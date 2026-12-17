from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from price_compare.alerts import (
    HttpxWebhookTransport,
    InMemoryTransport,
    evaluate_and_fire,
    expire_stale,
)
from price_compare.category_config import AlertRules
from price_compare.landed_cost import landed_cost
from price_compare.models import (
    Alert,
    Base,
    Evidence,
    Offer,
    PriceHistory,
    Product,
    Variant,
    WatchlistItem,
)

DEFAULT_RULES = AlertRules()  # cooldown 24h, expiry 72h, min discount 5%


@pytest.fixture
def session(sqlite_engine: Engine) -> Iterator[Session]:
    Base.metadata.create_all(sqlite_engine)
    factory = sessionmaker(bind=sqlite_engine, expire_on_commit=False, future=True)
    with factory() as s:
        yield s


def _seed(
    session: Session, *, offer_price: int, history: list[int], target: int = 35000
) -> WatchlistItem:
    product = Product(
        category="monitors", name="TestMonitor 27in 4K IPS 120Hz", gtin="123", mpn="T-1"
    )
    variant = Variant(product=product, label='27" 4K IPS 120Hz')
    ev = Evidence(
        source="test",
        url="https://example.test/p",
        kind="offer_price",
        fetched_at=datetime.now(UTC),
        payload_hash="h" * 64,
        payload_excerpt=None,
    )
    session.add_all([product, variant, ev])
    session.flush()
    offer = Offer(
        variant_id=variant.id,
        source="test",
        retailer="TestRetail",
        url="https://example.test/p",
        price_minor=offer_price,
        currency="GBP",
        in_stock=True,
        evidence_id=ev.id,
    )
    session.add(offer)
    session.flush()
    for p in history:
        session.add(
            PriceHistory(
                variant_id=variant.id,
                offer_id=offer.id,
                source="test",
                price_minor=p,
                currency="GBP",
            )
        )
    item = WatchlistItem(variant_id=variant.id, target_price_minor=target, active=True)
    session.add(item)
    session.commit()
    return item


def _fire(session: Session, item: WatchlistItem, transport, now: datetime, **kw):  # type: ignore[no-untyped-def]
    return evaluate_and_fire(
        session, item, config=DEFAULT_RULES, transport=transport, now=now, **kw
    )


def test_fires_exactly_once_with_evidence(session: Session) -> None:
    item = _seed(session, offer_price=30000, history=[34000, 35000, 36000])
    now = datetime.now(UTC)
    transport = InMemoryTransport()
    outcome = _fire(session, item, transport, now)
    assert outcome.status == "fired"
    assert outcome.alert is not None
    assert outcome.alert.status == "fired"
    assert outcome.alert.expires_at == now + timedelta(hours=72)
    assert len(transport.messages) == 1
    assert "£300.00" in transport.messages[0]
    assert "https://example.test/p" in transport.messages[0]
    fired_evidence = session.scalar(
        select(Evidence).where(Evidence.kind == "alert_fired")
    )
    assert fired_evidence is not None
    assert fired_evidence.id == outcome.alert.evidence_id

    # Second call inside the window: still exactly one message, no new alert.
    second = _fire(session, item, transport, now + timedelta(hours=1))
    assert second.status == "suppressed"
    assert second.reason == "alert already active"
    assert len(transport.messages) == 1


def test_cooldown_after_expiry(session: Session) -> None:
    item = _seed(session, offer_price=30000, history=[34000, 35000, 36000])
    rules = AlertRules(cooldown_hours=48, default_expiry_hours=24)
    now = datetime.now(UTC)
    transport = InMemoryTransport()
    outcome = evaluate_and_fire(
        session, item, config=rules, transport=transport, now=now
    )
    assert outcome.status == "fired"
    later = now + timedelta(hours=30)
    assert expire_stale(session, later) == 1
    stale = session.get(Alert, outcome.alert.id) if outcome.alert else None
    assert stale is not None and stale.status == "expired"
    second = evaluate_and_fire(
        session, item, config=rules, transport=transport, now=later
    )
    assert second.status == "suppressed"
    assert second.reason == "cooldown"
    assert len(transport.messages) == 1


def test_above_target_not_triggered(session: Session) -> None:
    item = _seed(session, offer_price=40000, history=[45000, 46000], target=35000)
    transport = InMemoryTransport()
    outcome = _fire(session, item, transport, datetime.now(UTC))
    assert outcome.status == "not_triggered"
    assert outcome.reason == "above target price"
    assert transport.messages == []
    assert session.scalar(select(Alert)) is None


def test_prefetch_recheck_suppresses_gone_deal(session: Session) -> None:
    item = _seed(session, offer_price=30000, history=[34000, 35000, 36000])
    transport = InMemoryTransport()
    now = datetime.now(UTC)
    gone = _fire(session, item, transport, now, prefetch=lambda: 36000)
    assert gone.status == "suppressed" and gone.reason == "deal gone on re-check"
    unreachable = _fire(session, item, transport, now + timedelta(seconds=1), prefetch=lambda: None)
    assert unreachable.status == "suppressed"
    assert unreachable.reason == "re-check unavailable"
    assert transport.messages == []


def test_tampered_price_rejected(session: Session) -> None:
    """Acceptance: verifier rejects a doctored price before anything renders."""
    item = _seed(session, offer_price=1000, history=[34000, 35000, 36000])
    transport = InMemoryTransport()
    outcome = _fire(session, item, transport, datetime.now(UTC))
    assert outcome.status == "suppressed"
    assert outcome.reason == "verifier violations"
    assert outcome.violations[0].kind == "price_inconsistent_with_history"
    assert transport.messages == []
    assert session.scalar(select(Alert)) is None


def test_discount_guardrail_suppresses_weak_deal(session: Session) -> None:
    item = _seed(session, offer_price=34800, history=[35000, 35000, 35000])
    transport = InMemoryTransport()
    outcome = _fire(session, item, transport, datetime.now(UTC))
    assert outcome.status == "suppressed"
    assert outcome.reason == "discount below guardrail"


def test_no_history_still_fires(session: Session) -> None:
    item = _seed(session, offer_price=30000, history=[])
    transport = InMemoryTransport()
    outcome = _fire(session, item, transport, datetime.now(UTC))
    assert outcome.status == "fired"


def test_landed_cost_evidence_row_stored(session: Session) -> None:
    """Acceptance: >£135 example computes VAT+duty and stores an evidence row."""
    item = _seed(session, offer_price=21000, history=[26000, 26500, 27000])
    lc = landed_cost(20000, shipping_minor=1000, duty_rate=0.0)
    transport = InMemoryTransport()
    outcome = _fire(session, item, transport, datetime.now(UTC), landed=lc)
    assert outcome.status == "fired"
    lc_ev = session.scalar(select(Evidence).where(Evidence.kind == "landed_cost"))
    assert lc_ev is not None
    # Summary text carries the recomputed total; hash covers the full payload.
    assert "252.00" in str(lc_ev.payload_excerpt)
    assert lc_ev.payload_hash


def test_send_failure_marks_failed_and_allows_retry(session: Session) -> None:
    class FailThenOk(InMemoryTransport):
        def __init__(self) -> None:
            super().__init__()
            self.fail = True

        def send(self, content: str) -> None:
            if self.fail:
                raise RuntimeError("webhook down")
            super().send(content)

    item = _seed(session, offer_price=30000, history=[34000, 35000, 36000])
    now = datetime.now(UTC)
    transport = FailThenOk()
    first = _fire(session, item, transport, now)
    assert first.status == "failed"
    assert first.alert is not None and first.alert.status == "failed"
    # Failed sends do not consume the cooldown: retry succeeds.
    transport.fail = False
    second = _fire(session, item, transport, now + timedelta(seconds=30))
    assert second.status == "fired"
    assert len(transport.messages) == 1


def test_http_webhook_delivery() -> None:
    """Real HTTP POST to a localhost server proves the transport works end-to-end."""
    captured: list[bytes] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            captured.append(self.rfile.read(length))
            self.send_response(204)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        transport = HttpxWebhookTransport(f"http://127.0.0.1:{port}/webhook")
        transport.send("deal alert")
    finally:
        server.shutdown()
        thread.join(timeout=5)
    assert len(captured) == 1
    body = json.loads(captured[0])
    assert body == {"content": "deal alert"}
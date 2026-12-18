from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from price_compare.digest import build_digest, render_digest
from price_compare.models import (
    Base,
    Evidence,
    Offer,
    PriceHistory,
    Product,
    Variant,
    WatchlistItem,
)


@pytest.fixture
def session(sqlite_engine: Engine) -> Iterator[Session]:
    Base.metadata.create_all(sqlite_engine)
    factory = sessionmaker(bind=sqlite_engine, expire_on_commit=False, future=True)
    with factory() as s:
        yield s


def _add_variant(
    session: Session, name: str, target: int, offer_price: int
) -> tuple[Variant, Offer]:
    product = Product(category="monitors", name=name, gtin=None, mpn=None)
    variant = Variant(product=product, label='27" 4K IPS 120Hz')
    ev = Evidence(
        source="test",
        url=f"https://example.test/{name.replace(' ', '-').lower()}",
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
        url=ev.url,
        price_minor=offer_price,
        currency="GBP",
        in_stock=True,
        evidence_id=ev.id,
    )
    session.add(offer)
    session.flush()
    item = WatchlistItem(variant_id=variant.id, target_price_minor=target, active=True)
    session.add(item)
    session.commit()
    return variant, offer


def _history(session: Session, variant: Variant, offer: Offer, at: datetime, price: int) -> None:
    session.add(
        PriceHistory(
            variant_id=variant.id,
            offer_id=offer.id,
            source="test",
            price_minor=price,
            currency="GBP",
            captured_at=at,
        )
    )
    session.commit()


def test_digest_moves_and_under_budget(session: Session) -> None:
    day = date(2026, 12, 17)
    day_start = datetime.combine(day, time.min, tzinfo=UTC)
    yesterday = day_start - timedelta(hours=1)
    today = day_start + timedelta(hours=2)

    a_variant, a_offer = _add_variant(session, "MonitorA", target=31000, offer_price=30000)
    _history(session, a_variant, a_offer, yesterday, 35000)
    _history(session, a_variant, a_offer, today, 30000)

    b_variant, b_offer = _add_variant(session, "MonitorB", target=15000, offer_price=20000)
    _history(session, b_variant, b_offer, yesterday, 20000)
    _history(session, b_variant, b_offer, today, 20000)

    digest = build_digest(session, day=day)
    assert len(digest.moves) == 2
    move_a = next(m for m in digest.moves if m.product_name == "MonitorA")
    assert move_a.yesterday_minor == 35000
    assert move_a.today_minor == 30000
    assert move_a.delta_minor == -5000
    move_b = next(m for m in digest.moves if m.product_name == "MonitorB")
    assert move_b.delta_minor == 0
    # Only MonitorA is under its £310 target.
    assert [c.product_name for c in digest.under_budget] == ["MonitorA"]
    assert digest.under_budget[0].url == a_offer.url

    text = render_digest(digest)
    assert "# Daily digest 2026-12-17" in text
    assert "£350.00 → £300.00 (down £50.00)" in text
    assert a_offer.url in text


def test_render_without_moves(session: Session) -> None:
    _add_variant(session, "Lonely", target=10000, offer_price=12000)
    digest = build_digest(session, day=date(2026, 12, 17))
    text = render_digest(digest)
    assert "Nothing moved." in text
    assert "None right now." in text

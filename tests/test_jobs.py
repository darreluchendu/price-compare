"""Scheduled-job tests — offline, with fake adapters and an in-memory transport."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from price_compare.alerts import InMemoryTransport
from price_compare.config import Settings
from price_compare.jobs import (
    _name_matches,
    evaluate_watchlist_alerts,
    refresh_watchlist,
    register_jobs,
    send_daily_digest,
    sync_hukd,
)
from price_compare.models import (
    Alert,
    Base,
    Evidence,
    Offer,
    Product,
    Variant,
    WatchlistItem,
)
from price_compare.scheduler import make_scheduler
from price_compare.sources.base import Hit, ParsedOffer


class FakeAdapter:
    name = "fake"

    def __init__(self, offers: list[ParsedOffer]) -> None:
        self._offers = offers

    def search(self, query: str) -> list[Hit]:
        return [Hit(source=self.name, product_name=query, url="https://example.com/p")]

    def offers_for(self, hit: Hit) -> list[ParsedOffer]:
        return self._offers


class BrokenAdapter:
    name = "broken"

    def search(self, query: str) -> list[Hit]:
        raise RuntimeError("page exploded")

    def offers_for(self, hit: Hit) -> list[ParsedOffer]:
        return []


def _offer(price: int = 32000) -> ParsedOffer:
    return ParsedOffer(
        source="fake",
        retailer="Shop A",
        url="https://example.com/buy",
        price_minor=price,
        evidence_url="https://example.com/evidence",
    )


@pytest.fixture
def factory(sqlite_engine: Engine) -> Iterator[sessionmaker[Session]]:
    Base.metadata.create_all(sqlite_engine)
    yield sessionmaker(sqlite_engine)


def _seed(factory: sessionmaker[Session], target: int | None = 35000) -> int:
    with factory() as session:
        product = Product(category="monitors", name="Test Monitor")
        session.add(product)
        session.flush()
        variant = Variant(product_id=product.id, label='27"')
        session.add(variant)
        session.flush()
        item = WatchlistItem(variant_id=variant.id, target_price_minor=target, active=True)
        session.add(item)
        session.commit()
        return item.id


def test_refresh_stores_offers_with_evidence(factory: sessionmaker[Session]) -> None:
    _seed(factory)
    settings = Settings(discord_webhook_url=None)
    report = refresh_watchlist(factory, settings, adapters=[FakeAdapter([_offer()])])
    assert report.items_seen == 1
    assert report.offers_stored == 1
    with factory() as session:
        offer = session.scalar(select(Offer))
        assert offer is not None
        assert offer.price_minor == 32000
        assert session.get(Evidence, offer.evidence_id) is not None


class NeighbourAdapter(FakeAdapter):
    """Search answers with category neighbours — cable pages under monitor queries."""

    def search(self, query: str) -> list[Hit]:
        return [
            Hit(
                source=self.name,
                product_name="Cable Matters Certified Thunderbolt 40Gbps",
                url="https://example.com/cable",
            )
        ]


def test_refresh_skips_name_mismatch_hits(factory: sessionmaker[Session]) -> None:
    _seed(factory)  # product "Test Monitor"
    settings = Settings(discord_webhook_url=None)
    report = refresh_watchlist(factory, settings, adapters=[NeighbourAdapter([_offer()])])
    assert report.offers_stored == 0
    with factory() as session:
        assert session.scalar(select(Offer)) is None


@pytest.mark.parametrize(
    ("product_name", "hit_name", "expected"),
    [
        # the reported incident: a Thunderbolt cable stored under an LG monitor
        ("LG UltraFine 27 4K", "Cable Matters Certified Thunderbolt 40Gbps", False),
        # only the brand shared — a different monitor line
        ("LG UltraFine 27 4K", "LG UltraWide 34 Curved Gaming Monitor", False),
        # full containment passes
        ("LG UltraFine 27 4K", "LG UltraFine 27 inch 4K Monitor", True),
        # ≥2 shared significant tokens (short tokens like 'fc'/'25' excluded)
        ("Sony WH-1000XM5", "Sony WH-1000XM5 Headphones Black", True),
        ("Sony WH-1000XM5", "Competitor ANC Headphones", False),
        # nothing meaningful to compare — let the source decide
        ("", "anything at all", True),
    ],
)
def test_name_matches(product_name: str, hit_name: str, expected: bool) -> None:
    assert _name_matches(product_name, hit_name) is expected


def test_refresh_isolates_broken_sources(factory: sessionmaker[Session]) -> None:
    _seed(factory)
    settings = Settings(discord_webhook_url=None)
    report = refresh_watchlist(
        factory, settings, adapters=[BrokenAdapter(), FakeAdapter([_offer()])]
    )
    assert "broken" in report.errors
    assert report.offers_stored == 1  # the healthy source still ran


def test_alert_fires_once_then_cooldown(factory: sessionmaker[Session]) -> None:
    _seed(factory)
    with factory() as session:
        product = session.scalar(select(Product))
        variant = session.scalar(select(Variant))
        assert product is not None and variant is not None
        evidence = Evidence(
            source="fake", url="https://example.com/evidence", kind="offer", payload_hash="x"
        )
        session.add(evidence)
        session.flush()
        session.add(
            Offer(
                variant_id=variant.id,
                source="fake",
                retailer="Shop A",
                url="https://example.com/buy",
                price_minor=32000,
                in_stock=True,
                evidence_id=evidence.id,
            )
        )
        session.commit()
    settings = Settings(discord_webhook_url=None)
    transport = InMemoryTransport()

    first = evaluate_watchlist_alerts(factory, settings, transport=transport)
    assert [outcome.status for _, outcome in first] == ["fired"]
    assert transport.messages  # the deal went out
    assert "£320.00" in transport.messages[0]

    second = evaluate_watchlist_alerts(factory, settings, transport=InMemoryTransport())
    assert [outcome.status for _, outcome in second] == ["suppressed"]
    with factory() as session:
        assert session.scalar(select(Alert).where(Alert.status == "fired")) is not None


def test_alerts_noop_without_webhook(factory: sessionmaker[Session]) -> None:
    _seed(factory)
    assert evaluate_watchlist_alerts(factory, Settings(discord_webhook_url=None)) == []


def test_hukd_sync_kill_switch_returns_empty(factory: sessionmaker[Session]) -> None:
    _seed(factory)
    report = sync_hukd(factory, Settings(discord_webhook_url=None, hukd_enabled=False))
    assert report.deals_seen == 0
    assert report.stored == 0


def test_digest_noop_then_send(factory: sessionmaker[Session]) -> None:
    _seed(factory)
    settings = Settings(discord_webhook_url=None)
    assert send_daily_digest(factory, settings) is False
    transport = InMemoryTransport()
    assert send_daily_digest(factory, settings, transport=transport) is True
    assert transport.messages


def test_register_jobs_ids(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path, discord_webhook_url=None)
    scheduler = make_scheduler(settings)
    ids = register_jobs(scheduler, settings)
    assert ids == ["refresh_watchlist", "hukd_sync", "watchlist_alerts", "daily_digest"]
    assert {job.id for job in scheduler.get_jobs()} == set(ids)

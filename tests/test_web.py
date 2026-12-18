"""Web UI tests — TestClient against a seeded sqlite DB and fake adapters (offline)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from price_compare.app import create_app
from price_compare.models import (
    Base,
    Evidence,
    Offer,
    PriceHistory,
    Product,
    Variant,
    WatchlistItem,
)
from price_compare.sources.base import Hit, ParsedOffer


class FakeAdapter:
    name = "fake"

    def __init__(
        self, hits: list[Hit] | None = None, offers: list[ParsedOffer] | None = None
    ) -> None:
        self._hits = hits or []
        self._offers = offers or []

    def search(self, query: str) -> list[Hit]:
        return self._hits

    def offers_for(self, hit: Hit) -> list[ParsedOffer]:
        return self._offers


class BrokenAdapter:
    name = "broken"

    def search(self, query: str) -> list[Hit]:
        raise RuntimeError("page exploded")

    def offers_for(self, hit: Hit) -> list[ParsedOffer]:
        return []


@pytest.fixture
def factory(sqlite_engine: Engine) -> Iterator[sessionmaker[Session]]:
    Base.metadata.create_all(sqlite_engine)
    yield sessionmaker(sqlite_engine)


def _client(factory: sessionmaker[Session], adapters: list[Any] | None = None) -> TestClient:
    return TestClient(create_app(session_factory=factory, adapters=adapters))


def _seed(factory: sessionmaker[Session]) -> tuple[int, int]:
    with factory() as session:
        product = Product(category="monitors", name="LG UltraGear 27GS93A-B")
        session.add(product)
        session.flush()
        variant = Variant(product_id=product.id, label='27" 165Hz')
        session.add(variant)
        session.flush()
        item = WatchlistItem(variant_id=variant.id, target_price_minor=35000, active=True)
        session.add(item)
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
        session.add(PriceHistory(variant_id=variant.id, source="fake", price_minor=33500))
        session.commit()
        return item.id, evidence.id


def test_dashboard_renders_watchlist_state(factory: sessionmaker[Session]) -> None:
    _seed(factory)
    resp = _client(factory).get("/")
    assert resp.status_code == 200
    assert "LG UltraGear" in resp.text
    assert "£320.00" in resp.text
    assert "https://example.com/evidence" in resp.text


def test_query_page_ranks_and_applies_price_cap(factory: sessionmaker[Session]) -> None:
    hit = Hit(source="fake", product_name="Some monitor", url="https://example.com/p")
    offers = [
        ParsedOffer(
            source="fake",
            retailer="Cheap Shop",
            url="https://example.com/a",
            price_minor=25000,
            evidence_url="https://example.com/ev-a",
        ),
        ParsedOffer(
            source="fake",
            retailer="Pricey Shop",
            url="https://example.com/b",
            price_minor=40000,
            in_stock=False,
            evidence_url="https://example.com/ev-b",
        ),
    ]
    resp = _client(factory, [FakeAdapter([hit], offers)]).get(
        "/query", params={"q": "monitor under £300"}
    )
    assert resp.status_code == 200
    assert "£250.00" in resp.text
    assert "Cheap Shop" in resp.text
    assert "https://example.com/ev-a" in resp.text
    # Over the stated cap and out of stock ⇒ filtered out.
    assert "Pricey Shop" not in resp.text


def test_query_page_without_cap_keeps_results_and_collapses_sellers(
    factory: sessionmaker[Session],
) -> None:
    hit = Hit(source="fake", product_name="Some monitor", url="https://example.com/p")
    offers = [
        ParsedOffer(
            source="fake", retailer="Cheap Shop", url="https://example.com/a", price_minor=25000
        ),
        ParsedOffer(
            source="fake",
            retailer="Pricey Shop",
            url="https://example.com/b",
            price_minor=40000,
            in_stock=False,
        ),
    ]
    resp = _client(factory, [FakeAdapter([hit], offers)]).get("/query", params={"q": "monitor"})
    assert "£250.00" in resp.text
    # No cap stated ⇒ nothing dropped for price; but same-product seller offers
    # collapse to one row (cheapest in stock), so the out-of-stock £400 listing
    # no longer floods the page as a duplicate.
    assert "£400.00" not in resp.text
    assert "Pricey Shop" not in resp.text


def test_query_page_shows_platform_chip(factory: sessionmaker[Session]) -> None:
    hit = Hit(source="fake", product_name="Stray", url="https://example.com/buy")
    offer = ParsedOffer(
        source="fake",
        retailer="Eneba",
        url="https://example.com/buy",
        price_minor=1068,
        platform="Windows / Xbox One",
    )
    resp = _client(factory, [FakeAdapter([hit], [offer])]).get(
        "/query", params={"q": "stray xbox key"}
    )
    assert resp.status_code == 200
    assert "Windows / Xbox One" in resp.text


def test_query_source_failure_is_visible_not_fatal(factory: sessionmaker[Session]) -> None:
    hit = Hit(source="fake", product_name="Some monitor", url="https://example.com/p")
    offers = [
        ParsedOffer(
            source="fake", retailer="Cheap Shop", url="https://example.com/a", price_minor=25000
        ),
    ]
    resp = _client(factory, [BrokenAdapter(), FakeAdapter([hit], offers)]).get(
        "/query", params={"q": "monitor"}
    )
    assert resp.status_code == 200
    assert "page exploded" in resp.text  # degraded source surfaced
    assert "£250.00" in resp.text  # other sources still render


def test_intent_chips_parsed_deterministically(factory: sessionmaker[Session]) -> None:
    resp = _client(factory, []).get("/query", params={"q": '27" 4k ips 165hz monitor under £300'})
    assert "27.0″" in resp.text
    assert "4K" in resp.text
    assert "IPS" in resp.text
    assert "165Hz" in resp.text
    assert "£300.00" in resp.text


def test_watchlist_page_shows_best_offer_and_history(factory: sessionmaker[Session]) -> None:
    item_id, _ = _seed(factory)
    client = _client(factory)
    page = client.get("/watchlist")
    assert page.status_code == 200
    assert "LG UltraGear" in page.text
    assert "£320.00" in page.text
    assert "evidence" in page.text

    history = client.get(f"/watchlist/{item_id}/history")
    assert history.status_code == 200
    assert "£335.00" in history.text

    missing = client.get("/watchlist/999/history")
    assert missing.status_code == 404


def test_watchlist_target_set_clear_and_at_goal(factory: sessionmaker[Session]) -> None:
    item_id, _ = _seed(factory)
    client = _client(factory)
    # seeded target £350 vs best offer £320 → badge shows
    assert "at goal" in client.get("/watchlist").text

    resp = client.post(
        f"/watchlist/{item_id}/target", data={"price": "300"}, follow_redirects=False
    )
    assert resp.status_code == 303
    with factory() as session:
        assert session.get(WatchlistItem, item_id).target_price_minor == 30000
    page = client.get("/watchlist")  # £320 is above a £300 target now
    assert "at goal" not in page.text
    assert 'value="300.00"' in page.text

    client.post(f"/watchlist/{item_id}/target", data={"price": ""})
    with factory() as session:
        assert session.get(WatchlistItem, item_id).target_price_minor is None

    assert client.post(f"/watchlist/{item_id}/target", data={"price": "abc"}).status_code == 400
    assert client.post("/watchlist/999/target", data={"price": "10"}).status_code == 404


def test_digest_page_renders(factory: sessionmaker[Session]) -> None:
    """Seeded with yesterday-vs-today history so the moves branch renders."""
    now = datetime.now(UTC)
    with factory() as s:
        product = Product(category="monitors", name="Test Monitor")
        s.add(product)
        s.flush()
        variant = Variant(product_id=product.id, label='27"')
        s.add(variant)
        s.flush()
        s.add(WatchlistItem(variant_id=variant.id, target_price_minor=35000, active=True))
        evidence = Evidence(
            source="fake", url="https://example.com/evidence", kind="offer", payload_hash="x"
        )
        s.add(evidence)
        s.flush()
        offer = Offer(
            variant_id=variant.id,
            source="fake",
            retailer="Shop A",
            url="https://example.com/buy",
            price_minor=32000,
            in_stock=True,
            evidence_id=evidence.id,
        )
        s.add(offer)
        s.flush()
        s.add(
            PriceHistory(
                variant_id=variant.id,
                offer_id=offer.id,
                source="fake",
                price_minor=33000,
                captured_at=now - timedelta(days=1),
            )
        )
        s.add(
            PriceHistory(
                variant_id=variant.id,
                offer_id=offer.id,
                source="fake",
                price_minor=32000,
                captured_at=now,
            )
        )
        s.commit()
    resp = _client(factory).get("/digest")
    assert resp.status_code == 200
    assert "Digest" in resp.text
    # the moves loop must render both prices (regression: `is not None` 500)
    assert "£330.00" in resp.text
    assert "£320.00" in resp.text

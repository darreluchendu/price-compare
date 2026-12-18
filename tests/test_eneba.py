"""Eneba game-key adapter tests — fully offline via FakeClient (no network)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from eneba_helpers import ENEBA_ROBOTS, UK_PRODUCT, product_html, sitemap_index, urlset
from hukd_helpers import FakeClient, resp
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from price_compare.models import Base
from price_compare.sources.budget import BudgetExceeded, CallBudget
from price_compare.sources.eneba import (
    _BASE,
    EnebaAdapter,
    EnebaBlocked,
    EnebaDisabled,
    ProductFacts,
)

STRAY_URL = UK_PRODUCT


def _client(
    *,
    products: dict[str, list[str]] | None = None,
    pages: dict[str, Any] | None = None,
    robots: Any | None = None,
) -> FakeClient:
    routes: dict[str, Any] = {
        "robots.txt": robots if robots is not None else resp(200, text=ENEBA_ROBOTS),
        "/sitemap.xml": resp(200, text=sitemap_index([1, 2])),
    }
    if products is not None:
        for n, urls in products.items():
            routes[f"/sitemap/products{n}.xml"] = resp(200, text=urlset(urls))
    if pages is not None:
        routes.update(pages)
    return FakeClient(routes)


@pytest.fixture
def session(sqlite_engine: Engine) -> Iterator[Session]:
    Base.metadata.create_all(sqlite_engine)
    with sessionmaker(sqlite_engine)() as session:
        yield session


UK_CATALOG = {
    1: [
        "https://www.eneba.com/xbox-stray-pc-xbox-live-key-united-kingdom",
        "https://www.eneba.com/playstation-stray-ps4-key-united-states",
        "https://www.eneba.com/spotify-premium-1-month-key-albania",
    ],
    2: [
        "https://www.eneba.com/xbox-stray-pc-xbox-live-key-united-kingdom",  # dup
        "https://www.eneba.com/xbox-halo-infinite-xbox-live-key-united-kingdom",
    ],
}


def _adapter(client: FakeClient, **kwargs: Any) -> EnebaAdapter:
    return EnebaAdapter(client, **kwargs)


def test_catalog_filters_region_and_dedupes() -> None:
    adapter = _adapter(_client(products=UK_CATALOG))
    catalog = adapter.catalog()
    assert catalog == [
        "https://www.eneba.com/xbox-stray-pc-xbox-live-key-united-kingdom",
        "https://www.eneba.com/xbox-halo-infinite-xbox-live-key-united-kingdom",
    ]


def test_catalog_skips_404_products_file() -> None:
    # products2 route absent → FakeClient defaults to 404; scan must survive it.
    adapter = _adapter(_client(products={1: UK_CATALOG[1]}))
    catalog = adapter.catalog()
    assert "https://www.eneba.com/xbox-stray-pc-xbox-live-key-united-kingdom" in catalog
    assert len(catalog) == 1


def test_catalog_is_scanned_once_per_instance() -> None:
    client = _client(products=UK_CATALOG)
    adapter = _adapter(client)
    adapter.catalog()
    requests_after_first = len(client.requested)
    adapter.catalog()
    assert len(client.requested) == requests_after_first


def test_search_matches_all_tokens_and_fetches_page() -> None:
    client = _client(
        products=UK_CATALOG,
        pages={
            STRAY_URL: resp(200, text=product_html("xbox-stray-pc-xbox-live-key-united-kingdom"))
        },
    )
    adapter = _adapter(client)
    hits = adapter.search("stray xbox")
    assert len(hits) == 1
    assert hits[0].product_name == "Stray PC/XBOX LIVE Key UNITED KINGDOM"
    assert hits[0].price_minor == 1068


def test_search_requires_every_token() -> None:
    adapter = _adapter(_client(products=UK_CATALOG))
    assert adapter.search("stray playstation 5") == []


def test_search_empty_query_short_circuits() -> None:
    adapter = _adapter(_client(products=UK_CATALOG))
    assert adapter.search("£ under 15") == []


def test_offers_picks_cheapest_in_stock_gbp_auction() -> None:
    html = product_html(
        "xbox-stray-pc-xbox-live-key-united-kingdom",
        auctions=[
            {"amount": 1068, "in_stock": True},
            {"amount": 1015, "in_stock": True},
            {"amount": 990, "in_stock": False},  # cheaper but unavailable
        ],
    )
    client = _client(products=UK_CATALOG, pages={STRAY_URL: resp(200, text=html)})
    adapter = _adapter(client)
    offers = adapter.offers_for(adapter.search("stray xbox")[0])
    assert len(offers) == 1
    offer = offers[0]
    assert offer.price_minor == 1015
    assert offer.in_stock is True
    assert offer.currency == "GBP"
    assert offer.retailer == "Eneba"
    assert offer.evidence_url == STRAY_URL
    assert "£10.15" in (offer.payload_excerpt or "")
    assert "2 sellers" in (offer.payload_excerpt or "")


def test_offers_joins_platform_labels() -> None:
    html = product_html(
        "xbox-stray-pc-xbox-live-key-united-kingdom",
        works_on=[{"label": "Windows"}, {"label": "Xbox One"}, {"label": "Windows"}],
    )
    client = _client(products=UK_CATALOG, pages={STRAY_URL: resp(200, text=html)})
    adapter = _adapter(client)
    offer = adapter.offers_for(adapter.search("stray xbox")[0])[0]
    assert offer.platform == "Windows / Xbox One"


def test_non_gbp_auction_is_ignored() -> None:
    html = product_html(
        "xbox-stray-pc-xbox-live-key-united-kingdom",
        auctions=[{"amount": 1300, "in_stock": True, "currency": "USD"}],
    )
    client = _client(products=UK_CATALOG, pages={STRAY_URL: resp(200, text=html)})
    adapter = _adapter(client)
    assert adapter.search("stray xbox") == []


def test_out_of_stock_product_yields_no_offer() -> None:
    html = product_html(
        "xbox-stray-pc-xbox-live-key-united-kingdom",
        auctions=[{"amount": 1068, "in_stock": False}],
    )
    client = _client(products=UK_CATALOG, pages={STRAY_URL: resp(200, text=html)})
    adapter = _adapter(client)
    assert adapter.search("stray xbox") == []


def test_region_mismatched_product_page_is_skipped() -> None:
    html = product_html("xbox-stray-pc-xbox-live-key-united-kingdom", regions=["united_states"])
    client = _client(products=UK_CATALOG, pages={STRAY_URL: resp(200, text=html)})
    adapter = _adapter(client)
    assert adapter.search("stray xbox") == []


def test_missing_apollo_state_yields_no_hits() -> None:
    client = _client(
        products=UK_CATALOG,
        pages={STRAY_URL: resp(200, text=product_html("x", with_apollo=False))},
    )
    adapter = _adapter(client)
    assert adapter.search("stray xbox") == []


def test_404_product_page_tolerated_in_search() -> None:
    client = _client(products=UK_CATALOG, pages={STRAY_URL: resp(404)})
    adapter = _adapter(client)
    assert adapter.search("stray xbox") == []


def test_budget_exhaustion_raises(session: Session) -> None:
    # robots.txt is unbudgeted (like HUKD); index + first products file = 2 calls,
    # so the third fetch (products2 or a product page) exhausts the budget.
    client = _client(products=UK_CATALOG)
    adapter = EnebaAdapter(client, CallBudget(session, "eneba", 2))
    with pytest.raises(BudgetExceeded):
        adapter.search("stray xbox")


def test_catalog_stops_scanning_on_budget_exhaustion(session: Session) -> None:
    # Budget dies on the second products file: the scan must stop at once.
    # Swallowing per-chunk (old behaviour) hammered ~70 remaining files with
    # tracebacks and returned a silently truncated catalog as if complete.
    client = _client(
        products={
            1: ["https://www.eneba.com/xbox-stray-pc-xbox-live-key-united-kingdom"],
            2: ["https://www.eneba.com/xbox-halo-infinite-xbox-live-key-united-kingdom"],
        }
    )
    adapter = EnebaAdapter(client, CallBudget(session, "eneba", 2))
    with pytest.raises(BudgetExceeded):
        adapter.catalog()


def test_short_tokens_survive_query_filtering(
    monkeypatch: pytest.MonkeyPatch, session: Session
) -> None:
    # "fc 27" (EA Sports FC 27): the >=2 word filter keeps "fc" — the old
    # >2 rule degenerated the query to just "27" and matched any slug with it.
    fc_url = "https://www.eneba.com/ea-sports-fc-27-ultimate-edition-xbox-live-key-united-kingdom"
    other_url = "https://www.eneba.com/xbox-stray-pc-xbox-live-key-united-kingdom"
    client = _client(products={1: [fc_url], 2: [other_url]})
    adapter = EnebaAdapter(client, CallBudget(session, "eneba", 10))

    def stub_fetch(url: str) -> ProductFacts:
        return ProductFacts(
            name="stub",
            url=url,
            price_minor=2000,
            currency="GBP",
            in_stock=True,
            platform=None,
            seller_count=1,
        )

    # Stub the page parse: this test is about slug/word matching, not Apollo HTML.
    monkeypatch.setattr(adapter, "_fetch_product", stub_fetch)
    hits = adapter.search("fc 27")
    assert [h.url for h in hits] == [fc_url]


def test_hard_bans_and_host_pinning() -> None:
    adapter = _adapter(_client())
    for bad in (
        f"{_BASE}/search?q=stray",  # robots-banned path + parameterised
        f"{_BASE}/checkout/cart",
        "https://www.eneba.com.evil.com/xbox-stray-pc-xbox-live-key-united-kingdom",
        "https://evil.com/xbox-stray",
    ):
        with pytest.raises(EnebaBlocked):
            adapter._assert_allowed(bad)  # guard logic exercised directly


def test_robots_unverifiable_fails_closed() -> None:
    adapter = _adapter(_client(robots=resp(500)))
    with pytest.raises(EnebaBlocked, match="unverifiable"):
        adapter.catalog()


def test_kill_switch_raises_disabled() -> None:
    adapter = _adapter(_client(), enabled=False)
    with pytest.raises(EnebaDisabled):
        adapter.search("stray xbox")

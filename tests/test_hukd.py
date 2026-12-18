"""HUKD adapter tests — fully offline via FakeClient (no network, no live fetching)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from hukd_helpers import (
    ROBOTS_PERMISSIVE,
    FakeClient,
    deal_detail,
    gz,
    recent_lastmod,
    resp,
    sitemap_index,
    thread_html,
    urlset,
)
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from price_compare.models import Base
from price_compare.sources.base import Hit
from price_compare.sources.budget import BudgetExceeded, CallBudget
from price_compare.sources.hukd import (
    _BASE,
    HukdAdapter,
    HukdBlocked,
    HukdDisabled,
)

DEAL_URL = "https://www.hotukdeals.com/deals/silvercrest-spot-cleaner-5067128"


@pytest.fixture
def session(sqlite_engine: Engine) -> Iterator[Session]:
    Base.metadata.create_all(sqlite_engine)
    with sessionmaker(sqlite_engine)() as session:
        yield session


def _client(deal_url: str = DEAL_URL, detail: dict[str, Any] | None = None) -> FakeClient:
    return FakeClient(
        {
            "robots.txt": resp(200, text=ROBOTS_PERMISSIVE),
            "/sitemap/sitemap.xml.gz": resp(200, content=gz(sitemap_index([1]))),
            "sitemap-index-deals-1": resp(
                200, content=gz(urlset([(deal_url, recent_lastmod())]))
            ),
            deal_url.removeprefix(_BASE): resp(
                200, text=thread_html(detail or deal_detail())
            ),
        }
    )


def test_recent_deals_extracts_facts() -> None:
    adapter = HukdAdapter(_client())
    deals = adapter.recent_deals()
    assert len(deals) == 1
    facts = deals[0]
    assert facts.title == "SILVERCREST Spot Cleaner"
    assert facts.price_minor == 1899
    assert facts.merchant == "Lidl"
    assert facts.temperature == pytest.approx(38.69)
    assert facts.was_price_minor is None
    assert facts.expired is False


def test_recent_deals_twice_does_not_refetch() -> None:
    client = _client()
    adapter = HukdAdapter(client)
    first = adapter.recent_deals()
    count = len(client.requested)
    second = adapter.recent_deals()
    assert second[0] is first[0]  # cached facts, not a re-fetch
    assert len(client.requested) == count  # zero extra calls: index + threads cached


def test_was_price_parsed_from_title() -> None:
    detail = deal_detail(
        title="LG monitor — was £499.99 now £349.99 at Currys", price=349.99
    )
    adapter = HukdAdapter(_client(detail=detail))
    facts = adapter.recent_deals()[0]
    assert facts.price_minor == 34999
    assert facts.was_price_minor == 49999


def test_search_filters_locally_without_touching_search_endpoint() -> None:
    second_url = "https://www.hotukdeals.com/deals/bike-tyres-42483"
    client = FakeClient(
        {
            "robots.txt": resp(200, text=ROBOTS_PERMISSIVE),
            "/sitemap/sitemap.xml.gz": resp(200, content=gz(sitemap_index([1]))),
            "sitemap-index-deals-1": resp(
                200,
                content=gz(
                    urlset(
                        [
                            (DEAL_URL, recent_lastmod()),
                            (second_url, recent_lastmod()),
                        ]
                    )
                ),
            ),
            "silvercrest-spot-cleaner": resp(200, text=thread_html(deal_detail())),
            "bike-tyres": resp(
                200,
                text=thread_html(
                    deal_detail(title="Bike tyres 40% off", price=19.99, threadId="42483")
                ),
            ),
        }
    )
    adapter = HukdAdapter(client)
    hits = adapter.search("silvercrest")
    assert [hit.product_name for hit in hits] == ["SILVERCREST Spot Cleaner"]
    assert not any("/search" in url for url in client.requested)


@pytest.mark.parametrize(
    "url",
    [
        f"{_BASE}/search?q=monitor",
        f"{_BASE}/wl/12345",
        f"{_BASE}/visit/threadmain/1",
        f"{_BASE}/deals/whatever-1?layout=grid",
        "https://evil.example.com/deals/x",
    ],
)
def test_disallowed_paths_refused(url: str) -> None:
    adapter = HukdAdapter(_client())
    with pytest.raises(HukdBlocked):
        adapter._get(url)


def test_robots_unverifiable_fails_closed() -> None:
    client = FakeClient(
        {
            "robots.txt": resp(500),
            "/sitemap/sitemap.xml.gz": resp(200, content=gz(sitemap_index([1]))),
        }
    )
    adapter = HukdAdapter(client)
    with pytest.raises(HukdBlocked, match="fail closed"):
        adapter.recent_deals()


def test_kill_switch_raises_disabled_without_fetching() -> None:
    client = _client()
    adapter = HukdAdapter(client, enabled=False)
    with pytest.raises(HukdDisabled):
        adapter.recent_deals()
    assert client.requested == []


def test_http_429_blocks_and_signals_backoff() -> None:
    client = _client()
    client.routes[DEAL_URL.removeprefix(_BASE)] = resp(429)
    adapter = HukdAdapter(client)
    with pytest.raises(HukdBlocked, match="429"):
        adapter.recent_deals()


def test_removed_deal_is_skipped() -> None:
    client = _client()
    client.routes[DEAL_URL.removeprefix(_BASE)] = resp(404)
    adapter = HukdAdapter(client)
    assert adapter.recent_deals() == []


def test_stale_lastmod_filtered_out() -> None:
    client = FakeClient(
        {
            "robots.txt": resp(200, text=ROBOTS_PERMISSIVE),
            "/sitemap/sitemap.xml.gz": resp(200, content=gz(sitemap_index([1]))),
            "sitemap-index-deals-1": resp(
                200, content=gz(urlset([(DEAL_URL, "2019-01-16T00:00:00+00:00")]))
            ),
        }
    )
    adapter = HukdAdapter(client)
    assert adapter.recent_deals() == []


def test_budget_exhausted_raises(session: Session) -> None:
    budget = CallBudget(session, "hukd", limit=0)
    adapter = HukdAdapter(_client(), budget=budget)
    with pytest.raises(BudgetExceeded):
        adapter.recent_deals()


def test_offers_for_carries_facts_and_evidence() -> None:
    detail = deal_detail(
        title="LG monitor — was £499.99 now £349.99", price=349.99
    )
    adapter = HukdAdapter(_client(detail=detail))
    facts = adapter.recent_deals()[0]
    hit = Hit(source="hukd", product_name=facts.title, url=facts.url, ref=facts.thread_id)
    offers = adapter.offers_for(hit)
    assert len(offers) == 1
    offer = offers[0]
    assert offer.price_minor == 34999
    assert offer.was_price_minor == 49999
    assert offer.retailer == "Lidl"
    assert offer.in_stock is True
    assert offer.evidence_url == facts.url
    assert offer.payload_excerpt is not None
    assert "LG monitor" in offer.payload_excerpt


def test_expired_deal_marked_out_of_stock() -> None:
    detail = deal_detail(isExpired=True)
    adapter = HukdAdapter(_client(detail=detail))
    facts = adapter.recent_deals()[0]
    hit = Hit(source="hukd", product_name=facts.title, url=facts.url)
    assert adapter.offers_for(hit)[0].in_stock is False

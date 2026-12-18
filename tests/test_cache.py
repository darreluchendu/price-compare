"""Cache-proxy behaviour: TTL hits, stale-on-error, corruption recovery, kill switch."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from price_compare.config import Settings
from price_compare.db import session_scope
from price_compare.models import CacheEntry
from price_compare.sources import cache
from price_compare.sources.base import Hit, ParsedOffer


class FakeAdapter:
    name = "fake"

    def __init__(self) -> None:
        self.search_calls = 0
        self.offer_calls = 0
        self.fail = False

    def search(self, query: str) -> list[Hit]:
        self.search_calls += 1
        if self.fail:
            raise RuntimeError("source down")
        return [Hit(source=self.name, product_name=f"item {query}", url=f"https://x.test/{query}")]

    def offers_for(self, hit: Hit) -> list[ParsedOffer]:
        self.offer_calls += 1
        if self.fail:
            raise RuntimeError("source down")
        return [ParsedOffer(source=self.name, retailer="Fake", url=hit.url, price_minor=4999)]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    cache._reset_sessions()
    yield Settings(data_dir=tmp_path)  # type: ignore[call-arg]
    cache._reset_sessions()


def test_fresh_entry_skips_second_call(settings: Settings) -> None:
    inner = FakeAdapter()
    adapter = cache.CachedAdapter(inner, settings)
    first = adapter.search("monitor")
    second = adapter.search("monitor")
    assert inner.search_calls == 1
    assert first == second


def test_different_queries_cache_separately(settings: Settings) -> None:
    inner = FakeAdapter()
    adapter = cache.CachedAdapter(inner, settings)
    adapter.search("monitor")
    adapter.search("keyboard")
    assert inner.search_calls == 2


def test_offers_cached_independently_of_search(settings: Settings) -> None:
    inner = FakeAdapter()
    adapter = cache.CachedAdapter(inner, settings)
    hit = adapter.search("monitor")[0]
    adapter.offers_for(hit)
    adapter.offers_for(hit)
    assert inner.offer_calls == 1


def test_stale_entry_served_when_source_fails(settings: Settings) -> None:
    inner = FakeAdapter()
    adapter = cache.CachedAdapter(inner, settings)
    expected = adapter.search("monitor")
    cache.expire_all(settings)  # entry now expired but inside the grace window
    inner.fail = True
    assert adapter.search("monitor") == expected


def test_failure_without_cache_propagates(settings: Settings) -> None:
    inner = FakeAdapter()
    inner.fail = True
    adapter = cache.CachedAdapter(inner, settings)
    with pytest.raises(RuntimeError, match="source down"):
        adapter.search("monitor")


def test_corrupt_payload_is_a_miss_not_a_crash(settings: Settings) -> None:
    inner = FakeAdapter()
    adapter = cache.CachedAdapter(inner, settings)
    adapter.search("monitor")
    factory = cache._sessions(settings)
    assert factory is not None
    with session_scope(factory) as session:
        row = session.get(CacheEntry, cache._key("fake", "search", '["monitor"]'))
        assert row is not None
        row.payload = "{not json"
    assert adapter.search("monitor")  # refetched, no exception
    assert inner.search_calls == 2


def test_cache_disabled_passes_through(tmp_path: Path) -> None:
    cache._reset_sessions()
    settings = Settings(data_dir=tmp_path, cache_enabled=False)  # type: ignore[call-arg]
    inner = FakeAdapter()
    adapter = cache.CachedAdapter(inner, settings)
    adapter.search("monitor")
    adapter.search("monitor")
    assert inner.search_calls == 2
    cache._reset_sessions()


def test_expired_beyond_grace_refetches(settings: Settings) -> None:
    inner = FakeAdapter()
    adapter = cache.CachedAdapter(inner, settings)
    adapter.search("monitor")
    factory = cache._sessions(settings)
    assert factory is not None
    cutoff = time.time() - settings.cache_stale_grace_s - 60
    with session_scope(factory) as session:
        session.query(CacheEntry).update({CacheEntry.expires_at: cutoff})
    adapter.search("monitor")
    assert inner.search_calls == 2

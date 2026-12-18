"""eBay item adapter — offline tests (fake client, no network).

Robots stance under test: /sch/ search is banned upstream, so only URL-paste
item tracking exists; the guard must fail closed.
"""

from __future__ import annotations

import httpx
import pytest

from price_compare.sources import ebay as ebay_mod
from price_compare.sources.ebay import (
    EbayBlocked,
    EbayItemAdapter,
    canonical_item_url,
    parse_item_page,
)

_ITEM_HTML = """<html><head>
<meta property="og:title" content="Xbox Series X 1TB Console — Marvels Limited Edition"/>
<meta itemprop="price" content="429.00"/>
</head><body><h1>Xbox Series X 1TB Console</h1></body></html>"""

_SOLD_OUT_HTML = """<html><head>
<meta property="og:title" content="Old Listing"/>
</head><body><div>This item is out of stock</div></body></html>"""


class FakeClient:
    def __init__(self, routes: dict[str, str]) -> None:
        self.routes = routes

    def get(self, url: str, **kwargs) -> httpx.Response:  # noqa: ANN003
        body = self.routes.get(url)
        if body is None:
            return httpx.Response(404, request=httpx.Request("GET", url))
        return httpx.Response(200, request=httpx.Request("GET", url), text=body)


@pytest.fixture(autouse=True)
def _fresh_robots() -> None:
    ebay_mod.reset_robots_cache()
    yield
    ebay_mod.reset_robots_cache()


def test_canonical_item_url_accepts_plain_listing() -> None:
    assert (
        canonical_item_url("https://www.ebay.co.uk/itm/1234567890ABCD?var=")
        == "https://www.ebay.co.uk/itm/1234567890"
    )


def test_canonical_item_url_rejects_banned_params_and_foreign_hosts() -> None:
    assert canonical_item_url("https://www.ebay.co.uk/itm/123?_nkw=xbox") is None
    assert canonical_item_url("https://www.ebay.co.uk/itm/123?action=BESTOFFER") is None
    assert canonical_item_url("https://www.ebay.com/itm/123") is None
    assert canonical_item_url("xbox series x") is None


def test_parse_item_page_reads_og_title_and_meta_price() -> None:
    title, price_minor, in_stock = parse_item_page(_ITEM_HTML, "https://www.ebay.co.uk/itm/1")
    assert title.startswith("Xbox Series X 1TB Console")
    assert price_minor == 42900
    assert in_stock is True


def test_parse_item_page_marks_sold_out() -> None:
    _title, _price, in_stock = parse_item_page(_SOLD_OUT_HTML, "https://www.ebay.co.uk/itm/2")
    assert in_stock is False


def test_search_only_answers_item_url_queries() -> None:
    adapter = EbayItemAdapter()
    assert adapter.search("xbox series x key") == []
    hits = adapter.search("look at https://www.ebay.co.uk/itm/5555")
    assert len(hits) == 1
    assert hits[0].ref == "5555"
    assert hits[0].url == "https://www.ebay.co.uk/itm/5555"


def test_offers_for_parses_item_page(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ebay_mod, "_load_robots", lambda: _allow_all())
    adapter = EbayItemAdapter(client=FakeClient({"https://www.ebay.co.uk/itm/5555": _ITEM_HTML}))
    hit = adapter.search("https://www.ebay.co.uk/itm/5555")[0]
    offers = adapter.offers_for(hit)
    assert len(offers) == 1
    assert offers[0].price_minor == 42900
    assert offers[0].retailer == "eBay"
    assert offers[0].in_stock is True


def test_offers_for_fails_closed_when_robots_disallows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ebay_mod, "_load_robots", lambda: _disallow_all())
    adapter = EbayItemAdapter(client=FakeClient({"https://www.ebay.co.uk/itm/5555": _ITEM_HTML}))
    hit = adapter.search("https://www.ebay.co.uk/itm/5555")[0]
    with pytest.raises(EbayBlocked):
        adapter.offers_for(hit)


def test_kill_switch_disables_adapter() -> None:
    adapter = EbayItemAdapter(enabled=False)
    assert adapter.search("https://www.ebay.co.uk/itm/5555") == []
    hit = adapter.search("https://www.ebay.co.uk/itm/5555")
    assert hit == []


def _allow_all() -> object:
    class _P:
        @staticmethod
        def can_fetch(_ua: str, _url: str) -> bool:
            return True

    return _P()


def _disallow_all() -> object:
    class _P:
        @staticmethod
        def can_fetch(_ua: str, _url: str) -> bool:
            return False

    return _P()

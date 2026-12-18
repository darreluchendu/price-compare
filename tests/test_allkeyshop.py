"""Offline tests for the Allkeyshop adapter (issue #8).

Fixtures mirror the real /blog page shapes: search cards with aria-labels and
card-body text carrying a historical low before the live price, and game pages
whose merchant offers are embedded in <script id="aks-offers-js-extra">.
"""

from __future__ import annotations

import json

import pytest

from price_compare.sources import browser
from price_compare.sources.allkeyshop import AllkeyshopAdapter
from price_compare.sources.base import Hit

SEARCH_HTML = """
<html><body>
<div class="grid-rows-none">
  <a href="/blog/buy-ea-sports-fc-25-cd-key-compare-prices/"
     aria-label="EA SPORTS FC 25"><img alt="EA SPORTS FC 25"></a>
  <span>Historical Low: 13.99€ Epic Games (1 year ago)</span>
  <span>45.49€</span>
</div>
<div class="grid-rows-none">
  <a href="/blog/buy-ea-sports-fc-25-xbox-series-compare-prices/">
    <img alt="EA SPORTS FC 25"></a>
  <span>Historical Low: 20.00€</span>
  <span>61.99€</span>
</div>
<div class="grid-rows-none">
  <a href="/blog/buy-fc-25-xbox-series-compare-prices/">
    <img alt="EA SPORTS FC 25 Xbox Series"></a>
  <span>30.00€</span>
</div>
<a href="/blog/some-editorial-page/" aria-label="Editorial">no</a>
</body></html>
"""


def _game_page(records: list[dict], *, editions: str = "", regions: str = "") -> str:
    # json.dumps — the real page carries a JSON object literal, not a Python repr.
    payload = json.dumps(records)
    blob = f'{{"prices": {payload}, "editions": {{{editions}}}, "regions": {{{regions}}}}}'
    return (
        "<html><head><title>Buy Compare Prices</title></head><body>"
        '<script id="aks-offers-js-extra">var gamePageTrans = ' + blob + ";</script>"
        "</body></html>"
    )


def _adapter(monkeypatch: pytest.MonkeyPatch, html: str) -> list[str]:
    rendered: list[str] = []

    def fake_render(url: str, **_kw: object) -> str:
        rendered.append(url)
        return html

    monkeypatch.setattr(browser, "render", fake_render)
    return rendered


def test_search_parses_cards_with_platform_suffix(monkeypatch: pytest.MonkeyPatch) -> None:
    _adapter(monkeypatch, SEARCH_HTML)
    hits = AllkeyshopAdapter().search("ea sports fc 25")
    assert [h.product_name for h in hits] == [
        "EA SPORTS FC 25",
        "EA SPORTS FC 25 (Xbox Series)",
        # Name already states the platform → no duplicate suffix appended.
        "EA SPORTS FC 25 Xbox Series",
    ]
    assert all(h.currency == "EUR" for h in hits)
    assert all("/blog/buy-" in h.url for h in hits)
    assert hits[0].price_minor == 4549  # live lowest, not the historical low
    assert hits[1].price_minor == 6199


def test_search_skips_cards_without_usable_name(monkeypatch: pytest.MonkeyPatch) -> None:
    html = (
        '<div class="grid-rows-none"><a href="/blog/buy-x-cd-key-compare-prices/">'
        '<img alt="X"></a><span>9.99€</span></div>'
    )
    _adapter(monkeypatch, html)
    assert AllkeyshopAdapter().search("x") == []


def test_offers_parse_blob_sorted_and_flagged(monkeypatch: pytest.MonkeyPatch) -> None:
    records = [
        {
            "merchantName": "Eneba",
            "price": 52.0,
            "originalPrice": 59.99,
            "edition": "1",
            "region": "412",
            "dispo": 1,
            "activationPlatform": "steam",
        },
        {
            "merchantName": "Kinguin",
            "price": 3.52,
            "edition": "1",
            "region": "412",
            "dispo": 1,
            "voucher_code": "AKS12",
            "voucher_discount_value": 12,
        },
        {
            "merchantName": "SoldOutShop",
            "price": 40.0,
            "originalPrice": 35.0,  # below live price → no "was" claim
            "edition": "1",
            "region": "412",
            "dispo": 0,
            "activationPlatform": "steam",
        },
    ]
    html = _game_page(
        records, editions='"1":{"name":"Standard"}', regions='"412":{"region_name":"GLOBAL"}'
    )
    rendered = _adapter(monkeypatch, html)
    hit = Hit(
        source="allkeyshop",
        product_name="EA SPORTS FC 25",
        url="https://www.allkeyshop.com/blog/buy-ea-sports-fc-25-cd-key-compare-prices/",
    )
    offers = AllkeyshopAdapter().offers_for(hit)
    assert rendered == [hit.url]  # one render, no retry when the blob is present
    # Cheapest first.
    assert [(o.retailer, o.price_minor) for o in offers] == [
        ("Kinguin", 352),
        ("SoldOutShop", 4000),
        ("Eneba", 5200),
    ]
    kinguin = offers[0]
    assert kinguin.currency == "EUR"
    assert "voucher AKS12 -12%" in (kinguin.payload_excerpt or "")
    assert "Standard" in (kinguin.payload_excerpt or "")
    assert "GLOBAL" in (kinguin.payload_excerpt or "")
    eneba = offers[-1]
    assert eneba.was_price_minor == 5999
    assert eneba.platform == "STEAM"
    sold_out = offers[1]
    assert sold_out.in_stock is False
    assert sold_out.was_price_minor is None  # original below price → no inverted claim


def test_offers_no_blob_returns_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    _adapter(monkeypatch, "<html><body>structure moved</body></html>")
    hit = Hit(
        source="allkeyshop",
        product_name="X",
        url="https://www.allkeyshop.com/blog/buy-x-cd-key-compare-prices/",
    )
    assert AllkeyshopAdapter().offers_for(hit) == []

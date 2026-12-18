"""Currys adapter: search-tile prices feed offers_for without product renders.

The renderer worker is one thread shared by every concurrent query; skipping
redundant product-page renders is the real fix for the 2026-12-18 stress
timeouts (see test_browser.py for the deadline bounds). Offline fixtures only.
"""

from __future__ import annotations

import pytest

from price_compare.sources import browser
from price_compare.sources.base import Hit
from price_compare.sources.currys import CurrysAdapter

TILE_HTML = (
    "<html><body>"
    '<div class="plp-tile-wrapper">'
    '<a class="link pdpLink" href="/products/ssd-1.html">'
    "Samsung 990 PRO 2TB NVMe SSD</a>"
    '<div class="price h2"><span class="sales">'
    '<span class="value" content="149.99">&#163;149.99</span>'
    "</span></div></div>"
    '<div class="plp-tile-wrapper">'
    '<a class="link pdpLink" href="/products/hdd-2.html">'
    "Corsair Force MP600 1TB</a>"
    '<span class="value" content="89.99">&#163;89.99</span>'
    "</div>"
    '<div class="plp-tile-wrapper">'
    '<a href="/products/nop-3.html">'
    "Something Without Price Markup</a>"
    "</div>"
    "</body></html>"
)

PRODUCT_PAGE_JSONLD = (
    '<html><head><script type="application/ld+json">'
    '{"@type":"Product","name":"X","offers":'
    '{"@type":"Offer","price":"199.99","priceCurrency":"GBP",'
    '"availability":"https://schema.org/InStock"}}'
    "</script></head><body><h1>X</h1>"
    '<a href="/products/ssd-1.html">x</a>'  # marker: ends _render's retry loop
    "</body></html>"
)


def _adapter(
    monkeypatch: pytest.MonkeyPatch, html: str = TILE_HTML
) -> tuple[CurrysAdapter, list[str]]:
    adapter = CurrysAdapter()
    rendered: list[str] = []

    def fake_render(url: str, **kwargs: object) -> str:
        rendered.append(url)
        return html

    monkeypatch.setattr(browser, "render", fake_render)
    adapter.rendered_urls = rendered  # type: ignore[attr-defined]
    return adapter, rendered


def test_search_extracts_tile_prices(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter, _ = _adapter(monkeypatch)
    hits = adapter.search("990 pro")
    assert [h.product_name for h in hits] == [
        "Samsung 990 PRO 2TB NVMe SSD",
        "Corsair Force MP600 1TB",
        "Something Without Price Markup",
    ]
    assert [h.price_minor for h in hits] == [14999, 8999, None]
    assert hits[0].url == "https://www.currys.co.uk/products/ssd-1.html"


def test_offers_for_uses_stashed_price_without_render(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter, rendered = _adapter(monkeypatch)
    hit = Hit(
        source="currys",
        product_name="Samsung 990 PRO 2TB NVMe SSD",
        url="https://www.currys.co.uk/products/ssd-1.html",
        price_minor=14999,
    )
    offers = adapter.offers_for(hit)
    assert len(offers) == 1
    assert offers[0].price_minor == 14999
    assert offers[0].in_stock is True
    assert offers[0].retailer == "Currys"
    assert rendered == []  # the whole point: no product-page render


def test_offers_for_falls_back_to_render_without_stashed_price(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter, rendered = _adapter(monkeypatch, html=PRODUCT_PAGE_JSONLD)
    hit = Hit(
        source="currys",
        product_name="Something Without Price Markup",
        url="https://www.currys.co.uk/products/nop-3.html",
    )
    offers = adapter.offers_for(hit)
    assert offers and offers[0].price_minor == 19999
    assert rendered == ["https://www.currys.co.uk/products/nop-3.html"]


def test_search_falls_back_to_anchor_scan_when_no_tiles(monkeypatch: pytest.MonkeyPatch) -> None:
    legacy = '<html><body><a href="/products/leg-4.html">Legacy 4K Monitor Panel</a></body></html>'
    adapter, _ = _adapter(monkeypatch, html=legacy)
    hits = adapter.search("monitor")
    assert len(hits) == 1
    assert hits[0].price_minor is None
    assert hits[0].url.endswith("/products/leg-4.html")

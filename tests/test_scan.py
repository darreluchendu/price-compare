"""Scan adapter: search-card prices feed offers_for without product renders.

Mirrors tests/test_currys.py — the renderer worker is one shared thread; every
product-page render skipped under load is a "source degraded" banner avoided
(2026-12-18 stress). Offline fixtures only, structure mirrors the live page:
link inside .description inside .details inside a card div carrying [class*=price]
nodes (clean price + RRP-prefixed + £0.00 placeholder).
"""

from __future__ import annotations

import pytest

from price_compare.sources import browser
from price_compare.sources.base import Hit
from price_compare.sources.scan import ScanAdapter


def _card(href: str, name: str, prices: str) -> str:
    return (
        '<div class="products-cont list"><div class="product-group">'
        '<div class="group searchProductGroup"><div class="offer-xmas product">'
        '<div class="details">'
        f'<div class="description"><a href="{href}">{name}</a></div>'
        f"{prices}"
        "</div></div></div></div></div>"
    )


PRICED_CARD = _card(
    "/products/990-pro-ssd-1.html",
    "4TB Samsung 990 PRO M.2 NVMe SSD",
    '<div class="price-box">'
    '<span class="price">RRP:£883.99£699.98Free delivery</span>'
    '<span class="price">£0.00</span>'
    '<span class="price">£699.98</span>'
    "</div>",
)

UNPRICED_CARD = _card(
    "/products/wobbly-2.html",
    "Wobbly Desk Lamp With No Price Markup",
    '<div class="price-box"><span class="price">RRP:£40.00£35.00</span></div>',
)

SEARCH_HTML = PRICED_CARD + UNPRICED_CARD

PRODUCT_PAGE_HTML = (
    "<html><head><title>P</title></head><body>"
    "<h1>Wobbly Desk Lamp</h1>"
    '<div class="product-prices">'
    '<span class="price">£35.00</span>'
    '<span class="priceAvailability">In stock</span>'
    "</div>"
    '<a href="/products/wobbly-2.html">x</a>'  # marker: ends _render's retry loop
    "</body></html>"
)


def _adapter(monkeypatch: pytest.MonkeyPatch, search_html: str) -> tuple[ScanAdapter, list[str]]:
    adapter = ScanAdapter()
    rendered: list[str] = []

    def fake_render(url: str, **kwargs: object) -> str:
        rendered.append(url)
        # the search phase returns SEARCH_HTML, the product phase PRODUCT_PAGE_HTML
        return search_html if "/search?" in url else PRODUCT_PAGE_HTML

    monkeypatch.setattr(browser, "render", fake_render)
    adapter.rendered_urls = rendered  # type: ignore[attr-defined]
    return adapter, rendered


def test_search_pairs_cards_with_prices(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter, _ = _adapter(monkeypatch, SEARCH_HTML)
    hits = adapter.search("990 pro")
    assert [h.product_name for h in hits] == [
        "4TB Samsung 990 PRO M.2 NVMe SSD",
        "Wobbly Desk Lamp With No Price Markup",
    ]
    assert hits[0].price_minor == 69998  # clean node wins over RRP-prefixed + £0.00
    assert hits[1].price_minor is None  # only an RRP-prefixed node → render fallback


def test_offers_for_uses_stashed_price_without_render(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter, rendered = _adapter(monkeypatch, SEARCH_HTML)
    hit = Hit(
        source="scan",
        product_name="4TB Samsung 990 PRO M.2 NVMe SSD",
        url="https://www.scan.co.uk/products/990-pro-ssd-1.html",
        price_minor=69998,
    )
    offers = adapter.offers_for(hit)
    assert len(offers) == 1
    assert offers[0].price_minor == 69998
    assert offers[0].in_stock is True
    assert offers[0].retailer == "Scan"
    assert rendered == []  # the whole point: no product-page render


def test_offers_for_falls_back_to_render_without_stashed_price(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter, rendered = _adapter(monkeypatch, SEARCH_HTML)
    hit = Hit(
        source="scan",
        product_name="Wobbly Desk Lamp With No Price Markup",
        url="https://www.scan.co.uk/products/wobbly-2.html",
    )
    offers = adapter.offers_for(hit)
    assert offers and offers[0].price_minor == 3500
    assert rendered == ["https://www.scan.co.uk/products/wobbly-2.html"]

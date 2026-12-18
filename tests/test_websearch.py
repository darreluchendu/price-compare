"""Tier-2 websearch (issue #11) + generic extractor (issue #12), fully offline."""

from __future__ import annotations

import httpx

from price_compare.config import Settings
from price_compare.sources.base import Hit, ParsedOffer
from price_compare.sources.extract import domain_of, extract_offers
from price_compare.sources.websearch import (
    DuckDuckGoProvider,
    WebResult,
    WebSearchAdapter,
    _resolve_redirect,
)

_KEYSHOP = "https%3A%2F%2Fwww.example-keyshop.com%2Ffc27-standard-edition"


def _row(url_encoded: str, title: str, snippet: str) -> str:
    link = f'<a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg={url_encoded}">'
    return (
        '<div class="result"><div class="result__body">'
        + link
        + title
        + "</a>"
        + f'<a class="result__snippet" href="//duckduckgo.com/l/?uddg=s">{snippet}</a>'
        + "</div></div>"
    )


DDG_HTML = (
    "<html><body>"
    + "".join(
        [
            _row(_KEYSHOP, "EA SPORTS FC 27 Standard Edition", "Buy FC 27 - GBP 24.99"),
            _row(
                "https%3A%2F%2Fen.wikipedia.org%2FEA_Sports_FC",
                "EA Sports FC - Wikipedia",
                "Encyclopedia article about the series",
            ),
            _row(
                "https%3A%2F%2Fwww.facebook.com%2Fexamplekeyshop",
                "Example Key Shop",
                "Buy game keys cheap deals GBP 9.99",
            ),
            _row(_KEYSHOP, "Duplicate URL row", "Same product again GBP 24.99"),
            _row(
                "https%3A%2F%2Fwww.gamestop.co.uk%2Ffc-27-points",
                "FC 27 Points bundle",
                "Top up your ultimate team GBP 4.99",
            ),
        ]
    )
    + "</body></html>"
)


def _response(html: str) -> httpx.Response:
    return httpx.Response(
        200,
        request=httpx.Request("GET", "https://html.duckduckgo.com/html/"),
        text=html,
    )


class FakeClient:
    def __init__(self, html: str) -> None:
        self._html = html

    def get(self, url: str, **kwargs: object) -> httpx.Response:
        return _response(self._html)

    def close(self) -> None:
        pass


def test_resolve_redirect_unwraps_uddg() -> None:
    wrapped = "//duckduckgo.com/l/?uddg=https%3A%2F%2Fshop.example%2Fitem&rut=1"
    assert _resolve_redirect(wrapped) == "https://shop.example/item"
    assert _resolve_redirect("https://shop.example/direct") == "https://shop.example/direct"


def test_provider_filters_denies_dups_and_non_shopping() -> None:
    provider = DuckDuckGoProvider(client=FakeClient(DDG_HTML))  # type: ignore[arg-type]
    results = provider.search("fc 27", limit=10)
    urls = [r.url for r in results]
    assert "https://www.example-keyshop.com/fc27-standard-edition" in urls
    assert not any("wikipedia.org" in u or "facebook.com" in u for u in urls)
    assert len(urls) == len(set(urls))  # deduped


def test_provider_respects_limit() -> None:
    provider = DuckDuckGoProvider(client=FakeClient(DDG_HTML))  # type: ignore[arg-type]
    assert len(provider.search("fc 27", limit=1)) == 1


JSONLD_PAGE = """
<html><head>
<script type="application/ld+json">
{"@context":"https://schema.org","@type":"Product","name":"EA SPORTS FC 27 Standard",
 "offers":{"@type":"Offer","price":"24.99","priceCurrency":"GBP","availability":"https://schema.org/InStock",
 "url":"https://store.example/checkout/fc27"}}
</script>
</head><body>text</body></html>
"""

JSONLD_GRAPH_PAGE = """
<html><head>
<script type="application/ld+json">
{"@graph":[{"@type":"WebPage","name":"shop"},{"@type":"Product","name":"Monitor X","offers":[
  {"@type":"Offer","price":199.00,"priceCurrency":"GBP","availability":"https://schema.org/OutOfStock"}]}]}
</script>
</head><body></body></html>
"""

META_PAGE = """
<html><head>
<meta property="og:title" content="LG UltraFine 27&quot;">
<meta property="product:price:amount" content="299.99">
</head><body></body></html>
"""


def test_extract_jsonld_product() -> None:
    offers = extract_offers(JSONLD_PAGE, "https://store.example/fc27", source="web")
    assert len(offers) == 1
    offer = offers[0]
    assert offer.price_minor == 2499
    assert offer.currency == "GBP"
    assert offer.in_stock is True
    assert offer.url == "https://store.example/checkout/fc27"
    assert offer.evidence_url == "https://store.example/fc27"
    assert offer.source == "web"
    assert offer.retailer == "store.example"


def test_extract_jsonld_graph_and_out_of_stock() -> None:
    offers = extract_offers(JSONLD_GRAPH_PAGE, "https://shop.example/mon", source="web")
    assert len(offers) == 1
    assert offers[0].price_minor == 19900
    assert offers[0].in_stock is False


def test_extract_meta_fallback() -> None:
    offers = extract_offers(META_PAGE, "https://retail.example/lg27", source="web")
    assert len(offers) == 1
    assert offers[0].price_minor == 29999
    assert "LG UltraFine" in (offers[0].payload_excerpt or "")


def test_extract_no_price_returns_empty() -> None:
    html = "<html><body>no structured data</body></html>"
    assert extract_offers(html, "https://x.example") == []


def test_domain_of_strips_www() -> None:
    assert domain_of("https://www.example.co.uk/path") == "example.co.uk"
    assert domain_of("https://example.co.uk") == "example.co.uk"


def test_parsed_offer_shape_is_cache_serialisable() -> None:
    import dataclasses
    import json

    offer = extract_offers(JSONLD_PAGE, "https://store.example/fc27", source="web")[0]
    restored = ParsedOffer(**json.loads(json.dumps(dataclasses.asdict(offer))))
    assert restored == offer


class _FakeProvider:
    name = "fake"

    def search(self, query: str, limit: int) -> list[WebResult]:
        return [
            WebResult(title=f"item {i}", url=f"https://shop{i}.example/x?key=1") for i in range(6)
        ]


def test_adapter_caps_at_settings_and_renders() -> None:
    settings = Settings(websearch_max_results=2)  # type: ignore[call-arg]
    rendered: list[str] = []

    def fake_render(url: str, **kwargs: object) -> str:
        rendered.append(url)
        return JSONLD_PAGE

    adapter = WebSearchAdapter(
        settings,
        _FakeProvider(),
        render_fn=fake_render,  # type: ignore[arg-type]
    )
    hits = adapter.search("fc 27")
    assert len(hits) == 2
    offers = adapter.offers_for(hits[0])
    assert rendered == ["https://shop0.example/x?key=1"]
    assert offers and offers[0].source == "web"
    assert offers[0].retailer == "shop0.example"
    assert offers[0].price_minor == 2499


def test_offers_for_swallows_render_failures() -> None:
    def boom(url: str, **kwargs: object) -> str:
        raise TimeoutError("render died")

    adapter = WebSearchAdapter(
        Settings(),
        _FakeProvider(),
        render_fn=boom,  # type: ignore[arg-type]
    )
    hit = Hit(source="web", product_name="item", url="https://shop.example/x")
    assert adapter.offers_for(hit) == []

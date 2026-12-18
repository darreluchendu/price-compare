"""Generic page → offer extraction (issue #12): JSON-LD first, product meta tags second.

Never invents a price: every offer comes from a structured block or a product
meta tag on the page itself, and ``evidence_url`` points at that page (ADR
0002). Used by the tier-2 web adapter for pages no shop-specific adapter knows.
"""

from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Iterator
from typing import Any
from urllib.parse import urljoin, urlsplit

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from .base import ParsedOffer

_OG_PRICE_KEYS = ("product:price:amount", "og:price:amount")
_OG_TITLE_KEYS = ("og:title", "twitter:title")
_OUT_MARKERS = ("out of stock", "sold out", "stockout")


def domain_of(url: str) -> str:
    """Registrable-ish host label used for retailer names and deny lists."""
    host = urlsplit(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def _price_minor(raw: Any) -> int | None:
    digits = re.sub(r"[^\d.]", "", str(raw))
    if not digits or digits.count(".") > 1:
        return None
    try:
        return int(round(float(digits) * 100))
    except ValueError:
        return None


_OUT_TOKENS = frozenset({"outofstock", "soldout", "stockout", "discontinued", "oos"})


def _in_stock(availability: Any) -> bool:
    """schema.org URLs end in the state name; free text falls back to markers."""
    text = str(availability or "").lower()
    if not text:
        return True
    tail = text.rsplit("/", 1)[-1].replace("-", "").replace("_", "")
    if tail in _OUT_TOKENS:
        return False
    return not any(marker in text for marker in _OUT_MARKERS)


def _absolute(url: Any, page_url: str) -> str:
    raw = str(url or "").strip()
    if raw.startswith(("http://", "https://")):
        return raw
    return urljoin(page_url, raw) if raw else page_url


def _iter_product_blocks(data: Any) -> Iterator[dict[str, Any]]:
    """Yield every Product-shaped dict, following @graph containers."""
    if isinstance(data, list):
        for item in data:
            yield from _iter_product_blocks(item)
        return
    if not isinstance(data, dict):
        return
    node_types = data.get("@type")
    types = node_types if isinstance(node_types, list) else [node_types]
    if "Product" in types or "IndividualProduct" in types or "ProductGroup" in types:
        yield data
    graph = data.get("@graph")
    if graph is not None:
        yield from _iter_product_blocks(graph)


def _offers_from_block(block: dict[str, Any], page_url: str) -> list[ParsedOffer]:
    name = str(block.get("name") or block.get("headline") or "").strip()
    offers = block.get("offers")
    offer_list = (
        offers if isinstance(offers, list) else [offers] if isinstance(offers, dict) else []
    )
    parsed: list[ParsedOffer] = []
    for offer in offer_list:
        if not isinstance(offer, dict):
            continue
        price_raw = offer.get("price")
        if price_raw in (None, ""):
            price_raw = offer.get("lowPrice")
        if price_raw in (None, ""):
            continue
        minor = _price_minor(price_raw)
        if minor is None:
            continue
        currency = str(offer.get("priceCurrency") or "GBP")
        parsed.append(
            ParsedOffer(
                source="",
                retailer="",  # filled by the caller from the page domain
                url=_absolute(offer.get("url"), page_url),
                price_minor=minor,
                currency=currency,
                in_stock=_in_stock(offer.get("availability")),
                evidence_url=page_url,
                payload_excerpt=f"{name[:60]} @ {price_raw} {currency}".strip(),
            )
        )
    return parsed


def _meta_first(tree: HTMLParser, selectors: tuple[str, ...]) -> str | None:
    for selector in selectors:
        node = tree.css_first(selector)
        if node is not None:
            value = (node.attributes.get("content") or "").strip()
            if value:
                return value
    return None


def extract_offers(html: str, page_url: str, *, source: str = "") -> list[ParsedOffer]:
    """Structured data first, product meta second; ``[]`` when a page states no price."""
    tree = HTMLParser(html)
    retailer = domain_of(page_url)

    offers: list[ParsedOffer] = []
    for node in tree.css('script[type="application/ld+json"]'):
        raw = node.text()
        if not raw:
            continue
        try:
            data: Any = json.loads(raw)
        except json.JSONDecodeError:
            continue
        for block in _iter_product_blocks(data):
            offers.extend(_offers_from_block(block, page_url))
    if offers:
        return [
            dataclasses.replace(o, source=source, retailer=o.retailer or retailer) for o in offers
        ]

    price_raw = _meta_first(
        tree, tuple(f'meta[property="{k}"]' for k in _OG_PRICE_KEYS)
    ) or _meta_first(tree, ('meta[itemprop="price"]',))
    if price_raw is None:
        return []
    minor = _price_minor(price_raw)
    if minor is None:
        return []
    title = _meta_first(tree, tuple(f'meta[property="{k}"]' for k in _OG_TITLE_KEYS))
    if title is None:
        title_node = tree.css_first("title")
        title = title_node.text().strip() if title_node is not None else ""
    return [
        ParsedOffer(
            source=source,
            retailer=retailer,
            url=page_url,
            price_minor=minor,
            currency="GBP",
            in_stock=True,
            evidence_url=page_url,
            payload_excerpt=f"{title[:60]} @ {price_raw} GBP".strip(),
        )
    ]

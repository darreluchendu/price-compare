"""Scan adapter — headless Chromium (search results are JS-rendered) then JSON-LD parse."""

from __future__ import annotations

import re
import time

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..config import SOURCE_REGISTRY
from . import browser
from .base import Hit, ParsedOffer

SEARCH_URL = "https://www.scan.co.uk/search?q={query}"
_PRODUCT_HREF = re.compile(r"^/products/[a-z0-9-]+", re.I)
# A full render cycle can spend ~20 s (goto + selector caps); only retry when the
# first attempt failed fast, so a slow site costs one render, not two.
_RETRY_BUDGET_S = 18.0


def _price_minor(price: str) -> int:
    return int(round(float(re.sub(r"[^\d.]", "", str(price))) * 100))


def _clean_title(text: str) -> str:
    """Collapse whitespace and drop the doubled-name artifact.

    Scan's listing anchors nest the product name in two sibling spans, so
    ``text()`` concatenates it twice ("…Duo 2Blackmagic Design SmartView Duo 2").
    When both halves of the collapsed text are identical, keep one.
    """
    t = re.sub(r"\s+", " ", text).strip()
    half = len(t) // 2
    if half and t[:half] == t[half:]:
        t = t[:half].strip()
    return t


class ScanAdapter:
    name = SOURCE_REGISTRY["scan"].name

    def _render(self, url: str) -> str:
        html = ""
        started = time.monotonic()
        for attempt in range(2):  # results/consent overlays render late; one retry
            if attempt and time.monotonic() - started > _RETRY_BUDGET_S:
                break
            html = browser.render(url, wait_for='[class*=price], a[href*="/products/"]')
            if "/products/" in html:
                break
        return html

    def search(self, query: str) -> list[Hit]:
        html = self._render(SEARCH_URL.format(query=query.replace(" ", "+")))
        tree = HTMLParser(html)
        hits: list[Hit] = []
        seen: set[str] = set()
        for node in tree.css("a[href]"):
            href = node.attributes.get("href") or ""
            if not _PRODUCT_HREF.match(href) or href in seen:
                continue
            title = _clean_title(node.text())
            if len(title) < 8:
                continue  # image-only anchor; the titled duplicate carries the name
            seen.add(href)
            hits.append(
                Hit(source=self.name, product_name=title, url="https://www.scan.co.uk" + href)
            )
        return hits

    def offers_for(self, hit: Hit) -> list[ParsedOffer]:
        """Scan product pages carry no JSON-LD; parse the .product-prices DOM block."""
        html = self._render(hit.url)
        tree = HTMLParser(html)
        container = tree.css_first('[class="product-prices"]')
        if container is None:
            return []
        price_text = ""
        for node in container.css('[class="price"]'):
            candidate = re.sub(r"\s+", "", node.text())
            if candidate and candidate not in {"£0.00", "£0.0"}:
                price_text = candidate
                break
        if not price_text:
            return []
        name_node = tree.css_first("h1")
        name = (
            re.sub(r"\s+", " ", name_node.text()).strip()
            if name_node is not None
            else hit.product_name
        )
        avail_node = tree.css_first("[class=priceAvailability]")
        avail_text = (
            re.sub(r"\s+", " ", avail_node.text()).lower() if avail_node is not None else ""
        )
        # markup runs words together ("...DecIn stock"), so match substrings, not \b
        in_stock = "in stock" in avail_text.replace("out of stock", "") if avail_text else True
        return [
            ParsedOffer(
                source=self.name,
                retailer="Scan",
                url=hit.url,
                price_minor=_price_minor(price_text),
                currency="GBP",
                in_stock=in_stock,
                evidence_url=hit.url,
                payload_excerpt=f"{price_text} GBP — {name[:50]}",
            )
        ]

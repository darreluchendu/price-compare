"""Currys adapter — headless Chromium (403 on plain HTTP) then JSON-LD/og parse."""

from __future__ import annotations

import json
import re
import time
from typing import Any

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..config import SOURCE_REGISTRY
from . import browser
from .base import Hit, ParsedOffer
from .budget import BudgetExceeded, CallBudget

SEARCH_URL = "https://www.currys.co.uk/search?q={query}"
_PRODUCT_HREF = re.compile(r"^/products/[a-z0-9-]+-\d+\.html$", re.I)
# A full render cycle can spend ~20 s (goto + selector caps); only retry when the
# first attempt failed fast, so a slow site costs one render, not two.
_RETRY_BUDGET_S = 18.0


def _price_minor(price: str) -> int:
    return int(round(float(re.sub(r"[^\d.]", "", str(price))) * 100))


class CurrysAdapter:
    name = SOURCE_REGISTRY["currys"].name

    def __init__(self, budget: CallBudget | None = None) -> None:
        self.budget = budget

    def _render(self, url: str) -> str:
        html = ""
        started = time.monotonic()
        for attempt in range(2):  # results/consent overlays render late; one retry
            if attempt and time.monotonic() - started > _RETRY_BUDGET_S:
                break
            if self.budget is not None and not self.budget.try_acquire():
                raise BudgetExceeded(f"{self.name}: daily call budget exhausted")
            html = browser.render(url, wait_for='a[href*="/products/"]')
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
            title = node.text().strip() or ""
            if len(title) < 8:
                continue  # image-only anchor; the titled duplicate carries the name
            seen.add(href)
            hits.append(
                Hit(source=self.name, product_name=title, url="https://www.currys.co.uk" + href)
            )
        return hits

    def offers_for(self, hit: Hit) -> list[ParsedOffer]:
        html = self._render(hit.url)
        tree = HTMLParser(html)
        parsed: list[ParsedOffer] = []
        for node in tree.css('script[type="application/ld+json"]'):
            raw = node.text()
            if not raw:
                continue
            try:
                data: Any = json.loads(raw)
            except json.JSONDecodeError:
                continue
            for block in data if isinstance(data, list) else [data]:
                if not isinstance(block, dict) or block.get("@type") != "Product":
                    continue
                offers = block.get("offers")
                offers = [offers] if isinstance(offers, dict) else offers or []
                for offer in offers:
                    price = offer.get("price")
                    if price in (None, ""):
                        continue
                    availability = str(offer.get("availability", ""))
                    offer_url = str(offer.get("url") or hit.url)
                    if offer_url.startswith("/"):
                        offer_url = "https://www.currys.co.uk" + offer_url
                    parsed.append(
                        ParsedOffer(
                            source=self.name,
                            retailer="Currys",
                            url=offer_url,
                            price_minor=_price_minor(str(price)),
                            currency=str(offer.get("priceCurrency", "GBP")),
                            in_stock=availability.endswith("InStock") if availability else True,
                            evidence_url=hit.url,
                            payload_excerpt=f"{str(block.get('name', ''))[:60]} @ {price} GBP",
                        )
                    )
        return parsed

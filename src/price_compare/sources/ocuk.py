"""OcUK adapter — JSON-LD over plain HTTP (fetch-ladder rung 1, ADR 0003).

Search pages list product links (``/slug/SKU.html``); product pages embed a schema.org
Product block with gtin/mpn/brand and an Offer per retailer price. No JS needed.
"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..config import SOURCE_REGISTRY
from .base import Hit, ParsedOffer
from .budget import BudgetExceeded, CallBudget

_BASE = "https://www.overclockers.co.uk"
_PRODUCT_HREF = re.compile(r"^/[a-z0-9][a-z0-9.-]*/[A-Z]{3}-[A-Z]{3}-\d{4,}\.html$")


def _price_minor(price: str) -> int:
    return int(round(float(price.replace(",", "")) * 100))


class OcukAdapter:
    name = SOURCE_REGISTRY["ocuk"].name

    def __init__(
        self, client: httpx.Client | None = None, budget: CallBudget | None = None
    ) -> None:
        self.client = client or httpx.Client(
            headers={"User-Agent": "price-compare/0.1 (personal deal tracker)"},
            timeout=30,
            follow_redirects=True,
        )
        self.budget = budget

    def _get(self, url: str) -> str:
        if self.budget is not None and not self.budget.try_acquire():
            raise BudgetExceeded(f"{self.name}: daily call budget exhausted")
        resp = self.client.get(url)
        resp.raise_for_status()
        return resp.text

    def search(self, query: str) -> list[Hit]:
        html = self._get(f"{_BASE}/search?q={httpx.QueryParams({'q': query}).get('q', query)}")
        tree = HTMLParser(html)
        hits: list[Hit] = []
        seen: set[str] = set()
        for node in tree.css("a[href]"):
            href = node.attributes.get("href") or ""
            if not _PRODUCT_HREF.match(href) or href in seen:
                continue
            seen.add(href)
            title = node.text().strip() or href.split("/")[1].replace("-", " ")
            hits.append(Hit(source=self.name, product_name=title, url=_BASE + href))
        return hits

    def offers_for(self, hit: Hit) -> list[ParsedOffer]:
        html = self._get(hit.url)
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
                    if not price:
                        continue
                    availability = str(offer.get("availability", ""))
                    parsed.append(
                        ParsedOffer(
                            source=self.name,
                            retailer="Overclockers UK",
                            url=str(offer.get("url") or hit.url),
                            price_minor=_price_minor(str(price)),
                            currency=str(offer.get("priceCurrency", "GBP")),
                            in_stock=availability.endswith("InStock"),
                            evidence_url=hit.url,
                            payload_excerpt=f"{block.get('name', '')[:80]} — {price} GBP",
                        )
                    )
        return parsed

"""SerpAPI Google Shopping adapter — needs the owner's PC_SERPAPI_KEY (250 free/mo).

Engine google_shopping, gl=uk. Each result row is one retailer listing: title, source
(retailer), price string, link. Facts only; no review text (ADR 0002/0006).
"""

from __future__ import annotations

import os
import re
from typing import Any

import httpx

from ..config import SOURCE_REGISTRY
from .base import Hit, ParsedOffer
from .budget import BudgetExceeded, CallBudget

_API = "https://serpapi.com/search.json"


def _price_minor_from_text(text: str) -> int | None:
    match = re.search(r"([\d,]+(?:\.\d{1,2})?)", text.replace("£", "").replace(",", ""))
    if not match:
        return None
    return int(round(float(match.group(1)) * 100))


class SerpApiAdapter:
    name = SOURCE_REGISTRY["serpapi"].name

    def __init__(self, budget: CallBudget | None = None, api_key: str | None = None) -> None:
        self.budget = budget
        self.api_key = api_key if api_key is not None else os.environ.get("PC_SERPAPI_KEY", "")
        self.client = httpx.Client(timeout=30)

    def _search(self, query: str) -> list[dict[str, Any]]:
        if not self.api_key:
            raise RuntimeError("PC_SERPAPI_KEY not set — ask the owner for a SerpAPI key")
        if self.budget is not None and not self.budget.try_acquire():
            raise BudgetExceeded(f"{self.name}: daily call budget exhausted")
        resp = self.client.get(
            _API,
            params={"engine": "google_shopping", "q": query, "gl": "uk", "api_key": self.api_key},
        )
        resp.raise_for_status()
        data = resp.json()
        results = data.get("shopping_results") or data.get("organic_results") or []
        return [r for r in results if isinstance(r, dict)]

    def search(self, query: str) -> list[Hit]:
        hits: list[Hit] = []
        for row in self._search(query):
            title = str(row.get("title", "")).strip()
            link = str(row.get("link", ""))
            if not title or not link:
                continue
            price = row.get("extracted_price")
            price_minor = (
                int(round(float(price) * 100)) if isinstance(price, (int, float)) else None
            )
            hits.append(
                Hit(source=self.name, product_name=title, url=link, price_minor=price_minor)
            )
        return hits

    def offers_for(self, hit: Hit) -> list[ParsedOffer]:
        """Re-run the query; every shopping result is one retailer's listing."""
        parsed: list[ParsedOffer] = []
        for row in self._search(hit.product_name):
            title = str(row.get("title", ""))
            link = str(row.get("link", ""))
            price_text = str(row.get("price", ""))
            extracted = row.get("extracted_price")
            if isinstance(extracted, (int, float)):
                price_minor = int(round(float(extracted) * 100))
            else:
                found = _price_minor_from_text(price_text)
                if found is None or not link:
                    continue
                price_minor = found
            retailer = str(row.get("source", "unknown"))
            display = price_text or f"{price_minor / 100:.2f}"
            parsed.append(
                ParsedOffer(
                    source=self.name,
                    retailer=retailer,
                    url=link,
                    price_minor=price_minor,
                    currency="GBP",
                    in_stock=True,
                    evidence_url=link,
                    payload_excerpt=f"{title[:60]} @ {display} GBP ({retailer})",
                )
            )
        return parsed

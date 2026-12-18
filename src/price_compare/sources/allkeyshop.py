"""Allkeyshop adapter — game-key price comparison via robots-allowed /blog pages.

Search cards come from ``/blog/products/?search_name=...``; each game's
per-platform price page (``/blog/buy-*-compare-prices/``) embeds the full
merchant offer list as a JS object literal in ``<script id="aks-offers-js-
extra">``. We never call the site's ``/api`` endpoints (robots.txt Disallows
/api — ADR 0006 fail-closed); everything is parsed from rendered blog HTML.

Prices are EUR as served by the site (the blog pages carry no GBP switch);
ParsedOffer.currency states that so the UI renders € and never mislabels.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..config import SOURCE_REGISTRY
from . import browser
from .base import Hit, ParsedOffer

SEARCH_URL = "https://www.allkeyshop.com/blog/products/?search_name={query}"
_BUY_HREF = re.compile(r"^/blog/buy-[a-z0-9-]+-compare-prices/$", re.I)
# A full render cycle can spend ~20 s (goto + selector caps); only retry when the
# first attempt failed fast, so a slow site costs one render, not two.
_RETRY_BUDGET_S = 18.0
# Slug token → platform label. Longest/most-specific first; cd-key and any
# remaining variant are the PC (Steam/official-store) listings.
_PLATFORM_TOKENS = (
    ("xbox-series", "Xbox Series"),
    ("xbox-one", "Xbox One"),
    ("xbox-360", "Xbox 360"),
    ("nintendo-switch", "Nintendo Switch"),
    ("playstation-5", "PlayStation 5"),
    ("ps5", "PlayStation 5"),
    ("playstation-4", "PlayStation 4"),
    ("ps4", "PlayStation 4"),
)
_OFFERS_SCRIPT = re.compile(r'<script id="aks-offers-js-extra">(.*?)</script>', re.S)
_CARD_PRICE = re.compile(r"(\d+(?:[.,]\d{1,2})?)\s*€")
_MAX_HITS = 8
# One key-shop page render (heavy, ~500 KB) needs this much of the adapter's
# remaining budget to finish; below it, offers_for degrades silently instead
# of tripping the run's error banner (2026-12-18 fc27 PS5 timeout).
_MIN_OFFERS_BUDGET_S = 15.0
_MAX_OFFERS = 12


def _platform_from_href(href: str) -> str:
    low = href.lower()
    for token, label in _PLATFORM_TOKENS:
        if token in low:
            return label
    return "PC"


def _scan_value(body: str, key: str) -> Any:
    """Extract the JSON array/object assigned to ``key`` from a JS literal.

    Bracket-scans from the first '[' or '{' after the key, respecting string
    literals and escapes, then json.loads the slice. Returns None when the
    key is absent or the slice is not valid JSON — callers degrade silently.
    """
    i = body.find(f'"{key}"')
    if i == -1:
        return None
    j = body.find("[", i)
    k = body.find("{", i)
    if j == -1 and k == -1:
        return None
    if j != -1 and (k == -1 or j < k):
        start, opener, closer = j, "[", "]"
    else:
        start, opener, closer = k, "{", "}"
    depth = 0
    in_str = False
    esc = False
    pos = start
    while pos < len(body):
        c = body[pos]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == opener:
            depth += 1
        elif c == closer:
            depth -= 1
            if depth == 0:
                break
        pos += 1
    try:
        return json.loads(body[start : pos + 1])
    except json.JSONDecodeError:
        return None


def _minor_from(value: Any) -> int | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        return int(round(float(value) * 100))
    return None


def _card_text(anchor: Any) -> str:
    """Text of the search card body (div with grid-rows-* Tailwind class)."""
    node = anchor.parent
    for _ in range(8):
        if node is None:
            return ""
        if "grid-rows" in (node.attributes.get("class") or ""):
            return re.sub(r"\s+", " ", node.text(strip=True))
        node = node.parent
    return ""


def _lowest_price_minor(text: str) -> int | None:
    """Current lowest price on a card: the LAST €NN.NN in its text.

    Cards render "Historical Low: 13.99€ …" before the live lowest price, so
    the final match is the current one. None when the card carries no price.
    """
    matches = _CARD_PRICE.findall(text)
    if not matches:
        return None
    try:
        return _minor_from(float(matches[-1].replace(",", ".")))
    except ValueError:
        return None


class AllkeyshopAdapter:
    name = SOURCE_REGISTRY["allkeyshop"].name

    def _render(self, url: str) -> str:
        html = ""
        started = time.monotonic()
        is_search = "/products/" in url
        for attempt in range(2):  # overlays render late; one retry when the first failed fast
            if attempt and time.monotonic() - started > _RETRY_BUDGET_S:
                break
            wait = 'a[href*="/blog/buy-"]' if is_search else "#aks-offers-js-extra"
            html = browser.render(url, wait_for=wait)
            marker = "/blog/buy-" in html if is_search else "aks-offers-js-extra" in html
            if marker:
                break
        return html

    def search(self, query: str) -> list[Hit]:
        html = self._render(SEARCH_URL.format(query=query.replace(" ", "+")))
        tree = HTMLParser(html)
        hits: list[Hit] = []
        seen: set[str] = set()
        for anchor in tree.css('a[href^="/blog/buy-"]'):
            href = anchor.attributes.get("href") or ""
            if not _BUY_HREF.match(href) or href in seen:
                continue
            name = (anchor.attributes.get("aria-label") or "").strip()
            if not name:
                img = anchor.css_first("img[alt]")
                name = ((img.attributes.get("alt") if img else "") or "").strip()
            name = re.sub(r"\s+", " ", name)
            if len(name) < 3:
                continue  # decorative overlay link without a product name
            seen.add(href)
            platform = _platform_from_href(href)
            # Card names sometimes already carry the platform ("… Xbox Series");
            # only append a suffix when the name does not state it.
            if platform == "PC" or platform.lower() in name.lower():
                display = name
            else:
                display = f"{name} ({platform})"
            hits.append(
                Hit(
                    source=self.name,
                    product_name=display,
                    url="https://www.allkeyshop.com" + href,
                    price_minor=_lowest_price_minor(_card_text(anchor)),
                    currency="EUR",
                )
            )
            if len(hits) >= _MAX_HITS:
                break
        return hits

    def offers_for(self, hit: Hit) -> list[ParsedOffer]:
        """Parse the merchant offer records embedded in the game page.

        One ParsedOffer per merchant listing, cheapest first (capped). No
        blob → empty list: never invent prices when the page structure moved.
        """
        if browser.remaining_budget() < _MIN_OFFERS_BUDGET_S:
            return []  # budget nearly spent — stop before a doomed render
        html = self._render(hit.url)
        script = _OFFERS_SCRIPT.search(html)
        if script is None:
            return []
        body = script.group(1)
        records = _scan_value(body, "prices")
        if not isinstance(records, list):
            return []
        editions = _scan_value(body, "editions")
        regions = _scan_value(body, "regions")
        offers: list[ParsedOffer] = []
        for rec in records:
            if not isinstance(rec, dict):
                continue
            merchant = str(rec.get("merchantName") or "").strip()
            price = _minor_from(rec.get("price"))
            if not merchant or price is None:
                continue
            edition_id = str(rec.get("edition") or "")
            region_id = str(rec.get("region") or "")
            ed = editions.get(edition_id) if isinstance(editions, dict) else None
            edition_name = str(ed.get("name") or "") if isinstance(ed, dict) else ""
            rg = regions.get(region_id) if isinstance(regions, dict) else None
            region_name = (
                str(rg.get("region_name") or rg.get("filter_name") or "")
                if isinstance(rg, dict)
                else ""
            )
            voucher = ""
            code = rec.get("voucher_code")
            disc = rec.get("voucher_discount_value")
            if code and isinstance(disc, (int, float)) and not isinstance(disc, bool):
                voucher = f" — voucher {code} -{disc:g}%"
            original = _minor_from(rec.get("originalPrice"))
            activation = str(rec.get("activationPlatform") or "").strip().upper()
            offers.append(
                ParsedOffer(
                    source=self.name,
                    retailer=merchant,
                    url=hit.url,
                    price_minor=price,
                    currency="EUR",
                    in_stock=bool(rec.get("dispo", 1)),
                    evidence_url=hit.url,
                    payload_excerpt=(
                        f"{merchant} · {edition_name or edition_id}"
                        f" · {region_name or region_id}{voucher}"
                    ),
                    # "was" only when it is genuinely above the live price,
                    # so DiscountClaimVerifier never sees an inverted claim.
                    was_price_minor=original if original and original > price else None,
                    platform=activation or None,
                )
            )
        offers.sort(key=lambda o: o.price_minor)
        return offers[:_MAX_OFFERS]

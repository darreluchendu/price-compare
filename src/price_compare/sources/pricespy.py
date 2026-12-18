"""PriceSpy adapter — low-volume personal-use polling (ADR 0003; ToS §1.2).

Robots: product/category pages allowed; /search?*, filters and pagination disallowed —
so this adapter navigates via /categories and product.php links, never the search page.
Offer rows live in the Next.js RSC flight payload (``"offerRows":[...]``), not JSON-LD.
Links/facts/scores only: excerpts carry offer name + condition, never copied review text.
"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..config import SOURCE_REGISTRY
from .base import Hit, ParsedOffer

_BASE = "https://pricespy.co.uk"


def _price_minor(amount: float) -> int:
    return int(round(amount * 100))


def _balanced_array(text: str, start: int) -> str | None:
    """Return the balanced JSON array starting at text[start] == '['."""
    depth = 0
    in_str = False
    esc = False
    i = start
    while i < len(text):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        else:
            if c == '"':
                in_str = True
            elif c == "[":
                depth += 1
            elif c == "]":
                depth -= 1
                if depth == 0:
                    return text[start : i + 1]
        i += 1
    return None


def _unflight(text: str) -> str:
    """Undo the flight payload's quote escaping in one left-to-right pass.

    ``text.replace('\\\\"', '"')`` is NOT equivalent: on a literal quote inside
    a product name (escaped as ``\\\\\\\"`` in the raw payload) the global replace
    leaves ``\\\\"``, which terminates the JSON string early and silently drops
    the whole offerRows array (Dell S2725QC monitors → 0 offers). A single pass
    maps ``\\\\\\\\``→``\\\\`` and ``\\\\"``→``"`` so inner JSON escapes survive.
    """
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c == "\\" and i + 1 < n and text[i + 1] in ("\\", '"'):
            out.append(text[i + 1])
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def extract_offer_rows(html: str) -> list[dict[str, Any]]:
    """Pull every offerRows array out of the flight payload (unescape first)."""
    text = _unflight(html)
    rows: list[dict[str, Any]] = []
    for m in re.finditer(r'"offerRows":\[', text):
        chunk = _balanced_array(text, m.end() - 1)
        if not chunk:
            continue
        try:
            parsed = json.loads(chunk)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, list):
            rows.extend(r for r in parsed if isinstance(r, dict))
    return rows


def extract_shop_names(html: str) -> dict[int, str]:
    """shopId -> shopName pairs seen in price-history items."""
    text = _unflight(html)
    names: dict[int, str] = {}
    for m in re.finditer(r'"shopId":(\d+),"shopOfferId":"[^"]*","shopName":"([^"]+)"', text):
        names[int(m.group(1))] = m.group(2)
    return names


def _stems(word: str) -> set[str]:
    base = word.rstrip("s") if len(word) > 3 else word
    return {base, word, base + "s"}


def _category_score(words: list[str], slug_part: str) -> int:
    """Count query words matching the slug as whole tokens.

    Substring matching was too loose: "ips" lives inside "sl-ips-pers", so a
    monitor query could route to /c/slippers (alphabetical tie-break) and dump
    44 slipper hits past the relevance gate. Match stems of split slug tokens
    only ("monitors" matches "monitor"; "slippers" does not match "ips").
    """
    slug_stems: set[str] = set()
    for token in re.split(r"[^a-z0-9]+", slug_part):
        if token:
            slug_stems |= _stems(token)
    return sum(1 for w in words if slug_stems & _stems(w))


class PriceSpyAdapter:
    name = SOURCE_REGISTRY["pricespy"].name

    def __init__(self, client: httpx.Client | None = None) -> None:
        self.client = client or httpx.Client(
            headers={"User-Agent": "price-compare/0.1 (personal deal tracker)"},
            timeout=30,
            follow_redirects=True,
        )

    def _get(self, url: str) -> str:
        resp = self.client.get(url)
        resp.raise_for_status()
        return resp.text

    def search(self, query: str) -> list[Hit]:
        """Category navigation (robots-allowed); never /search?*.

        Picks the /c/<slug> category whose name best matches the query words, then
        lists that category's product.php links.
        """
        html = self._get(f"{_BASE}/categories")
        tree = HTMLParser(html)
        words = [w for w in re.split(r"[^a-z0-9]+", query.lower()) if w]
        # (score, -len(slug)) — most matched words wins, ties go to the shortest
        # (most specific) category so "4k monitor" picks /c/monitors, not /c/baby-monitors.
        best: tuple[int, int, str] | None = None
        for node in tree.css("a[href]"):
            href = node.attributes.get("href") or ""
            if not href.startswith("/c/"):
                continue
            slug_part = href.rsplit("/c/", 1)[-1]
            score = _category_score(words, slug_part)
            if score == 0:
                continue
            candidate = (score, -len(slug_part), href)
            if best is None or candidate > best:
                best = candidate
        if best is None:
            return []
        category_html = self._get(_BASE + best[2])
        cat_tree = HTMLParser(category_html)
        hits: list[Hit] = []
        seen: set[str] = set()
        for node in cat_tree.css("a[href]"):
            href = node.attributes.get("href") or ""
            if not href.startswith("/product.php?p=") or href in seen:
                continue
            seen.add(href)
            # Category anchors append the from-price ("…2470 W£169.00"); the
            # price belongs to the offer row, never to the product name.
            title = re.split("£", node.text())[0].strip()
            if not title:
                continue
            hits.append(
                Hit(
                    source=self.name,
                    product_name=re.sub(r"\s+", " ", title),
                    url=_BASE + href,
                    ref=href,
                )
            )
        return hits

    def offers_for(self, hit: Hit) -> list[ParsedOffer]:
        html = self._get(hit.url)
        shop_names = extract_shop_names(html)
        parsed: list[ParsedOffer] = []
        for row in extract_offer_rows(html):
            price = row.get("price")
            if not isinstance(price, dict) or price.get("amount") is None:
                continue
            shop_id = row.get("shopId")
            retailer = shop_names.get(int(shop_id)) if isinstance(shop_id, int) else None
            condition = str(row.get("condition", "New"))
            parsed.append(
                ParsedOffer(
                    source=self.name,
                    retailer=retailer or f"shop {shop_id}",
                    url=str(row.get("clickoutUrl", hit.url)),
                    price_minor=_price_minor(float(price["amount"])),
                    currency=str(price.get("currency", "GBP")),
                    in_stock=True,
                    evidence_url=hit.url,
                    payload_excerpt=(
                        f"{str(row.get('name', ''))[:60]} ({condition})"
                        f" @ {price['amount']} {price.get('currency', 'GBP')}"
                    ),
                )
            )
        return parsed

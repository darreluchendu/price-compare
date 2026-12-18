"""eBay item-page adapter — URL-paste tracking only.

eBay's robots.txt (checked 2026-12-18) disallows ``/sch/`` search for every
user agent, so per ADR 0006 there is NO search scraping here. Item pages
``/itm/<id>`` are allowed as long as they carry no banned query parameters
(``action=BESTOFFER``, ``boolp=``, ``_nkw``, ``fits``, ``_pgn=``, and the
cart/watch/ajax paths), so a pasted listing URL can be tracked honestly:
one robots-allowed GET per offer refresh, own UA, fail closed on any doubt.
"""

from __future__ import annotations

import re
import time
from html import unescape
from urllib.robotparser import RobotFileParser

import httpx

from ..config import SOURCE_REGISTRY
from .base import Hit, ParsedOffer

_BASE = "https://www.ebay.co.uk"
_ROBOTS_URL = f"{_BASE}/robots.txt"
_ITEM_URL_RE = re.compile(r"https?://(?:www\.)?ebay\.co\.uk/itm/(\d+)", re.I)
# Query-parameter shapes robots.txt bans on /itm/ (see module docstring).
_BANNED_ITEM_PARAMS = ("action=bestoffer", "boolp=", "_nkw", "fits", "_pgn=", "watch", "soi")
_OG_TITLE_RE = re.compile(r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', re.I | re.S)
_META_PRICE_RE = re.compile(r'<meta[^>]+itemprop="price"[^>]+content="([0-9]+\.?[0-9]*)"', re.I)
_JSONLD_PRICE_RE = re.compile(
    r'"price"\s*:\s*(?:\{[^{}]*?"value"\s*:\s*"?([0-9]+(?:\.[0-9]{1,2})?)"?|"?£?([0-9]+(?:\.[0-9]{1,2})?)"?)',
    re.I,
)
_H1_RE = re.compile(r"<h1[^>]*>(.*?)</h1>", re.I | re.S)
_OUT_OF_STOCK_RE = re.compile(r"\bout of stock\b|\bsold out\b|\bisn[''t] longer available\b", re.I)
_USER_AGENT = "price-compare/0.1 (personal deal tracker)"
_ROBOTS_TTL_S = 86_400.0

_robots_cache: tuple[float, RobotFileParser | None] | None = None


class EbayBlocked(RuntimeError):
    """Robots guard fired or the page refused us; caller must not retry blindly."""


def _load_robots(now: float | None = None) -> RobotFileParser | None:
    """Fail-closed robots fetch, cached for a day (None = unusable, callers skip)."""
    global _robots_cache
    ts = time.monotonic() if now is None else now
    if _robots_cache is not None and ts - _robots_cache[0] < _ROBOTS_TTL_S:
        return _robots_cache[1]
    parser: RobotFileParser | None = None
    try:
        resp = httpx.get(
            _ROBOTS_URL, headers={"User-Agent": _USER_AGENT}, timeout=15.0, follow_redirects=True
        )
        if resp.status_code == 200:
            parser = RobotFileParser()
            parser.parse(resp.text.splitlines())
    except httpx.HTTPError:
        parser = None
    _robots_cache = (ts, parser)
    return parser


def reset_robots_cache() -> None:
    """Test hook — drop the cached robots parser."""
    global _robots_cache
    _robots_cache = None


def canonical_item_url(raw: str) -> str | None:
    """Normalize a pasted eBay item URL; None when robots disallows it."""
    match = _ITEM_URL_RE.search(raw)
    if match is None:
        return None
    lowered = raw.lower()
    if any(bad in lowered for bad in _BANNED_ITEM_PARAMS):
        return None
    return f"{_BASE}/itm/{match.group(1)}"


def _strip_tags(fragment: str) -> str:
    return unescape(re.sub(r"<[^>]+>", " ", fragment)).strip()


def _price_from_html(html: str) -> int | None:
    match = _META_PRICE_RE.search(html) or _JSONLD_PRICE_RE.search(html)
    if match is None:
        return None
    value = next((g for g in match.groups() if g), None)
    if value is None:
        return None
    try:
        return int(round(float(value) * 100))
    except ValueError:
        return None


def parse_item_page(html: str, url: str) -> tuple[str, int | None, bool] | None:
    """(title, price_minor, in_stock) from a robots-allowed item page, or None."""
    if _OUT_OF_STOCK_RE.search(html):
        title_match = _OG_TITLE_RE.search(html) or _H1_RE.search(html)
        title = (
            _strip_tags(title_match.group(1))
            if title_match
            else f"eBay item {url.rsplit('/', 1)[-1]}"
        )
        return title, _price_from_html(html), False
    title = ""
    og = _OG_TITLE_RE.search(html)
    if og is not None:
        title = unescape(og.group(1)).strip()
    else:
        h1 = _H1_RE.search(html)
        if h1 is not None:
            title = _strip_tags(h1.group(1))
    title = re.sub(r"\s+", " ", title)[:200]
    return title or f"eBay item {url.rsplit('/', 1)[-1]}", _price_from_html(html), True


class EbayItemAdapter:
    name = SOURCE_REGISTRY["ebay"].name

    def __init__(self, enabled: bool = True, client: httpx.Client | None = None) -> None:
        self.enabled = enabled
        self._client = client

    def _get(self, url: str) -> str:
        client = self._client or httpx
        resp = client.get(
            url,
            headers={"User-Agent": _USER_AGENT, "Accept-Language": "en-GB"},
            timeout=20.0,
            follow_redirects=True,
        )
        if resp.status_code >= 400:
            raise EbayBlocked(f"ebay item page returned {resp.status_code}")
        return resp.text

    def search(self, query: str) -> list[Hit]:
        """Only item URLs embedded in the query are eligible (robots ban /sch/)."""
        if not self.enabled:
            return []
        url = canonical_item_url(query)
        if url is None:
            return []
        item_id = url.rsplit("/", 1)[-1]
        return [Hit(source=self.name, product_name=f"eBay item {item_id}", url=url, ref=item_id)]

    def offers_for(self, hit: Hit) -> list[ParsedOffer]:
        if not self.enabled:
            return []
        url = canonical_item_url(hit.url) or hit.url
        parser = _load_robots()
        if parser is None or not parser.can_fetch(_USER_AGENT, url):
            raise EbayBlocked("robots.txt unavailable or disallows this item URL")
        try:
            html = self._get(url)
        except httpx.HTTPError as exc:
            raise EbayBlocked(f"ebay fetch failed: {exc}") from exc
        parsed = parse_item_page(html, url)
        if parsed is None:
            return []
        title, price_minor, in_stock = parsed
        if price_minor is None:
            return []
        return [
            ParsedOffer(
                source=self.name,
                retailer="eBay",
                url=url,
                price_minor=price_minor,
                currency="GBP",
                in_stock=in_stock,
                evidence_url=url,
                payload_excerpt=f"{price_minor / 100:.2f} GBP — {title[:60]}",
            )
        ]

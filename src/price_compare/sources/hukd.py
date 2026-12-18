"""HUKD deals adapter — owner-approved override (ADR 0006), mitigations in code.

Verified live data path (2026-12-18):

- ``/sitemap/sitemap.xml.gz`` → ``/sitemap/sitemap-index-deals-{N}.xml.gz`` (higher N = newer);
- each urlset lists deal pages (``/deals/<slug>-<threadId>``) with ``lastmod``;
- thread pages embed ``window.__INITIAL_STATE__`` JSON whose ``threadDetail`` carries the
  deal facts (title, price in GBP pounds, merchant, temperature, isExpired).

Mitigations enforced here (ADR 0006): own UA, daily call budget, robots-allowed paths
only — never ``/search``, ``/wl/*``, ``/visit/`` or parameterised URLs — 429/503 raises
:class:`HukdBlocked` so the caller backs off, and a kill switch (``enabled=False``)
disables every fetch. Facts only: links, prices, merchant and temperature; comment and
review text is never read, stored or republished.
"""

from __future__ import annotations

import gzip
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, cast
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from ..config import SOURCE_REGISTRY
from .base import Hit, ParsedOffer
from .budget import BudgetExceeded, CallBudget

_BASE = "https://www.hotukdeals.com"
_BASE_HOST = urlparse(_BASE).netloc
_SITEMAP_INDEX = f"{_BASE}/sitemap/sitemap.xml.gz"
_ROBOTS_URL = f"{_BASE}/robots.txt"
_DEALS_INDEX_RE = re.compile(r"/sitemap/sitemap-index-deals-(\d+)\.xml\.gz$")
_WAS_RE = re.compile(r"\bwas\s*£?\s*([0-9][0-9.,]*)", re.I)
_STATE_RE = re.compile(r"window\.__INITIAL_STATE__\s*=\s*")
_URL_BLOCK_RE = re.compile(
    r"<url>\s*<loc>([^<]+)</loc>\s*(?:<lastmod>([^<]*)</lastmod>)?", re.S
)
_LOC_RE = re.compile(r"<loc>([^<]+)</loc>")

# Hard bans on top of robots.txt (ADR 0006 mitigation 1): search, watchlist, clickout
# and admin surfaces plus every parameterised URL, regardless of what robots says.
HARD_DISALLOWED_PREFIXES = (
    "/search",
    "/wl/",
    "/visit/",
    "/admin",
    "/login",
    "/graphql",
    "/rest-api/",
    "/vouchers/",
    "/bpn/",
    "/cdn-cgi/",
    "/selection",
)

_DEFAULT_MAX_DEALS = 10
_USER_AGENT = "price-compare/0.1 (personal deal tracker)"


class ResponseLike(Protocol):
    """Structural stand-in for httpx.Response (keeps tests offline).

    Members mirror httpx.Response's read-only properties; ``raise_for_status``
    returns ``object`` because httpx's version returns the response itself.
    """

    @property
    def status_code(self) -> int: ...

    @property
    def text(self) -> str: ...

    @property
    def content(self) -> bytes: ...

    def raise_for_status(self) -> object: ...


class HttpClient(Protocol):
    def get(self, url: str, **kwargs: Any) -> ResponseLike: ...


@dataclass(frozen=True)
class DealFacts:
    """Links/facts/scores about one deal (ADR 0006 rule 3) — never comment text."""

    thread_id: str
    title: str
    url: str
    price_minor: int
    merchant: str | None
    retailer_host: str | None
    temperature: float | None
    expired: bool
    was_price_minor: int | None = None


class HukdBlocked(RuntimeError):
    """Robots/blocked-response guard fired; caller must back off (ADR 0006)."""


class HukdDisabled(RuntimeError):
    """Kill switch is on — HUKD ingestion must not run (ADR 0006 rule 5)."""


def _parse_state(html: str) -> dict[str, Any]:
    match = _STATE_RE.search(html)
    if match is None:
        raise ValueError("no __INITIAL_STATE__ blob in page")
    obj, _ = json.JSONDecoder().raw_decode(html, html.find("{", match.end()))
    return obj if isinstance(obj, dict) else {}


def _deal_from_state(state: dict[str, Any], url: str) -> DealFacts | None:
    detail = state.get("threadDetail")
    if not isinstance(detail, dict) or detail.get("type") != "Deal":
        return None
    price = detail.get("price")
    if not isinstance(price, (int, float)) or price <= 0:
        return None
    title = str(detail.get("title") or "").strip()
    merchant_raw = detail.get("merchant")
    merchant = (
        str(merchant_raw.get("merchantName"))
        if isinstance(merchant_raw, dict) and merchant_raw.get("merchantName")
        else None
    )
    # "Was" price claim lives in the title/meta text ("now £X — was £Y"); we only
    # ever *check* it against stored history (DiscountClaimVerifier), never trust it.
    blob = f"{title} {detail.get('metaDescription') or ''}"
    was_match = _WAS_RE.search(blob)
    was_minor = (
        int(round(float(was_match.group(1).replace(",", "")) * 100)) if was_match else None
    )
    temperature = detail.get("temperature")
    return DealFacts(
        thread_id=str(detail.get("threadId") or ""),
        title=title,
        url=str(detail.get("canonicalUrl") or url),
        price_minor=int(round(float(price) * 100)),
        merchant=merchant,
        retailer_host=str(detail.get("linkHost")) if detail.get("linkHost") else None,
        temperature=float(temperature) if isinstance(temperature, (int, float)) else None,
        expired=bool(detail.get("isExpired")),
        was_price_minor=was_minor,
    )


def _sitemap_locs(payload: bytes) -> list[str]:
    """``<loc>`` values from a sitemap *index* (``<sitemap>`` blocks, no lastmod needed)."""
    text = gzip.decompress(payload).decode("utf-8", "replace")
    return [loc.strip() for loc in _LOC_RE.findall(text)]


def _sitemap_urls(payload: bytes) -> list[tuple[str, datetime | None]]:
    text = gzip.decompress(payload).decode("utf-8", "replace")
    entries: list[tuple[str, datetime | None]] = []
    for loc, lastmod in _URL_BLOCK_RE.findall(text):
        when: datetime | None = None
        if lastmod:
            try:
                when = datetime.fromisoformat(lastmod.strip())
            except ValueError:
                when = None
        entries.append((loc.strip(), when))
    return entries


class HukdAdapter:
    """Recent-deals adapter. No search endpoint exists (robots disallows /search),
    so :meth:`search` filters the recent-deal pool locally — it never queries HUKD
    search surfaces."""

    name = SOURCE_REGISTRY["hukd"].name

    def __init__(
        self,
        client: HttpClient | None = None,
        budget: CallBudget | None = None,
        *,
        enabled: bool = True,
        recent_days: int = 7,
        max_deals: int = _DEFAULT_MAX_DEALS,
    ) -> None:
        self._enabled = enabled
        self.recent_days = recent_days
        self.max_deals = max_deals
        self.client: HttpClient = cast(
            "HttpClient",
            client
            if client is not None
            else httpx.Client(
                headers={"User-Agent": _USER_AGENT}, timeout=30, follow_redirects=True
            ),
        )
        self.budget = budget
        self._robots_fetched = False
        self._robots: RobotFileParser | None = None
        self._cache: dict[str, DealFacts] = {}
        self._index_entries: list[tuple[str, datetime | None]] | None = None

    # -- guards -------------------------------------------------------------

    def _ensure_robots(self) -> RobotFileParser | None:
        """Fetch robots.txt once per instance; fail closed when unverifiable."""
        if self._robots_fetched:
            return self._robots
        parser: RobotFileParser | None = None
        try:
            resp = self.client.get(_ROBOTS_URL)
            if resp.status_code == 200:
                candidate = RobotFileParser()
                candidate.parse(resp.text.splitlines())
                parser = candidate
        except Exception:  # noqa: BLE001 — any fetch/parse failure ⇒ fail closed
            parser = None
        self._robots_fetched = True
        self._robots = parser
        return parser

    def _assert_allowed(self, url: str) -> None:
        if not url.startswith(_BASE):
            raise HukdBlocked(f"off-site URL refused: {url}")
        parsed = urlparse(url)
        # prefix checks alone pass "https://www.hotukdeals.com.evil.com/…": pin the host.
        if parsed.netloc != _BASE_HOST or parsed.scheme not in ("http", "https"):
            raise HukdBlocked(f"off-site URL refused: {url}")
        if parsed.query:
            raise HukdBlocked(f"parameterised URL refused (ADR 0006): {url}")
        for prefix in HARD_DISALLOWED_PREFIXES:
            if parsed.path.startswith(prefix):
                raise HukdBlocked(f"path refused by ADR 0006 hard ban: {url}")
        robots = self._ensure_robots()
        if robots is None:
            raise HukdBlocked("robots.txt unverifiable — refusing to fetch (fail closed)")
        if not robots.can_fetch("*", url):
            raise HukdBlocked(f"robots.txt disallows {url}")

    def _get(self, url: str) -> ResponseLike:
        self._assert_allowed(url)
        if self.budget is not None and not self.budget.try_acquire():
            raise BudgetExceeded(f"{self.name}: daily call budget exhausted")
        resp = self.client.get(url)
        if resp.status_code in (429, 503):
            raise HukdBlocked(
                f"{self.name}: HTTP {resp.status_code} — back off and stop (ADR 0006)"
            )
        resp.raise_for_status()
        return resp

    # -- fetching -----------------------------------------------------------

    def _latest_deals_index(self) -> list[tuple[str, datetime | None]]:
        if self._index_entries is not None:
            return self._index_entries  # one sitemap walk per process; the cache saves budget
        resp = self._get(_SITEMAP_INDEX)
        indices: list[tuple[int, str]] = []
        for loc in _sitemap_locs(resp.content):
            match = _DEALS_INDEX_RE.search(loc)
            if match:
                indices.append((int(match.group(1)), loc))
        indices.sort(reverse=True)
        entries: list[tuple[str, datetime | None]] = []
        for _num, url in indices[:3]:  # newest chunks first; stop at the first with data
            try:
                page = self._get(url)
            except httpx.HTTPStatusError as exc:
                if exc.response is not None and exc.response.status_code == 404:
                    continue  # chunk does not exist; fall back to an older one
                raise
            entries = _sitemap_urls(page.content)
            if entries:
                self._index_entries = entries
                return entries
        self._index_entries = entries
        return entries

    def _fetch_thread(self, url: str) -> DealFacts | None:
        cached = self._cache.get(url)
        if cached is not None:
            return cached  # search() already fetched it; never re-fetch in one run
        try:
            resp = self._get(url)
        except httpx.HTTPStatusError as exc:
            if exc.response is not None and exc.response.status_code == 404:
                return None  # deal removed between sitemap publish and fetch
            raise
        except ValueError:
            return None
        try:
            facts = _deal_from_state(_parse_state(resp.text), url)
        except (ValueError, json.JSONDecodeError):
            return None
        if facts is not None:
            # key by the REQUESTED url: the page's canonical state url can differ
            self._cache[url] = facts
        return facts

    def recent_deals(self, limit: int | None = None) -> list[DealFacts]:
        """Newest deal pages (lastmod within ``recent_days``), at most ``max_deals`` fetches."""
        if not self._enabled:
            raise HukdDisabled("HUKD ingestion disabled by kill switch (ADR 0006 rule 5)")
        limit = limit or self.max_deals
        cutoff = datetime.now(UTC) - timedelta(days=self.recent_days)
        entries = [
            (url, when)
            for url, when in self._latest_deals_index()
            if "/deals/" in url and (when is None or when >= cutoff)
        ]
        entries.sort(key=lambda item: item[1] or datetime.min.replace(tzinfo=UTC), reverse=True)
        deals: list[DealFacts] = []
        for url, _when in entries[:limit]:
            facts = self._fetch_thread(url)
            if facts is not None:
                deals.append(facts)
        return deals

    # -- Adapter protocol ---------------------------------------------------

    def search(self, query: str) -> list[Hit]:
        """Keyword filter over the recent-deal pool (no /search endpoint — robots ban)."""
        words = [w for w in re.split(r"\W+", query.lower()) if len(w) > 2]
        hits: list[Hit] = []
        for facts in self.recent_deals():
            haystack = f"{facts.title} {facts.merchant or ''}".lower()
            if words and all(word in haystack for word in words):
                hits.append(
                    Hit(
                        source=self.name,
                        product_name=facts.title,
                        url=facts.url,
                        price_minor=facts.price_minor,
                        ref=facts.thread_id,
                    )
                )
        return hits

    def offers_for(self, hit: Hit) -> list[ParsedOffer]:
        facts = self._cache.get(hit.url) or self._fetch_thread(hit.url)
        if facts is None:
            return []
        retailer = facts.merchant or facts.retailer_host or "unknown retailer"
        excerpt = f"{facts.title} — £{facts.price_minor / 100:.2f} at {retailer}"
        if facts.temperature is not None:
            excerpt += f" (HUKD temp {facts.temperature:.0f})"
        return [
            ParsedOffer(
                source=self.name,
                retailer=facts.merchant or facts.retailer_host or "HUKD deal",
                url=facts.url,
                price_minor=facts.price_minor,
                in_stock=not facts.expired,
                evidence_url=facts.url,
                payload_excerpt=excerpt[:200],
                was_price_minor=facts.was_price_minor,
            )
        ]

"""Eneba game-key adapter — robots-compliant, sitemap-driven discovery (fail closed).

Eneba's robots.txt disallows ``/search``, so there is no search endpoint to call.
Discovery walks the public product sitemaps instead (``/sitemap.xml`` →
``products-N.xml``, region-sorted): we keep URLs ending in ``-{region}``, match
query keywords against slugs, and fetch each match once. The product page embeds
its SSR GraphQL state (``__APOLLO_STATE__``) with price in minor units, stock
flag, platform labels and region — all parsed as fetched facts, never invented
(ADR 0002). Guard stack mirrors HukdAdapter: robots fail-closed, host pinning,
query-string ban, hard-disallowed prefixes, daily call budget, 429/503 backoff.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Protocol, cast
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from ..config import SOURCE_REGISTRY
from .base import Hit, ParsedOffer
from .budget import BudgetExceeded, CallBudget

log = logging.getLogger(__name__)

_BASE = "https://www.eneba.com"
_BASE_HOST = urlparse(_BASE).netloc
_ROBOTS_URL = f"{_BASE}/robots.txt"
_SITEMAP_INDEX = f"{_BASE}/sitemap.xml"
_PRODUCTS_FILE_RE = re.compile(r"/sitemap/products(\d+)\.xml$")
_APOLLO_RE = re.compile(
    r'<script id="__APOLLO_STATE__" type="application/json">(.*?)</script>', re.S
)
_URL_BLOCK_RE = re.compile(r"<url>\s*<loc>([^<]+)</loc>", re.S)
_LOC_RE = re.compile(r"<loc>([^<]+)</loc>")  # index <sitemap><loc> blocks
_USER_AGENT = "price-compare/0.1 (personal game-key tracker)"
_DEFAULT_REGION = "united-kingdom"
_DEFAULT_MAX_OFFERS = 5
_EXPECTED_CURRENCY = "GBP"

# Hard bans on top of robots.txt: everything Eneba disallows plus every
# parameterised URL (product pages are path-only; tracking params only add noise).
HARD_DISALLOWED_PREFIXES = (
    "/checkout",
    "/payment",
    "/search",
    "/redeem-keys",
    "/user",
    "/metrics",
    "/avatars",
    "/cdn-cgi",
    "/404",
)


class ResponseLike(Protocol):
    """Structural stand-in for httpx.Response (keeps tests offline)."""

    status_code: int
    text: str
    content: bytes

    def raise_for_status(self) -> object: ...


class HttpClient(Protocol):
    def get(self, url: str, **kwargs: Any) -> ResponseLike: ...


class EnebaBlocked(RuntimeError):
    """Robots/blocked-response guard fired; caller must back off."""


class EnebaDisabled(RuntimeError):
    """Kill switch is on — Eneba ingestion must not run."""


@dataclass(frozen=True)
class ProductFacts:
    """Facts scraped from one product page's Apollo state (never invented)."""

    name: str
    url: str
    price_minor: int | None  # None when no in-stock GBP auction exists
    currency: str
    in_stock: bool
    platform: str | None  # worksOn labels joined, e.g. "Windows / Xbox One"
    seller_count: int


def _parse_apollo(html: str) -> dict[str, Any]:
    match = _APOLLO_RE.search(html)
    if match is None:
        return {}
    try:
        obj = json.loads(match.group(1))
    except (ValueError, json.JSONDecodeError):
        return {}
    return obj if isinstance(obj, dict) else {}


def _money(node: dict[str, Any], prefix: str) -> tuple[int, str] | None:
    """First ``prefix``-keyed Money node: (amount minor units, currency)."""
    for key, value in node.items():
        if key.startswith(prefix) and isinstance(value, dict):
            amount = value.get("amount")
            if isinstance(amount, int) and not isinstance(amount, bool):
                return amount, str(value.get("currency", "GBP"))
    return None


def _platform_of(product: dict[str, Any]) -> str | None:
    works_on = product.get("worksOn")
    if not isinstance(works_on, list):
        return None
    labels: list[str] = []
    for entry in works_on:
        if isinstance(entry, dict):
            label = entry.get("label")
            if isinstance(label, str) and label and label not in labels:
                labels.append(label)
    return " / ".join(labels) if labels else None


def _region_ok(product: dict[str, Any], region: str) -> bool:
    regions = product.get("regions")
    if not isinstance(regions, list) or not regions:
        return True  # no region data; trust the sitemap URL suffix
    codes = [
        r.get("code") for r in regions if isinstance(r, dict) and isinstance(r.get("code"), str)
    ]
    return region.replace("-", "_") in codes


def _product_facts(state: dict[str, Any], url: str, region: str) -> ProductFacts | None:
    slug = url.rstrip("/").rsplit("/", 1)[-1]
    product = state.get(f"Product::{slug}")
    if not isinstance(product, dict):
        products = [v for k, v in state.items() if k.startswith("Product::")]
        product = products[0] if len(products) == 1 else None
    if not isinstance(product, dict) or not _region_ok(product, region):
        return None
    name = product.get("name")
    auctions: list[tuple[int, str]] = []
    for key, node in state.items():
        if not key.startswith("Auction::") or not isinstance(node, dict):
            continue
        if not node.get("isInStock", False):
            continue
        money = _money(node, "price(")
        if money is None or money[1] != _EXPECTED_CURRENCY:
            continue
        auctions.append(money)
    if not auctions:
        return ProductFacts(
            name=str(name) if isinstance(name, str) else slug.replace("-", " ").title(),
            url=url,
            price_minor=None,
            currency=_EXPECTED_CURRENCY,
            in_stock=False,
            platform=_platform_of(product),
            seller_count=0,
        )
    amount, currency = min(auctions, key=lambda pair: pair[0])
    return ProductFacts(
        name=str(name) if isinstance(name, str) else slug.replace("-", " ").title(),
        url=url,
        price_minor=amount,
        currency=currency,
        in_stock=True,
        platform=_platform_of(product),
        seller_count=len(auctions),
    )


def _sitemap_locs(payload_text: str) -> list[str]:
    return [loc.strip() for loc in _URL_BLOCK_RE.findall(payload_text)]


class EnebaAdapter:
    """Game-key adapter. No search endpoint (robots ban) — discovery walks the
    public product sitemaps, filters to the configured region, and keyword-matches
    slugs; every match is one budgeted, robots-checked page fetch."""

    name = SOURCE_REGISTRY["eneba"].name

    def __init__(
        self,
        client: HttpClient | None = None,
        budget: CallBudget | None = None,
        *,
        enabled: bool = True,
        region: str = _DEFAULT_REGION,
        max_offers: int = _DEFAULT_MAX_OFFERS,
    ) -> None:
        self._enabled = enabled
        self.region = region
        self.max_offers = max_offers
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
        self._cache: dict[str, ProductFacts] = {}
        self._catalog: list[str] | None = None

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
            raise EnebaBlocked(f"off-site URL refused: {url}")
        parsed = urlparse(url)
        # prefix checks alone pass "https://www.eneba.com.evil.com/…": pin the host.
        if parsed.netloc != _BASE_HOST or parsed.scheme not in ("http", "https"):
            raise EnebaBlocked(f"off-site URL refused: {url}")
        if parsed.query:
            raise EnebaBlocked(f"parameterised URL refused: {url}")
        for prefix in HARD_DISALLOWED_PREFIXES:
            if parsed.path.startswith(prefix):
                raise EnebaBlocked(f"path refused by hard ban: {url}")
        robots = self._ensure_robots()
        if robots is None:
            raise EnebaBlocked("robots.txt unverifiable — refusing to fetch (fail closed)")
        if not robots.can_fetch("*", url):
            raise EnebaBlocked(f"robots.txt disallows {url}")

    def _get(self, url: str) -> ResponseLike:
        self._assert_allowed(url)
        if self.budget is not None and not self.budget.try_acquire():
            raise BudgetExceeded(f"{self.name}: daily call budget exhausted")
        resp = self.client.get(url)
        if resp.status_code in (429, 503):
            raise EnebaBlocked(f"{self.name}: HTTP {resp.status_code} — back off and stop")
        resp.raise_for_status()
        return resp

    # -- fetching -----------------------------------------------------------

    def catalog(self) -> list[str]:
        """UK (or configured-region) product URLs from the public sitemaps.

        One walk per instance; a missing/unreadable products file is skipped so
        one bad chunk cannot take the whole catalog down.
        """
        if self._catalog is not None:
            return self._catalog
        suffix = f"-{self.region}"
        files: list[tuple[int, str]] = []
        for loc in _LOC_RE.findall(self._get(_SITEMAP_INDEX).text):
            match = _PRODUCTS_FILE_RE.search(loc.strip())
            if match is not None:
                files.append((int(match.group(1)), loc))
        files.sort()
        urls: list[str] = []
        seen: set[str] = set()
        for _num, file_url in files:
            try:
                page = self._get(file_url)
            except (BudgetExceeded, EnebaBlocked):
                # Source-level stop conditions: budget exhausted or the site asked
                # us to back off. Never hammer the remaining chunks after these.
                raise
            except httpx.HTTPStatusError as exc:
                if exc.response is not None and exc.response.status_code == 404:
                    continue  # chunk does not exist; keep scanning the rest
                log.warning("eneba: products file failed: %s", file_url)
                continue
            except Exception:  # noqa: BLE001 — a bad chunk must not kill the scan
                log.warning("eneba: products file unreadable: %s", file_url, exc_info=True)
                continue
            for loc in _sitemap_locs(page.text):
                if (
                    loc.startswith(_BASE)
                    and loc.endswith(suffix)
                    and loc not in seen
                    and "?" not in loc
                ):
                    seen.add(loc)
                    urls.append(loc)
        self._catalog = urls
        log.info("eneba: catalog scan found %d %s product URLs", len(urls), self.region)
        return urls

    def _fetch_product(self, url: str) -> ProductFacts | None:
        cached = self._cache.get(url)
        if cached is not None:
            return cached  # search() already fetched it; never re-fetch in one run
        try:
            resp = self._get(url)
        except httpx.HTTPStatusError as exc:
            if exc.response is not None and exc.response.status_code == 404:
                return None  # product removed between sitemap publish and fetch
            raise
        except ValueError:
            return None
        facts = _product_facts(_parse_apollo(resp.text), url, self.region)
        if facts is not None:
            self._cache[url] = facts
        return facts

    # -- Adapter protocol ---------------------------------------------------

    def search(self, query: str) -> list[Hit]:
        """Keyword filter over the region catalog; fetches at most ``max_offers`` pages."""
        if not self._enabled:
            raise EnebaDisabled("Eneba ingestion disabled by kill switch")
        # >=2 keeps short but meaningful tokens like "fc" (EA Sports FC 27);
        # >2 degenerated that query to just "27" and matched any slug with it.
        words = [w for w in re.split(r"\W+", query.lower()) if len(w) >= 2]
        if not words:
            return []
        matches: list[str] = []
        for url in self.catalog():
            slug_words = set(url.rstrip("/").rsplit("/", 1)[-1].replace("-", " ").split())
            if all(word in slug_words for word in words):
                matches.append(url)
        hits: list[Hit] = []
        for url in matches[: self.max_offers]:
            facts = self._fetch_product(url)
            if facts is not None and facts.price_minor is not None:
                hits.append(
                    Hit(
                        source=self.name,
                        product_name=facts.name,
                        url=facts.url,
                        price_minor=facts.price_minor,
                        currency=facts.currency,
                    )
                )
        return hits

    def offers_for(self, hit: Hit) -> list[ParsedOffer]:
        facts = self._cache.get(hit.url) or self._fetch_product(hit.url)
        if facts is None or facts.price_minor is None:
            return []
        excerpt = f"{facts.name} — £{facts.price_minor / 100:.2f} at Eneba"
        if facts.platform:
            excerpt += f" ({facts.platform})"
        if facts.seller_count > 1:
            excerpt += f", {facts.seller_count} sellers"
        return [
            ParsedOffer(
                source=self.name,
                retailer="Eneba",
                url=facts.url,
                price_minor=facts.price_minor,
                currency=facts.currency,
                in_stock=facts.in_stock,
                evidence_url=facts.url,
                payload_excerpt=excerpt[:200],
                platform=facts.platform,
            )
        ]

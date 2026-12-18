"""Tier-2 web discovery (issue #11) over DuckDuckGo's HTML endpoint.

Shop adapters only ever see their own catalogue; this is the coverage backstop
that finds key shops, marketplaces and retailers the registry does not know
("fc 27" surfacing the base game, not just FC Points bundles). DDG's html
endpoint allows crawling (robots.txt ``Allow: /``), needs no API key, and we
send our own honest UA (ADR 0006 mitigation 2 — never impersonate a browser).

Page → offer conversion lives in extract.py (issue #12).
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import parse_qs, quote_plus, unquote, urlsplit

import httpx
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..config import Settings
from . import browser
from .base import Hit, ParsedOffer
from .extract import domain_of, extract_offers

DDG_URL = "https://html.duckduckgo.com/html/?q={query}"
_TIMEOUT_S = 15.0
_MIN_INTERVAL_S = 2.0  # politeness throttle between provider calls
_ROUND_RENDER_BUDGET_S = 40.0  # total render window opened per search round
_THROTTLE_LOCK = threading.Lock()
_LAST_CALL = 0.0

# Pages that rank well but never sell: social, reference, forums.
_DENY_DOMAINS = frozenset(
    {
        "facebook.com",
        "instagram.com",
        "tiktok.com",
        "x.com",
        "twitter.com",
        "youtube.com",
        "wikipedia.org",
        "reddit.com",
        "pinterest.com",
        "discord.com",
        "quora.com",
    }
)

# Cheap shopping-intent pre-filter on URL or snippet, before spending a render.
_SHOPPING_RE = re.compile(r"(buy|shop|store|product|price|deal|offer|key|gbp|£|\d+[.,]\d{2})", re.I)


@dataclass(frozen=True)
class WebResult:
    title: str
    url: str
    snippet: str = ""


class WebSearchProvider(Protocol):
    name: str

    def search(self, query: str, limit: int) -> list[WebResult]: ...


def _resolve_redirect(href: str) -> str:
    """DDG wraps result URLs in /l/?uddg=<encoded>; unwrap when present."""
    parts = urlsplit(href)
    if not parts.netloc.lower().endswith("duckduckgo.com") or not parts.path.startswith("/l/"):
        return href
    uddg = parse_qs(parts.query).get("uddg")
    return unquote(uddg[0]) if uddg else href


def _throttle() -> None:
    global _LAST_CALL
    with _THROTTLE_LOCK:
        wait = _MIN_INTERVAL_S - (time.monotonic() - _LAST_CALL)
        if wait > 0:
            time.sleep(wait)
        _LAST_CALL = time.monotonic()


class DuckDuckGoProvider:
    """html.duckduckgo.com parser; ``client`` is injectable for offline tests."""

    name = "ddg"

    def __init__(self, client: httpx.Client | None = None, user_agent: str | None = None) -> None:
        self._client = client
        self._user_agent = user_agent

    def search(self, query: str, limit: int) -> list[WebResult]:
        _throttle()
        client = self._client or httpx.Client(
            headers={"User-Agent": self._user_agent or Settings().user_agent},
            timeout=_TIMEOUT_S,
            follow_redirects=True,
        )
        try:
            response = client.get(DDG_URL.format(query=quote_plus(query)))
            response.raise_for_status()
            body = response.text
        finally:
            if self._client is None:
                client.close()

        tree = HTMLParser(body)
        results: list[WebResult] = []
        seen: set[str] = set()
        for row in tree.css(".result__body"):
            link = row.css_first("a.result__a")
            if link is None:
                continue
            url = _resolve_redirect(link.attributes.get("href") or "")
            title = link.text().strip()
            if not url.startswith("https://") or not title or url in seen:
                continue
            if domain_of(url) in _DENY_DOMAINS:
                continue
            snippet_node = row.css_first("a.result__snippet") or row.css_first(".result__snippet")
            snippet = snippet_node.text().strip() if snippet_node is not None else ""
            if not (_SHOPPING_RE.search(url) or _SHOPPING_RE.search(snippet)):
                continue  # informational page, not a shop
            seen.add(url)
            results.append(WebResult(title=title[:140], url=url, snippet=snippet[:200]))
            if len(results) >= max(1, limit):
                break
        return results


class WebSearchAdapter:
    """DDG discovery → generic extraction. Satisfies the Adapter protocol."""

    name = "web"

    def __init__(
        self,
        settings: Settings | None = None,
        provider: WebSearchProvider | None = None,
        *,
        render_fn: Callable[..., str] | None = None,
    ) -> None:
        self._settings = settings or Settings()
        self._provider: WebSearchProvider = provider or DuckDuckGoProvider(
            user_agent=self._settings.user_agent
        )
        self._render = render_fn or browser.render
        self._limit = max(1, self._settings.websearch_max_results)
        # Worst-case renders are hard-capped at ~30s each; six of them could
        # blow the per-adapter job budget and surface a "source degraded"
        # banner. Each search round opens its own bounded render window.
        self._round_end = 0.0

    def search(self, query: str) -> list[Hit]:
        self._round_end = time.monotonic() + _ROUND_RENDER_BUDGET_S
        # Ask for double the cap so deny-list/intent filtering has candidates.
        found = self._provider.search(query, self._limit * 2)
        hits: list[Hit] = []
        seen: set[str] = set()
        for result in found:
            if result.url in seen:
                continue
            seen.add(result.url)
            hits.append(Hit(source=self.name, product_name=result.title, url=result.url))
            if len(hits) >= self._limit:
                break
        return hits

    def offers_for(self, hit: Hit) -> list[ParsedOffer]:
        if time.monotonic() > self._round_end:
            return []  # render window spent; degrade quietly, never raise
        try:
            html = self._render(hit.url, settle_ms=600)
        except Exception:
            return []  # a page that will not render is not a query-level error
        return extract_offers(html, hit.url, source=self.name)

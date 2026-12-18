"""Shared offline fixtures for HUKD adapter/sync tests (no network)."""

from __future__ import annotations

import gzip
import io
import json
from datetime import UTC, datetime
from typing import Any

import httpx

ROBOTS_PERMISSIVE = "User-agent: *\nAllow: /\nDisallow: /search\n"


def resp(status_code: int = 200, *, text: str = "", content: bytes = b"") -> httpx.Response:
    request = httpx.Request("GET", "https://www.hotukdeals.com/probe")
    if content:
        return httpx.Response(status_code, content=content, request=request)
    return httpx.Response(status_code, text=text, request=request)


class FakeClient:
    """Records requested URLs; serves canned responses by substring match."""

    def __init__(self, routes: dict[str, httpx.Response]) -> None:
        self.routes = routes
        self.requested: list[str] = []

    def get(self, url: str, **kwargs: Any) -> httpx.Response:
        self.requested.append(url)
        for key, response in self.routes.items():
            if key in url:
                return response
        return resp(404)


def gz(text: str) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb") as fh:
        fh.write(text.encode())
    return buf.getvalue()


def sitemap_index(deal_indices: list[int]) -> str:
    rows = "".join(
        "<sitemap><loc>https://www.hotukdeals.com/sitemap/"
        f"sitemap-index-deals-{n}.xml.gz</loc></sitemap>"
        for n in deal_indices
    )
    return (
        f'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{rows}</sitemapindex>'
    )


def urlset(urls: list[tuple[str, str | None]]) -> str:
    rows = ""
    for loc, lastmod in urls:
        mod = f"<lastmod>{lastmod}</lastmod>" if lastmod else ""
        rows += f"<url><loc>{loc}</loc>{mod}</url>"
    return f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{rows}</urlset>'


def thread_html(detail: dict[str, Any]) -> str:
    state = json.dumps({"threadDetail": detail})
    return (
        "<html><head><title>deal</title></head><body>"
        f"<script>window.__INITIAL_STATE__ = {state};</script>"
        "</body></html>"
    )


def deal_detail(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "type": "Deal",
        "threadId": "5067128",
        "title": "SILVERCREST Spot Cleaner",
        "price": 18.99,
        "merchant": {"merchantName": "Lidl"},
        "linkHost": "www.lidl.co.uk",
        "temperature": 38.69,
        "isExpired": False,
        "canonicalUrl": "https://www.hotukdeals.com/deals/silvercrest-spot-cleaner-5067128",
    }
    base.update(overrides)
    return base


def recent_lastmod() -> str:
    return datetime.now(UTC).isoformat()

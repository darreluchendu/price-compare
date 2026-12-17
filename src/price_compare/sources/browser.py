"""Headless Chromium renderer — fetch-ladder rung 2 (ADR 0003) for JS-heavy shops.

Raw Playwright rather than the full Crawlee framework: two sites (Currys, Scan), no
queue/proxy/retry needs beyond what httpx adapters already cover. One browser per
process, closed at exit.
"""

from __future__ import annotations

import atexit
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.sync_api import Browser

_PLAYWRIGHT = None
_BROWSER: Browser | None = None


def get_browser() -> Browser:
    global _PLAYWRIGHT, _BROWSER
    if _BROWSER is None:
        from playwright.sync_api import sync_playwright

        _PLAYWRIGHT = sync_playwright().start()
        _BROWSER = _PLAYWRIGHT.chromium.launch(headless=True)
        atexit.register(_shutdown)
    return _BROWSER


def _shutdown() -> None:
    global _PLAYWRIGHT, _BROWSER
    if _BROWSER is not None:
        _BROWSER.close()
        _BROWSER = None
    if _PLAYWRIGHT is not None:
        _PLAYWRIGHT.stop()
        _PLAYWRIGHT = None


def render(
    url: str, timeout_ms: int = 45_000, settle_ms: int = 1_500, wait_for: str | None = None
) -> str:
    """Load a page in headless Chromium and return the settled HTML.

    wait_for: optional CSS selector to await (e.g. the first product link) instead
    of relying on a fixed settle delay; a timeout here is non-fatal — the settled
    HTML is still returned.
    """
    browser = get_browser()
    page = browser.new_page(
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/160.0 Safari/537.36"
        )
    )
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        if wait_for:
            import contextlib

            from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

            with contextlib.suppress(PlaywrightTimeoutError):
                page.wait_for_selector(wait_for, timeout=timeout_ms)
        else:
            page.wait_for_timeout(settle_ms)
        return page.content()
    finally:
        page.close()

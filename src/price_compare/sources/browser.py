"""Headless Chromium renderer — fetch-ladder rung 2 (ADR 0003) for JS-heavy shops.

Raw Playwright rather than the full Crawlee framework: two sites (Currys, Scan), no
queue/proxy/retry needs beyond what httpx adapters already cover. One browser per
process, closed at exit.

This sits on the request path, so every wait is bounded and failures are loud but
fast: launch is time-capped, a dead connection is re-launched once, and a render
that cannot produce HTML in the budget raises promptly — run_query then degrades
the source instead of stalling the request (the unbounded version hung /query for
minutes on 2026-12-18).
"""

from __future__ import annotations

import atexit
import contextlib
import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.sync_api import Browser

_PLAYWRIGHT = None
_BROWSER: Browser | None = None
_LOCK = threading.Lock()
# Sync Playwright connections are NOT thread-safe: run_query fans adapters out
# one-per-thread, and two threads driving the same browser concurrently corrupt
# the protocol ("TargetClosedError: Playwright connection closed", issue #6).
# render() holds this for its whole call so exactly one page is ever driven.
_RENDER_LOCK = threading.Lock()

LAUNCH_TIMEOUT_MS = 20_000
GOTO_TIMEOUT_MS = 12_000
SELECTOR_TIMEOUT_MS = 8_000

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/160.0 Safari/537.36"
)


def _shutdown_locked() -> None:
    global _PLAYWRIGHT, _BROWSER
    if _BROWSER is not None:
        with contextlib.suppress(Exception):  # dead connection — nothing to close cleanly
            _BROWSER.close()
        _BROWSER = None
    if _PLAYWRIGHT is not None:
        with contextlib.suppress(Exception):
            _PLAYWRIGHT.stop()
        _PLAYWRIGHT = None


def get_browser() -> Browser:
    """Return a live browser, relaunching once if the previous connection died."""
    global _BROWSER
    with _LOCK:
        if _BROWSER is not None and _BROWSER.is_connected():
            return _BROWSER
        _shutdown_locked()
        from playwright.sync_api import sync_playwright

        try:
            _PLAYWRIGHT = sync_playwright().start()
            _BROWSER = _PLAYWRIGHT.chromium.launch(headless=True, timeout=LAUNCH_TIMEOUT_MS)
        except Exception:
            _shutdown_locked()
            raise
        atexit.register(_shutdown)
        return _BROWSER


def _shutdown() -> None:
    with _LOCK:
        _shutdown_locked()


def render(url: str, settle_ms: int = 1_500, wait_for: str | None = None) -> str:
    """Load a page in headless Chromium and return the settled HTML.

    wait_for: optional CSS selector to await (e.g. the first product link) instead
    of relying on a fixed settle delay; a selector timeout here is non-fatal — the
    settled HTML is still returned. Navigation itself is hard-capped, so the whole
    call finishes in roughly GOTO_TIMEOUT_MS + SELECTOR_TIMEOUT_MS.
    """
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

    with _RENDER_LOCK:
        browser = get_browser()
        page = browser.new_page(user_agent=_USER_AGENT)
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=GOTO_TIMEOUT_MS)
            if wait_for:
                with contextlib.suppress(PlaywrightTimeoutError):
                    page.wait_for_selector(wait_for, timeout=SELECTOR_TIMEOUT_MS)
            else:
                page.wait_for_timeout(settle_ms)
            return page.content()
        finally:
            with contextlib.suppress(Exception):
                page.close()

"""Renderer deadline + queue-cap bounds (concurrent-query timeout fix).

Stress repro 2026-12-18: three parallel /query runs queued ~30 renders onto the
one worker; the fixed per-call timeout counted queue wait as execution time, so
healthy jobs behind the backlog died as "unavailable: TimeoutError" (currys+scan).
These tests pin the two bounds that fix it: request-deadline inheritance (caller
budget reaches render(); expired jobs are skipped, not rendered) and the queue cap.
"""

from __future__ import annotations

import threading
import time
from typing import Any

import pytest

from price_compare.query import parse_intent, run_query
from price_compare.sources import browser


def test_set_request_deadline_roundtrip() -> None:
    assert browser._request_deadline() is None
    browser.set_request_deadline(123.0)
    assert browser._request_deadline() == 123.0
    browser.set_request_deadline(None)
    assert browser._request_deadline() is None


def test_render_deadline_expired_before_dispatch_fails_fast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(browser, "_render_page", lambda *a, **k: calls.append("x") or "<html/>")
    monkeypatch.setattr(browser, "_ensure_worker", lambda: None)
    browser.set_request_deadline(time.monotonic() - 1.0)
    try:
        with pytest.raises(TimeoutError, match="before dispatch"):
            browser.render("https://example.com/x")
    finally:
        browser.set_request_deadline(None)
    assert calls == []


def test_worker_skips_job_whose_deadline_expired(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def fake_page(url: str, settle_ms: int, wait_for: str | None) -> str:
        calls.append(url)
        time.sleep(0.4)
        return "<html/>"

    monkeypatch.setattr(browser, "_render_page", fake_page)
    # Job 1 (no request deadline — legacy path) occupies the real worker ~0.4 s.
    first = threading.Thread(target=browser.render, args=("https://example.com/1",), daemon=True)
    first.start()
    time.sleep(0.1)
    # Job 2 gets a 50 ms budget: its caller gives up while the worker is busy,
    # and the worker must SKIP it afterwards instead of rendering a dead job.
    browser.set_request_deadline(time.monotonic() + 0.05)
    try:
        with pytest.raises(TimeoutError):
            browser.render("https://example.com/2")
    finally:
        browser.set_request_deadline(None)
    time.sleep(0.6)  # worker finishes job 1, reaches job 2's expired deadline
    first.join(timeout=5)
    assert calls == ["https://example.com/1"]


def test_render_queue_cap_fails_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(browser, "RENDER_MAX_QUEUE", 0)
    monkeypatch.setattr(browser, "_ensure_worker", lambda: None)
    with pytest.raises(RuntimeError, match="busy"):
        browser.render("https://example.com/y")


def test_run_query_publishes_render_deadline_to_adapter_thread() -> None:
    seen: dict[str, Any] = {}

    class _Spy:
        name = "spy"

        def search(self, query: str) -> list[Any]:
            seen["during"] = browser._request_deadline()
            return []

        def offers_for(self, hit: Any) -> list[Any]:
            return []

    run_query([_Spy()], parse_intent("thing"), adapter_budget_s=60.0)
    assert seen.get("during") is not None
    assert seen["during"] > time.monotonic()  # still ~60 s of headroom when read

"""Headless Chromium renderer — fetch-ladder rung 2 (ADR 0003) for JS-heavy shops.

Raw Playwright rather than the full Crawlee framework: two sites (Currys, Scan), no
queue/proxy/retry needs beyond what httpx adapters already cover. One browser per
process, closed at exit.

Thread affinity (issue #6 root cause): Playwright's sync API is greenlet-based and
must be driven from ONE thread. run_query fans adapters out one-per-thread, so a
plain lock around render() is not enough — the browser could be launched by thread
A and then driven by thread B, which corrupts the protocol ("TargetClosedError:
Playwright connection closed"). Instead, every render is dispatched to a single
daemon worker thread that owns the Playwright connection; callers block on a
Future. This serializes rendering AND guarantees affinity.

This sits on the request path, so every wait is bounded and failures are loud but
fast: launch is time-capped, a dead connection is re-launched and the render
retried once inside the worker, and a render that cannot produce HTML in the
budget raises promptly — run_query then degrades the source instead of stalling
the request (the unbounded version hung /query for minutes on 2026-12-18).

Under concurrent queries the queue is the bottleneck, not the page: three
parallel /query runs dispatch ~30 renders onto this one worker, and a fixed
per-call timeout that counts QUEUE WAIT as execution time makes healthy jobs
time out behind the backlog (stress repro 2026-12-18: currys+scan "unavailable:
TimeoutError"). Two bounds fix that without a second browser:
- request deadline: run_query publishes its per-adapter budget via
  set_request_deadline(); render() waits only the remaining time and the worker
  SKIPS jobs whose deadline expired in queue instead of rendering dead pages,
  so the backlog drains at the rate callers still care about;
- queue cap: past RENDER_MAX_QUEUE pending renders a new dispatch fails fast
  ("renderer busy") — honest degradation beats an unbounded backlog.
"""

from __future__ import annotations

import atexit
import contextlib
import queue
import threading
import time
from concurrent.futures import Future
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.sync_api import Browser

_PLAYWRIGHT = None
_BROWSER: Browser | None = None
_LOCK = threading.Lock()

LAUNCH_TIMEOUT_MS = 20_000
GOTO_TIMEOUT_MS = 12_000
SELECTOR_TIMEOUT_MS = 8_000
# Hard ceiling for one dispatched render: navigation + selector waits + launch +
# margin. A worker stuck past this cannot wedge /query forever (issue: hang fix).
RENDER_TOTAL_TIMEOUT_S = (GOTO_TIMEOUT_MS + SELECTOR_TIMEOUT_MS) / 1000 + 10
# Fail-fast bound on pending renders (queue wait is caller-visible latency).
RENDER_MAX_QUEUE = 16

_REQUEST_DEADLINE = threading.local()


def set_request_deadline(deadline: float | None) -> None:
    """Publish a monotonic absolute deadline for renders on THIS thread.

    run_query calls it around each adapter worker so every render dispatched
    from that thread inherits the source's remaining budget (issue: concurrent
    query timeouts). None clears it — pool threads are reused across queries.
    """
    _REQUEST_DEADLINE.deadline = deadline


def _request_deadline() -> float | None:
    return getattr(_REQUEST_DEADLINE, "deadline", None)


def remaining_budget() -> float:
    """Seconds left on this thread's render deadline (total timeout if unset).

    Adapters do heavy per-hit renders; near the end of their budget one more
    render cannot finish. remaining_budget() lets them stop gracefully instead
    of raising into the run's error banner (2026-12-18 allkeyshop degradation).
    """
    deadline = _request_deadline()
    if deadline is None:
        return RENDER_TOTAL_TIMEOUT_S
    return deadline - time.monotonic()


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
    """Return a live browser, relaunching if the previous connection died.

    Must only be called from the renderer worker thread (Playwright affinity).
    """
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
        return _BROWSER


@dataclass
class _RenderJob:
    url: str
    settle_ms: int
    wait_for: str | None
    future: Future[str]
    deadline: float | None = None


_QUEUE: queue.Queue[_RenderJob | None] = queue.Queue()
_WORKER: threading.Thread | None = None
_WORKER_BOOT_LOCK = threading.Lock()


def _render_page(url: str, settle_ms: int, wait_for: str | None) -> str:
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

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


def _render_once(url: str, settle_ms: int, wait_for: str | None) -> str:
    """One render attempt; relaunch + retry ONCE when the connection died mid-flight."""
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

    try:
        return _render_page(url, settle_ms, wait_for)
    except PlaywrightTimeoutError:
        raise  # a slow page is not a dead connection — no relaunch storm
    except PlaywrightError as exc:
        msg = str(exc).lower()
        if "closed" not in msg and "crash" not in msg:
            raise
        _shutdown_locked()  # worker thread owns the connection — safe to tear down
        return _render_page(url, settle_ms, wait_for)


def _worker_main() -> None:
    try:
        while True:
            job = _QUEUE.get()
            if job is None:  # shutdown sentinel
                break
            try:
                if job.deadline is not None and time.monotonic() >= job.deadline:
                    # Caller already gave up — rendering it would burn worker
                    # time the next live job needs. Skip and transport the error.
                    raise TimeoutError("render deadline expired in queue; job skipped")
                job.future.set_result(_render_once(job.url, job.settle_ms, job.wait_for))
            except BaseException as exc:  # transported to the waiting caller
                job.future.set_exception(exc)
    finally:
        with contextlib.suppress(Exception):
            _shutdown_locked()  # on the worker thread — Playwright affinity


def _ensure_worker() -> None:
    global _WORKER
    with _WORKER_BOOT_LOCK:
        if _WORKER is None or not _WORKER.is_alive():
            _WORKER = threading.Thread(target=_worker_main, name="pc-renderer", daemon=True)
            _WORKER.start()


def _shutdown_worker() -> None:
    global _WORKER
    with _WORKER_BOOT_LOCK:
        worker, _WORKER = _WORKER, None
    if worker is not None and worker.is_alive():
        _QUEUE.put(None)
        worker.join(timeout=5)


atexit.register(_shutdown_worker)


def render(url: str, settle_ms: int = 1_500, wait_for: str | None = None) -> str:
    """Load a page in headless Chromium and return the settled HTML.

    Any calling thread may invoke this: the job is dispatched to the dedicated
    renderer worker (Playwright affinity + serialization, issue #6). Bounded by
    RENDER_TOTAL_TIMEOUT_S so a wedged page degrades the source instead of
    hanging /query.

    wait_for: optional CSS selector to await (e.g. the first product link) instead
    of relying on a fixed settle delay; a selector timeout here is non-fatal — the
    settled HTML is still returned. Navigation itself is hard-capped, so the whole
    call finishes in roughly GOTO_TIMEOUT_MS + SELECTOR_TIMEOUT_MS.
    """
    request_deadline = _request_deadline()
    if request_deadline is not None:
        budget = request_deadline - time.monotonic()
        if budget <= 0:
            raise TimeoutError("render deadline exceeded before dispatch")
    else:
        budget = RENDER_TOTAL_TIMEOUT_S
    if _QUEUE.qsize() >= RENDER_MAX_QUEUE:
        raise RuntimeError("renderer busy: render queue saturated")
    _ensure_worker()
    job = _RenderJob(
        url=url,
        settle_ms=settle_ms,
        wait_for=wait_for,
        future=Future(),
        deadline=request_deadline,
    )
    _QUEUE.put(job)
    try:
        return job.future.result(timeout=budget)
    except TimeoutError as exc:
        # A bare future-timeout has an empty message and surfaced as an
        # opaque "unavailable: TimeoutError:" banner (2026-12-18 stress).
        detail = str(exc) or "no HTML within budget"
        raise TimeoutError(
            f"render budget exhausted after {budget:.0f}s ({detail}) — "
            f"source busy or page slow: {url}"
        ) from None

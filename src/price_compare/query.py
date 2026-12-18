"""Open search: free-text query → deterministic intent → ranked cross-source results.

The LLM edge (``llm_edge``) is optional augmentation only — never a hard
dependency, and its output never becomes a price or verdict (ADR 0004/0007).
Per-source failures degrade gracefully and surface as ``QueryOutcome.errors``
instead of killing the whole search.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from .relevance import content_tokens, tokens_overlap
from .sources.base import Adapter, Hit, ParsedOffer


@dataclass(frozen=True)
class Intent:
    """Typed reading of a free-text query (deterministic; no prices invented)."""

    query_text: str
    size_in: float | None = None
    resolution: str | None = None  # "4k" | "qhd" | "fhd"
    panel: str | None = None  # "ips" | "oled" | "qdoled" | "va" | "tn"
    refresh_hz: int | None = None
    max_price_minor: int | None = None


_SIZE_RE = re.compile(r"(\d{2}(?:\.\d)?)\s*(?:inch(?:es)?|in\b|\"|″)", re.I)
_HZ_RE = re.compile(r"(\d{3})\s*hz", re.I)
_PRICE_CAP_RE = re.compile(
    r"(?:under|below|less than|up to|max(?:imum)?|cheaper than)\s*£?\s*"
    r"(\d[\d,]*(?:\.\d{1,2})?)",
    re.I,
)
_RESOLUTION_MAP = {
    "4k": "4k",
    "uhd": "4k",
    "qhd": "qhd",
    "1440p": "qhd",
    "fhd": "fhd",
    "1080p": "fhd",
}
_PANEL_RE = re.compile(r"\b(qdoled|oled|ips|va|tn)\b", re.I)


def parse_intent(text: str) -> Intent:
    """Regex-first parsing; anything not explicitly stated stays None."""
    stripped = text.strip()
    lowered = stripped.lower()
    size_match = _SIZE_RE.search(stripped)
    hz_match = _HZ_RE.search(stripped)
    price_match = _PRICE_CAP_RE.search(stripped)
    panel_match = _PANEL_RE.search(lowered)
    resolution = next(
        (name for key, name in _RESOLUTION_MAP.items() if re.search(rf"\b{key}\b", lowered)),
        None,
    )
    return Intent(
        query_text=stripped,
        size_in=float(size_match.group(1)) if size_match else None,
        resolution=resolution,
        panel=panel_match.group(1).lower() if panel_match else None,
        refresh_hz=int(hz_match.group(1)) if hz_match else None,
        max_price_minor=_to_minor(price_match.group(1)) if price_match else None,
    )


def _to_minor(amount: str) -> int:
    return int(round(float(amount.replace(",", "")) * 100))


@dataclass(frozen=True)
class QueryResult:
    """One ranked offer. ``url`` is where to buy; ``evidence_url`` where the number came from."""

    source: str
    product_name: str
    retailer: str
    price_minor: int | None
    in_stock: bool
    url: str
    evidence_url: str | None = None
    excerpt: str | None = None
    was_price_minor: int | None = None
    platform: str | None = None
    currency: str = "GBP"


@dataclass
class QueryOutcome:
    intent: Intent
    results: list[QueryResult]
    errors: dict[str, str]  # source name → reason it degraded


def _within_budget(intent: Intent, result: QueryResult) -> bool:
    cap = intent.max_price_minor
    if cap is None or result.price_minor is None:
        return True
    return result.price_minor <= cap


def run_query(
    adapters: Sequence[Adapter],
    intent: Intent,
    *,
    per_source: int = 5,
    max_results: int = 50,
    adapter_budget_s: float = 60.0,
    reranker: Callable[[str, Sequence[str]], Sequence[int] | None] | None = None,
) -> QueryOutcome:
    """Search every adapter, keep offers within the stated cap, rank cheap-and-in-stock first.

    Adapters fan out one-per-thread (they are I/O bound; browser renders are
    serialised by the dedicated renderer worker). Workers merge in adapter order, so output stays
    deterministic regardless of completion order, and one slow source can no longer
    stall the rest. A worker stops parsing further hits once ``adapter_budget_s``
    expires and reports the source as incomplete.
    """
    results: list[QueryResult] = []
    errors: dict[str, str] = {}
    seen: set[tuple[str, str]] = set()

    def work(adapter: Adapter) -> tuple[list[tuple[Hit, ParsedOffer]], str | None]:
        # One budget for search + every offers_for render on this thread: the
        # renderer worker inherits it (set_request_deadline) so queued renders
        # that outlive the source's slot are skipped instead of timing out
        # healthy callers behind the backlog (issue: concurrent query timeouts).
        deadline = time.monotonic() + adapter_budget_s
        from .sources import browser as _renderer

        _renderer.set_request_deadline(deadline)
        try:
            found = adapter.search(intent.query_text)
            # Deterministic relevance gate (issue #5): never spend offer-fetch
            # budget on products that share no content word with the query —
            # pricespy's category dumps used to return whole listings as hits.
            # An all-stopword query has no tokens: gate is then a no-op.
            query_tokens = content_tokens(intent.query_text)
            hits = [
                h
                for h in found
                if not query_tokens or tokens_overlap(intent.query_text, h.product_name)
            ]
            # Rank by overlap BEFORE truncating to per_source: scan's raw
            # search order used to lead with signage panels and accessory junk,
            # so the budget went to merely-related hits instead of the product.
            if query_tokens:
                hits.sort(key=lambda h: -len(query_tokens & content_tokens(h.product_name)))
            hits = hits[:per_source]
        except Exception as exc:  # scraping is untrusted input; degrade per source
            _renderer.set_request_deadline(None)
            return [], f"unavailable: {type(exc).__name__}: {exc}"

        parsed: list[tuple[Hit, ParsedOffer]] = []
        error: str | None = None
        for hit in hits:
            if parsed and time.monotonic() >= deadline:
                error = error or f"incomplete: per-source budget {adapter_budget_s:.0f}s exceeded"
                break
            try:
                for offer in adapter.offers_for(hit):
                    parsed.append((hit, offer))
            except Exception as exc:
                error = error or f"hit failed: {type(exc).__name__}: {exc}"
                continue
        # One row per product: a marketplace-style source (PriceSpy) lists every
        # seller's offer for the same product page — collapse them to the best
        # (in-stock first, then cheapest) instead of flooding the result list.
        best_per_product: dict[str, tuple[Hit, ParsedOffer]] = {}
        for hit, offer in parsed:
            key = f"{adapter.name}|{hit.url}"
            current = best_per_product.get(key)
            if current is None or (offer.in_stock, -offer.price_minor) > (
                current[1].in_stock,
                -current[1].price_minor,
            ):
                best_per_product[key] = (hit, offer)
        _renderer.set_request_deadline(None)  # every work() re-sets its own; clear for reuse
        return list(best_per_product.values()), error

    with ThreadPoolExecutor(max_workers=max(len(adapters), 1)) as pool:
        futures = [(adapter, pool.submit(work, adapter)) for adapter in adapters]
        for adapter, future in futures:
            pairs, error = future.result()
            if error is not None:
                errors[adapter.name] = error
            for hit, offer in pairs:
                key = (adapter.name, offer.url)
                if key in seen:
                    continue
                seen.add(key)
                results.append(
                    QueryResult(
                        source=adapter.name,
                        product_name=hit.product_name,
                        retailer=offer.retailer or hit.product_name,
                        price_minor=offer.price_minor,
                        in_stock=offer.in_stock,
                        url=offer.url,
                        evidence_url=offer.evidence_url or offer.url,
                        excerpt=offer.payload_excerpt,
                        was_price_minor=offer.was_price_minor,
                        platform=offer.platform,
                        currency=offer.currency,
                    )
                )

    # Budget cap first, then the optional LLM relevance rerank (issue #5,
    # ADR 0004: selection/ordering only — never prices or verdicts). The
    # reranker returns indices to keep, best match first; None = endpoint
    # unavailable → merge order stands. Final sort keeps relevance primary
    # (user decision), then in-stock, then price — stable within each class.
    # A £0 listing on a price-comparison site is app-store or placeholder noise;
    # drop it unless the query itself asks for free software.
    wants_free = "free" in content_tokens(intent.query_text)
    within: list[tuple[int, QueryResult]] = [
        (i, r)
        for i, r in enumerate(results)
        if _within_budget(intent, r) and not (r.price_minor == 0 and not wants_free)
    ]
    rank: dict[int, int] = {}
    if reranker is not None and within:
        names = [
            f"{r.product_name}"
            + (f" — sold by {r.retailer}" if r.retailer else "")
            + (f" [{r.platform}]" if r.platform else "")
            for _, r in within
        ]
        order = reranker(intent.query_text, names)
        if order is not None:
            for pos, within_pos in enumerate(order):
                if 0 <= within_pos < len(within):
                    rank[within[within_pos][0]] = pos
            within = [(i, r) for i, r in within if i in rank]
    within.sort(
        key=lambda pair: (
            rank.get(pair[0], len(rank) + pair[0]),
            not pair[1].in_stock,
            pair[1].price_minor is None,
            pair[1].price_minor or 0,
        )
    )
    return QueryOutcome(intent=intent, results=[r for _, r in within[:max_results]], errors=errors)

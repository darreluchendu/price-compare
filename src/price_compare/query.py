"""Open search: free-text query → deterministic intent → ranked cross-source results.

The LLM edge (``llm_edge``) is optional augmentation only — never a hard
dependency, and its output never becomes a price or verdict (ADR 0004/0007).
Per-source failures degrade gracefully and surface as ``QueryOutcome.errors``
instead of killing the whole search.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from .sources.base import Adapter
from .sources.budget import BudgetExceeded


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
    max_results: int = 20,
) -> QueryOutcome:
    """Search every adapter, keep offers within the stated cap, rank cheap-and-in-stock first."""
    results: list[QueryResult] = []
    errors: dict[str, str] = {}
    seen: set[tuple[str, str]] = set()

    for adapter in adapters:
        try:
            hits = adapter.search(intent.query_text)[:per_source]
        except BudgetExceeded as exc:
            errors[adapter.name] = str(exc)
            continue
        except Exception as exc:  # scraping is untrusted input; degrade per source
            errors[adapter.name] = f"unavailable: {type(exc).__name__}: {exc}"
            continue

        for hit in hits:
            try:
                parsed = adapter.offers_for(hit)
            except BudgetExceeded as exc:
                errors.setdefault(adapter.name, str(exc))
                break
            except Exception as exc:
                errors.setdefault(adapter.name, f"hit failed: {type(exc).__name__}: {exc}")
                continue
            for offer in parsed:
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
                    )
                )

    kept = [r for r in results if _within_budget(intent, r)]
    kept.sort(key=lambda r: (not r.in_stock, r.price_minor is None, r.price_minor or 0))
    return QueryOutcome(intent=intent, results=kept[:max_results], errors=errors)

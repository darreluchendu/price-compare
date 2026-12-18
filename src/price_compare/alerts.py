"""Guarded Discord alerts (ADR 0002/0007): verifiers + pre-fire re-check before any transport write.

Exactly-once: an alert fires only when no active (unexpired) alert exists for the
watchlist item and none fired within the cooldown window. Send failure persists a
'failed' row which does NOT consume the cooldown, so the next poll retries.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Protocol, cast

import httpx
from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from .category_config import AlertRules
from .landed_cost import LandedCost
from .models import Alert, Evidence, Offer, PriceHistory, WatchlistItem
from .verifier import (
    LandedCostVerifier,
    OfferLike,
    PriceConsistencyVerifier,
    PricePoint,
    Violation,
)


class AlertError(RuntimeError):
    """Transport-level failure delivering an alert."""


class AlertTransport(Protocol):
    def send(self, content: str) -> None: ...


class HttpxWebhookTransport:
    """Posts a Discord webhook message ({"content": ...})."""

    def __init__(self, webhook_url: str, client: httpx.Client | None = None) -> None:
        self._webhook_url = webhook_url
        self._client = client or httpx.Client(timeout=10.0)

    def send(self, content: str) -> None:
        resp = self._client.post(self._webhook_url, json={"content": content})
        if resp.status_code >= 300:
            raise AlertError(f"webhook responded {resp.status_code}")


class InMemoryTransport:
    """Test transport: captures messages instead of sending them."""

    def __init__(self) -> None:
        self.messages: list[str] = []

    def send(self, content: str) -> None:
        self.messages.append(content)


@dataclass(frozen=True)
class AlertOutcome:
    status: str  # fired | suppressed | failed | not_triggered
    reason: str | None = None
    alert: Alert | None = None
    violations: tuple[Violation, ...] = field(default_factory=tuple)


def _cheapest_in_stock(session: Session, variant_id: int) -> Offer | None:
    return session.scalar(
        select(Offer)
        .where(Offer.variant_id == variant_id, Offer.in_stock.is_(True))
        .order_by(Offer.price_minor.asc())
        .limit(1)
    )


def _history_points(session: Session, variant_id: int) -> list[PricePoint]:
    rows = session.scalars(
        select(PriceHistory.price_minor).where(PriceHistory.variant_id == variant_id)
    ).all()
    return [PricePoint(price_minor=p) for p in rows]


def evaluate_and_fire(
    session: Session,
    item: WatchlistItem,
    *,
    config: AlertRules,
    transport: AlertTransport,
    now: datetime,
    prefetch: Callable[[], int | None] | None = None,
    landed: LandedCost | None = None,
    consistency_tolerance: float = 0.25,
) -> AlertOutcome:
    """Run the full guarded pipeline for one watchlist item; fire at most once."""
    # Exactly-once guards first (cheap DB reads before any work).
    active = session.scalar(
        select(Alert)
        .where(
            Alert.watchlist_item_id == item.id,
            Alert.status == "fired",
            Alert.expires_at > now,
        )
        .limit(1)
    )
    if active is not None:
        return AlertOutcome(status="suppressed", reason="alert already active")
    cooldown_cutoff = now - timedelta(hours=config.cooldown_hours)
    # Cooldown counts past fires even after expiry rewrote their status; 'failed'
    # stays retryable and is deliberately excluded.
    recent = session.scalar(
        select(Alert.id)
        .where(
            Alert.watchlist_item_id == item.id,
            Alert.status.in_(["fired", "expired"]),
            Alert.fired_at >= cooldown_cutoff,
        )
        .limit(1)
    )
    if recent is not None:
        return AlertOutcome(status="suppressed", reason="cooldown")
    if item.target_price_minor is None:
        return AlertOutcome(status="not_triggered", reason="no target price set")

    offer = _cheapest_in_stock(session, item.variant_id)
    if offer is None:
        return AlertOutcome(status="not_triggered", reason="no in-stock offer")
    if offer.price_minor > item.target_price_minor:
        return AlertOutcome(status="not_triggered", reason="above target price")

    # Pre-fire re-check: current price straight from the source, fail closed.
    if prefetch is not None:
        current = prefetch()
        if current is None:
            return AlertOutcome(status="suppressed", reason="re-check unavailable")
        if current > item.target_price_minor:
            return AlertOutcome(status="suppressed", reason="deal gone on re-check")

    history = _history_points(session, item.variant_id)
    violations = PriceConsistencyVerifier(
        [OfferLike(source=offer.source, url=offer.url, price_minor=offer.price_minor)],
        history,
        tolerance=consistency_tolerance,
    ).check()
    if landed is not None:
        violations.extend(
            LandedCostVerifier(landed, claimed_total_minor=landed.total_minor).check()
        )
    if violations:
        return AlertOutcome(
            status="suppressed", reason="verifier violations", violations=tuple(violations)
        )

    # Discount guardrail: only fires when history-backed savings clear the bar.
    # Runs BEFORE any rows are added — a suppressed return leaves the session clean
    # (jobs commit only on fired/failed; dirty rows would leak into a later commit).
    if history:
        highest = max(p.price_minor for p in history)
        if highest > 0:
            discount_pct = (highest - offer.price_minor) / highest * 100
            if discount_pct < config.min_discount_pct_vs_history:
                return AlertOutcome(
                    status="suppressed", reason="discount below guardrail"
                )

    # Acceptance: a computed landed cost is stored as its own evidence row.
    if landed is not None:
        lc_payload = landed.evidence
        session.add(
            Evidence(
                source="system",
                url=offer.url,
                kind="landed_cost",
                fetched_at=now,
                payload_hash=hashlib.sha256(
                    json.dumps(lc_payload, sort_keys=True, default=str).encode()
                ).hexdigest(),
                payload_excerpt=str(lc_payload["summary"]),
            )
        )

    evidence = Evidence(
        source=offer.source,
        url=offer.url,
        kind="alert_fired",
        fetched_at=now,
        payload_hash=hashlib.sha256(
            f"{item.id}|{offer.id}|{offer.price_minor}|{item.target_price_minor}|{now.isoformat()}"
            .encode()
        ).hexdigest(),
        payload_excerpt=(
            f"alert fired: {offer.retailer} {offer.price_minor} <= target "
            f"{item.target_price_minor}"
        ),
    )
    session.add(evidence)
    session.flush()
    alert = Alert(
        watchlist_item_id=item.id,
        kind="price_drop",
        status="fired",
        fired_at=now,
        expires_at=now + timedelta(hours=config.default_expiry_hours),
        evidence_id=evidence.id,
    )
    session.add(alert)
    session.flush()

    content = (
        f"**Deal: {offer.retailer} — £{offer.price_minor / 100:,.2f}** "
        f"(target ≤ £{item.target_price_minor / 100:,.2f})\n"
        f"{offer.url}\n"
        f"Evidence: {evidence.payload_excerpt}\n"
        f"Expires {alert.expires_at:%Y-%m-%d %H:%M} UTC"
    )
    try:
        transport.send(content)
    except Exception as exc:  # noqa: BLE001 — transport failure must not lose the row
        alert.status = "failed"
        session.flush()
        return AlertOutcome(status="failed", reason=str(exc), alert=alert)
    return AlertOutcome(status="fired", alert=alert)


def expire_stale(session: Session, now: datetime) -> int:
    """Mark fired alerts past their expiry as expired; returns the row count."""
    result = cast(
        "CursorResult[Any]",
        session.execute(
            update(Alert)
            .where(Alert.status == "fired", Alert.expires_at < now)
            .values(status="expired")
        ),
    )
    return result.rowcount or 0
"""Persistence for adapter output: every offer gets an evidence row (ADR 0002)."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from ..models import Evidence, Offer, PriceHistory, Variant
from .base import ParsedOffer


def _payload_hash(offer: ParsedOffer) -> str:
    blob = "|".join(
        [
            offer.source,
            offer.retailer,
            offer.url,
            str(offer.price_minor),
            offer.currency,
            str(offer.in_stock),
        ]
    )
    return hashlib.sha256(blob.encode()).hexdigest()


def store_offers(session: Session, variant: Variant, parsed: list[ParsedOffer]) -> list[Offer]:
    """Write offers + evidence rows + a price_history point for one variant."""
    stored: list[Offer] = []
    for offer in parsed:
        evidence = Evidence(
            source=offer.source,
            url=offer.evidence_url or offer.url,
            kind="offer_price",
            fetched_at=datetime.now(UTC),
            payload_hash=_payload_hash(offer),
            payload_excerpt=offer.payload_excerpt,
        )
        session.add(evidence)
        session.flush()
        row = Offer(
            variant_id=variant.id,
            source=offer.source,
            retailer=offer.retailer,
            url=offer.url,
            price_minor=offer.price_minor,
            currency=offer.currency,
            in_stock=offer.in_stock,
            evidence_id=evidence.id,
        )
        session.add(row)
        session.flush()
        session.add(
            PriceHistory(
                variant_id=variant.id,
                offer_id=row.id,
                source=offer.source,
                price_minor=offer.price_minor,
                currency=offer.currency,
            )
        )
        stored.append(row)
    return stored

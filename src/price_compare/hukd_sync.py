"""HUKD → watchlist sync: match recent deals, gate fake discounts, store with evidence.

Matched deals become ordinary :class:`Offer` rows, so the alert and digest pipelines
(ADR 0002/0006) pick them up with all existing guardrails. A deal whose "was" price
contradicts stored history is rejected by :class:`DiscountClaimVerifier` before it is
stored; a claim with no history at all still stores (it carries its own evidence row)
but stays unverified for display until history exists.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from .matching import match_candidate
from .models import Offer, PriceHistory, Product, Variant, WatchlistItem
from .sources.base import Hit, ParsedOffer
from .sources.hukd import DealFacts, HukdAdapter
from .sources.store import store_offers
from .verifier import DiscountClaim, DiscountClaimVerifier, PricePoint


@dataclass(frozen=True)
class RejectedDeal:
    url: str
    kinds: tuple[str, ...]


@dataclass
class SyncReport:
    deals_seen: int = 0
    stored: int = 0
    skipped_duplicate: int = 0
    unmatched: int = 0
    rejected: list[RejectedDeal] = field(default_factory=list)


log = logging.getLogger(__name__)


def _claimed_discount_pct(was_minor: int, now_minor: int) -> float:
    if was_minor <= now_minor:
        return 0.0
    return (was_minor - now_minor) / was_minor * 100.0


def _best_match(
    session: Session, deal: DealFacts
) -> tuple[float, WatchlistItem, Variant, Product] | None:
    rows = session.execute(
        select(WatchlistItem, Variant, Product)
        .join(Variant, WatchlistItem.variant_id == Variant.id)
        .join(Product, Variant.product_id == Product.id)
        .where(WatchlistItem.active.is_(True))
    ).all()
    best: tuple[float, WatchlistItem, Variant, Product] | None = None
    for item, variant, product in rows:
        result = match_candidate(
            deal.title,
            target_gtin=product.gtin,
            target_mpn=product.mpn,
            target_text=f"{product.name} {variant.label}",
        )
        if result is not None and (best is None or result.score > best[0]):
            best = (result.score, item, variant, product)
    return best


def _is_duplicate(session: Session, offer: ParsedOffer) -> bool:
    existing = session.scalar(
        select(Offer.id)
        .where(
            Offer.source == offer.source,
            Offer.url == offer.url,
            Offer.price_minor == offer.price_minor,
        )
        .limit(1)
    )
    return existing is not None


def sync_hukd_deals(
    session: Session, adapter: HukdAdapter, *, limit: int | None = None
) -> SyncReport:
    """Fetch recent deals, match against the active watchlist, store what passes.

    Commits on completion (unit of work: evidence rows + call-budget counters).
    """
    report = SyncReport()
    deals = adapter.recent_deals(limit)
    report.deals_seen = len(deals)
    for deal in deals:
        try:
            stored = _sync_one_deal(session, adapter, deal, report)
        except Exception as exc:  # noqa: BLE001 — one bad deal must not sink the run
            log.warning("hukd deal %s skipped: %s: %s", deal.url, type(exc).__name__, exc)
            report.rejected.append(RejectedDeal(url=deal.url, kinds=("error",)))
            continue
        if stored:
            report.stored += 1
    session.commit()  # always commit: persists per-source budget counters too
    return report


def _sync_one_deal(
    session: Session, adapter: HukdAdapter, deal: DealFacts, report: SyncReport
) -> bool:
    """Match + guard + store one deal; returns True when an offer was stored."""
    best = _best_match(session, deal)
    if best is None:
        report.unmatched += 1
        return False
    _score, _item, variant, _product = best
    hits = [
        Hit(
            source=adapter.name,
            product_name=deal.title,
            url=deal.url,
            price_minor=deal.price_minor,
            ref=deal.thread_id,
        )
    ]
    offers = adapter.offers_for(hits[0])
    if not offers:
        return False
    offer = offers[0]
    if offer.was_price_minor is not None:
        history = [
            PricePoint(price_minor=point)
            for (point,) in session.execute(
                select(PriceHistory.price_minor).where(
                    PriceHistory.variant_id == variant.id
                )
            ).all()
        ]
        violations = DiscountClaimVerifier(
            DiscountClaim(
                source=offer.source,
                url=offer.url,
                current_price_minor=offer.price_minor,
                claimed_was_minor=offer.was_price_minor,
                claimed_discount_pct=_claimed_discount_pct(
                    offer.was_price_minor, offer.price_minor
                ),
            ),
            history,
        ).check()
        blocking = [v for v in violations if v.kind == "discount_was_inflated"]
        if blocking:
            report.rejected.append(
                RejectedDeal(url=offer.url, kinds=tuple(v.kind for v in violations))
            )
            return False
    if _is_duplicate(session, offer):
        report.skipped_duplicate += 1
        return False
    store_offers(session, variant, [offer])
    return True

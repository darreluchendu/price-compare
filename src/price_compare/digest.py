"""Daily digest rendered from stored rows only — never from a live network call."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Offer, PriceHistory, Product, Variant, WatchlistItem


@dataclass(frozen=True)
class WatchlistMove:
    product_name: str
    variant_label: str
    yesterday_minor: int | None
    today_minor: int | None
    currency: str = "GBP"

    @property
    def delta_minor(self) -> int | None:
        if self.yesterday_minor is None or self.today_minor is None:
            return None
        return self.today_minor - self.yesterday_minor


@dataclass(frozen=True)
class UnderBudgetCandidate:
    product_name: str
    variant_label: str
    price_minor: int
    target_minor: int
    url: str
    currency: str = "GBP"


@dataclass(frozen=True)
class Digest:
    day: date
    moves: list[WatchlistMove]
    under_budget: list[UnderBudgetCandidate]


def _gbp(minor: int, currency: str = "GBP") -> str:
    symbol = {"GBP": "£", "EUR": "€", "USD": "$"}.get(currency.upper(), currency.upper() + " ")
    return f"{symbol}{minor / 100:,.2f}"


def build_digest(session: Session, *, day: date) -> Digest:
    """Watchlist moves (history yesterday-vs-today) + best under-budget candidates."""
    day_start = datetime.combine(day, time.min, tzinfo=UTC)
    next_day_start = datetime.combine(date.fromordinal(day.toordinal() + 1), time.min, tzinfo=UTC)

    moves: list[WatchlistMove] = []
    under_budget: list[UnderBudgetCandidate] = []
    rows = session.execute(
        select(WatchlistItem, Variant, Product)
        .join(Variant, WatchlistItem.variant_id == Variant.id)
        .join(Product, Variant.product_id == Product.id)
        .where(WatchlistItem.active.is_(True))
    ).all()

    for item, variant, product in rows:
        yesterday = session.scalar(
            select(PriceHistory)
            .where(
                PriceHistory.variant_id == variant.id,
                PriceHistory.captured_at < day_start,
            )
            .order_by(PriceHistory.captured_at.desc())
            .limit(1)
        )
        today = session.scalar(
            select(PriceHistory)
            .where(
                PriceHistory.variant_id == variant.id,
                PriceHistory.captured_at >= day_start,
                PriceHistory.captured_at < next_day_start,
            )
            .order_by(PriceHistory.captured_at.desc())
            .limit(1)
        )
        ref = today if today is not None else yesterday
        moves.append(
            WatchlistMove(
                product_name=product.name,
                variant_label=variant.label,
                yesterday_minor=yesterday.price_minor if yesterday is not None else None,
                today_minor=today.price_minor if today is not None else None,
                currency=ref.currency if ref is not None else "GBP",
            )
        )
        if item.target_price_minor is None:
            continue
        best = session.execute(
            select(Offer)
            .where(Offer.variant_id == variant.id, Offer.in_stock.is_(True))
            .order_by(Offer.price_minor.asc())
            .limit(1)
        ).scalar_one_or_none()
        if best is not None and best.price_minor <= item.target_price_minor:
            under_budget.append(
                UnderBudgetCandidate(
                    product_name=product.name,
                    variant_label=variant.label,
                    price_minor=best.price_minor,
                    target_minor=item.target_price_minor,
                    url=best.url,
                    currency=best.currency,
                )
            )

    return Digest(day=day, moves=moves, under_budget=under_budget)


def render_digest(digest: Digest) -> str:
    lines = [f"# Daily digest {digest.day.isoformat()}", ""]
    lines.append("## Watchlist moves")
    moved = False
    for move in digest.moves:
        yesterday, today = move.yesterday_minor, move.today_minor
        if yesterday is None and today is None:
            continue
        moved = True
        if yesterday is None or today is None:
            lines.append(f"- {move.product_name} ({move.variant_label}): no data both days")
            continue
        delta = today - yesterday
        if delta == 0:
            lines.append(
                f"- {move.product_name} ({move.variant_label}): "
                f"unchanged at {_gbp(today, move.currency)}"
            )
        else:
            arrow = "down" if delta < 0 else "up"
            lines.append(
                f"- {move.product_name} ({move.variant_label}): "
                f"{_gbp(yesterday, move.currency)} → {_gbp(today, move.currency)} "
                f"({arrow} {_gbp(abs(delta), move.currency)})"
            )
    if not moved:
        lines.append("- Nothing moved.")
    lines.append("")
    lines.append("## Best under budget")
    if digest.under_budget:
        for cand in digest.under_budget:
            lines.append(
                f"- {cand.product_name} ({cand.variant_label}): "
                f"{_gbp(cand.price_minor, cand.currency)} ≤ target "
                f"{_gbp(cand.target_minor)} — {cand.url}"
            )
    else:
        lines.append("- None right now.")
    return "\n".join(lines)

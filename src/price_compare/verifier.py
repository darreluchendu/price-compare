"""Verifier boundary (ADR 0002 / hard rule: verifier checks numbers before render).

First real check: offer prices must not wildly contradict a variant's stored price history.
The LLM may propose; only the verifier's verdict reaches the user.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Protocol

from .landed_cost import LandedCost, landed_cost


@dataclass(frozen=True)
class Violation:
    kind: str
    detail: str


@dataclass(frozen=True)
class PricePoint:
    price_minor: int


@dataclass(frozen=True)
class OfferLike:
    source: str
    url: str
    price_minor: int


class Verifier(Protocol):
    def check(self) -> list[Violation]: ...


class PriceConsistencyVerifier:
    """Flags offers deviating more than `tolerance` from the median of recent history."""

    def __init__(
        self,
        offers: list[OfferLike],
        history: list[PricePoint],
        tolerance: float = 0.5,
    ) -> None:
        self.offers = offers
        self.history = history
        self.tolerance = tolerance

    def check(self) -> list[Violation]:
        if not self.history:
            return []
        med = median(p.price_minor for p in self.history)
        violations: list[Violation] = []
        for offer in self.offers:
            if med <= 0:
                continue
            deviation = abs(offer.price_minor - med) / med
            if deviation > self.tolerance:
                violations.append(
                    Violation(
                        kind="price_inconsistent_with_history",
                        detail=(
                            f"{offer.source} {offer.url}: price {offer.price_minor} "
                            f"deviates {deviation:.0%} from history median {med}"
                        ),
                    )
                )
        return violations


@dataclass(frozen=True)
class DiscountClaim:
    """A rendered claim: "was £X, now Y% off"."""

    source: str
    url: str
    current_price_minor: int
    claimed_was_minor: int
    claimed_discount_pct: float


class DiscountClaimVerifier:
    """Rejects discount claims not backed by stored price history (ADR 0002).

    Two checks: the "was" price must not exceed the highest stored price (no
    inflated was-prices), and the stated percentage must match the arithmetic.
    """

    def __init__(
        self, claim: DiscountClaim, history: list[PricePoint], tolerance_pct: float = 1.0
    ) -> None:
        self.claim = claim
        self.history = history
        self.tolerance_pct = tolerance_pct

    def check(self) -> list[Violation]:
        violations: list[Violation] = []
        if not self.history:
            return [
                Violation(
                    kind="discount_claim_unverified",
                    detail=f"{self.claim.source} {self.claim.url}: no history to back claim",
                )
            ]
        highest = max(p.price_minor for p in self.history)
        if self.claim.claimed_was_minor > highest * (1 + self.tolerance_pct / 100):
            violations.append(
                Violation(
                    kind="discount_was_inflated",
                    detail=(
                        f"{self.claim.source} {self.claim.url}: claimed was-price "
                        f"{self.claim.claimed_was_minor} exceeds history high {highest}"
                    ),
                )
            )
        if self.claim.claimed_was_minor > 0:
            actual_pct = (
                (self.claim.claimed_was_minor - self.claim.current_price_minor)
                / self.claim.claimed_was_minor
                * 100
            )
            if abs(actual_pct - self.claim.claimed_discount_pct) > self.tolerance_pct:
                violations.append(
                    Violation(
                        kind="discount_pct_mismatch",
                        detail=(
                            f"{self.claim.source} {self.claim.url}: claimed "
                            f"{self.claim.claimed_discount_pct:.1f}% off but arithmetic "
                            f"gives {actual_pct:.1f}%"
                        ),
                    )
                )
        return violations


class LandedCostVerifier:
    """Recomputes landed-cost maths from stored inputs; flags any mismatch."""

    def __init__(
        self,
        stored: LandedCost,
        claimed_total_minor: int,
        claimed_import_vat_minor: int | None = None,
    ) -> None:
        self.stored = stored
        self.claimed_total_minor = claimed_total_minor
        self.claimed_import_vat_minor = claimed_import_vat_minor

    def check(self) -> list[Violation]:
        s = self.stored
        recomputed = landed_cost(
            s.goods_minor,
            shipping_minor=s.shipping_minor,
            insurance_minor=s.insurance_minor,
            import_vat_rate=s.import_vat_rate,
            duty_rate=s.duty_rate,
            vat_threshold_minor=s.vat_threshold_minor,
        )
        violations: list[Violation] = []
        if recomputed.total_minor != self.claimed_total_minor:
            violations.append(
                Violation(
                    kind="landed_cost_total_mismatch",
                    detail=(
                        f"claimed total {self.claimed_total_minor} != recomputed "
                        f"{recomputed.total_minor}"
                    ),
                )
            )
        if (
            self.claimed_import_vat_minor is not None
            and recomputed.import_vat_minor != self.claimed_import_vat_minor
        ):
            violations.append(
                Violation(
                    kind="landed_cost_vat_mismatch",
                    detail=(
                        f"claimed VAT {self.claimed_import_vat_minor} != recomputed "
                        f"{recomputed.import_vat_minor}"
                    ),
                )
            )
        return violations

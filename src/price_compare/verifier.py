"""Verifier boundary (ADR 0002 / hard rule: verifier checks numbers before render).

First real check: offer prices must not wildly contradict a variant's stored price history.
The LLM may propose; only the verifier's verdict reaches the user.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Protocol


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

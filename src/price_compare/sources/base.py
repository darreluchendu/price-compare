"""Adapter contract: every source implements search + offers_for and returns normalised rows.

Normalisation rules (ADR 0002/0006): prices are fetched facts in minor units; excerpts are
short link/fact/score strings — never copied review or comment text.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Hit:
    """A search result pointing at one product (possibly a variant family)."""

    source: str
    product_name: str
    url: str
    gtin: str | None = None
    mpn: str | None = None
    price_minor: int | None = None
    currency: str = "GBP"
    ref: str | None = None  # source-native product id (e.g. idealo productRef)


@dataclass(frozen=True)
class ParsedOffer:
    """One retailer offer, normalised. evidence_url is the page the payload came from."""

    source: str
    retailer: str
    url: str
    price_minor: int
    currency: str = "GBP"
    in_stock: bool = True
    evidence_url: str | None = None
    payload_excerpt: str | None = None
    # "Was" price when the source states one (e.g. HUKD deal titles); feeds
    # DiscountClaimVerifier for fake-discount detection. None = no claim made.
    was_price_minor: int | None = None
    # Platform labels as stated by the source (e.g. "Windows / Xbox One");
    # surfaced as a UI chip. None when the source does not state one.
    platform: str | None = None


class Adapter(Protocol):
    name: str

    def search(self, query: str) -> list[Hit]: ...

    def offers_for(self, hit: Hit) -> list[ParsedOffer]: ...

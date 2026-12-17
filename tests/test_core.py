from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from price_compare.models import (
    Alert,
    Evidence,
    Offer,
    PriceHistory,
    Product,
    Variant,
    WatchlistItem,
)
from price_compare.verifier import OfferLike, PriceConsistencyVerifier, PricePoint


def _chain(session: Session) -> tuple[Product, Variant, Offer]:
    ev = Evidence(
        source="idealo",
        url="https://example.com/offer/1",
        kind="offer_price",
        payload_hash="a" * 64,
        fetched_at=datetime.now(UTC),
    )
    session.add(ev)
    product = Product(category="monitors", name="Test 27in 4K", gtin="1234567890123", mpn="TEST-1")
    variant = Variant(product=product, label='27" 144Hz IPS')
    session.add_all([product, variant])
    session.flush()
    offer = Offer(
        variant_id=variant.id,
        source="idealo",
        retailer="TestRetail",
        url="https://example.com/offer/1",
        price_minor=39999,
        currency="GBP",
        evidence_id=ev.id,
    )
    session.add(offer)
    session.flush()
    history = PriceHistory(
        variant_id=variant.id,
        offer_id=offer.id,
        source="idealo",
        price_minor=39999,
        captured_at=datetime.now(UTC),
    )
    watch = WatchlistItem(variant_id=variant.id, target_price_minor=35000)
    session.add_all([history, watch])
    session.flush()
    alert = Alert(watchlist_item_id=watch.id, kind="price_drop", evidence_id=ev.id)
    session.add(alert)
    session.commit()
    return product, variant, offer


def test_schema_roundtrip_in_memory(sqlite_engine: Engine) -> None:
    from price_compare.models import Base

    Base.metadata.create_all(sqlite_engine)
    with Session(sqlite_engine) as session:
        product, variant, offer = _chain(session)
        loaded = session.get(Product, product.id)
        assert loaded is not None
        assert loaded.variants[0].label == '27" 144Hz IPS'
        assert loaded.variants[0].offers[0].price_minor == 39999
        assert loaded.variants[0].offers[0].evidence.url == "https://example.com/offer/1"
        assert loaded.variants[0].price_history[0].price_minor == 39999
        assert loaded.variants[0].watchlist_items[0].alerts[0].kind == "price_drop"


def test_offer_without_evidence_rejected(sqlite_engine: Engine) -> None:
    """ADR 0002 structural guarantee: an offer row cannot exist without an evidence row."""
    from sqlalchemy.exc import IntegrityError

    from price_compare.models import Base, Offer, Product, Variant

    Base.metadata.create_all(sqlite_engine)
    with Session(sqlite_engine) as session:
        product = Product(category="monitors", name="No Evidence")
        variant = Variant(product=product, label="x")
        session.add_all([product, variant])
        session.flush()
        session.add(
            Offer(
                variant_id=variant.id,
                source="s",
                retailer="r",
                url="u",
                price_minor=100,
                evidence_id=None,
            )
        )
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
        else:
            raise AssertionError("offer without evidence_id must violate NOT NULL")


def test_verifier_flags_tampered_price() -> None:
    offers = [OfferLike(source="test", url="u", price_minor=1000)]
    history = [PricePoint(price_minor=50000), PricePoint(price_minor=50000)]
    violations = PriceConsistencyVerifier(offers, history).check()
    assert len(violations) == 1
    assert violations[0].kind == "price_inconsistent_with_history"


def test_verifier_passes_consistent_prices() -> None:
    offers = [OfferLike(source="test", url="u", price_minor=50500)]
    history = [PricePoint(price_minor=50000), PricePoint(price_minor=50000)]
    assert PriceConsistencyVerifier(offers, history).check() == []

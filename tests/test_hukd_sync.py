"""HUKD sync tests: matching into the watchlist, fake-discount gate, evidence rows."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from hukd_helpers import (
    ROBOTS_PERMISSIVE,
    FakeClient,
    deal_detail,
    gz,
    recent_lastmod,
    resp,
    sitemap_index,
    thread_html,
    urlset,
)
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from price_compare.hukd_sync import sync_hukd_deals
from price_compare.models import (
    Base,
    Evidence,
    Offer,
    PriceHistory,
    Product,
    Variant,
    WatchlistItem,
)
from price_compare.sources.hukd import HukdAdapter

_BASE = "https://www.hotukdeals.com"
_PRODUCT_NAME = "LG UltraGear 27GS93A-B 27-inch Nano IPS 165Hz"


@pytest.fixture
def session(sqlite_engine: Engine) -> Iterator[Session]:
    Base.metadata.create_all(sqlite_engine)
    with sessionmaker(sqlite_engine)() as session:
        yield session


def _seed_watchlist(session: Session, target_price: int | None = 35000) -> Variant:
    product = Product(category="monitors", name=_PRODUCT_NAME)
    session.add(product)
    session.flush()
    variant = Variant(product_id=product.id, label='27" 165Hz')
    session.add(variant)
    session.flush()
    session.add(
        WatchlistItem(variant_id=variant.id, target_price_minor=target_price, active=True)
    )
    session.commit()
    return variant


def _adapter_for(deal_url: str, detail: dict[str, Any]) -> HukdAdapter:
    return HukdAdapter(
        FakeClient(
            {
                "robots.txt": resp(200, text=ROBOTS_PERMISSIVE),
                "/sitemap/sitemap.xml.gz": resp(200, content=gz(sitemap_index([1]))),
                "sitemap-index-deals-1": resp(
                    200, content=gz(urlset([(deal_url, recent_lastmod())]))
                ),
                deal_url.removeprefix(_BASE): resp(200, text=thread_html(detail)),
            }
        )
    )


def _monitor_deal(price: float, was: str | None = None) -> tuple[str, dict[str, Any]]:
    claim = f" — was {was}" if was else ""
    title = f"{_PRODUCT_NAME} monitor at Currys{claim}"
    url = "https://www.hotukdeals.com/deals/lg-ultragear-27gs93a-b-9000001"
    detail = deal_detail(
        title=title,
        price=price,
        threadId="9000001",
        merchant={"merchantName": "Currys"},
        canonicalUrl=url,
    )
    return url, detail


def test_matched_deal_stored_with_evidence(session: Session) -> None:
    variant = _seed_watchlist(session)
    url, detail = _monitor_deal(349.99)
    report = sync_hukd_deals(session, _adapter_for(url, detail))
    assert report.deals_seen == 1
    assert report.stored == 1
    offer = session.scalar(select(Offer).where(Offer.source == "hukd"))
    assert offer is not None
    assert offer.variant_id == variant.id
    assert offer.price_minor == 34999
    assert offer.retailer == "Currys"
    evidence = session.get(Evidence, offer.evidence_id)
    assert evidence is not None
    assert evidence.url == url  # evidence traceability: every number has its source
    history = session.scalars(
        select(PriceHistory).where(PriceHistory.variant_id == variant.id)
    ).all()
    assert [point.price_minor for point in history] == [34999]


def test_inflated_was_price_is_rejected(session: Session) -> None:
    variant = _seed_watchlist(session)
    session.add(PriceHistory(variant_id=variant.id, source="pricespy", price_minor=29999))
    session.commit()
    url, detail = _monitor_deal(349.99, was="£499.99")
    report = sync_hukd_deals(session, _adapter_for(url, detail))
    assert report.stored == 0
    assert len(report.rejected) == 1
    assert "discount_was_inflated" in report.rejected[0].kinds
    assert session.scalar(select(Offer).where(Offer.source == "hukd")) is None


def test_claim_without_history_still_stores_unverified(session: Session) -> None:
    # No stored history ⇒ DiscountClaimVerifier cannot confirm the claim; the deal
    # still stores (its own evidence row exists) and stays unverified for display.
    _seed_watchlist(session)
    url, detail = _monitor_deal(349.99, was="£399.99")
    report = sync_hukd_deals(session, _adapter_for(url, detail))
    assert report.stored == 1
    assert report.rejected == []


def test_rerun_skips_duplicate(session: Session) -> None:
    _seed_watchlist(session)
    url, detail = _monitor_deal(349.99)
    adapter = _adapter_for(url, detail)
    first = sync_hukd_deals(session, adapter)
    second = sync_hukd_deals(session, _adapter_for(url, detail))
    assert (first.stored, second.stored) == (1, 0)
    assert second.skipped_duplicate == 1


def test_unmatched_deal_counts_without_storing(session: Session) -> None:
    _seed_watchlist(session)
    url = "https://www.hotukdeals.com/deals/bike-tyres-42483"
    detail = deal_detail(title="Bike tyres 40% off", price=19.99, threadId="42483")
    report = sync_hukd_deals(session, _adapter_for(url, detail))
    assert report.unmatched == 1
    assert report.stored == 0
    assert session.scalar(select(Offer)) is None

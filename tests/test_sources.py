"""Adapter parsing + persistence tests — offline fixtures only, no live calls (CI-safe)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from price_compare.models import Base, Evidence, Offer, PriceHistory, Product, Variant
from price_compare.sources import idealo, ocuk, pricespy, serpapi
from price_compare.sources.base import Hit, ParsedOffer
from price_compare.sources.budget import CallBudget
from price_compare.sources.store import store_offers

OCUK_PRODUCT_HTML = """<html><head>
<script type="application/ld+json">{"@type":"BreadcrumbList","itemListElement":[]}</script>
<script type="application/ld+json">{"@type":"Product","name":"Acer CE320QKX 4K Monitor","gtin":"4711474933317","mpn":"MON-ACR-09320","brand":{"@type":"Brand","name":"Acer"},"offers":[{"@type":"Offer","price":"699.95","priceCurrency":"GBP","availability":"https://schema.org/InStock","url":"https://www.overclockers.co.uk/x/MON-ACR-09320.html"}]}</script>
</head><body></body></html>"""

PRICESPY_FLIGHT = (
    '{"initialData":{"priceHistory":{"historyItems":['
    '{"shopId":29044,"shopOfferId":"v1|127171501801|0","shopName":"eBay","date":"2026-09-17"}]}}'
    '"offerRows":[{"index":0,"shopId":29044,'
    '\\"clickoutUrl\\":\\"https://pricespy.co.uk/go-to-shop/29044/x?client_id=1\\",'
    '\\"price\\":{\\"amount\\":349.95,\\"currency\\":\\"GBP\\"},'
    '\\"name\\":\\"Xbox Series S 512GB\\",\\"condition\\":\\"Refurbished\\"}]}'
)


def _hit(source: str = "test", url: str = "https://example.com/p") -> Hit:
    return Hit(source=source, product_name="Test product", url=url)


# --------------------------------------------------------------------- OcUK


def test_ocuk_offers_for_parses_jsonld(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = ocuk.OcukAdapter()
    monkeypatch.setattr(adapter, "_get", lambda _url: OCUK_PRODUCT_HTML)
    offers = adapter.offers_for(_hit("ocuk", "https://www.overclockers.co.uk/x/MON-ACR-09320.html"))
    assert len(offers) == 1
    offer = offers[0]
    assert offer.price_minor == 69995
    assert offer.currency == "GBP"
    assert offer.in_stock is True
    assert offer.retailer == "Overclockers UK"
    assert offer.evidence_url == "https://www.overclockers.co.uk/x/MON-ACR-09320.html"


# ----------------------------------------------------------------- PriceSpy


def test_pricespy_extract_offer_rows() -> None:
    rows = pricespy.extract_offer_rows(PRICESPY_FLIGHT)
    assert len(rows) == 1
    assert rows[0]["price"]["amount"] == 349.95


def test_pricespy_extract_shop_names() -> None:
    assert pricespy.extract_shop_names(PRICESPY_FLIGHT)[29044] == "eBay"


def test_pricespy_offers_for(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = pricespy.PriceSpyAdapter()
    monkeypatch.setattr(adapter, "_get", lambda _url: PRICESPY_FLIGHT)
    offers = adapter.offers_for(_hit("pricespy", "https://pricespy.co.uk/product.php?p=1"))
    assert len(offers) == 1
    assert offers[0].price_minor == 34995
    assert offers[0].retailer == "eBay"
    assert "Refurbished" in (offers[0].payload_excerpt or "")


# ------------------------------------------------------------------- idealo


def test_idealo_parse_sse() -> None:
    body = 'event: message\ndata: {"jsonrpc":"2.0","id":1,"result":{"ok":true}}\n\n'
    assert idealo._parse_sse(body) == {"jsonrpc": "2.0", "id": 1, "result": {"ok": True}}


def test_idealo_find_products_nested() -> None:
    payload = {"results": {"items": [{"name": "A", "url": "u"}]}}
    assert idealo._find_products(payload)[0]["name"] == "A"


def test_idealo_to_parsed_offer() -> None:
    offer = idealo._to_parsed_offer(
        "idealo",
        {"price": {"value": 123.45}, "shop": "Argos", "url": "https://argos/y", "currency": "GBP"},
        _hit("idealo"),
    )
    assert offer is not None
    assert offer.price_minor == 12345
    assert offer.retailer == "Argos"


def test_idealo_tokens_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "tokens.json"
    tokens = idealo.Tokens(access_token="a", refresh_token="r", expires_at=1.0, client_id="c")
    idealo.save_tokens(tokens, path)
    assert idealo.load_tokens(path) == tokens


# ------------------------------------------------------------------ SerpAPI


def test_serpapi_offers_for(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = serpapi.SerpApiAdapter(api_key="test-key")
    rows = [
        {
            "title": "Acer 4K monitor",
            "link": "https://example.com/p",
            "price": "£699.99",
            "extracted_price": 699.99,
            "source": "Currys",
        }
    ]
    monkeypatch.setattr(adapter, "_search", lambda _q: rows)
    offers = adapter.offers_for(_hit("serpapi"))
    assert len(offers) == 1
    assert offers[0].price_minor == 69999
    assert offers[0].retailer == "Currys"


def test_serpapi_price_text_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = serpapi.SerpApiAdapter(api_key="test-key")
    rows = [{"title": "T", "link": "https://e.co/p", "price": "£1,234.50", "source": "Shop"}]
    monkeypatch.setattr(adapter, "_search", lambda _q: rows)
    offers = adapter.offers_for(_hit("serpapi"))
    assert offers[0].price_minor == 123450


# ------------------------------------------------------- budget + store (DB)


@pytest.fixture()
def session() -> Iterator[Session]:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def test_budget_counts_and_caps(session: Session) -> None:
    budget = CallBudget(session, "idealo", 2)
    today = date(2026, 12, 17)
    assert budget.try_acquire(today)
    assert budget.try_acquire(today)
    assert not budget.try_acquire(today)
    assert budget.used(today) == 2
    assert budget.try_acquire(date(2026, 12, 18))  # new day resets
    session.commit()


def test_budget_zero_limit_blocks(session: Session) -> None:
    budget = CallBudget(session, "idealo", 0)
    assert not budget.try_acquire(date(2026, 12, 17))


def test_store_offers_writes_evidence_and_history(session: Session) -> None:
    product = Product(category="monitor", name="Test 4K")
    session.add(product)
    session.flush()
    variant = Variant(product_id=product.id, label="32in")
    session.add(variant)
    session.flush()
    parsed = [
        ParsedOffer(
            source="ocuk",
            retailer="Overclockers UK",
            url="https://ocuk/x",
            price_minor=69995,
            currency="GBP",
            evidence_url="https://ocuk/page",
            payload_excerpt="Acer — 699.95 GBP",
        )
    ]
    stored = store_offers(session, variant, parsed)
    session.commit()
    assert len(stored) == 1
    assert session.scalar(select(func.count()).select_from(Evidence)) == 1
    assert session.scalar(select(func.count()).select_from(PriceHistory)) == 1
    offer = session.scalar(select(Offer))
    assert offer is not None and offer.evidence_id is not None

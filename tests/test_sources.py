"""Adapter parsing + persistence tests — offline fixtures only, no live calls (CI-safe)."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from price_compare.config import Settings
from price_compare.db import make_engine
from price_compare.models import (
    Base,
    Evidence,
    Offer,
    PriceHistory,
    Product,
    Variant,
)
from price_compare.sources import idealo, ocuk, pricespy, scan, serpapi
from price_compare.sources.base import Hit, ParsedOffer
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


# ------------------------------------------------------------- concurrency


def test_render_serializes_concurrent_callers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sync Playwright is not thread-safe (issue #6): exactly one render at a time.

    run_query fans adapters out one-per-thread; two threads driving one browser
    connection concurrently corrupt the protocol ("TargetClosedError"). The fake
    browser records peak in-render concurrency and must never see 2.
    """
    from price_compare.sources import browser as browser_mod

    concurrency = 0
    peak = 0
    guard = threading.Lock()

    class FakePage:
        def goto(self, url: str, **kwargs: object) -> None:
            nonlocal concurrency, peak
            with guard:
                concurrency += 1
                peak = max(peak, concurrency)
            time.sleep(0.05)
            with guard:
                concurrency -= 1

        def wait_for_timeout(self, ms: int) -> None:
            time.sleep(ms / 1000)

        def content(self) -> str:
            return "<html/>"

        def close(self) -> None:
            pass

    class FakeBrowser:
        def new_page(self, **kwargs: object) -> FakePage:
            return FakePage()

    monkeypatch.setattr(browser_mod, "get_browser", lambda: FakeBrowser())
    threads = [
        threading.Thread(target=browser_mod.render, args=("https://example.com/",))
        for _ in range(4)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak == 1


def test_render_relaunches_and_retries_once_on_dead_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A connection that dies mid-render is torn down and the render retried once.

    Live failure this replaces: currys/scan degraded EVERY query with "TargetClosedError:
    Playwright connection closed" once the browser died — render() had no in-call
    recovery, so the source stayed broken until the process was restarted.
    """
    playwright = pytest.importorskip("playwright.sync_api")
    from price_compare.sources import browser as browser_mod

    attempts = 0

    class DeadOncePage:
        def goto(self, url: str, **kwargs: object) -> None:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise playwright.Error("Target closed, check the page has been closed")

        def wait_for_timeout(self, ms: int) -> None:
            pass

        def content(self) -> str:
            return "<html>recovered</html>"

        def close(self) -> None:
            pass

    class FakeBrowser:
        def new_page(self, **kwargs: object) -> DeadOncePage:
            return DeadOncePage()

    monkeypatch.setattr(browser_mod, "get_browser", lambda: FakeBrowser())
    assert browser_mod.render("https://example.com/") == "<html>recovered</html>"
    assert attempts == 2


def test_concurrent_request_writers_wait_instead_of_locking(tmp_path: Path) -> None:
    """Two overlapping /query requests each hold their own Session.

    Live failure this replaces: the second writer died with SQLITE_BUSY
    (busy_timeout=0), rolled its transaction back, and the endpoint's
    commit() then raised PendingRollbackError. make_engine sets WAL +
    busy_timeout so concurrent writers queue instead of failing.
    (Renamed from the CallBudget era — self-imposed budgets were removed,
    issue #18; what this guards is WAL contention behaviour.)
    """
    engine = make_engine(Settings(data_dir=tmp_path))
    Base.metadata.create_all(engine)
    errors: list[BaseException] = []

    def hammer(source: str, commits: int = 15) -> None:
        try:
            with sessionmaker(bind=engine, expire_on_commit=True)() as session:
                for i in range(commits):
                    session.add(Product(category="probe", name=f"{source}-{i}"))
                    session.commit()
        except BaseException as exc:  # noqa: BLE001 — asserted below
            errors.append(exc)

    threads = [threading.Thread(target=hammer, args=(f"src-{n}",)) for n in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    with sessionmaker(bind=engine)() as session:
        total = session.scalar(select(func.count()).select_from(Product))
    assert total == 4 * 15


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


def test_pricespy_extract_offer_rows_survives_quoted_names() -> None:
    """A literal quote inside a product name must not drop the whole array.

    The flight payload escapes every quote; a name containing a quote arrives
    as ``\\\\\\"``. The old global replace degenerated that to ``\\\\"``, closing
    the JSON string early and silently discarding every offer row (live: Dell
    S2725QC monitors → 0 offers).
    """
    row = {
        "index": 0,
        "shopId": 7,
        "clickoutUrl": "https://pricespy.co.uk/go-to-shop/7/x",
        "price": {"amount": 199.0, "currency": "GBP"},
        "name": 'Dell S2725QC | 27 " | IPS | UHD',
        "condition": "New",
    }
    flight = '{"offerRows":' + json.dumps([row]) + "}"
    escaped = flight.replace('"', '\\"')  # flight stringification layer
    rows = pricespy.extract_offer_rows(escaped)
    assert len(rows) == 1
    assert rows[0]["name"] == 'Dell S2725QC | 27 " | IPS | UHD'
    assert rows[0]["price"]["amount"] == 199.0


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


def test_pricespy_search_strips_price_bleed_from_titles(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = pricespy.PriceSpyAdapter()

    def fake_get(url: str) -> str:
        if url.endswith("/categories"):
            return '<html><body><a href="/c/air-fryers">Air Fryers</a></body></html>'
        return (
            '<html><body><a href="/product.php?p=77">Ninja Foodi Max Dual Zone'
            " AF400 9.5L Air Fryer 2470 W£169.00</a></body></html>"
        )

    monkeypatch.setattr(adapter, "_get", fake_get)
    hits = adapter.search("air fryer")
    assert len(hits) == 1
    assert hits[0].product_name == "Ninja Foodi Max Dual Zone AF400 9.5L Air Fryer 2470 W"
    assert "£" not in hits[0].product_name


def test_pricespy_category_routes_by_whole_token_match(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = pricespy.PriceSpyAdapter()
    requested: list[str] = []

    def fake_get(url: str) -> str:
        requested.append(url)
        if url.endswith("/categories"):
            return (
                "<html><body>"
                '<a href="/c/slippers">Slippers</a>'
                '<a href="/c/monitors">Monitors</a>'
                '<a href="/c/lip-care">Lip Care</a>'
                "</body></html>"
            )
        return (
            '<html><body><a href="/product.php?p=9">'
            "LG UltraFine 27 4K IPS Monitor</a></body></html>"
        )

    monkeypatch.setattr(adapter, "_get", fake_get)
    hits = adapter.search("27 inch 4k ips monitor under £300")
    # "ips" lives inside "slippers" but is not a whole token — only /c/monitors
    # may match (the old substring scoring routed this query to /c/slippers).
    assert any(url.endswith("/c/monitors") for url in requested), requested
    assert not any("/c/slippers" in url for url in requested)
    assert hits and "UltraFine" in hits[0].product_name


def test_scan_clean_title_drops_doubled_name() -> None:
    doubled = "Blackmagic Design SmartView Duo 2Blackmagic Design SmartView Duo 2"
    assert scan._clean_title(doubled) == "Blackmagic Design SmartView Duo 2"
    assert scan._clean_title('  27" 4K IPS   Monitor ') == '27" 4K IPS Monitor'
    # A legitimately repeated word is not a doubled title.
    assert scan._clean_title("AA AA") == "AA AA"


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

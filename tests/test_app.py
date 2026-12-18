from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from price_compare.app import create_app
from price_compare.config import Settings
from price_compare.models import Evidence, Offer, Product, Variant


def test_health_page(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    client = TestClient(create_app(settings))
    resp = client.get("/health")
    assert resp.status_code == 200
    assert "price-compare" in resp.text
    js = client.get("/health.json").json()
    assert js == {"status": "ok", "version": "0.2.0"}


def test_watchlist_add_tracks_product_and_is_idempotent(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    client = TestClient(create_app(settings))
    for _ in range(2):  # pressing watch twice must not duplicate the item
        resp = client.post(
            "/watchlist/add",
            data={"name": "FC 27", "label": "Xbox Series", "target_price_minor": "1500"},
            follow_redirects=False,
        )
        assert resp.status_code == 303
        assert resp.headers["location"] == "/watchlist"
    page = client.get("/watchlist")
    assert page.status_code == 200
    assert "FC 27" in page.text


def test_watchlist_add_requires_name(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    client = TestClient(create_app(settings))
    resp = client.post("/watchlist/add", data={"name": "   "})
    assert resp.status_code == 400


def test_dashboard_filters_seeded_offers(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    client = TestClient(create_app(settings))
    engine = create_engine(settings.db_url)
    with sessionmaker(engine)() as s:
        product = Product(category="games", name="FC 27")
        s.add(product)
        s.flush()
        variant = Variant(product_id=product.id, label="Xbox Series")
        s.add(variant)
        s.flush()
        evidence = Evidence(
            source="allkeyshop",
            url="https://allkeyshop.test/p",
            kind="offers",
            payload_hash="0" * 64,
        )
        s.add(evidence)
        s.flush()
        s.add(
            Offer(
                variant_id=variant.id,
                source="allkeyshop",
                retailer="Kinguin",
                url="https://kinguin.test/x",
                price_minor=1315,
                currency="EUR",
                in_stock=True,
                evidence_id=evidence.id,
            )
        )
        s.commit()

    page = client.get("/", params={"q": "fc 27", "sort": "price_asc", "source": "allkeyshop"})
    assert page.status_code == 200
    assert 'value="fc 27"' in page.text  # filter input echoes the query
    assert "Kinguin" in page.text  # seeded offer renders with its buy link
    assert 'href="https://kinguin.test/x"' in page.text
    assert '<option value="allkeyshop"' in page.text  # source filter lists known sources

    # a source filter that matches nothing hides the offer rows (and the table)
    other = client.get("/", params={"source": "currys"})
    assert "Kinguin" not in other.text

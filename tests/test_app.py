from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from price_compare.app import create_app
from price_compare.config import Settings


def test_health_page(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    client = TestClient(create_app(settings))
    resp = client.get("/health")
    assert resp.status_code == 200
    assert "price-compare" in resp.text
    js = client.get("/health.json").json()
    assert js == {"status": "ok", "version": "0.2.0"}

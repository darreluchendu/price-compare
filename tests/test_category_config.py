from __future__ import annotations

from pathlib import Path

import pytest

from price_compare.category_config import (
    CONFIG_DIR,
    ConfigError,
    load_category_config,
)


def test_monitors_config_loads() -> None:
    cfg = load_category_config("monitors")
    assert cfg.category == "monitors"
    assert cfg.landed_cost.vat_threshold_minor == 13500
    assert cfg.landed_cost.import_vat_rate == 0.20
    assert cfg.landed_cost.duty_rate("8528") == 0.0
    assert cfg.alerts.cooldown_hours == 24
    assert cfg.alerts.default_expiry_hours == 72
    assert cfg.alerts.min_discount_pct_vs_history == 5.0
    assert "price" in cfg.scoring_weights


def test_duty_rate_defaults() -> None:
    cfg = load_category_config("monitors")
    # No duty entry for a random heading -> default (0% here).
    default_rate = cfg.landed_cost.duty_rates_percent["default"] / 100.0
    assert cfg.landed_cost.duty_rate("9999") == default_rate


def test_duty_rate_custom_default(tmp_path: Path) -> None:
    (tmp_path / "tv.yaml").write_text(
        "category: tv\n"
        "landed_cost:\n"
        "  duty_rates_percent:\n"
        '    "8528": 0.0\n'
        "    default: 14.0\n",
        encoding="utf-8",
    )
    cfg = load_category_config("tv", config_dir=tmp_path)
    assert cfg.landed_cost.duty_rate("8528") == 0.0
    assert cfg.landed_cost.duty_rate("85287111") == pytest.approx(0.14)


def test_missing_category_raises(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="no scoring config"):
        load_category_config("monitors", config_dir=tmp_path)


def test_wrong_category_field_raises(tmp_path: Path) -> None:
    (tmp_path / "monitors.yaml").write_text("category: something_else\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="category"):
        load_category_config("monitors", config_dir=tmp_path)


def test_bad_type_raises(tmp_path: Path) -> None:
    (tmp_path / "monitors.yaml").write_text(
        "category: monitors\nlanded_cost:\n  vat_threshold_minor: 'lots'\n", encoding="utf-8"
    )
    with pytest.raises(ConfigError, match="vat_threshold_minor"):
        load_category_config("monitors", config_dir=tmp_path)


def test_repo_config_dir_exists() -> None:
    assert (CONFIG_DIR / "monitors.yaml").exists()
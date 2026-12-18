"""Per-category YAML scoring/guardrail config (ADR 0007), validated at load."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

CONFIG_DIR = Path(__file__).resolve().parents[2] / "config" / "scoring"


class ConfigError(ValueError):
    """Malformed or missing category config."""


@dataclass(frozen=True)
class LandedCostRules:
    vat_threshold_minor: int = 13500
    import_vat_rate: float = 0.20
    duty_rates_percent: dict[str, float] = field(default_factory=dict)

    def duty_rate(self, hs_code: str) -> float:
        rates = self.duty_rates_percent
        if hs_code in rates:
            return rates[hs_code] / 100.0
        return rates.get("default", 0.0) / 100.0


@dataclass(frozen=True)
class AlertRules:
    cooldown_hours: int = 24
    default_expiry_hours: int = 72
    min_discount_pct_vs_history: float = 5.0


@dataclass(frozen=True)
class CategoryConfig:
    category: str
    landed_cost: LandedCostRules = field(default_factory=LandedCostRules)
    scoring_weights: dict[str, float] = field(default_factory=dict)
    alerts: AlertRules = field(default_factory=AlertRules)


def _as_int(value: Any, path: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ConfigError(f"{path}: expected int, got {value!r}")
    return value


def _as_float(value: Any, path: str) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ConfigError(f"{path}: expected number, got {value!r}")
    return float(value)


def _as_str_float_map(value: Any, path: str) -> dict[str, float]:
    if not isinstance(value, dict):
        raise ConfigError(f"{path}: expected mapping, got {value!r}")
    return {str(k): _as_float(v, f"{path}.{k}") for k, v in value.items()}


def load_category_config(category: str, config_dir: Path | None = None) -> CategoryConfig:
    base = config_dir if config_dir is not None else CONFIG_DIR
    path = base / f"{category}.yaml"
    if not path.exists():
        raise ConfigError(f"no scoring config for category {category!r} at {path}")
    raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ConfigError(f"{path}: expected a YAML mapping")
    if raw.get("category") != category:
        raise ConfigError(f"{path}: 'category' field must be {category!r}")

    lc_raw = raw.get("landed_cost") or {}
    if not isinstance(lc_raw, dict):
        raise ConfigError(f"{path}: 'landed_cost' must be a mapping")
    landed = LandedCostRules(
        vat_threshold_minor=_as_int(
            lc_raw.get("vat_threshold_minor", 13500), "landed_cost.vat_threshold_minor"
        ),
        import_vat_rate=_as_float(
            lc_raw.get("import_vat_rate", 0.20), "landed_cost.import_vat_rate"
        ),
        duty_rates_percent=_as_str_float_map(
            lc_raw.get("duty_rates_percent", {}), "landed_cost.duty_rates_percent"
        ),
    )

    weights = _as_str_float_map(raw.get("scoring_weights") or {}, "scoring_weights")

    al_raw = raw.get("alerts") or {}
    if not isinstance(al_raw, dict):
        raise ConfigError(f"{path}: 'alerts' must be a mapping")
    alerts = AlertRules(
        cooldown_hours=_as_int(al_raw.get("cooldown_hours", 24), "alerts.cooldown_hours"),
        default_expiry_hours=_as_int(
            al_raw.get("default_expiry_hours", 72), "alerts.default_expiry_hours"
        ),
        min_discount_pct_vs_history=_as_float(
            al_raw.get("min_discount_pct_vs_history", 5.0), "alerts.min_discount_pct_vs_history"
        ),
    )

    return CategoryConfig(
        category=category, landed_cost=landed, scoring_weights=weights, alerts=alerts
    )

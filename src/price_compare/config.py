"""Application settings. Env vars use the PC_ prefix; secrets never hardcode."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


@dataclass(frozen=True)
class SourceConfig:
    name: str
    kind: str  # mcp | html | api
    daily_call_budget: int | None = None


# Registry per ADR 0003 (amended by ADR 0006 for HUKD). Amazon/Which? excluded; Keepa deferred.
SOURCE_REGISTRY: dict[str, SourceConfig] = {
    "idealo": SourceConfig("idealo", "mcp", daily_call_budget=500),
    "pricespy": SourceConfig("pricespy", "html"),
    "ocuk": SourceConfig("ocuk", "html"),
    "currys": SourceConfig("currys", "html"),
    "scan": SourceConfig("scan", "html"),
    "serpapi": SourceConfig("serpapi", "api"),
    # Low volume per ADR 0006 mitigation 2; raised to 100 on 2026-12-18 (user decision).
    "hukd": SourceConfig("hukd", "html", daily_call_budget=100),
    # Game keys: catalog scan costs ~70 sitemap fetches per refresh; query-time
    # fetches are per product page. Budget sized for weekly-ish scans + queries.
    "eneba": SourceConfig("eneba", "html", daily_call_budget=150),
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PC_", env_file=".env", extra="ignore")

    data_dir: Path = Path("data")
    discord_webhook_url: str | None = None
    idealo_daily_call_budget: int = 500
    poll_interval_minutes: int = 60
    # Own UA per ADR 0006 mitigation 2 — never impersonate a blocked bot UA.
    user_agent: str = "price-compare/0.1 (personal deal tracker)"
    # HUKD kill switch + recency window (ADR 0006 mitigation 5).
    hukd_enabled: bool = True
    hukd_recent_days: int = 7
    # Eneba game keys: kill switch + region slug suffix (sitemap products end in it).
    eneba_enabled: bool = True
    eneba_region: str = "united-kingdom"
    # Optional LLM query augmentation (ADR 0004): off by default; deterministic
    # parsing always runs first and the LLM never sets prices or verdicts.
    llm_intent_enabled: bool = False
    llm_model: str | None = None
    # Relevance rerank (issue #5): strict LLM filter over merged results, on top
    # of the always-on deterministic token gate. Degrades to gate-only when the
    # endpoint or model is unavailable — selection only, never prices/verdicts.
    llm_rerank_enabled: bool = True

    @property
    def db_path(self) -> Path:
        return self.data_dir / "price_compare.sqlite"

    @property
    def db_url(self) -> str:
        return f"sqlite:///{self.db_path.as_posix()}"

    @property
    def scheduler_db_path(self) -> Path:
        # Separate file from the app DB to keep the APScheduler jobstore writer isolated.
        return self.data_dir / "apscheduler.sqlite"

    @property
    def scheduler_db_url(self) -> str:
        return f"sqlite:///{self.scheduler_db_path.as_posix()}"

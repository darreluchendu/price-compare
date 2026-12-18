"""Application settings. Env vars use the PC_ prefix; secrets never hardcode."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


@dataclass(frozen=True)
class SourceConfig:
    name: str
    kind: str  # mcp | html | api


# Registry per ADR 0003 (amended by ADR 0006 for HUKD). Amazon/Which? excluded; Keepa deferred.
SOURCE_REGISTRY: dict[str, SourceConfig] = {
    "idealo": SourceConfig("idealo", "mcp"),
    "pricespy": SourceConfig("pricespy", "html"),
    "ocuk": SourceConfig("ocuk", "html"),
    "currys": SourceConfig("currys", "html"),
    "scan": SourceConfig("scan", "html"),
    "serpapi": SourceConfig("serpapi", "api"),
    # ADR 0006 mitigations stay (robots fail-closed, own UA, no query params);
    # the self-imposed daily call budgets were removed 2026-12-18 (issue #18) —
    # no upstream API enforces one and they caused spurious degradation banners.
    "hukd": SourceConfig("hukd", "html"),
    # Game keys: catalog scan costs ~70 sitemap fetches per refresh; query-time
    # fetches are per product page.
    "eneba": SourceConfig("eneba", "html"),
    # eBay: robots.txt disallows /sch/ search, so only robots-allowed /itm/ item
    # pages can be tracked (URL-paste flow) — never search scraping (ADR 0006).
    "ebay": SourceConfig("ebay", "html"),
    # Game keys across keyshops: robots-allowed /blog pages only (the site's
    # /api endpoints are Disallowed); offers are embedded server-side in HTML.
    "allkeyshop": SourceConfig("allkeyshop", "html"),
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PC_", env_file=".env", extra="ignore")

    data_dir: Path = Path("data")
    discord_webhook_url: str | None = None
    poll_interval_minutes: int = 60
    # Own UA per ADR 0006 mitigation 2 — never impersonate a blocked bot UA.
    user_agent: str = "price-compare/0.1 (personal deal tracker)"
    # HUKD kill switch + recency window (ADR 0006 mitigation 5).
    hukd_enabled: bool = True
    hukd_recent_days: int = 7
    # Eneba game keys: kill switch + region slug suffix (sitemap products end in it).
    eneba_enabled: bool = True
    eneba_region: str = "united-kingdom"
    # Allkeyshop game keys: kill switch (prices are EUR as served).
    allkeyshop_enabled: bool = True
    # eBay item-page tracking (URL-paste only; robots disallows /sch/ search).
    ebay_enabled: bool = True
    # Optional LLM query augmentation (ADR 0004): off by default; deterministic
    # parsing always runs first and the LLM never sets prices or verdicts.
    llm_intent_enabled: bool = False
    llm_model: str | None = None
    # Relevance rerank (issue #5): strict LLM filter over merged results, on top
    # of the always-on deterministic token gate. Degrades to gate-only when the
    # endpoint or model is unavailable — selection only, never prices/verdicts.
    llm_rerank_enabled: bool = True
    # Response cache (issue #10): parsed search hits / offers keyed by (source,
    # method, args). Fresh entries skip network+render; when a source call then
    # fails, an entry expired within the stale grace is served instead of
    # degrading the run.
    cache_enabled: bool = True
    search_cache_ttl_s: int = 900
    offers_cache_ttl_s: int = 1800
    cache_stale_grace_s: int = 86_400
    # Tier-2 web discovery (issues #11/#12): DDG html endpoint → generic
    # extractor. Coverage backstop for shops the registry does not know.
    websearch_enabled: bool = True
    websearch_max_results: int = 6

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

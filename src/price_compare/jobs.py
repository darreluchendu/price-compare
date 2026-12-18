"""Scheduled jobs — the wiring tickets 08/09 promised but never landed.

Every job is idempotent, budget-guarded and degrades per source: one broken
adapter never stops the run. Callers own commits only where noted
(``evaluate_and_fire`` flushes; this module commits).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .alerts import (
    AlertOutcome,
    AlertTransport,
    HttpxWebhookTransport,
    evaluate_and_fire,
    expire_stale,
)
from .category_config import CategoryConfig, ConfigError, load_category_config
from .config import Settings
from .db import make_engine, make_session_factory
from .digest import build_digest, render_digest
from .hukd_sync import SyncReport, sync_hukd_deals
from .models import Product, Variant, WatchlistItem
from .sources.base import Adapter
from .sources.hukd import HukdAdapter
from .sources.store import store_offers

log = logging.getLogger(__name__)


@dataclass
class RefreshReport:
    items_seen: int = 0
    offers_stored: int = 0
    errors: dict[str, str] = field(default_factory=dict)


def _live_adapters(settings: Settings, session: Session) -> list[Adapter]:
    """Refresh-set adapters; HUKD has its own sync job."""
    from .sources.allkeyshop import AllkeyshopAdapter
    from .sources.currys import CurrysAdapter
    from .sources.ebay import EbayItemAdapter
    from .sources.pricespy import PriceSpyAdapter
    from .sources.scan import ScanAdapter

    adapters: list[Adapter] = [
        PriceSpyAdapter(),
        CurrysAdapter(),
        ScanAdapter(),
    ]
    if settings.allkeyshop_enabled:
        adapters.append(AllkeyshopAdapter())
    if settings.ebay_enabled:
        adapters.append(EbayItemAdapter(enabled=settings.ebay_enabled))
    if settings.websearch_enabled:
        from .sources.websearch import WebSearchAdapter

        adapters.append(WebSearchAdapter(settings=settings))
    if settings.cache_enabled:
        from .sources.cache import CachedAdapter

        return [CachedAdapter(a, settings) for a in adapters]
    return adapters


_TOKEN_RE = re.compile(r"[^a-z0-9]+")


def _name_matches(product_name: str, hit_name: str) -> bool:
    """True when a refresh hit is actually the tracked product.

    refresh_watchlist re-searches by product name and sources answer with
    category neighbours — a Thunderbolt cable page under a monitor query, an
    UltraWide under an UltraFine. Storing those against the tracked product
    puts wrong links in front of users (2026-12-18 report). Require full
    token containment or at least two shared significant tokens.
    """
    prod = {t for t in _TOKEN_RE.split(product_name.lower()) if len(t) >= 3}
    if not prod:
        return True  # nothing meaningful to compare; let the source decide
    hit_tokens = set(_TOKEN_RE.split(hit_name.lower()))
    return prod <= hit_tokens or len(prod & hit_tokens) >= 2


def refresh_watchlist(
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    adapters: list[Adapter] | None = None,
    max_hits_per_source: int = 2,
) -> RefreshReport:
    """Search each source for every active watchlist product; store matched offers."""
    report = RefreshReport()
    with session_factory() as session:
        live = adapters if adapters is not None else _live_adapters(settings, session)
        rows = session.execute(
            select(WatchlistItem, Variant, Product)
            .join(Variant, WatchlistItem.variant_id == Variant.id)
            .join(Product, Variant.product_id == Product.id)
            .where(WatchlistItem.active.is_(True))
        ).all()
        for _item, variant, product in rows:
            report.items_seen += 1
            for adapter in live:
                try:
                    hits = adapter.search(product.name)[:max_hits_per_source]
                except Exception as exc:  # untrusted scraping; degrade per source
                    report.errors.setdefault(
                        adapter.name, f"search failed: {type(exc).__name__}: {exc}"
                    )
                    continue
                for hit in hits:
                    if not _name_matches(product.name, hit.product_name):
                        continue  # category neighbour, not the tracked product
                    try:
                        parsed = adapter.offers_for(hit)
                    except Exception:
                        continue  # one bad product page must not kill the run
                    report.offers_stored += len(store_offers(session, variant, parsed))
        session.commit()
    return report


def sync_hukd(session_factory: sessionmaker[Session], settings: Settings) -> SyncReport:
    """Dedicated HUKD job — kill switch and recency window from settings."""
    with session_factory() as session:
        adapter = HukdAdapter(
            enabled=settings.hukd_enabled,
            recent_days=settings.hukd_recent_days,
        )
        try:
            return sync_hukd_deals(session, adapter)
        except Exception as exc:
            log.warning("hukd sync degraded: %s", exc)
            return SyncReport(deals_seen=0, stored=0)


def evaluate_watchlist_alerts(
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    transport: AlertTransport | None = None,
    now: datetime | None = None,
) -> list[tuple[int, AlertOutcome]]:
    """Expire stale alerts, then run the guarded fire pipeline for every active item.

    Without a configured webhook (and no injected transport) this is a no-op —
    the UI never fires alerts on its own.
    """
    webhook = settings.discord_webhook_url
    if transport is None and not webhook:
        return []
    chosen: AlertTransport = transport or HttpxWebhookTransport(webhook or "")
    stamp = now or datetime.now(UTC)
    outcomes: list[tuple[int, AlertOutcome]] = []
    with session_factory() as session:
        expire_stale(session, stamp)
        rows = session.execute(
            select(WatchlistItem, Product)
            .join(Variant, WatchlistItem.variant_id == Variant.id)
            .join(Product, Variant.product_id == Product.id)
            .where(WatchlistItem.active.is_(True))
        ).all()
        for item, product in rows:
            try:
                cfg: CategoryConfig = load_category_config(product.category)
            except ConfigError:
                cfg = CategoryConfig(category=product.category)  # guardrail defaults
            outcome = evaluate_and_fire(
                session, item, config=cfg.alerts, transport=chosen, now=stamp
            )
            outcomes.append((item.id, outcome))
            if outcome.status in ("fired", "failed"):
                session.commit()  # persist alert/evidence rows even if later items error
    return outcomes


def send_daily_digest(
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    transport: AlertTransport | None = None,
    day: datetime | None = None,
) -> bool:
    """Render today's digest and push it to the webhook; no-op when unconfigured."""
    webhook = settings.discord_webhook_url
    if transport is None and not webhook:
        return False
    chosen: AlertTransport = transport or HttpxWebhookTransport(webhook or "")
    with session_factory() as session:
        digest = build_digest(session, day=(day or datetime.now(UTC)).date())
        try:
            chosen.send(render_digest(digest))
        except Exception as exc:  # noqa: BLE001 — degrade like every other job
            log.warning("daily digest send failed: %s: %s", type(exc).__name__, exc)
            return False
    return True


def register_jobs(scheduler: BackgroundScheduler, settings: Settings) -> list[str]:
    """Attach every job to the scheduler. Returns the job ids added."""
    factory = make_session_factory(make_engine(settings))
    poll_minutes = max(settings.poll_interval_minutes, 1)
    interval_seconds = timedelta(minutes=poll_minutes).total_seconds()
    hukd_seconds = max(interval_seconds, 3600.0)
    args = (factory, settings)
    scheduler.add_job(
        refresh_watchlist,
        IntervalTrigger(seconds=interval_seconds),
        id="refresh_watchlist",
        args=args,
        replace_existing=True,
    )
    scheduler.add_job(
        sync_hukd,
        IntervalTrigger(seconds=hukd_seconds),
        id="hukd_sync",
        args=args,
        replace_existing=True,
    )
    scheduler.add_job(
        evaluate_watchlist_alerts,
        IntervalTrigger(seconds=interval_seconds),
        id="watchlist_alerts",
        args=args,
        replace_existing=True,
    )
    scheduler.add_job(
        send_daily_digest,
        CronTrigger(hour=8, minute=0),
        id="daily_digest",
        args=args,
        replace_existing=True,
    )
    return ["refresh_watchlist", "hukd_sync", "watchlist_alerts", "daily_digest"]


def run_scheduler(settings: Settings | None = None) -> None:
    """Blocking entry point: ``python -m price_compare.jobs`` (or the console script)."""
    from .scheduler import make_scheduler

    settings = settings if settings is not None else Settings()
    scheduler = make_scheduler(settings)
    register_jobs(scheduler, settings)
    scheduler.start()
    log.info("price-compare scheduler started with %d jobs", len(scheduler.get_jobs()))
    try:
        import threading

        threading.Event().wait()  # run until killed; jobs are persistent
    except KeyboardInterrupt:
        scheduler.shutdown(wait=False)


def main() -> None:  # console-script entry
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    run_scheduler()


if __name__ == "__main__":
    main()

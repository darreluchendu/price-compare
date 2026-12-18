"""FastAPI app factory — /health plus the user-facing pages (ticket 10).

Pages render server-side (Jinja2); numbers always carry their source URL.
The LLM edge is optional query augmentation only — deterministic parsing runs
first and any LLM failure degrades silently to the regex intent (ADR 0004/0007).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from . import __version__
from .config import Settings
from .db import make_engine, make_session_factory
from .digest import build_digest
from .models import Base
from .query import Intent, QueryOutcome, parse_intent, run_query
from .sources.base import Adapter

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

HEALTH_HTML = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>price-compare</title></head>
<body>
<h1>price-compare</h1>
<p>Status: <strong>ok</strong> — version {version}</p>
<p>Database: <code>{db_url}</code></p>
</body>
</html>
"""


_CURRENCY_SYMBOL = {"GBP": "£", "EUR": "€", "USD": "$"}


def _gbp(minor: int, currency: str = "GBP") -> str:
    symbol = _CURRENCY_SYMBOL.get(currency.upper(), currency.upper() + " ")
    return f"{symbol}{minor / 100:,.2f}"


_DSN_CREDS_RE = re.compile(r"://[^/@]+:[^/@]+@")


def _safe_dsn(url: str) -> str:
    """Mask user:pass in a DSN before it reaches /health."""
    return _DSN_CREDS_RE.sub("://***@", url)


def _get_session(request: Request) -> Iterator[Session]:
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory() as session:
        yield session


# Module-level alias so FastAPI can resolve the annotation from module globals.
DbSession = Annotated[Session, Depends(_get_session)]


def default_adapters(settings: Settings, session: Session) -> list[Adapter]:
    """Build the live source set (kill switches respected)."""
    from .sources.allkeyshop import AllkeyshopAdapter
    from .sources.currys import CurrysAdapter
    from .sources.ebay import EbayItemAdapter
    from .sources.eneba import EnebaAdapter
    from .sources.hukd import HukdAdapter
    from .sources.pricespy import PriceSpyAdapter
    from .sources.scan import ScanAdapter

    adapters: list[Adapter] = [
        PriceSpyAdapter(),
        CurrysAdapter(),
        ScanAdapter(),
    ]
    if settings.allkeyshop_enabled:
        adapters.append(AllkeyshopAdapter())
    if settings.hukd_enabled:
        adapters.append(
            HukdAdapter(
                enabled=settings.hukd_enabled,
                recent_days=settings.hukd_recent_days,
            )
        )
    if settings.eneba_enabled:
        adapters.append(
            EnebaAdapter(
                enabled=settings.eneba_enabled,
                region=settings.eneba_region,
            )
        )
    if settings.ebay_enabled:
        adapters.append(EbayItemAdapter(enabled=settings.ebay_enabled))
    if settings.websearch_enabled:
        from .sources.websearch import WebSearchAdapter

        adapters.append(WebSearchAdapter(settings=settings))
    if settings.cache_enabled:
        from .sources.cache import CachedAdapter

        return [CachedAdapter(a, settings) for a in adapters]
    return adapters


def _llm_intent(query_text: str, settings: Settings) -> Intent | None:
    """Optional augmentation. Returns None whenever the edge is off or unreachable."""
    if not settings.llm_intent_enabled or not settings.llm_model:
        return None
    try:
        from .llm_edge import SearchIntent, make_intent_agent

        agent = make_intent_agent(model_name=settings.llm_model)
        outcome = agent.run_sync(query_text)
        parsed: SearchIntent = outcome.output
        base = parse_intent(query_text)
        f = parsed.filters
        return Intent(
            query_text=base.query_text,
            size_in=base.size_in if base.size_in is not None else f.size_in,
            resolution=base.resolution or f.resolution,
            panel=base.panel or f.panel,
            refresh_hz=base.refresh_hz or f.refresh_hz,
            max_price_minor=base.max_price_minor or f.max_price_minor,
        )
    except Exception:  # GPU down, schema retry exhausted, anything — never block search
        return None


def create_app(
    settings: Settings | None = None,
    *,
    session_factory: sessionmaker[Session] | None = None,
    adapters: list[Adapter] | None = None,
) -> FastAPI:
    settings = settings if settings is not None else Settings()
    if session_factory is None:
        engine = make_engine(settings)
        # Fresh-install bootstrap: without this the watchlist/dashboard routes
        # fail with "no such table" until something warms the query cache.
        Base.metadata.create_all(engine)
        session_factory = make_session_factory(engine)

    templates = Jinja2Templates(directory=TEMPLATES_DIR)
    templates.env.filters["gbp"] = _gbp

    app = FastAPI(title="price-compare", version=__version__)
    app.state.settings = settings
    app.state.session_factory = session_factory
    app.state.adapters = adapters

    def common(**extra: object) -> dict[str, object]:
        return {"settings": settings, "version": __version__, **extra}

    @app.get("/health", response_class=HTMLResponse)
    def health() -> HTMLResponse:
        return HTMLResponse(
            HEALTH_HTML.format(version=__version__, db_url=_safe_dsn(settings.db_url))
        )

    @app.get("/health.json")
    def health_json() -> JSONResponse:
        return JSONResponse({"status": "ok", "version": __version__})

    @app.get("/", response_class=HTMLResponse)
    def dashboard(
        request: Request,
        db: DbSession,
        q: str = "",
        source: str = "",
        sort: str = "newest",
        limit: int = 50,
    ) -> HTMLResponse:
        from sqlalchemy import func

        from .models import Offer, Product, Variant, WatchlistItem

        items = db.scalars(select(WatchlistItem).where(WatchlistItem.active.is_(True))).all()
        stmt = (
            select(Offer, Variant, Product)
            .join(Variant, Offer.variant_id == Variant.id)
            .join(Product, Variant.product_id == Product.id)
        )
        needle = q.strip()
        if needle:
            like = f"%{needle}%"
            stmt = stmt.where(Product.name.ilike(like) | Offer.retailer.ilike(like))
        src = source.strip()
        if src:
            stmt = stmt.where(Offer.source == src)
        if sort == "price_asc":
            stmt = stmt.order_by(Offer.price_minor.asc())
        elif sort == "price_desc":
            stmt = stmt.order_by(Offer.price_minor.desc())
        elif sort == "name":
            stmt = stmt.order_by(Product.name.asc(), Offer.price_minor.asc())
        else:
            stmt = stmt.order_by(Offer.fetched_at.desc())
        stmt = stmt.limit(max(1, min(limit, 100)))
        recent = db.execute(stmt).all()
        sources = sorted({s for s in db.scalars(select(Offer.source).distinct())})
        return templates.TemplateResponse(
            request,
            "index.html",
            common(
                items=items,
                offers_total=db.scalar(select(func.count()).select_from(Offer)) or 0,
                recent=recent,
                sources=sources,
                filters={"q": needle, "source": src, "sort": sort},
            ),
        )

    def relevance_reranker() -> Callable[[str, Sequence[str]], Sequence[int] | None] | None:
        """Strict LLM relevance filter over token-gated results (issue #5).

        None when disabled or the model is unresolvable — the deterministic
        gate always runs regardless (ADR 0004).
        """
        if not settings.llm_rerank_enabled:
            return None

        def rerank(query_text: str, names: Sequence[str]) -> Sequence[int] | None:
            from .llm_edge import rerank_relevant  # lazy: pydantic-ai import cost

            return rerank_relevant(query_text, names, model_name=settings.llm_model)

        return rerank

    @app.get("/query", response_class=HTMLResponse)
    def query_page(request: Request, db: DbSession, q: str = "") -> HTMLResponse:
        intent: Intent | None = None
        outcome: QueryOutcome | None = None
        if q.strip():
            intent = _llm_intent(q, settings) or parse_intent(q)
            adapters_to_use = (
                app.state.adapters
                if app.state.adapters is not None
                else default_adapters(settings, db)
            )
            outcome = run_query(adapters_to_use, intent, reranker=relevance_reranker())
            # Persist stored offers/history — a request session that never
            # commits would silently discard every stored row.
            db.commit()
        return templates.TemplateResponse(
            request, "query.html", common(q=q, intent=intent, outcome=outcome)
        )

    @app.get("/watchlist", response_class=HTMLResponse)
    def watchlist_page(request: Request, db: DbSession) -> HTMLResponse:
        from .models import Offer, Product, Variant, WatchlistItem

        rows = db.execute(
            select(WatchlistItem, Variant, Product)
            .join(Variant, WatchlistItem.variant_id == Variant.id)
            .join(Product, Variant.product_id == Product.id)
            .where(WatchlistItem.active.is_(True))
            .order_by(Product.name, Variant.label)
        ).all()
        best: dict[int, Offer | None] = {}
        for item, variant, _product in rows:
            offers = db.scalars(
                select(Offer)
                .where(Offer.variant_id == variant.id, Offer.in_stock.is_(True))
                .order_by(Offer.price_minor.asc())
            ).all()
            best[item.id] = offers[0] if offers else None
        return templates.TemplateResponse(request, "watchlist.html", common(rows=rows, best=best))

    @app.get("/watchlist/{item_id}/history", response_class=HTMLResponse)
    def watchlist_history(request: Request, item_id: int, db: DbSession) -> HTMLResponse:
        from .models import PriceHistory, WatchlistItem

        item = db.get(WatchlistItem, item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="watchlist item not found")
        points = db.scalars(
            select(PriceHistory)
            .where(PriceHistory.variant_id == item.variant_id)
            .order_by(PriceHistory.captured_at.desc())
            .limit(10)
        ).all()
        return templates.TemplateResponse(request, "history.html", common(points=points))

    @app.post("/watchlist/{item_id}/target")
    async def watchlist_set_target(
        request: Request, item_id: int, db: DbSession
    ) -> RedirectResponse:
        """Set (or clear, when blank) the alert target price of a watchlist item."""
        from .models import WatchlistItem

        item = db.get(WatchlistItem, item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="watchlist item not found")
        form = await request.form()
        raw = form.get("price", "")
        if not isinstance(raw, str):  # a file upload landed here instead
            raise HTTPException(status_code=400, detail="expected a form field")
        raw = raw.strip()
        if raw:
            try:
                pounds = float(raw)
            except ValueError:
                raise HTTPException(status_code=400, detail="price is not a number") from None
            if not 0 < pounds <= 1_000_000:
                raise HTTPException(status_code=400, detail="price out of range")
            item.target_price_minor = round(pounds * 100)
        else:
            item.target_price_minor = None
        db.commit()
        return RedirectResponse("/watchlist", status_code=303)

    @app.post("/watchlist/add")
    async def watchlist_add(request: Request, db: DbSession) -> RedirectResponse:
        """Track a product from a search result row (idempotent).

        Search results used to be dead ends: nothing in the UI could start
        tracking a product, so watchlist refreshes never saw anything real.
        """
        from .models import Product, Variant, WatchlistItem

        form = await request.form()

        def field(key: str) -> str:
            raw = form.get(key)
            return raw.strip() if isinstance(raw, str) else ""

        name = field("name")[:256]
        if not name:
            raise HTTPException(status_code=400, detail="name required")
        category = field("category")[:64] or "general"
        label = field("label")[:256] or "default"
        target_raw = field("target_price_minor")
        target = int(target_raw) if target_raw.isdigit() else None

        product = db.scalar(
            select(Product).where(Product.name == name, Product.category == category)
        )
        if product is None:
            product = Product(category=category, name=name)
            db.add(product)
            db.flush()
        variant = db.scalar(
            select(Variant).where(Variant.product_id == product.id, Variant.label == label)
        )
        if variant is None:
            variant = Variant(product_id=product.id, label=label)
            db.add(variant)
            db.flush()
        item = db.scalar(
            select(WatchlistItem).where(
                WatchlistItem.variant_id == variant.id, WatchlistItem.active.is_(True)
            )
        )
        if item is None:
            db.add(WatchlistItem(variant_id=variant.id, target_price_minor=target, active=True))
        elif target is not None and item.target_price_minor is None:
            item.target_price_minor = target
        db.commit()
        return RedirectResponse("/watchlist", status_code=303)

    @app.get("/digest", response_class=HTMLResponse)
    def digest_page(request: Request, db: DbSession) -> HTMLResponse:
        digest = build_digest(db, day=datetime.now(UTC).date())
        return templates.TemplateResponse(request, "digest.html", common(digest=digest))

    return app

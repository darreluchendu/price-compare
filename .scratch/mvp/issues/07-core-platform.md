# Core platform: scaffold, schema, migrations

Status: resolved (2026-12-17)
Type: build
Blocked by: none (stack locked in issues/05)

## Scope

- uv project scaffold: `pyproject.toml`, src layout, `uv.lock` committed, ruff + mypy + pytest configured; `uv run` for all entrypoints.
- Config module: data dir (gitignored SQLite file), source registry, Discord webhook placeholder, idealo daily call budget (500), polling intervals.
- SQLAlchemy 2.0 typed models per ADR 0002: products / variants / offers / price_history / evidence / watchlist (+ alerts state for ticket 09); Alembic initialised, first migration applied.
- FastAPI app skeleton serving a health page; APScheduler `BackgroundScheduler` with SQLite jobstore wired (empty job registry).
- Verifier-boundary scaffolding: numbers only enter render/alert paths via evidence-backed rows (stub verifier interface + first real check).

## Acceptance

- `uv run` boots the app and serves the health page; `alembic upgrade head` applies cleanly on a fresh file.
- ruff, mypy and pytest all pass (pytest includes a schema round-trip test).
- `uv.lock` committed; no secrets in the repo.

## Answer

Built and verified 2026-12-17. `pyproject.toml` (Python >=3.13, hatchling src layout, ruff/mypy-strict/pytest config), `src/price_compare/`: config.py (PC_-prefixed settings + SOURCE_REGISTRY per ADR 0003/0006), db.py (SQLite WAL engine, foreign_keys ON, session_scope), models.py (7 typed tables: products/variants/offers/price_history/evidence/watchlist_items/alerts — offers.evidence_id is NOT NULL, structurally enforcing ADR 0002), app.py (FastAPI factory, /health HTML + /health.json), scheduler.py (BackgroundScheduler + isolated SQLAlchemyJobStore file), verifier.py (Verifier protocol + PriceConsistencyVerifier first real check). Alembic initialised with autogenerate migration b9173ab58bc2. Tests: schema round-trip, evidence NOT NULL rejection, verifier tamper/pass, health page.

## Verification

- `uv run alembic upgrade head` on a fresh temp file: applied, all 7 tables + alembic_version present.
- ruff check + ruff format --check: clean. mypy strict: no issues (10 files). pytest: 5 passed.
- uvicorn smoke: GET /health.json → {"status":"ok","version":"0.1.0"}; GET /health → 200 HTML. Server stopped after test.
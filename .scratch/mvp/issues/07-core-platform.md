# Core platform: scaffold, schema, migrations

Status: open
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
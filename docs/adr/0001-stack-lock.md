# 0001 — Stack lock

Status: accepted (2026-12-17, ticket .scratch/mvp/issues/05-lock-stack-and-category.md)

## Context

The MVP is a personal, local-first price-comparison tool: on-demand "best product under budget" queries, a watchlist with price history, fake-discount detection and Discord alerts, minimal web UI. Research compared two credible stacks (`.scratch/mvp/research/01-best-modern-stack.md`): the recommended Python stack vs a TypeScript-on-Node runner-up (crawlee-js, Drizzle/Kysely, Hono/Fastify, Vercel AI SDK + Zod). Node 24 is installed and the owner knows TS, but splitting one tool across two ecosystems adds no value, and Python's scraping/data/LLM-edge ecosystem is deeper.

## Decision

- Language/runtime: **Python 3.13**, project/deps: **uv** (installed 0.11.32), `uv.lock` committed.
- Web: **FastAPI + Jinja2 + htmx** (server-rendered, no SPA build step; optional Alpine.js).
- Data: **SQLite + SQLAlchemy 2.0 (typed) + Alembic**; Pydantic v2 at edges only (see ADR 0002).
- Scraping: **Crawlee for Python** (HTTP + Playwright crawlers); plain **httpx + selectolax/lxml** for spot checks; stealth escalation **Patchright → Camoufox** only for a source that actually blocks.
- Scheduling: **APScheduler** `BackgroundScheduler` in-process (SQLite jobstore).
- LLM edges: see ADR 0004. Quality: **pytest + ruff + mypy**, `uv run` for all entrypoints.

## Consequences

- One runtime for CLI, service, scraper and scheduler; reproducible on Windows and WSL.
- htmx+Jinja keeps the UI deterministic (server-rendered from stored records) — the verifier boundary stays in one place.
- Stealth-browser infra is deliberately minimal until a source blocks; re-check per blocked site.
- Runner-up TS stack documented in research 01 if a future frontend is wanted.
# 01 — Best modern stack for the goal

Researched 17 Dec 2026 by the main agent (owner cancelled parallel subagents: cache contention on the single-GPU box). All claims cited; primary sources = official docs, source code, and the local Strata engine docs.

## Recommendation (TL;DR)

| Layer | Pick | Runner-up |
|---|---|---|
| Language / runtime | Python 3.13 (installed) | TypeScript on Node 24 (installed) |
| Project / deps | uv 0.11 (installed) | pdm |
| Web framework | FastAPI + Jinja2 | Litestar |
| Data layer | SQLite + SQLAlchemy 2.0 + Alembic | SQLModel (thin Pydantic+SQLAlchemy layer) |
| Scraping | Crawlee for Python 1.11 (HTTP + Playwright crawlers) | plain httpx + selectolax |
| Stealth browser (if blocked) | Patchright, then Camoufox | invisible-playwright |
| Scheduling | APScheduler 3.11 (BackgroundScheduler) in-process | Windows Task Scheduler |
| UI | FastAPI + Jinja2 + htmx | Streamlit (fastest, least control) |
| LLM edges | Strata/llama-swap `/v1/chat/completions` + `response_format: json_schema`, client = Pydantic AI | Instructor, BAML |
| Quality | pytest + ruff + mypy/pyright, uv.lock | — |

Rationale in one line: the handoff's proposed stack is right at its core (Python, SQLite, Playwright-family, local LLM); this recommendation keeps that core but replaces the tired edges with current best practice — uv instead of pip/venv, Crawlee instead of hand-rolled fetch loops, SQLAlchemy 2.0 typed instead of raw SQL or SQLModel's slower-moving layer, Pydantic AI instead of hand-rolled JSON parsing, htmx instead of a JS SPA for the minimal UI.

## Environment facts (verified on the box, 17 Dec 2026)

- Python 3.13.3, Node v24.16.0, uv 0.11.32 installed; no Bun; WSL2 Ubuntu available.
- Local LLM serving: llama-swap → strata.py serve (RX 7800 XT). Strata exposes an OpenAI-compatible API (see LLM edges below).
- Existing tooling culture: uv-compatible Python scripts, PowerShell + bash, task.py workflow (AGENTS.md).

## Per-layer evaluation

### Language / runtime — Python 3.13, runner-up TypeScript/Node 24

- Scraping, data wrangling and LLM-edge ecosystems are deepest in Python; the handoff already proposes it; Playwright/Crawlee first-class support.
- The owner also knows TypeScript (oh-my-pi is TS/Bun) and wants learning value — Node 24 is a credible alternative stack (below), but splitting the tool across two languages adds no value here. Python keeps one runtime for CLI, service, scraper and scheduler.
- Modern Python practice in 2026 is uv-managed, type-annotated, ruff-linted — this stack adopts all of it, so "Python" doesn't mean "legacy Python".

### Project management — uv

- uv 0.11.32 already installed; single tool for Python versions, venvs, deps, lockfiles (`uv.lock`), running scripts (`uv run`). Official docs: https://docs.astral.sh/uv/
- Runner-up pdm (PEP-compliant, plugin ecosystem) — no advantage here since uv is present and Astral also ships ruff (lint) which this stack uses.

### Web framework — FastAPI + Jinja2, runner-up Litestar

- FastAPI: async-first, Pydantic-native (the LLM-edge validation models are reused at the HTTP boundary), huge ecosystem, first-class OpenAPI docs for free. Official docs: https://fastapi.tiangolo.com/
- The UI is a *minimal local page* (handoff): server-rendered Jinja2 templates + htmx for interactivity beats bolting a JS SPA onto a personal tool. htmx: https://htmx.org/
- Runner-up Litestar (https://litestar.dev/) — faster benchmark-wise, more batteries; worth adopting only if the app outgrows FastAPI's shape.
- Streamlit (https://streamlit.io/) rejected as primary: fastest to a demo but fights the deterministic-core design (session-state UI, hard to keep evidence rows and verifier boundaries clean); fine as a throwaway dashboard later.

### Data layer — SQLite + SQLAlchemy 2.0 + Alembic

- Handoff's data model (products/variants/offers/price_history/evidence) is relational with heavy write-then-aggregate patterns → SQLite is right (local-first, single file, zero ops).
- SQLAlchemy 2.0 typed ORM (`Mapped[...]`, `select()` style) is the modern best practice for Python SQL: https://www.sqlalchemy.org/ ; Alembic for migrations: https://alembic.sqlalchemy.org/
- SQLModel 0.0.50 (https://sqlmodel.tiangolo.com/) merges Pydantic models with SQLAlchemy tables — attractive thin layer, but releases are slow-moving (0.0.x for years, last release cadence sparse). Runner-up if the owner wants less boilerplate; not the pick for a build meant to last.
- Pydantic v2 stays at the edges only (LLM output schemas, API request/response models) — keeps the hard rule "LLM never produces facts" structurally enforced: DB rows are SQLAlchemy objects, LLM output is validated Pydantic models that must map onto stored records.
- Optional later: DuckDB (https://duckdb.org/) attached over the SQLite file for analytics (price-history queries, spread stats) without moving data.

### Scraping — Crawlee for Python 1.11, fallback httpx + selectolax

- Crawlee (Apify): "a modern and modular web scraping framework… designed for both HTTP-only and browser-based scraping" (https://crawlee.dev/python/docs/introduction). Provides router, dataset/storage, session pool with rotation, automatic retries, proxy support, `PlaywrightCrawler`/`PuppeteerCrawler`-equivalents, and scrapy-compatible plumbing. Version 1.11 current (https://crawlee.dev/python/docs/quick-start).
- It directly implements the handoff's fetch ladder (JSON-LD → HTML parser → browser) with retries/sessions handled — this is the "cutting edge" piece worth learning vs hand-rolled `requests.get` loops.
- For one-off verification fetches (e.g. checking a single offer URL), plain httpx + selectolax/lxml is lighter; use both: Crawlee for ingestion pipelines, httpx for spot checks.
- Playwright itself remains the browser engine under Crawlee's browser crawlers: https://playwright.dev/python/

### Stealth browser (fallback when a site blocks) — Patchright, then Camoufox

- 2026 benchmarks (undetectedlabs.com/benchmark, Dec 2026 run): several Playwright-family stealth options pass mainstream bot checks — invisible-playwright (~89 score), camoufox headless (~86), patchright all in the top tier (https://undetectedlabs.com/blog/browser-automation-benchmark-2026; Patchright vs Camoufox compare: https://undetectedlabs.com/benchmark/compare/patchright-vs-camoufox).
- Patchright = drop-in stealth fork of Playwright (keeps the API, patches leaks): https://github.com/Kaliiiiiiiiii-VinnyD/patchright (verify exact repo at implementation). Camoufox = Firefox-based anti-detect: https://camoufox.com/
- Decision rule: start with vanilla Playwright via Crawlee (ticket 03 determines which sites actually block); escalate to Patchright, then Camoufox, only per blocked source. Personal tool, low volume — heavy fingerprint-spoofing infra is overkill unless a key aggregator blocks.

### Scheduling — APScheduler 3.11 in-process, OS-level fallback

- Watchlist snapshots = periodic jobs in a long-running personal service. APScheduler's userguide explicitly covers scheduler choice by environment; `BackgroundScheduler` (thread-based) works on Windows: https://apscheduler.readthedocs.io/en/latest/userguide.html
- Runner-up: Windows Task Scheduler triggering a `uv run` CLI job — more "ops", less in-process state; useful if the service should not be always-on.
- The handoff's "start history accumulating early" argues for always-on anyway → in-process APScheduler with a SQLite jobstore is the boring, correct pick.

### UI — FastAPI + Jinja2 + htmx

- Minimal local web page (handoff) → server-rendered templates, htmx for partial updates (price tables, digest feed), no build step, no SPA state to maintain. https://htmx.org/
- Optional Alpine.js for small client state if needed. A real JS framework (SvelteKit/React) is out of proportion for one user on localhost; the TS runner-up stack below is where a frontend would live if the owner ever wants one.

### LLM edges — Strata json_schema + Pydantic AI

Server side (local primary source — Strata docs `DETAILS.md`, lines 609–619, 1041):
- `response_format: {"type":"json_schema", ...}` supported on `/v1/chat/completions` (and `text.format` on `/v1/responses`). Schema must accept only JSON objects at the root; local `#` refs work, remote refs refused.
- **It is schema prompting followed by server validation, NOT grammar-constrained decoding** — one generation per request; malformed output returns HTTP 502 with `error.code: structured_output_failed`; invalid schema returns 400. `jsonschema>=4.23,<5` used for validation when installed.
- JSON formats combined with tools/MCP are refused → the intent-parser and any structured task must use `response_format`, not function/tool calling.
- Optional `"repair_latex_escapes": true` fixes LaTeX-escape breakage in math-heavy answers.
- Streaming buffers the answer until validated.

Client side — Pydantic AI (https://ai.pydantic.dev/ , https://pydantic.dev/docs/ai/):
- Type-safe, model-agnostic agent framework built by the Pydantic team: `output_type=<PydanticModel>` gives schema-validated structured output with built-in retry on validation failure (https://pydantic.dev/docs/ai/core-concepts/output).
- Local OpenAI-compatible servers are a documented pattern: its Ollama integration is "Ollama model implementation using OpenAI-compatible API" (https://pydantic.dev/docs/ai/models/ollama); `OpenAIChatModel` accepts custom configuration incl. base URL (https://ai.pydantic.dev/models/openai). Strata/llama-swap speak the same dialect → wire Pydantic AI at the llama-swap `/v1` base URL.
- This pairing satisfies hard rule 1 structurally: LLM emits schema-validated structure only; numbers come from the DB, never the model.

### Quality tooling — pytest, ruff, mypy/pyright

- pytest: https://docs.pytest.org/ ; ruff (Astral, same family as uv): https://docs.astral.sh/ruff/ ; type checking per PEP 12 style with mypy (https://mypy-lang.org/) or pyright (https://github.com/microsoft/pyright).
- `uv.lock` committed; `uv run` for all entrypoints — reproducible on the Windows box and in WSL.

## Runner-up stack (if the owner picks TypeScript for learning value)

Node 24 (installed; Bun not installed): crawlee-js (same framework, https://crawlee.dev/js/docs/introduction), Drizzle ORM or Kysely over SQLite (https://orm.drizzle.team/, https://kysely.dev/), Hono or Fastify for HTTP (https://hono.dev/, https://fastify.dev/), Vercel AI SDK with Zod schemas for LLM edges (https://ai-sdk.dev/), Playwright test-runner-style scrapers. Honest assessment: equally modern, but the owner would maintain two ecosystems (their omp extensions are TS; this tool would be TS too) — the deciding factor is which runtime they want to *learn more of*. Python's data/scraping ecosystem depth still tips it for this project.

## Design notes / risks carried into the build

1. Strata's json_schema is validate-after-generate, not constrained decoding → expect occasional 502 `structured_output_failed`; Pydantic AI's retry covers it. Keep schemas small, root-object-only, no tools+JSON combos.
2. `jsonschema>=4.23,<5` must be installed in the strata env for server-side validation to be strict (Strata DETAILS.md).
3. One GPU: the scraper/scheduler and any local-model calls contend for the same card — serialize LLM-edge calls; ingestion is mostly non-LLM.
4. Windows: APScheduler BackgroundScheduler is thread-based and fine; avoid assuming POSIX cron. Paths via `pathlib`; the repo already lives on NTFS.
5. htmx+Jinja keeps the UI deterministic (server-rendered from stored records) — the verifier boundary stays in one place.

## Sources

- Strata engine docs (local): C:/Users/darre/Documents/Projects/Strata/docs/DETAILS.md lines 609–619, 1039–1042 — response_format/json_schema semantics
- https://docs.astral.sh/uv/ (uv), https://docs.astral.sh/ruff/ (ruff)
- https://fastapi.tiangolo.com/ (FastAPI), https://litestar.dev/ (Litestar), https://streamlit.io/ (Streamlit)
- https://htmx.org/ (htmx), https://jinja.palletsprojects.com/ (Jinja2)
- https://www.sqlalchemy.org/ (SQLAlchemy 2.0), https://alembic.sqlalchemy.org/ (Alembic), https://sqlmodel.tiangolo.com/ + https://github.com/fastapi/sqlmodel/releases (SQLModel 0.0.50 status), https://docs.pydantic.dev/ (Pydantic v2)
- https://crawlee.dev/python/docs/introduction , https://crawlee.dev/python/docs/quick-start (Crawlee Python 1.11), https://crawlee.dev/js/docs/introduction (crawlee-js)
- https://playwright.dev/python/ (Playwright), https://camoufox.com/antibot-benchmark/ (Camoufox), https://undetectedlabs.com/blog/browser-automation-benchmark-2026 + https://undetectedlabs.com/benchmark/compare/patchright-vs-camoufox (2026 stealth benchmarks, Dec 9 2026 run)
- https://apscheduler.readthedocs.io/en/latest/userguide.html (APScheduler 3.11, scheduler choice), https://apscheduler.readthedocs.io/en/latest/modules/schedulers/background.html (BackgroundScheduler)
- https://ai.pydantic.dev/ , https://pydantic.dev/docs/ai/core-concepts/output (Pydantic AI structured output), https://pydantic.dev/docs/ai/models/ollama (OpenAI-compatible local servers), https://ai.pydantic.dev/models/openai (OpenAIChatModel config)
- https://orm.drizzle.team/ , https://kysely.dev/ , https://hono.dev/ , https://fastify.dev/ , https://ai-sdk.dev/ (TS runner-up stack)
- https://duckdb.org/ (optional analytics layer)
- Local facts: `python --version`, `node --version`, `uv --version`, `bun` absent, WSL2 distros (verified 17 Dec 2026); docs/handoff.md; CONTEXT.md
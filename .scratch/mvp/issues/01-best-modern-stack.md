# Best modern stack for the goal

Status: resolved
Type: research

## Question

What is the best modern stack for this tool — language, web framework, data layer, scraping tooling, scheduling, UI, LLM integration — given the goal: a personal price-comparison + recommendation tool with scraping-heavy ingestion, local-first data (SQLite-class), deterministic scoring, LLM edges via local models (schema-constrained JSON), watchlist scheduling, Discord webhook alerts, a minimal web UI, and a single Windows dev box?

The handoff proposes Python + SQLite + Playwright + FastAPI/Streamlit + a local LLM. Treat it as one candidate, not a constraint: the owner is a software developer who wants to learn cutting-edge modern best practices, so weigh current best practice and learning value alongside fit (scraping-ecosystem maturity, structured-output support for LLMs, async/parallel ingestion, Windows support, maintainability).

Deliverable: a recommended stack with per-layer picks, rationale, and runners-up, cited to primary sources (official docs, source code, first-party APIs).

## Answer

Recommended stack (full evidence + runners-up per layer: `.scratch/mvp/research/01-best-modern-stack.md`):

**Python 3.13 + uv · FastAPI + Jinja2 + htmx · SQLite + SQLAlchemy 2.0 + Alembic · Crawlee for Python 1.11 (Playwright underneath; Patchright→Camoufox stealth fallback only if a source blocks) · APScheduler in-process · Pydantic AI client against Strata/llama-swap `/v1` with `response_format: json_schema` · pytest + ruff + mypy.**

Key facts behind it: uv/Python 3.13/Node 24 already installed; Strata's json_schema is *validate-after-generate, not grammar-constrained decoding* (502 `structured_output_failed` on malformed output; JSON+tools refused → use response_format, not function calling), so Pydantic AI's built-in validation+retry is the correct client; SQLModel exists (0.0.50) but moves slowly → SQLAlchemy 2.0 typed as the durable pick; 2026 stealth benchmarks put Patchright/Camoufox/invisible-playwright in the top tier — escalate only per blocked site. TypeScript-on-Node runner-up stack documented for the owner's learning-value angle; Python's scraping/data ecosystem depth tips the recommendation.
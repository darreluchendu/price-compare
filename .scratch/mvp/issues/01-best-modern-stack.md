# Best modern stack for the goal

Status: open
Type: research

## Question

What is the best modern stack for this tool — language, web framework, data layer, scraping tooling, scheduling, UI, LLM integration — given the goal: a personal price-comparison + recommendation tool with scraping-heavy ingestion, local-first data (SQLite-class), deterministic scoring, LLM edges via local models (schema-constrained JSON), watchlist scheduling, Discord webhook alerts, a minimal web UI, and a single Windows dev box?

The handoff proposes Python + SQLite + Playwright + FastAPI/Streamlit + a local LLM. Treat it as one candidate, not a constraint: the owner is a software developer who wants to learn cutting-edge modern best practices, so weigh current best practice and learning value alongside fit (scraping-ecosystem maturity, structured-output support for LLMs, async/parallel ingestion, Windows support, maintainability).

Deliverable: a recommended stack with per-layer picks, rationale, and runners-up, cited to primary sources (official docs, source code, first-party APIs).
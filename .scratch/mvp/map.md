# Wayfinder map: price-compare MVP

## Destination

A running personal price-comparison & recommendation tool in this repo: on-demand "best product under budget" queries plus a watchlist with price history, fake-discount detection and Discord alerts, plus a minimal web UI — one pilot category, 3–5 source adapters, evidence-traceable recommendations, deterministic core with LLM only at the edges. Sources: any retailer that ships to the UK (amended 2026-12-17; the handoff said UK-only), landed cost includes delivery + import charges.

## Notes

- Domain: personal deal-hunting tool. Owner is the sole user — a software developer hunting the best/cheapest deals and wanting to stay current on the best deals on the internet.
- **Execution is in scope** (owner instruction 2026-12-17): this effort overrides wayfinder's plan-only default — the map carries build work through to a running MVP, not just decisions.
- Owner wants a modern stack with cutting-edge best practices and learning value; the handoff's proposed stack (Python + SQLite + Playwright + FastAPI/Streamlit) is a candidate, not a constraint — see ticket "Best modern stack for the goal".
- Skills every session: /grilling + /domain-modeling for decision tickets; the /research skill for research tickets. Hard rules bind all work — see docs/handoff.md ("Hard rules"): LLM never produces prices or facts; every user-visible claim is an evidence row; a verifier checks numbers before render; ranking is commission-independent; store links/facts/scores, not copied review text.
- Settled at charting (2026-12-17): destination above; MVP includes both modes + alerts + minimal web UI; alerts via Discord webhook; category-agnostic architecture with one evidence-chosen pilot category (owner has no preference); repo = price-compare, local-markdown tracker in .scratch/mvp/.
- Research assets live in .scratch/mvp/research/NN-<slug>.md; parallel research agents write files without git operations — resolutions get committed with their ticket updates.
- Owner also wants oh-my-pi plugins/extensions that help this project and improve the dev workspace generally — see ticket "oh-my-pi plugins for this project and the dev workspace" (instrumental research; does not gate the stack lock).

## Decisions so far

<!-- one line per closed ticket: enough to judge relevance, then zoom the link for the detail the ticket holds -->

- [Best modern stack for the goal](issues/01-best-modern-stack.md) — Python 3.13 + uv · FastAPI + Jinja2 + htmx · SQLite + SQLAlchemy 2.0/Alembic · Crawlee (Playwright; Patchright→Camoufox fallback) · APScheduler · Pydantic AI ↔ Strata json_schema (validate-after-generate — design retries); TS-on-Node runner-up documented.
- [Pilot category for the MVP](issues/02-pilot-category.md) — 4K monitors (runners-up GPUs, SSDs): cleanest variant structure, deepest review ecosystem (RTINGS/Which?), structured spec sheets on PriceSpy/idealo, high volatility; suggested MVP sources PriceSpy + idealo + Scan + Ebuyer + OcUK/Currys.
- [Other useful functionality for a personal deal-hunting tool](issues/04-useful-functionality.md) — 15 candidates cited; shortlist: HUKD ingestion + watchlist matcher + daily digest + real-discount badge + cross-border landed-cost check, with expiry tracking and pre-alert re-check as guardrails.
- [Source feasibility and terms](issues/03-source-feasibility.md) — idealo official MCP Trial (free, 500 calls/day) is the primary aggregator; PriceSpy low-volume polling (ToS personal-use only); OcUK JSON-LD + Currys/Scan Crawlee as retailer adapters; SerpAPI Free/$25 for Google Shopping; Amazon/Which? avoided (ToS bans); Keepa paid-only ≥€49/mo deferred. UK landed cost: ≤£135 seller-collected VAT, >£135 import VAT+duty, monitors 0% duty (HS 8528). Findings: research/03-source-feasibility.md.
- [oh-my-pi plugins for this project and the dev workspace](issues/06-omp-plugins.md) — workspace already well-equipped (ai-workspace skills + task-guard + omp built-ins); no installs now. At build time: `playwright` (+ optional `logfire`) from the official Claude-compatible marketplace; paid scraping-SaaS plugins skipped (ToS risk vs ticket 03 stance); custom extensions/hooks deferred until friction shows. Findings: research/06-omp-plugins.md.
- [Lock the stack and pilot category](issues/05-lock-stack-and-category.md) — grilled + confirmed with owner 2026-12-17: Python 3.13+uv / FastAPI+Jinja2+htmx / SQLite+SQLAlchemy2.0+Alembic / Crawlee-Playwright / APScheduler / Pydantic AI↔Strata json_schema; pilot = 4K monitors; sources idealo→PriceSpy+OcUK→Currys/Scan+SerpAPI (HUKD in MVP, gated on ToS check); landed-cost + guardrails in MVP; edges on existing llama-swap/strata (model benched at build time). ADRs 0001–0005 in docs/adr/; execution tickets issues/07–11.
- HUKD ingestion (issues/11) — gate FAILED 2026-12-17 (GTC §4.1 misuse clause; no official RSS/API; AI-UA robots blocks; research/11-hukd-tos-validation.md); **owner chose override**: ingestion proceeds under ADR 0006 mitigations (robots-allowed paths only, own UA low volume, links/facts/scores only, evidence rows, kill switch). Ticket un-parked, blocked by 09.
- [Core platform](issues/07-core-platform.md) — BUILT 2026-12-17: uv/py3.13 src layout, 7-table schema (offer.evidence_id NOT NULL = ADR 0002 structural), alembic migration, FastAPI health, APScheduler jobstore skeleton, verifier interface + price-consistency check; ruff/mypy-strict/pytest green, smoke-tested. Next: 08 sources.
- [Sources](issues/08-sources.md) — BUILT + live-verified 2026-12-17 (resolved): 6 adapters (idealo MCP-OAuth, PriceSpy categories, OcUK JSON-LD, Currys, Scan DOM, SerpAPI) on shared Adapter protocol; store_offers→Evidence+Offer+PriceHistory; CallBudget + SourceCallLog migration; 18 fixture tests green, ruff/mypy clean. Live: ocuk £699.95, pricespy 21 offers, currys £269, scan £178.99. idealo/SerpAPI await owner credentials (non-blocking). Next: 09 matching.
- [Matching, scoring, landed cost, alerts, digest](issues/09-matching-alerts.md) — BUILT 2026-12-17 (resolved): deterministic matcher (GTIN→MPN→attribute-score fallback, ADR 0007), per-category YAML scoring config (config/scoring/monitors.yaml), UK landed cost (≤£135 seller-VAT; >£135 import VAT+duty, HS8528 0%) with evidence row, DiscountClaim/LandedCost verifiers added to price-consistency, guarded alert pipeline (cooldown+expiry+pre-fire re-fetch, fail-closed, failed sends retryable, real-HTTP webhook test), stored-rows-only daily digest, LLM intent/explainer edges (Pydantic AI ↔ strata json_schema, offline-tested). 38 new tests, ruff/mypy-strict/pytest green (56 total). Live Discord webhook awaits owner URL. Next: 10 UI (11 HUKD unblocked).

## Not yet specified

Cleared into execution tickets 2026-12-17:

- Exact data schema + adapter interface → `issues/07-core-platform.md` (schema/models/migrations) + `issues/08-sources.md` (adapter interface).
- Matching strategy for 4K monitors (GTIN/MPN availability, tiebreaks), scoring features / per-category YAML → `issues/09-matching-alerts.md`.
- LLM edge design (intent-parser schema, explainer prompts, verifier rules) → `issues/09-matching-alerts.md`; runtime locked in ADR 0004 (llama-swap/strata), concrete model chosen at build time via `strata bench`.
- HUKD ToS/robots validation (gate for `issues/11-hukd.md`) → run inline before that ticket starts.

Cleared into ticket 09 (built 2026-12-17, ADR 0007 + issues/09 design section): watchlist mechanics (cooldown 24h / expiry 72h / min-discount-vs-history 5% guardrails in config/scoring/monitors.yaml; alert content = price+target+URL+evidence+expiry) and cross-border landed-cost folding (landed_cost.py, evidence row per computation).

Still open (owned by execution tickets):

- Web UI scope and pages (needs the core pipeline working).
- SerpAPI purchase decision (needs source research verdicts).
- MVP build order + execution tickets (graduates once stack/category locked).

## Out of scope

- Public or multi-user product; affiliate, disclosure or redistribution obligations — personal tool only (handoff, Decided).
- Retailers that do not ship to the UK.
- Categories beyond the one pilot (post-destination; architecture stays category-agnostic so more can be added as a later effort).
- Mobile/native apps.
- More than 3–5 source adapters in the MVP.
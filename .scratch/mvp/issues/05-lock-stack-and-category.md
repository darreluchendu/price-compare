# Lock the stack and pilot category

Status: resolved
Type: grilling
Blocked by: 01, 02, 03, 04

## Question

With research 01–04 in hand, confirm with the owner: the final stack (per-layer picks from "Best modern stack for the goal"), the pilot category (from "Pilot category for the MVP"), the MVP source set (from "Source feasibility and terms"), and which extra features from "Other useful functionality for a personal deal-hunting tool" make the MVP cut. Then fix the MVP build order (execution plan) and propose ADRs for hard-to-reverse choices.

Output: locked decisions recorded here + execution tickets created from the fog.

## Answer

Grilled with owner 2026-12-17 (rounds via ask-forms; owner confirmed shared understanding, then authorised recording + build start).

**Locked decisions:**

- **Stack** (per ADR `docs/adr/0001-stack-lock.md`): Python 3.13 + uv · FastAPI + Jinja2 + htmx · SQLite + SQLAlchemy 2.0 + Alembic (ADR 0005) · Crawlee for Python / Playwright, Patchright→Camoufox escalation only per blocked source · APScheduler in-process · pytest/ruff/mypy. TS-on-Node runner-up rejected (two ecosystems, one tool).
- **Pilot category**: 4K monitors.
- **MVP source set** (ADR `docs/adr/0003-source-set-and-tos-stance.md`): all five, built core-three-first — idealo MCP (primary) → PriceSpy + OcUK → Currys/Scan + SerpAPI. Amazon/Which? avoided; Keepa deferred; paid scraping SaaS rejected as default (ToS stance). **HUKD in MVP** (owner override of fast-follow recommendation), gated on a ToS/robots validation run before its build ticket executes.
- **Feature cut**: watchlist matcher + digest + real-discount badge + cross-border landed-cost check + guardrails (expiry tracking, pre-alert re-check) — all in MVP.
- **Data model** (ADR `docs/adr/0002-evidence-rows-and-verifier-boundary.md`): evidence rows for every user-visible number; Pydantic v2 at edges only; verifier before render/alert; commission-independent ranking.
- **LLM edges** (ADR `docs/adr/0004-llm-edges-local-json-schema.md`): existing llama-swap/strata `response_format: json_schema` + Pydantic AI client with retry; concrete model chosen at build time via `strata bench`; edge calls serialized on the one GPU.
- **ADRs**: all five proposed written to `docs/adr/` (0001–0005), owner chose `docs/adr/` over tracker-local storage.
- **Execution tickets** (~5 grouped, owner pick): `issues/07-core-platform.md`, `issues/08-sources.md`, `issues/09-matching-alerts.md`, `issues/10-ui.md`, `issues/11-hukd.md`.
- **Build order** (owner confirmed): scaffold → schema/migrations → idealo → PriceSpy+OcUK → Currys/Scan+SerpAPI → matching/scoring/landed-cost → alerts/guardrails/digest → UI; HUKD parallel-tracks after its ToS check passes.
# Sources: five adapters in confirmed order

Status: open
Type: build
Blocked by: 07-core-platform

## Scope

Adapters per ADR 0003, built and landed in this order:

1. **idealo MCP (Trial)** — primary aggregator; scheduler budgets ≤500 calls/day; schema-structured offers → products/variants/offers + evidence rows.
2. **PriceSpy** — low-volume polling within ToS §1.2 personal-use; review-backed evidence (links/facts/scores, never copied review text).
3. **OcUK** — JSON-LD over plain HTTP (httpx + parser); easiest adapter, validates the evidence pipeline end-to-end.
4. **Currys / Scan** — Crawlee (Playwright) adapters where JSON-LD/HTML paths fall short; robots compliance; stealth escalation (Patchright→Camoufox) only if a site actually blocks.
5. **SerpAPI** (Free 250/mo) — Google Shopping coverage adapter.

Cross-cutting: one adapter interface (fetch → parse → normalise → store offer + evidence row); fetch ladder JSON-LD → HTML parser → browser; httpx spot-check utility for single-offer verification.

## Acceptance

- For sample 4K-monitor products, each landed adapter stores offers with evidence rows (URL, fetched-at, payload reference).
- idealo call budget enforced in the scheduler (no day exceeds 500).
- Each adapter has a pytest covering parse/normalise on a saved fixture payload (no live calls in CI).
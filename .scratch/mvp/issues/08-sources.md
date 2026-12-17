# Sources: five adapters in confirmed order

Status: resolved (2026-12-17; idealo + SerpAPI adapters built, live verification deferred pending owner credentials)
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

## Resolution (2026-12-17)

Built `src/price_compare/sources/`: shared `Adapter` protocol (`Hit`/`ParsedOffer`), `store.py` (store_offers → Evidence + Offer + PriceHistory), `budget.py` (CallBudget; idealo ≤500/day enforced via SourceCallLog, migration 368b48fcf6c1), and six adapters: idealo (MCP OAuth DCR+PKCE client + adapter + `python -m price_compare.sources.idealo` CLI), pricespy, ocuk, currys, scan, serpapi.

Deviations from ticket: raw Playwright headless-shell instead of Crawlee (single render singleton in `browser.py`, selector-based waiting; simpler, same capability); selectolax 1.0 (lexbor backend — `.parser` removed in 1.0).

Tests: `tests/test_sources.py` — 18 fixture-only tests (no live calls in CI), full suite green; ruff + mypy-strict clean.

Live verification 2026-12-17 (4/6 sources):
- ocuk: search ✓ (Acer CE320QKX), offers ✓ £699.95 via JSON-LD.
- pricespy: category-word-match search ✓ (45 monitor hits; robots-allowed, never /search?*), offers ✓ 21 (Xbox Series S p=5513058).
- currys: search ✓ 17 hits (`/search?q=` discovered from homepage form), offers ✓ £269 MSI monitor.
- scan: search ✓ 125 hits, offers ✓ £178.99 in_stock. No JSON-LD on product pages → DOM `.product-prices` parse; renders need selector waits, not fixed delays.
- Bug fixed during verification: image-only anchors poisoned href dedupe before the titled duplicate (scan/currys) — dedupe now happens after the title check.

Deferred (owner credentials needed, non-blocking): SerpAPI needs `PC_SERPAPI_KEY`; idealo needs one-time browser OAuth (`uv run python -m price_compare.sources.idealo`). Both adapters code-complete with fixture tests.
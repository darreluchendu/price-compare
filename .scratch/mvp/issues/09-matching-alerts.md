# Matching, scoring, landed cost, alerts, digest

Status: resolved (2026-12-17; built: deterministic matcher + per-category YAML scoring, landed cost + evidence row, DiscountClaim/LandedCost verifiers, guarded Discord alert pipeline w/ expiry+cooldown+pre-fire re-check, stored-rows-only digest, LLM intent/explainer edges — ADR 0007; SerpAPI/idealo deferred pending owner credentials)
Type: build
Blocked by: 08-sources (needs ≥2 live sources)

## Scope

- **Watchlist matcher** for 4K monitors: GTIN/MPN where available, variant-aware fallback (size/panel/refresh-rate), tiebreaks; per-category YAML scoring config (first category: monitors).
- **Landed-cost check** per ticket 03 UK rules: ≤£135 seller-collected VAT; >£135 import VAT (value+shipping/insurance) + duty; monitors HS 8528 = 0% UKGT (TV-reception 14%); re-check LVI reform outcome before launch.
- **Verifier**: real checks (price consistency across sources, discount-vs-history claims, landed-cost math) run before render/alert — per ADR 0002.
- **Discord alerts**: webhook delivery with expiry tracking + pre-alert re-check (re-fetch the offer before firing); alert state persisted.
- **Daily digest**: watchlist moves, new best-under-budget candidates, HUKD matches (once ticket 11 lands).
- **LLM edges** (ADR 0004): intent-parser schema (query → filters), explainer prompts; Pydantic AI ↔ strata `json_schema` with retry; model chosen via `strata bench`; edge calls serialized on the GPU.

## Acceptance

- End-to-end: a real price drop on a watchlisted monitor fires exactly one guarded Discord alert (pre-check passes, deal not expired) with evidence links.
- Landed cost correct for a >£135 example (VAT+duty computed, evidence row stored).
- Verifier rejects a doctored price in a test fixture; digest renders from stored rows only.

## Design (2026-12-17, ADR 0007)

Modules under `src/price_compare/`:

- `matching.py` — deterministic pipeline per ADR 0007: `normalize_code`, `extract_monitor_attrs` (size/resolution/panel/refresh from names), `match_candidate(name, gtin, mpn, product, variant_label) -> MatchResult|None` (status gtin|mpn|attributes, score, reasons; contradicting required attribute ⇒ None).
- `category_config.py` + `config/scoring/monitors.yaml` — PyYAML-loaded, validated `CategoryConfig`: landed-cost constants (threshold 13500p, VAT 20%, duty by HS chapter), scoring weights, alert guardrails (cooldown_hours, default_expiry_hours, min_discount_pct_vs_history).
- `landed_cost.py` — `landed_cost(goods_minor, *, shipping, insurance, ...) -> LandedCost` (seller-VAT ≤£135; else import VAT on goods+shipping+insurance + duty on goods); returns evidence dict (kind=`landed_cost`) for an Evidence row.
- `verifier.py` additions — `DiscountClaimVerifier` (claim vs history-window max), `LandedCostVerifier` (recompute math); existing `PriceConsistencyVerifier` unchanged.
- `alerts.py` — `AlertTransport` protocol (`HttpxWebhookTransport`, `InMemoryTransport`); `evaluate_and_fire(session, item, *, config, offers, transport, now, prefetch=None)`: trigger (cheapest in-stock ≤ target) → cooldown/active-alert guard (exactly-once) → verifiers → `prefetch` re-fetch re-check (suppress if deal gone) → persist Alert(fired, expires_at) → send with evidence links; send failure ⇒ status=failed. `expire_stale(session, now)` marks past-expiry alerts.
- `digest.py` — `build_digest(session, day)` from stored rows only: watchlist moves (PriceHistory today-vs-yesterday), new best-under-budget candidates; `render_digest` → markdown with evidence URLs.
- `llm_edge.py` — `SearchIntent`/`Filters` pydantic schemas; Pydantic AI agent factory (OpenAI-compatible → llama-swap/Strata, validate-after-generate retry); tests use schema round-trips + fake transport, never live GPU in CI.
- No schema migration needed (Alert/Evidence/PriceHistory tables suffice).

Acceptance mapping: (1) e2e alert test = real SQLite session + InMemoryTransport + stubbed prefetch; HTTP delivery proven by a localhost `http.server` test. (2) landed-cost fixture with evidence row. (3) doctored-price fixture through the pipeline. Live Discord webhook + idealo/SerpAPI remain owner-credential deferred.
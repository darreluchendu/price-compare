# Matching, scoring, landed cost, alerts, digest

Status: open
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
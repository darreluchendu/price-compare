# Handoff: Personal Price Comparison & Recommendation Tool

Handoff · 17 December 2026 · Owner: Darrel

## Goal

A personal app that (1) finds and compares the cheapest landed prices for a product across UK retailers and (2) recommends the best product under a given budget, with traceable evidence. Deterministic wherever possible; LLM only where input is messy text.

## Status

Design only. No code, no schema, no category chosen yet.

## Decided

- Personal tool, not a public product. Scraping is acceptable; no affiliate, disclosure or redistribution obligations.
- Deterministic core. The LLM is used only at the edges.

## Proposed, not yet confirmed

- Python + SQLite (replaces Postgres), Playwright for JS-heavy pages.
- CLI plus a minimal local web page (FastAPI + HTML, or Streamlit).
- Local model with schema-constrained JSON output for the LLM tasks.
- MVP: one category, UK only, 3-5 sources.

## Hard rules

1. The LLM never produces prices or facts. It emits schema-validated structure, or prose built from stored records.
2. Every claim shown to the user is an evidence row: `{claim, value, source_url, retrieved_at}`.
3. A verifier checks every number in an explanation against the DB before rendering.
4. Ranking is independent of any commission.
5. Store links, extracted facts and scores, not copied review text.

## Pipeline

1. **LLM:** query → `{category, budget, constraints, weights}`. Schema-validated, user-editable.
2. **SQL:** filter by category and landed price ≤ budget.
3. **Deterministic scoring** over structured features.
4. **LLM:** explain the top 3-5 using only attached evidence.
5. **Verifier:** check claims against the DB; render with retrieved-at timestamps.

Two modes:

- **On-demand:** e.g. best 4K monitor under £400 → fetch live offers → score → explain.
- **Watchlist:** cron snapshots prices for tracked products → price history, alerts, fake-discount detection. History only accumulates once this runs, so start it early.

## Deterministic vs LLM

| Deterministic | LLM (edges only) |
| --- | --- |
| Price ingestion, currency/VAT normalisation | Intent parsing (query → constraints + weights) |
| Landed cost = price + delivery (+ unit price) | Spec extraction from messy listing/review text, only when parsers return junk |
| Cheapest-offer ranking, budget filter | Product-matching tiebreak when identifiers are missing |
| Price history, fake-discount check vs real history | Explanation of top results from evidence rows |
| Weighted scoring from per-category YAML |  |
| Evidence storage and verifier |  |

## Data layer

One adapter per source, one interface: `fetch(query_or_url) -> list[Offer]`.

`Offer = {gtin, mpn, title, price, delivery, currency, in_stock, url, retrieved_at}`

Fetch order per retailer:

1. schema.org JSON-LD (often has everything)
2. Site-specific HTML parser
3. Playwright for JS-heavy pages
4. LLM spec extraction only if 1-3 return junk

Sources:

- **Aggregators first:** PriceSpy UK, idealo, Google Shopping. One adapter covers many retailers; hit individual shops only to verify and get delivery cost. They block bots harder, so budget time. SerpAPI Shopping is the paid fallback.
- **Amazon:** scraping is painful. Use Keepa for history, or skip at first.
- **Independent evidence:** RTINGS, Notebookcheck, Which?, manufacturer specs, rating aggregates weighted by review count.

Verify current terms and availability of every source before building on it.

## Data model (SQLite)

- `products`: canonical model (brand, model, category)
- `variants`: storage/colour/region SKUs under a product. Must be separate or comparisons are wrong.
- `offers`: current offers per variant
- `price_history`: timestamped snapshots
- `evidence`: `{claim, value, source_url, retrieved_at}`

## Matching (main risk)

1. GTIN/EAN/MPN exact match
2. Normalised brand + model string
3. Embedding or LLM tiebreak on leftovers only, flagged low confidence in the UI

## Scoring

Score = weighted sum of normalised features: value (spec per £), Bayesian-averaged rating, spec fit, price vs 90-day median. Weights and features live in per-category YAML. Every component is stored, so the explanation is a score breakdown table that links each claim to its evidence row.

## Build order

1. SQLite schema
2. Two adapters for one category, plus matching
3. Landed-cost comparison CLI, no LLM. Already a useful price comparer and tests the hard part first.
4. Scoring config for that category
5. LLM intent parser, then explainer + verifier
6. Watchlist cron and alerts
7. More categories and sources

## Risks

- Variant collapse (colour/storage SKUs merged into one product)
- Stale prices: always show retrieved-at and re-check before display
- Aggregator bot-blocking and site layout changes breaking adapters
- “Best” differs per category, so scoring must be per-category config
- Fake discounts: compare the was-price to real history, not the listed was-price

## Open questions

1. **Which category first?** Blocks the review sources, score features and schema details.
2. Which local model and runtime for the LLM edges?
3. Alert channel for the watchlist (email, push, other)?
4. Which 3-5 retailers/aggregators for the MVP?

## Next actions

1. Pick the first category.
2. Draft the SQLite schema and the adapter interface.
3. Build steps 1-3 above and test matching on real offers before adding any LLM.

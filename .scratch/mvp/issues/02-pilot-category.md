# Pilot category for the MVP

Status: resolved
Type: research

## Question

Which single product category should the MVP cover? The owner has no category preference — pick on evidence. Criteria: UK + UK-shipping source coverage (aggregators and direct retailers), review/evidence ecosystem (e.g. RTINGS, Which?, manufacturer specs), variant-collapse risk (storage/colour/region SKUs), spec comparability for deterministic scoring, price volatility (watchlist value), and scraper feasibility. Candidates worth surveying: 4K monitors, GPUs, laptops, phones, SSDs, CPUs, headphones, …

Deliverable: a ranked recommendation with per-criterion evidence.

## Answer

**Winner: 4K monitors** (category = monitors, initial scope 4K). Runners-up: **GPUs** (#2), **SSDs** (#3).

Monitors are the only candidate strong on every criterion at once: lowest variant-collapse risk (one model number ≈ one SKU; no storage/colour/region SKU ladders — the handoff's main risk), deepest review ecosystem (RTINGS 423+ monitors tested with standardised measurements; Which? UK lab), fully structured spec sheets on PriceSpy (3,149 products) and idealo (2,799) enabling deterministic scoring without LLM extraction, per-product price-history graphs plus large cross-shop spreads (Dell S2725QC: £269 Amazon vs £361.55 eBay same day) for watchlist value, and a validated scraper path (aggregator-first; OcUK serves JSON-LD with GTIN+MPN over plain HTTP; Currys/Scan/Argos need the Playwright path or deprioritisation).

GPUs lose on product granularity (a dozen+ AIB card SKUs per chip, verified on OcUK — ambiguous ranking unit); SSDs lose on review ecosystem (no RTINGS-class lab data) despite clean capacity-tier variants and extreme current volatility; headphones fail spec comparability; laptops/phones fail variant structure; CPUs have the weakest watchlist value.

Suggested MVP sources: PriceSpy UK, idealo UK, Scan, Ebuyer, plus OcUK or Currys; evidence from RTINGS + Which? + manufacturer specs; Amazon history via CamelCamelCamel UK/Keepa.

Full evidence, per-criterion score table, scraper-verification results, and source list: `.scratch/mvp/research/02-pilot-category.md`
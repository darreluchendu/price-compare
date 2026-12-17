# 0006 — HUKD ingestion: owner stance override

Status: accepted (2026-12-17, owner decision on ticket .scratch/mvp/issues/11-hukd.md)
Amends: ADR 0003 (source set and ToS-respecting stance)

## Context

The ticket-11 gate validated HUKD (HotUKDeals / Pepper Deals Ltd.) against ADR 0003's ToS-respecting stance and **failed** it (`research/11-hukd-tos-validation.md`):

- GTC §4.1 deems it misuse to "reproduce, copy, make available to third parties … or otherwise interfere with the Platform Offers without authorization" — automated ingestion of deal content is unauthorised reproduction.
- No official machine-readable channel exists (no RSS/API/developer route; `/alerts/feed` is an HTML settings page).
- robots.txt allows generic UAs on deal pages but Disallows `/search`, `/wl/*` and parameterised URLs, and explicitly blocks every listed AI/agent UA (GPTBot, ClaudeBot, anthropic-ai, PerplexityBot, FirecrawlAgent, …) — a clear anti-agent stance.

The owner was presented with five options (close / inbox-alert ingestion / manual paste / licensing approach / override) and chose **override**. This is not legal advice; the owner accepts the residual risk knowingly.

## Decision

HUKD ingestion proceeds in MVP (ticket 11) despite the terms conflict, under these mitigations:

1. **robots-allowed paths only**: fetch deal/thread pages that `User-agent: *` permits; never `/search`, `/wl/*`, parameterised URLs (`?layout=`, `?sortBy=`, `?priceFrom=` …), or any Disallowed path.
2. **Own UA, low volume**: identify as the personal tool's own UA (not impersonating a listed bot); poll at the lowest frequency that keeps the digest useful; honour 429/503 with backoff and stop on repeated blocks.
3. **Minimal content**: store links, facts and scores (deal title, price, retailer, temperature, URL, fetched-at) per the project hard rule — never copied review/comment text, never republish HUKD content onward.
4. **Evidence rows** per ADR 0002: every HUKD-derived number carries its source URL and fetch timestamp.
5. **Kill switch**: if Pepper contacts us, blocks the site, or the owner changes their mind, ticket 11 closes and the feature is removed; the rest of the MVP is unaffected (HUKD is additive).

## Consequences

- ADR 0003's blanket ToS stance now has a documented, owner-approved exception limited to HUKD; Amazon/Which?/Keepa positions are unchanged.
- Residual risk (account/site action against the owner's HUKD account if ingestion is tied to one; terms-violation exposure) is accepted by the owner.
- The digest/alerts pipeline must treat HUKD as an optional source: no core feature depends on it.
# Other useful functionality for a personal deal-hunting tool

Status: resolved
Type: research

## Question

The owner is the only user: a software developer personally hunting the best/cheapest deals and wanting to stay up to date on the best deals on the internet. Beyond the handoff's scope (price comparison, budget recommendations, watchlist, fake-discount detection, alerts), what functionality would materially help that goal?

Survey how deal-hunters actually find deals today — deal forums/aggregators (e.g. HotUKDeals), Reddit deal threads, retailer newsletters/RSS, browser extensions, deal calendars and Black-Friday trackers, price-history tools (Keepa, Camelcamelcamel), community curation/voting — and what a personal tool could do with them: deal-aggregator ingestion, deal-quality/vote signals, a "best deals right now" digest, cross-border shipping checks, spec-driven "worth it?" verdicts, …

Deliverable: a candidate feature list with value/effort notes and citations, so the owner can pick which graduate into MVP scope.

## Answer

15 candidate features surveyed from how deal-hunters actually work (HotUKDeals RSS + temperature voting verified live, Keepa/camelcamelcamel history framing, Slickdeals curation, retailer RSS/newsletter archives, GOV.UK import-VAT rules), each with value/effort notes and citations. Full list + evidence: `.scratch/mvp/research/04-useful-functionality.md`.

Suggested shortlist for the owner (~5, the "stay up to date" spine): (1) HUKD deal-forum ingestion with vote signals, (2) watchlist↔forum matcher (GTIN/MPN — reuses the handoff matching pipeline), (3) daily "best deals right now" digest rendered from stored records, (4) real-discount badge on every offer (current vs 90-day median of own history), (8) cross-border landed-cost check (delivery + import VAT/duty) so EU/US deals rank on true cost. Quality guardrails: (7) deal expiry tracking, (15) pre-alert liveness re-check. Dropped: Reddit deal-thread ingestion (RSS shut down 13 Nov 2026 — needs API creds, revisit post-MVP); full browser extension (feature 13 "check this URL" covers the useful half).
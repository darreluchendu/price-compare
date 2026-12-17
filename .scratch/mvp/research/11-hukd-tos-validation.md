# 11 — HUKD ToS/robots validation (gate for issues/11-hukd.md)

Validated inline 2026-12-17 by the main agent (owner cancelled subagents; sequential main-agent research). Site: HotUKDeals (`hotukdeals.com`, `hukd.co.uk` 301s to it; operator Pepper Deals Ltd. / atolls.com).

## Verdict: FAIL against ADR 0003's ToS-respecting stance

Automated ingestion of HUKD deal content is prohibited by the site's terms, and no official machine-readable access channel exists. robots.txt "Allow" does not cure the terms conflict. Ticket 11 cannot proceed as scoped without an owner decision.

## Evidence

### 1. robots.txt (`https://www.hotukdeals.com/robots.txt`, fetched 2026-12-17)

- `User-agent: *` → `Allow: /` with Disallows on `/search`, `/wl/*`, `/admin`, `/login`, `/graphql`, `/rest-api/`, voucher clickout endpoints, and parameterised URLs (`?layout=`, `?sortBy=`, `?priceFrom=` …). Deal pages themselves are not Disallowed for a generic UA.
- Explicit `Disallow: /` for AI/agent UAs: `GPTBot`, `ChatGPT-User`, `ClaudeBot`, `anthropic-ai`, `PerplexityBot`, `Amazonbot`, `Applebot-Extended`, `Google-Extended`, `Bytespider`, `CCBot`, `Diffbot`, `omgili`, `cohere-ai`, `FirecrawlAgent`, `NovaAct`, `Seekbot`, `Meta-ExternalAgent`. A personal tool using its own UA would fall under `*`, but the blocking list signals an anti-agent stance.

### 2. Terms and conditions (`https://www.hotukdeals.com/terms-and-conditions`, fetched 2026-12-17)

- **§4.1 (Obligations of the User)**: "Any use of the Platforms or Platform Offers that deviates from these GTC or constitutes misuse is not permitted. Misuse is deemed to occur in particular if you: **reproduce, copy, make available to third parties (whether for a fee or free of charge), modify, or otherwise interfere with the Platform Offers without authorization**, distribute content from other Users without their permission…" — automated ingestion is unauthorised reproduction/copying of Platform Offers.
- **§7.1**: platform content "may only be used in accordance with the applicable contractual … and legal regulations, in particular in compliance with copyright laws. In particular, unauthorized use on third-party websites without our prior consent … is not permitted."
- Syndication exists only as contractually agreed provision of content to other media — no self-serve channel for a personal tool.

### 3. No official machine-readable channel

Probed 2026-12-17 (all → 301 catchall `/tag` or 404): `/rss.xml`, `/rss`, `/forumrss`, `/deals.rss`, `/feeds`, `/atom.xml`, `/api`, `/api/v1`, `/api/deals`, `/developer`. `/alerts/feed` is an HTML email-alert configuration page, not a feed. Sitemap index (`/sitemap/sitemap.xml.gz`) contains static/events/group sitemaps only — no feed sitemaps. About page links no API/partner/developer resources.

## Options for the owner (ticket 11 re-scope or close)

- **(a) Close ticket 11** — drop HUKD from MVP; the deals-community leg is covered by SerpAPI/Google Shopping + PriceSpy volatility instead. Cleanest under the stance.
- **(b) Re-scope to inbox ingestion** — owner subscribes to HUKD's official deal alerts (email); the tool parses the owner's own alert emails (links/facts only, per the hard rule "store links/facts/scores, not copied review text"). Content sent to you, processed for personal use — materially more defensible than site crawling, though still not legal advice and still local reproduction.
- **(c) Re-scope to manual paste** — owner pastes HUKD links; tool fetches the linked retailer pages (not HUKD content) and matches against the watchlist. Zero HUKD ingestion; minimal value-add.
- **(d) Contact Pepper about licensing/syndication** — long shot for a personal tool; terms show syndication is contractual.
- **(e) Override and scrape anyway** — contradicts ADR 0003; not recommended; would need a new ADR amending the stance.

Recommendation: **(a)** unless the owner specifically wants the HUKD signal, in which case **(b)**.
# 03 — Source feasibility & terms (Dec 2026)

Method: robots.txt fetched for every candidate (2026-12-17); ToS/legal pages fetched or
analysed; live access checks from ticket 02 reused; pricing pages fetched directly.

## Per-source verdicts

### PriceSpy UK — usable-with-care (permissive robots, ToS restricts commercial reuse)
- robots.txt: `*` allowed on product/category pages; Disallow `/search?*`, filter/sort
  params, pagination, `/c/*?*sort=*` etc.; DataForSeoBot blocked.
- ToS: user rules §1.2 — site is "only for your personal use"; may not "distribute,
  exchange, modify, sell or transmit anything you copy from this site … for any business,
  commercial or public purpose". No explicit anti-scraping clause; Business Center terms
  are seller-facing (Swedish law, SCC arbitration), no scraping clause.
- Data: offers across UK shops; 4K-monitor subcategory ≈ 3149 products (ticket 02);
  price history on product pages.
- Verdict: low-volume polling for a personal watchlist arguably fits "personal use";
  commercial redistribution/re-publication is prohibited. MVP: modest polling, no
  re-publication beyond the user's own alerts; longer term ask about a partnership/feed.
  Drop if the owner wants strict ToS compliance.

### idealo UK — official MCP server, NOT scraping (ToS bans it)
- ToS (idealo.co.uk/legal/terms-conditions, Feb 2023 rev., per Oct-2026 analysis):
  reproduction needs explicit written permission; "automated reading of databases and
  websites (e.g. via scraping) … is not permitted"; use limited to private offer
  comparison; violations prosecuted.
- robots.txt: Allow `/cat/*-*I16-*/*.html`; Disallow `/prices/`, `/price-chart/`,
  `/priceChartApi/`, `/offerfilters/`, `/go/`, pagination+filter params; sentibot,
  DataForSeoBot, MJ12bot fully blocked.
- Official route: **MCP server** (github.com/idealo/mcp-server-guide). Trial tier
  self-serve: 500 calls/day/user, 3 rps (bursts of 6), ≤10 offers/product, 30-day price
  history, 6 European marketplaces. Partner tier by email for higher limits. Compliance
  blocklist removes Amazon/eBay/Otto offers on all tiers; unknown country code falls back
  to Germany. idealo Private Network = premium publishers only.
- Scale: ≈2799 products (ticket 02).
- Verdict: use the MCP Trial tier — free and legitimate; 500 calls/day covers a personal
  watchlist with daily refresh. Do not scrape the site.

### Amazon.co.uk — avoid (hostile robots + explicit ToS ban)
- robots.txt: UA-blocks Scrapy, Crawl4AI, GPTBot, ClaudeBot, PerplexityBot, Diffbot,
  Copilot etc.; Disallow `/gp/offer-listing`, `/dp/twister-update`.
- Conditions of Use (fetched 2026-12-17, updated 28 Nov 2025): §3 forbids "data mining,
  robots, or similar data gathering and extraction tools" to extract substantial parts,
  and building/publishing a database featuring "our prices and product listings" without
  written consent; §5 licence is personal, non-commercial only and excludes "any
  collection and use of any product listings, descriptions, or prices"; AI-content clause
  forbids using Amazon content to train models.
- Verdict: no direct access. Paid alternative only: Keepa.

### Keepa API — paid-only route to Amazon data
- keepa.com/api + /api/pricing: plans from €49/mo (20 tok/min), €459 (250 tok/min),
  €2499 (2000 tok/min); token-bucket rate limits; every plan = all endpoints + 11
  marketplaces + AI connector. Docs: keepa.com/api-docs/ (plans-tokens.html,
  statistics-object.html).
- Verdict: viable iff Amazon coverage is required; ≥€49/mo — defer unless owner wants it.

### Google Shopping — no official consumer API; paid SERP channel only
- Merchant API (developers.google.com/merchant/api) is merchant-side account/product
  management — not a third-party source of shopping prices. No official public Google
  Shopping price API exists.
- SerpAPI (serpapi.com/pricing, fetched 2026-12-17): Free $0 / 250 searches/mo; Starter
  $25 / 1,000; Developer $75 / 5,000; Production $150 / 15,000 (+ US Legal Shield, up to
  $2M coverage for scraping/parsing search data); Big Data $275 / 30,000; Searcher $725 /
  100,000. Month-to-month, cancel anytime; only successful searches counted; cached/
  errored ones free.
- Verdict: SerpAPI Free or Starter covers Google Shopping for a personal watchlist;
  Production adds legal shield if needed. Google's own ToS bans scraping — SerpAPI is the
  paid channel whose terms govern the data use.

### RTINGS — evidence source: cite, don't scrape
- robots.txt: very permissive (only `/user_reviews/`, `/admin/` disallowed); has
  sitemap.xml + sitemap-side-by-side.xml.
- ToS: shop.rtings.com ToS exists (Oct 2026); main-site terms referenced via privacy
  policy; not fully audited here. Note: full scores members-only since Mar 2026; review
  text free (third-party observation).
- Verdict: use for review evidence by citation/link; no bulk reproduction.

### Which? — avoid (ToS bans automated access; paywall)
- General terms ban "use or permit the use, where by automated means or otherwise, of any
  software, tool or other device (including … robots, crawlers, spiders or scripts)" on
  their sites/apps. Membership content behind paywall.
- Verdict: no automated access; manual/licensed only.

### Notebookcheck — permissive robots, low priority
- robots.txt: permissive (only `/nbcbattery/`, `/cdn-cgi/` disallowed). ToS not audited.
- Laptop-focused; monitor coverage thin. Verdict: optional evidence source, cite/link.

### Major UK retailers (Scan, Currys, OcUK, Ebuyer, Argos) — direct adapters feasible; ToS not fully audited
- Ticket 02 live checks: OcUK serves JSON-LD (gtin+mpn) over plain HTTP — simplest
  adapter; Currys/Scan have no JSON-LD in initial HTML → Crawlee/Playwright needed;
  Argos 403s bots.
- ToS: consumer terms exist (scan.co.uk/terms-and-conditions,
  currys.co.uk/terms-and-conditions.html) but scraping clauses were not verified in this
  pass — residual risk.
- Mitigations: low-frequency polling (≈≤1 check/product/day), honour robots.txt, honest
  identification, prefer retailer affiliate feeds where available.

## UK cross-border rules for landed cost (verified on gov.uk)
- Consignments ≤£135 **intrinsic value** (total per consignment, not per item; excludes
  separately-shown transport/insurance/taxes): goods sold directly (not via marketplace)
  from outside GB to UK consumers → the seller charges and accounts for UK VAT at point of
  sale (seller registers for UK VAT). B2B sale with a UK VAT number → reverse charge.
  Source: gov.uk/guidance/vat-and-overseas-goods-sold-directly-to-customers-in-the-uk.
- Consignments >£135: normal import rules — import VAT plus any duty at importation.
  Import-VAT value = customs value + duties/levies/excise (excluding VAT itself) +
  incidental costs such as transport. Source:
  gov.uk/guidance/how-to-value-goods-for-import-vat (updated 2 Nov 2026).
- Low Value Consignment Relief (£15 import-VAT exemption) removed. Excise goods and
  non-commercial gifts are outside the ≤£135 seller-collects rule.
- Duty on monitors: HS 8528 — computer monitors (designed to connect to ADP machines) are
  **0%** under the UK Global Tariff; monitors with TV reception apparatus are **14%**
  (trade-tariff.service.gov.uk/headings/8528). Verify classification per product.
- Landed-cost formula for MVP: overseas item ≤£135 → checkout price is final (VAT
  included); >£135 → add import VAT (20% on value + shipping/insurance) + duty by HS code
  (monitors usually 0%).
- Note: gov.uk ran a consultation on reforming low-value-import customs treatment (outcome
  published ~2026) — re-check before launch.

## Recommended MVP source set (aggregators-first, 5 adapters)
1. **idealo MCP server** (Trial, free, legitimate) — primary offers + 30-day price history.
2. **PriceSpy low-volume poller** — secondary UK shop breadth; personal-use posture, no
   re-publication; revisit a partnership later.
3. **OcUK direct adapter** (JSON-LD over plain HTTP) — representative UK retailer,
   template for further retailer adapters.
4. **Currys or Scan via Crawlee/Playwright** — second retailer, JS rendering.
5. **SerpAPI Free/Starter** — Google Shopping results as cross-check + long-tail discovery.

Deferred: Keepa (€49+/mo, only if Amazon required); Which?/RTINGS/Notebookcheck as
evidence links only; Amazon direct (avoid).

## Residual risks
- PriceSpy "personal use" clause vs a commercial-ish product — owner decision (ticket 05).
- Retailer ToS scraping clauses not audited — mitigated by low-frequency polling + robots
  compliance; escalate if legal concern.
- idealo MCP blocklist excludes Amazon/eBay/Otto offers.
- SerpAPI Free tier (250/mo) is tight; $25 Starter ≈ 1,000 searches.
- LVI reform consultation may change ≤£135 treatment.
# 04 — Useful functionality for a personal deal-hunting tool

Ticket: `.scratch/mvp/issues/04-useful-functionality.md` · Researched 17 Dec 2026.
Owner goal: sole user (developer) hunting the best/cheapest deals and staying current on the best deals on the internet, beyond the handoff's scope.

Local context: `docs/handoff.md` (pipeline, hard rules, risks), `CONTEXT.md` (landed price, fake discount, evidence row definitions).

---

## Part 1 — How deal-hunters actually find deals today

### 1. Community deal forums with voting (HotUKDeals, Slickdeals)

- **HotUKDeals (HUKD)** is a community platform where members post deals and vote them **hot (red up) or cold (blue down)**; the combined votes form a **"temperature"** — a community quality signal. New deals have their temperature masked for 10 minutes so early votes aren't bandwagoned. https://help.hotukdeals.com/help/votes-and-temperature-03f53346
- HUKD's tabs encode deal lifecycle: **All** (newest, chronological — "beat the crowds to short-lived offers"), **Trending** (what just went hot, moves hourly), **Hottest** (temperature-ordered, filterable by day/week/month), **Popular** (editor/exclusive mix), plus a personalised **For You** tab and **Custom** filters. https://help.hotukdeals.com/help/the-different-deal-tabs-what-are-they-for
- HUKD separates **Deals / Discount Codes / Freebies / Discussions** — voucher codes are a first-class content type. Same source (tabs doc).
- **Slickdeals** promotes deals **data-driven**: a deal crossing vote/click/view thresholds is automatically marked "Popular"; Frontpage deals come from community votes validated by editors. https://help.slickdeals.net/hc/en-us/articles/360000551534-What-Is-a-Popular-Deal and https://help.slickdeals.net/hc/en-us/articles/115004710094-How-Does-a-Deal-Become-a-Frontpage-Deal
- Slickdeals treats **expiry as a tracked deal state** — users can report expired deals. https://help.slickdeals.net/hc/en-us/articles/22959932182171-How-Do-I-Report-an-Expired-Deal
- Takeaway: the community vote is the single highest-leverage "is this a good deal?" signal on the internet, and it's public.

### 2. Price-history tools (Keepa, camelcamelcamel)

- **camelcamelcamel**: free Amazon price tracker; watchlists with email **price-drop alerts**, **price history charts**, a **Top Price Drops** page and curated **Highlighted Deals**; product cards show current price vs **average price** (e.g. "$23.60 / Avg: $58.70" — a "best price" badge). https://camelcamelcamel.com/ (observed live)
- **Camelizer** browser extension embeds the price-history chart directly on Amazon product pages. https://camelcamelcamel.com/camelizer
- **Keepa**: tracks 7B+ Amazon products; Pro adds sales rank, Buy Box & stock history, a full Deals table, Product Finder. https://keepa.com/ (observed live); https://keepa.com/?device=m&gh_src=d3f15b361
- **Keepa has a documented paid API** (`api.keepa.com`) exposing the product object, offer object and statistics (current/avg/avg30…avg365/min/max, out-of-stock percentage) as time series — programmatic history without scraping. https://keepa.com/api-docs , https://keepa.com/api-docs/statistics-object.html
- Takeaway: what makes these tools valuable is (a) history that lets you judge a discount as real, (b) alerts on watched items, (c) current-vs-average framing, (d) history visible at the moment of shopping (extension).

### 3. Browser extensions (Capital One Shopping et al.)

- **Capital One Shopping** automatically finds and tests coupon codes at checkout, compares prices across retailers for the product you're viewing, and notifies you when prices drop on items you've viewed. https://capitaloneshopping.com/about , https://www.capitalone.com/learn-grow/money-management/capital-one-shopping
- Takeaway: the extension pattern = context-aware (works on the page you're on) + automated code testing + viewed-item price tracking. A personal tool can't run in-browser easily, but the "check this URL now" and code-capture patterns are portable.

### 4. Retailer newsletters / RSS / email archives

- Some retailers still publish offer RSS (e.g. Ethical Superstore's "Special Offers" feed: https://www.ethicalsuperstore.com/rss).
- **Milled** archives retailer marketing emails (e.g. Argos archive since 2018, Currys since 2014) — a searchable corpus of newsletter deals. https://milled.com/argos-co-uk , https://milled.com/currys
- **HUKD itself publishes RSS**: verified live on 17 Dec 2026 — `https://www.hotukdeals.com/rss/new` and `/rss/hot` both return HTTP 200 `text/xml` (WordPress-style feeds, `pepper:` namespace). This is a ready-made ingestion point for community-voted deals.
- **Reddit deal threads** (r/UKDeals, r/buildapcsales-style subs) were an RSS-ingestible source but **Reddit switched off `.rss` feeds on 13 Nov 2026** with no official replacement; direct fetch of `reddit.com/r/UKDeals/new/.rss` returned 403 in testing. https://support.reddithelp.com/hc/en-us/articles/55472297340308-Changelog-November-10-2026 (official changelog: "RSS feed support ending November 13"). Deal-thread ingestion now needs API credentials or Playwright — still high signal, higher friction.

### 5. Cross-border landed cost

- The handoff already defines landed price = price + delivery + import charges (CONTEXT.md). For non-UK shops the missing piece is a duty/VAT estimate: **GOV.UK** publishes how to value goods for import VAT (https://www.gov.uk/guidance/how-to-value-goods-for-import-vat) and third-party calculators exist (https://importcalculator.com/ , https://ukimportcalculator.co.uk/). ParcelsApp demonstrates the pattern of duty-by-product/origin lookup (https://parcelsapp.com/en/customs/united-states).

---

## Part 2 — Candidate features (pick which graduate into scope)

Effort scale: S = days, M = ~1–2 weeks, L = multi-week project. All fit the handoff's hard rules (evidence rows, verifier, deterministic core) unless noted.

| # | Feature | What it does | Value to owner | Effort | Key citations |
|---|---------|--------------|----------------|--------|---------------|
| 1 | **Deal-forum ingestion with vote signals** | Poll HUKD RSS (`/rss/new`, `/rss/hot`) + optional HTML scrape; store each deal as an Offer-like row with temperature/vote counts and source URL; rank feed by community heat. | Turns the internet's best vetted-deal signal into a queryable local DB; free, no affiliate strings (personal tool). RSS verified live. | S–M (RSS trivial; temperature needs a scrape pass) | help.hotukdeals.com temperature + tabs pages; live RSS probe 17 Dec 2026 |
| 2 | **Watchlist ↔ forum matcher** | When an ingested forum deal matches a watchlisted variant (GTIN/MPN/normalised string — handoff matching pipeline), alert immediately with the deal's vote count attached. | Catches "your monitor just hit its all-time low AND it's front-page hot" — the core reason to build this instead of browsing HUKD. | M (reuses handoff matching) | handoff.md matching section; CONTEXT.md |
| 3 | **"Best deals right now" digest** | Daily generated digest: top-N by community heat ∩ your categories, each entry showing real-discount %, landed price, expiry, evidence rows. Rendered from stored records only (verifier-checked). | The "stay up to date on the best deals" ask, in one deterministic artifact; no LLM needed beyond optional prose over evidence. | M | camelcamelcamel.com Top Price Drops/Highlighted Deals as precedent; handoff pipeline steps 4–5 |
| 4 | **Real-discount badge everywhere** | Extend the handoff's fake-discount check from watchlist to every ingested offer: computed discount = current vs 90-day median of *your* history (flag when history is thin). | One badge answers "is this deal real?" for every row in the digest — highest value-per-line-of-code feature. | S (price_history already in schema) | handoff.md fake-discount risk + CONTEXT.md definition |
| 5 | **Current vs average/low framing** | Every product card shows current price vs historical avg/min (camelcamelcamel-style), computed from price_history once it accumulates. | Instant "buy now or wait" context; exactly the framing that makes Keepa/camel valuable. | S | camelcamelcamel.com homepage cards ("$23.60 / Avg: $58.70") |
| 6 | **Spec-driven "worth it?" verdict on a deal** | Run an ingested deal through the handoff's deterministic scoring (category YAML weights) → verdict row: score breakdown vs your budget/constraints, evidence-linked. | Converts "cheap" into "cheap *for this product at your priorities*" — the recommendation half applied to deals. | M (scoring config is handoff build step 4) | handoff.md scoring section |
| 7 | **Deal expiry tracking** | Parse/store sale end dates and vote-decay; mark deals expired, suppress stale alerts, keep an "expired but maybe returns" log. | Forum deals die fast (HUKD's own Trending tab churns hourly); an alert to a dead deal is worse than none. | M | Slickdeals expired-deal reporting (help.slickdeals.net); HUKD tabs doc |
| 8 | **Cross-border landed-cost check on every offer** | For non-UK shipping offers: add delivery + import VAT/duty estimate (GOV.UK valuation rules; commodity-code table per category) so forum deals from EU/US shops rank on true landed cost. | UK deal hunters routinely miss that a "cheaper" EU price loses to duty+shipping; the handoff's landed price needs this to be honest cross-border. | M | gov.uk import-VAT guidance; importcalculator.com; CONTEXT.md landed price |
| 9 | **Voucher-code capture (+ optional test)** | Scrape HUKD Discount Codes section / retailer pages for codes; store {code, merchant, expiry, source}; optional Playwright pass that tests the code at checkout. | Codes are a first-class HUKD content type; Capital One Shopping proves auto-testing is the killer feature. Capture-only is cheap; checkout-testing is the L-effort tail. | S (capture) / L (checkout test) | HUKD tabs doc (Discount Codes); capitaloneshopping.com/about |
| 10 | **Retailer RSS/newsletter ingestion** | Adapters for retailer offer feeds (e.g. Ethical Superstore-style RSS) and optionally Milled email archives, so deals enter the DB before forums amplify them. | Earliest possible signal; feeds are deterministic structured text — fits the no-LLM-core rule perfectly. | S–M per feed | ethicalsuperstore.com/rss; milled.com/argos-co-uk |
| 11 | **Event mode (Black Friday / Prime-day style)** | Seasonal config: raise poll frequency, track event landing pages, pre-seed watchlist thresholds ahead of events. | The owner's "stay up to date" peaks exactly at events; camel runs event banners/Highlighted Deals for holidays — same pattern, self-hosted. | S–M | camelcamelcamel.com event banner (observed live) |
| 12 | **Keepa API integration for Amazon history** | Paid API pulls Amazon price/sales-rank/stock history as time series into price_history — no Amazon scraping. | Handoff already says "use Keepa for history"; the documented API makes this a clean adapter, and statistics objects (avg30/avg365, OOS %) arrive pre-computed. | S (+ subscription cost) | keepa.com/api-docs; statistics-object docs |
| 13 | **"Check this URL" mode** | CLI/local-page input: paste any product/retailer URL → fetch offers + history + score + verdict (the extension's context-aware utility without building an extension). | Matches how people actually shop (on a product page, wondering "deal or pass?"); reuses the whole pipeline. | M | camelizer/capitaloneshopping as the pattern being ported |
| 14 | **Community-signal quality heuristics** | Derived features from forum data: temperature velocity (how fast it went hot), comment-keyword extraction ("expired", "back in stock", "price error") via LLM edge → schema-validated flags, never facts. | Vote count alone is coarse; velocity + keywords separate "genuinely hot" from "hype/error". Stays inside hard rule 1 (LLM emits structure only). | M | HUKD temperature doc; Slickdeals Popular thresholds; handoff hard rules |
| 15 | **Pre-alert liveness re-check** | Before firing any alert, re-fetch the offer and confirm price/stock still holds (retrieved-at stamped); drop alerts that fail. | Directly mitigates the handoff's "stale prices" risk — an alert is a promise about *now*. | S | handoff.md stale-prices risk |

**Dropped candidates** (considered, not recommended): Reddit deal-thread ingestion as an MVP source — RSS shut down 13 Nov 2026 (official changelog above), so it needs API creds or Playwright for uncertain yield; revisit post-MVP. Full browser-extension build — out of scope for a personal CLI/web tool; feature 13 covers the useful half.

### Suggested shortlist for the owner to react to

If picking ~5: **1 + 2 + 3** (ingest → match → digest is the "stay up to date" spine), **4** (real-discount badge, cheap and decisive), **8** (landed cost, makes cross-border deals trustworthy). 7 and 15 are the quality guardrails that keep the digest honest.

---

## Sources

- https://help.hotukdeals.com/help/votes-and-temperature-03f53346 (temperature/voting)
- https://help.hotukdeals.com/help/the-different-deal-tabs-what-are-they-for (tabs, content types)
- https://help.slickdeals.net/hc/en-us/articles/360000551534-What-Is-a-Popular-Deal (data-driven Popular)
- https://help.slickdeals.net/hc/en-us/articles/115004710094-How-Does-a-Deal-Become-a-Frontpage-Deal
- https://help.slickdeals.net/hc/en-us/articles/22959932182171-How-Do-I-Report-an-Expired-Deal
- https://camelcamelcamel.com/ (features, avg-price cards, Top Price Drops, event banner — observed 17 Dec 2026)
- https://camelcamelcamel.com/camelizer
- https://keepa.com/ and https://keepa.com/api-docs , https://keepa.com/api-docs/statistics-object.html
- https://capitaloneshopping.com/about , https://www.capitalone.com/learn-grow/money-management/capital-one-shopping
- https://www.ethicalsuperstore.com/rss (retailer offer RSS example)
- https://milled.com/argos-co-uk , https://milled.com/currys (email archives)
- https://support.reddithelp.com/hc/en-us/articles/55472297340308-Changelog-November-10-2026 (Reddit RSS shutdown, official)
- https://www.gov.uk/guidance/how-to-value-goods-for-import-vat , https://importcalculator.com/ , https://parcelsapp.com/en/customs/united-states
- Local: `docs/handoff.md`, `CONTEXT.md`
- Live probes 17 Dec 2026: HUKD `/rss/new` + `/rss/hot` → 200 text/xml; `reddit.com/r/UKDeals/new/.rss` → 403.
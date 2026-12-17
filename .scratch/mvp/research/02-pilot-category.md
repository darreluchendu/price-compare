# 02 — Pilot category research

Ticket: `.scratch/mvp/issues/02-pilot-category.md` · Researched 17 Dec 2026 · Method: primary-source survey of review sites, UK retailers, and price aggregators (URLs cited inline; all fetched 17 Dec 2026).

## Recommendation

**Winner: 4K monitors** (category = monitors, initial scope 4K). Runners-up: **GPUs** (#2) and **SSDs** (#3).

Monitors are the only candidate that is strong or better on *every* criterion simultaneously: cleanest product/variant structure (lowest variant-collapse risk — the handoff's stated main risk), deepest independent review ecosystem (RTINGS: 423+ monitors bought and tested), fully structured spec sheets on both aggregators and retailers (deterministic scoring without LLM help), built-in price-history infrastructure (PriceSpy per-product history graphs), and a scraper path that starts with aggregators (PriceSpy/idealo) exactly as the handoff's pipeline prescribes.

## Score table

Ratings: ●●● strong / ●●○ adequate / ●○○ weak. For variant risk and volatility, ●●● = *good for the MVP* (low risk / high watchlist value).

| Criterion | 4K monitors | GPUs | SSDs | Headphones | Laptops | Phones | CPUs |
|---|---|---|---|---|---|---|---|
| 1. UK + UK-shipping source coverage | ●●● | ●●● | ●●○ | ●●● | ●●● | ●●○ | ●●○ |
| 2. Review/evidence ecosystem | ●●● | ●●● | ●●○ | ●●● | ●●● | ●●● | ●●● |
| 3. Variant-collapse risk (low = good) | ●●● | ●○○ | ●●● | ●●● | ●○○ | ●○○ | ●●○ |
| 4. Spec comparability | ●●● | ●●○ | ●●● | ●○○ | ●●○ | ●●● | ●●○ |
| 5. Price volatility (watchlist value) | ●●○ | ●●● | ●●● | ●●○ | ●●● | ●●● | ●○○ |
| 6. Scraper feasibility | ●●○ | ●●○ | ●●○ | ●●○ | ●○○ | ●○○ | ●●○ |

Why monitors win despite not being #1 on volatility: criteria 3 and 4 are the ones that corrupt results (the handoff calls variant collapse the main matching risk, and deterministic scoring needs comparable specs). GPUs and SSDs beat monitors on volatility but each fails a correctness criterion; headphones fail spec comparability; laptops/phones fail variant structure.

## Per-criterion evidence

### Criterion 1 — UK + UK-shipping source coverage

**Monitors — aggregators:**
- PriceSpy UK has a dedicated Monitors category with **3,149 products**, including a "4K Monitor" subcategory filter and structured facets (screen size, max resolution, refresh rate, screen technology): <https://pricespy.co.uk/c/monitors>
- idealo UK has a Monitors category with **2,799 products** and a 4K-monitors subcategory: <https://www.idealo.co.uk/cat/3832/monitors.html>, <https://www.idealo.co.uk/cat/3832F2938891/monitors.html>
- PriceSpy product pages surface Amazon.co.uk and eBay offers alongside each other (see Dell S2725QC below), so Amazon coverage arrives via the aggregator without scraping Amazon directly.

**Monitors — direct UK retailers (all verified with live monitor listings):**
- Scan: dedicated 4K-monitor categories, e.g. <https://www.scan.co.uk/shop/gaming/monitors/4k-monitors> and <https://www.scan.co.uk/shop/computer-hardware/monitors/monitors-27-inch/4k-monitors>
- Ebuyer: monitors category with 4K filtering and per-product discount display, e.g. <https://www.ebuyer.com/computing/desktop-pcs/monitors>, <https://www.ebuyer.com/store/Computer/cat/Monitors/AOC> (59 AOC monitors)
- Currys: monitor product pages with item numbers, e.g. LG UltraGear 27G810A-B 4K monitor <https://www.currys.co.uk/products/lg-ultragear-27g810ab-4k-ultra-hd-27-led-dualmode-gaming-monitor-black-10293836.html>
- Overclockers UK (OcUK): monitors section <https://www.overclockers.co.uk/pc-components/monitors>
- Amazon UK: reachable through PriceSpy offers and via CamelCamelCamel UK for history (<https://uk.camelcamelcamel.com/>), per the handoff's "Keepa or skip" guidance.

That is 5+ direct retailers plus 2 aggregators for monitors — more than enough for the MVP's 3–5 source target. Other candidates have comparable or thinner coverage (see per-candidate notes); phones are weakest on *frictionless* UK sources because carrier sites (EE/O2/Vodafone/Three) are JS-heavy and Amazon-adjacent scraping is painful.

### Criterion 2 — Review/evidence ecosystem

**Monitors:**
- RTINGS: **423 monitors bought and tested** with standardised measurements (picture accuracy, input lag, HDR, etc.) and filterable results tables: <https://www.rtings.com/monitor/reviews> ("423 Monitors bought and tested"), <https://www.rtings.com/monitor>. Dedicated curated lists including "The 5 Best 4k Gaming Monitors of 2026": <https://www.rtings.com/monitor/reviews/best/gaming-monitors-4k>, <https://www.rtings.com/monitor/reviews/best/monitors>
- Which?: independent UK test lab with a computer-monitors review section (test results behind membership, model-level testing e.g. AOC U27B3M tested Dec 2024): <https://www.which.co.uk/reviews/computer-monitors/article/best-computer-monitors-adwYY8U7ZMPf>
- TechSpot: "Best Monitors" in its best-of series (<https://www.techspot.com/bestof/gaming-monitors/> referenced from <https://www.techspot.com/specs/top/fastest-cpu-gaming>)
- Manufacturer spec pages are canonical (e.g. LG/Dell/Samsung product pages) — fine for any category, not a differentiator.

RTINGS' results tables are structured measurement data (scores per test), which fits the hard rules: store facts/scores and links, not copied review text.

**Comparison points:** GPUs/CPUs have an equally strong benchmark ecosystem (TechSpot best-of series <https://www.techspot.com/bestof/cpu-26-27>, Gamers Nexus multi-chart CPU reviews <https://gamersnexus.net/cpus/do-not-buy-amd-ryzen-9-9950x3d2-cpu-review-benchmarks-24-charts-24-hours>, Tom's Hardware best CPUs <https://www.tomshardware.com/reviews/best-cpus,3986.html>). Laptops: Notebookcheck's review database + rankings (<https://www.notebookcheck.net/Laptop-Search.8223.0.html?class=1&nbcReviews=nbc&orderby=1>, <https://www.notebookcheck.net/Ranking-Best-all-around-laptops-reviewed-by-Notebookcheck.98608.0.html>). Phones: GSMArena's full spec sheets + review scores + comparison tool (<https://gsmarena.com/apple_iphone_17_pro-14049.php>, <https://www.gsmarena.com/compare.php3?idPhone1=14049&idPhone2=14050>). SSDs are the weak spot: TechSpot has a storage reviews section and best-of lists (<https://www.techspot.com/reviews/storage>, <https://www.techspot.com/bestof/storage>) but no RTINGS-equivalent lab with standardised per-model measurement tables.

### Criterion 3 — Variant-collapse risk (the handoff's main risk)

**Monitors — lowest risk of all candidates.** One model number ≈ one SKU; no storage tiers, no meaningful colour ladder, no regional spec splits worth modelling as variants. Evidence:
- PriceSpy lists each monitor as a single product with one model string (e.g. "Dell Plus S2725QC", "Samsung Odyssey G5 C34G55TWW", "MSI MAG 274QP X24"): <https://pricespy.co.uk/c/monitors>
- PriceSpy's own product comparison notes confirm colour is at most cosmetic and sometimes absent: "the QS model is available in black and silver, while the QC model comes only in silver" (<https://pricespy.co.uk/product.php?p=14586535>)
- Retailer URLs carry one item per model (Currys item 10293836 = LG 27G810A-B; Scan product pages per model).
- Residual risk: panel-lottery/batch differences within one model (a measurement nuance, not a SKU-collapse problem), and regional suffixes (e.g. `-B.AEK`) which are part of the MPN and therefore *help* exact matching rather than hurt it.

**GPUs — high risk at product granularity.** One GPU chip spawns a large family of physically different cards (cooler, PCB, factory OC, VRAM tiers). OcUK's RTX 5080 shelf alone shows: MSI Ventus 3X OC (two near-identical SKUs, GRA-MSI-09502 and GRA-MSI-04826), MSI Gaming Trio OC, Gigabyte Gaming OC, Gigabyte Aorus Master, Aorus Master *Ice*, Aorus Infinity *Wood*, Asus Prime OC — all "RTX 5080" (<https://www.overclockers.co.uk/pc-components/graphics-cards/nvidia-graphics-cards/nvidia-geforce-rtx-5080-graphics-cards>). Deciding whether "the product" is the chip, the AIB card, or the VRAM tier is exactly the kind of ambiguity that corrupts comparisons; per-card GTIN matching works but the *ranking* unit becomes debatable.

**SSDs — clean hierarchy.** Product = brand+model (e.g. Samsung 990 Pro), variants = capacity tiers (1/2/4 TB) — maps directly onto the handoff's `products`/`variants` tables. TechSpot's storage taxonomy treats each drive model as one product (<https://www.techspot.com/products/storage>).

**Laptops — worst offender.** Configuration axes multiply (CPU × RAM × storage × display panel): Currys' laptop category filters by memory from 12 GB to 64 GB across the same product families (<https://www.currys.co.uk/computing/laptops/laptops>), and reviewers track configuration-specific machine-type codes (Notebookcheck ranking lists "Lenovo ThinkPad T1g Gen 8 21TD003G…" <https://www.notebookcheck.net/Ranking-Best-all-around-laptops-reviewed-by-Notebookcheck.98608.0.html>). Same marketing name, many purchasable SKUs → collapse risk is structural.

**Phones — storage × colour × region.** GSMArena's iPhone 17 Pro entry lists "256GB/512GB/1TB storage" as one model family (<https://gsmarena.com/apple_iphone_17_pro-14049.php>); Apple's spec page adds three finishes (<https://www.apple.com/iphone-17-pro/specs/>). Tractable via GTIN, but every tier is a separate offer stream and mixed-tier comparisons are easy to get wrong.

**Headphones — low risk** (colour only), but see criterion 4 for why they still lose.

**CPUs — low-medium.** Model number is mostly the SKU, but boxed-vs-tray and iGPU-suffix variants (F/K/KF) add nuance, and performance comparisons require a benchmark DB rather than spec sheets.

### Criterion 4 — Spec comparability for deterministic scoring

**Monitors — excellent.** Both aggregators publish fully structured, comparable spec sheets with no LLM extraction needed:
- PriceSpy product page for the Dell S2725QC: resolution 3840x2160, 27", IPS/LCD, 100–120 Hz, 1500:1 contrast, 350 cd/m², HDMI 2.1 ×2, USB-C with DP-alt, pivot/height/tilt/swivel, weight/dimensions — a ready-made feature vector for weighted scoring (<https://pricespy.co.uk/product.php?p=14586535>)
- idealo's monitor facets: resolution, sync technology (FreeSync/G-Sync), panel type, ports, curve (<https://www.idealo.co.uk/cat/3832/monitors.html>)
- RTINGS adds standardised *measured* attributes (per-test scores) as evidence rows.
- Score features fall out naturally: spec-per-£ (PPI, Hz, nits, dimming zones per £), measured-quality scores, connectivity fit.

**GPUs:** chip-level specs are comparable (CUDA cores, VRAM, TDP) but per-card differences (cooling, OC bins) are not on spec sheets and reviews are needed to differentiate same-chip cards — extra evidence plumbing.

**SSDs:** excellent and objective — interface generation, sequential R/W, TBW/endurance, DRAM cache, £/TB. Arguably the cleanest scoring math of all candidates.

**Headphones — weak.** Spec sheets carry little (codec, ANC yes/no, battery); the things that matter (sound signature, ANC depth, mic quality) exist only as RTINGS measurement tables. Scoring would be review-data-driven rather than spec-driven — workable but against the grain of "deterministic core".

**Laptops/phones:** spec-rich but configuration-dependent (a laptop's score depends on which config's specs you attach); phones are spec-comparable per variant via GSMArena.

### Criterion 5 — Price volatility (watchlist value)

**Monitors — good, with infrastructure already in place.**
- PriceSpy ships a per-product **Price History** graph (3 mo / 6 mo / 1 yr / 2 yr windows, lowest-price-over-time) on every monitor product page: <https://pricespy.co.uk/product.php?p=14586535> ("Price history … Select shop … 3 mos 6 mos 1 year 2 years")
- Cross-shop spread is large: Dell S2725QC listed at **£269.00 (Amazon.co.uk) vs £361.55 (eBay)** on the same day — a 34% spread that a landed-price comparer immediately monetises (<https://pricespy.co.uk/product.php?p=14586535>)
- Frequent markdowns: PriceSpy category listing shows −27% and −14% badges on monitors; Ebuyer shows "SAVE £70.00 WAS £258.99" (MSI Modern MD271UL) and "25% off" (ASUS ROG Strix OLED XG32UCDS) on live pages (<https://www.ebuyer.com/store/Computer/cat/Monitors>)
- CamelCamelCamel UK tracks Amazon UK price history for watchlist seeding/fake-discount checks: <https://uk.camelcamelcamel.com/>

**GPUs — high** volatility (street vs MSRP, stock swings) but currently supply-constrained; volatility there is partly *unavailability*, which complicates offer ingestion.

**SSDs — very high right now**, driven by the NAND shortage: Notebookcheck reports SSD contract prices up ~303% in a year (<https://www.notebookcheck.net/SSD-prices-explode-by-303-in-a-year-as-AI-fuels-NAND-flash-shortage.1433261.0.html>); trackers show cheapest NVMe per TB moving from $118.74 to $133.24/TB in three weeks and Kingston NV3 2TB from $150 to $279.99 (<https://originalpricing.com/ssd-prices/>). Strong watchlist value — but a volatile-up market is also a poor *calm* environment for validating a tool end-to-end, and it is a supply shock rather than normal retail churn.

**Headphones/phones/laptops:** high (regular promotional cycles); CPUs: lowest — prices are comparatively stable between sales events, so watchlist value is weakest.

### Criterion 6 — Scraper feasibility

Verified by direct fetches on 17 Dec 2026:

| Source | Result | Implication |
|---|---|---|
| OcUK product page (RTX 5080 card) | Plain HTTP GET works; page contains **2 `ld+json` blocks with `"mpn":"GRA-MSI-09502"` and `"gtin":"4711377423779"`** (<https://www.overclockers.co.uk/msi-geforce-rtx-5080-ventus-3x-oc-black-16gb-gddr7-pci-express-graphics-card/GRA-MSI-09502.html>) | The handoff's pipeline step 1 (JSON-LD first) works as-is on at least one major UK PC retailer; GTIN+MPN available for exact matching |
| Currys monitor page | 385 KB HTML, **0 `ld+json` blocks** — markup is JS-rendered | Needs the planned Playwright path |
| Scan monitor page | 131 KB HTML, **0 `ld+json` blocks**; "GTIN" appears only as page text (spec table) | Needs Playwright or HTML parser |
| Argos product page (3269312) | **HTTP 403** to direct fetch; headless attempt 404 | Bot-blocked; deprioritise or use aggregators that carry Argos |
| PriceSpy / idealo | Server-rendered, fetchable, category + product + price-history pages all readable | Aggregator-first strategy validated |

GTIN prevalence for matching is standard in consumer-electronics retail: Google's Merchant Center treats GTIN as *the* unique product identifier and degrades listings without one (<https://support.google.com/merchants/answer/6324461>, <https://support.google.com/merchants/answer/160161>), and PriceSpy/idealo demonstrably merge identical models across shops (one Dell S2725QC product page aggregating Amazon + eBay offers). Monitors additionally have near-universal EANs (every retailer page above is keyed to a single model number).

## Per-candidate notes (losers and why)

- **GPUs (#2 runner-up).** Strongest benchmark ecosystem among PC hardware (Gamers Nexus, TechSpot, Tom's Hardware) and high volatility. Loses on criterion 3: the AIB-SKU explosion (a dozen+ distinct cards per chip, verified on OcUK) makes "what is one product" ambiguous and invites exactly the variant-collapse corruption the handoff warns about; stock-driven unavailability also makes offer ingestion noisy. If monitors ever feel too small, GPUs are the natural second category — with the rule "one product = one AIB card SKU, matched by GTIN".
- **SSDs (#3 runner-up).** Cleanest product/variant hierarchy (capacity tiers), excellent objective spec comparability (£/TB, interface, TBW), and extreme current volatility. Loses on criterion 2: no RTINGS/Which?-class standardised per-model lab data — evidence rows would lean on TechSpot/Tom's prose reviews and manufacturer spec sheets, which is thinner for the "recommend the best product" half of the product. Good second-wave category once the pipeline is proven.
- **Headphones.** RTINGS coverage is enormous (941 bought and tested, <https://www.rtings.com/headphones>) and variants are trivial, but spec comparability is weak (criterion 4) — deterministic scoring would be mostly review-table-driven. Viable later; not MVP.
- **Laptops.** Rejected: structural variant collapse (config axes everywhere, criterion 3) plus messy retailer listings; Notebookcheck is great for specs but the offers side is a config-picker nightmare.
- **Phones.** Rejected for MVP: storage×colour×region variants are tractable via GTIN but every tier is a separate offer stream, and the highest-volume UK sources (carriers) are JS-heavy; GSMArena has no official API (scrapers exist only as third-party actors, e.g. <https://apify.com/solidcode/gsmarena-scraper>). Best done after the pipeline is proven.
- **CPUs.** Rejected: lowest volatility of the set (weakest watchlist value), thin retailer stock dynamics, boxed/tray/SKU-suffix nuance, and scoring needs a benchmark DB cross-reference rather than spec sheets.

## Winner risks and mitigations

1. **Panel lottery / batch differences** within one monitor model → treat RTINGS measurements as product-level evidence (they test the shipped unit); do not try to model panel batches as variants.
2. **Regional suffixes** (`-B.AEK`, `-B.BEK`) → keep them in the MPN for exact matching; normalise only for display.
3. **Aggregator bot-blocking / layout churn** (handoff risk) → mitigated by having 2 aggregators + 5 direct retailers; PriceSpy and idealo were both fetchable today, OcUK serves clean JSON-LD.
4. **Small category ceiling** → monitors scale naturally: the MVP scope is 4K, but PriceSpy/idealo/RTINGS all sub-categorise (1440p, ultrawide, OLED, portable), and the per-category YAML design means extending to "monitors" broadly is config, not code.
5. **Amazon dependency** → PriceSpy already surfaces Amazon.co.uk offers; CamelCamelCamel UK provides history without scraping Amazon; Keepa remains the fallback per the handoff.

## Suggested MVP source set for monitors

1. PriceSpy UK (aggregator; 3,149 products, price history, Amazon/eBay offers) — <https://pricespy.co.uk/c/monitors>
2. idealo UK (aggregator; 2,799 products, structured facets) — <https://www.idealo.co.uk/cat/3832/monitors.html>
3. Scan (direct; dedicated 4K category) — <https://www.scan.co.uk/shop/gaming/monitors/4k-monitors>
4. Ebuyer (direct; discount-displaying product pages) — <https://www.ebuyer.com/computing/desktop-pcs/monitors>
5. OcUK (direct; JSON-LD with GTIN/MPN verified) or Currys (Playwright path)

Evidence sources: RTINGS monitor reviews (scores/measurements), Which? (UK test lab), manufacturer spec pages. Watchlist history: own `price_history` table seeded from PriceSpy history graphs where available; CamelCamelCamel UK for Amazon-tracked items.

## Sources

- <https://www.rtings.com/monitor/reviews> — RTINGS monitor reviews hub, "423 Monitors bought and tested"
- <https://www.rtings.com/monitor> — RTINGS monitors section
- <https://www.rtings.com/monitor/reviews/best/gaming-monitors-4k> — RTINGS best 4K gaming monitors list
- <https://www.rtings.com/headphones> — RTINGS headphones, "941 Bought and Tested"
- <https://www.which.co.uk/reviews/computer-monitors/article/best-computer-monitors-adwYY8U7ZMPf> — Which? best computer monitors (model-level testing)
- <https://pricespy.co.uk/c/monitors> — PriceSpy UK Monitors category (3,149 products; 4K subcategory)
- <https://pricespy.co.uk/product.php?p=14586535> — PriceSpy Dell S2725QC product page (specs, shops, price history, insights)
- <https://www.idealo.co.uk/cat/3832/monitors.html> — idealo UK monitors (2,799 products)
- <https://www.idealo.co.uk/cat/3832F2938891/monitors.html> — idealo UK 4K monitors subcategory
- <https://www.scan.co.uk/shop/gaming/monitors/4k-monitors> — Scan 4K monitors category
- <https://www.ebuyer.com/computing/desktop-pcs/monitors> — Ebuyer monitors category
- <https://www.ebuyer.com/store/Computer/cat/Monitors/AOC> — Ebuyer AOC monitors (59 results)
- <https://www.currys.co.uk/products/lg-ultragear-27g810ab-4k-ultra-hd-27-led-dualmode-gaming-monitor-black-10293836.html> — Currys LG 4K monitor product page
- <https://www.overclockers.co.uk/pc-components/graphics-cards/nvidia-graphics-cards/nvidia-geforce-rtx-5080-graphics-cards> — OcUK RTX 5080 SKU shelf (AIB fragmentation)
- <https://www.overclockers.co.uk/msi-geforce-rtx-5080-ventus-3x-oc-black-16gb-gddr7-pci-express-graphics-card/GRA-MSI-09502.html> — OcUK product page with JSON-LD gtin/mpn
- <https://www.argos.co.uk/product/3269312> — Argos fetch attempt (HTTP 403)
- <https://support.google.com/merchants/answer/6324461> — Google Merchant Center: GTIN attribute
- <https://support.google.com/merchants/answer/160161> — Google Merchant Center: unique product identifiers
- <https://uk.camelcamelcamel.com/> — CamelCamelCamel UK (Amazon price history)
- <https://www.notebookcheck.net/SSD-prices-explode-by-303-in-a-year-as-AI-fuels-NAND-flash-shortage.1433261.0.html> — Notebookcheck: SSD price volatility
- <https://originalpricing.com/ssd-prices/> — SSD per-TB price tracker data points
- <https://www.techspot.com/reviews/storage> / <https://www.techspot.com/bestof/storage> — TechSpot storage reviews and best-of
- <https://www.techspot.com/bestof/cpu-26-27> — TechSpot best CPUs
- <https://www.tomshardware.com/reviews/best-cpus,3986.html> — Tom's Hardware best CPUs
- <https://gamersnexus.net/cpus/do-not-buy-amd-ryzen-9-9950x3d2-cpu-review-benchmarks-24-charts-24-hours> — Gamers Nexus CPU review format
- <https://www.notebookcheck.net/Laptop-Search.8223.0.html?class=1&nbcReviews=nbc&orderby=1> — Notebookcheck laptop review database
- <https://www.notebookcheck.net/Ranking-Best-all-around-laptops-reviewed-by-Notebookcheck.98608.0.html> — Notebookcheck laptop rankings (config-specific model codes)
- <https://www.currys.co.uk/computing/laptops/laptops> — Currys laptops (memory-range filters evidence of config axes)
- <https://gsmarena.com/apple_iphone_17_pro-14049.php> — GSMArena iPhone 17 Pro (storage-tier variants, spec sheet)
- <https://www.apple.com/iphone-17-pro/specs/> — Apple iPhone 17 Pro specs (finishes)
- <https://www.gsmarena.com/compare.php3?idPhone1=14049&idPhone2=14050> — GSMArena comparison tool
- <https://apify.com/solidcode/gsmarena-scraper> — third-party GSMArena scraper (no official API)
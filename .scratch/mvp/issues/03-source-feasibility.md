# Source feasibility and terms (any retailer shipping to the UK)

Status: resolved
Type: research

## Question

For price ingestion — amended 2026-12-17: any retailer that ships to the UK is valid, not just UK-domestic — what is the current (Dec 2026) feasibility, terms-of-use stance, and anti-bot posture of: PriceSpy UK, idealo, Google Shopping, SerpAPI Shopping (pricing/limits), Keepa (API terms/pricing), Amazon, and major review/evidence sites (RTINGS, Notebookcheck, Which?)? Per source: robots.txt/ToS stance on scraping, observed bot protection, data obtainable (offers vs reviews vs history), rate limits, and paid alternatives.

Also verify the current UK cross-border rules that landed cost must account for (import VAT on consignments ≤£135, duty thresholds, how major overseas retailers handle charges at checkout), since landed price now covers international shipping.

Deliverable: per-source verdicts + a recommended MVP source set (3–5 adapters) consistent with the handoff's aggregators-first strategy.

## Answer

Full per-source verdicts, UK import rules, and the recommended MVP source set:
see `research/03-source-feasibility.md`.

Gist: PriceSpy = permissive robots but ToS §1.2 restricts the site to personal use /
no commercial transmission → low-volume polling, no re-publication. idealo = ToS bans
scraping; official **MCP server** (Trial free: 500 calls/day, ≤10 offers/product,
30-day history) is the legitimate route. Amazon = avoid (hostile robots + Conditions of
Use §3/§5 explicit bans); Keepa paid-only from €49/mo. Google Shopping = no official
consumer API; SerpAPI Free 250/mo or Starter $25/1k (Legal Shield from Production
$150/mo). Which? = avoid (ToS bans robots/crawlers/scripts; paywall). RTINGS /
Notebookcheck = permissive robots; evidence via citation only. Retailers: OcUK JSON-LD
over plain HTTP (easiest adapter), Currys/Scan need Playwright, Argos 403s bots;
retailer ToS not fully audited → low-frequency polling + robots compliance as
mitigation. MVP set (5 adapters): idealo MCP, PriceSpy poller, OcUK adapter, Currys/Scan
Crawlee adapter, SerpAPI. UK rules: ≤£135 intrinsic value per consignment sold direct
from overseas → seller collects VAT at point of sale; >£135 → import VAT (on value +
shipping/insurance) + duty at import; computer monitors HS 8528 = 0% UK Global Tariff
(TV-reception monitors 14%); £15 Low Value Consignment Relief removed; LVI reform
consultation outcome published ~2026 — re-check before launch.
# 0003 — Source set and ToS-respecting stance

Status: accepted (2026-12-17, ticket .scratch/mvp/issues/05-lock-stack-and-category.md)
Amended: ADR 0006 (2026-12-17) — HUKD ingestion proceeds by owner override despite the failed ToS gate; all other positions in this ADR unchanged.

## Context

Research (`.scratch/mvp/research/03-source-feasibility.md`) audited candidate sources for 4K-monitor pricing against their terms, robots policies and technical access paths. The tool is a personal, low-volume deal-hunting aid; the owner's stance is to respect source terms rather than escalate into bot-detection bypass.

## Decision

MVP source set, built in this order:

1. **idealo official MCP (Trial)** — primary aggregator; free tier 500 calls/day; schema-structured product/offer data.
2. **PriceSpy** — low-volume polling only, within ToS §1.2 personal-use allowance; review-backed evidence.
3. **OcUK** — JSON-LD over plain HTTP; cheapest retailer adapter.
4. **Currys / Scan** — Crawlee (Playwright) adapters where JSON-LD/HTML paths are insufficient.
5. **SerpAPI** (Free 250/mo, $25/1k Starter) — Google Shopping coverage; Legal Shield only if ever moved to production.

Explicitly avoided: **Amazon** and **Which?** (ToS bans on robots/crawlers/scripts; paywall). **Keepa** deferred (paid-only, ≥€49/mo). Paid scraping SaaS (Bright Data, Firecrawl, Zyte, Nimble — see research 06) rejected as default: bot-detection bypass conflicts with this stance; revisit only on a source wall, and only after checking vendor ToS against these rules.

**HUKD** (UK deals community) is in MVP scope per owner decision, gated on a ToS/robots validation performed before its build ticket executes. *Update 2026-12-17: the gate failed (GTC §4.1 misuse clause; no official channel; AI-UA blocks — see `research/11-hukd-tos-validation.md`); the owner chose to override, recorded in ADR 0006 with mitigations.*

Cross-cutting rules: low-frequency polling, robots compliance where applicable, per-source fetch ladder (JSON-LD → HTML parser → browser), stealth escalation (Patchright → Camoufox) only for a source that actually blocks.

## Consequences

- Five adapters, one evidence model (ADR 0002); source-specific quirks live in adapters, not the core.
- idealo's 500 calls/day caps polling volume; scheduler must budget calls per day.
- Amazon coverage is a known gap; if it becomes critical, the Keepa/paid route is an explicit owner decision, not a silent drift.
- UK landed cost (ticket 03): ≤£135 seller-collected VAT; >£135 import VAT (on value+shipping/insurance) + duty; monitors HS 8528 = 0% UKGT (TV-reception 14%); LVC relief removed — re-check LVI reform outcome before launch.
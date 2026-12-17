# HUKD ingestion (gated)

Status: open
Type: build
Blocked by: 09-matching-alerts + HUKD ToS/robots validation passing

## Gate

Before any build work: validate HUKD's terms + robots policy against the project's ToS-respecting stance (ADR 0003). Findings recorded in `research/` before this ticket moves to in-progress. If the stance fails, the ticket is re-scoped or closed by owner decision — never silently bypassed.

## Scope

- HUKD deals ingestion adapter (fetch ladder per ADR 0003; low volume, robots-compliant).
- Deal → product/variant matching into the watchlist matcher (ticket 09); real-discount badge cross-check against stored price history (fake-discount detection).
- Digest integration: matched deals surface in the daily digest and Discord alerts (with guardrails).

## Acceptance

- ToS validation documented in research/ (pass or explicit owner re-scope).
- HUKD deals land in the store with evidence rows and match against a test watchlist.
- Fake-discount detection rejects a deal whose "was" price contradicts stored history (verifier test).
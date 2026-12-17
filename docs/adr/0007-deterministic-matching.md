# 0007. Deterministic matching pipeline; LLM only at intent-parse and explain edges

- Status: accepted (2026-12-17)
- Relates: ADR 0002 (evidence rows, verifier before render), ADR 0004 (LLM edges on Strata json_schema)

## Decision

Watchlist matching is code, never an LLM call:

1. **GTIN exact match** (normalized: strip non-alphanumerics, uppercase) — decisive.
2. **MPN exact match** (same normalization) — decisive.
3. **Attribute-score fallback** for 4K monitors: extract size (inches), resolution
   (4K/QHD/FHD), panel (IPS/OLED/QD-OLED/VA/TN) and refresh rate (Hz) from the
   candidate name; a contradicting *required* attribute (e.g. wrong resolution)
   means no match; otherwise a deterministic score with recorded reasons.
   Tiebreaks: more matched attributes wins, then higher confidence — fully
   reproducible from stored data.

Scoring weights and alert guardrails (cooldown, expiry, minimum discount vs
history) live in per-category YAML (`config/scoring/<category>.yaml`, first
category `monitors`), loaded and validated at startup — tuning never touches code.

The LLM (Pydantic AI ↔ Strata `json_schema`, validate-after-generate with retry)
is used only for two edges:

- **intent parser**: natural-language query → `SearchIntent` filters (typed schema);
- **explainer**: narrative over *stored* evidence rows only.

The LLM never produces prices, match decisions, or alert verdicts; every number
that reaches a user passes the verifier first (ADR 0002).

## Consequences

- Matcher, landed-cost math, digest are pure/deterministic → fixture-tested, no GPU.
- Alert pipeline runs verifiers + a pre-fire re-fetch before any transport write.
- Single GPU: LLM edge calls are serialized by the scheduler, not per-request.
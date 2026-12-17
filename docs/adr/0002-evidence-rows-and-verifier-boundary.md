# 0002 — Evidence rows and the verifier boundary

Status: accepted (2026-12-17, ticket .scratch/mvp/issues/05-lock-stack-and-category.md)

## Context

Hard rules from the handoff (`docs/handoff.md`) bind every session: the LLM never produces prices or facts; every user-visible claim is an evidence row; a verifier checks numbers before render; ranking is commission-independent; store links/facts/scores, not copied review text. The data model must make these structural, not aspirational.

## Decision

- Core relational model (SQLite via SQLAlchemy 2.0): products / variants / offers / price_history / **evidence** rows. Every user-visible number carries an evidence row pointing at its source (URL, fetched-at, raw payload hash or excerpt reference).
- **Pydantic v2 lives at the edges only**: LLM output schemas and API request/response models. DB rows are SQLAlchemy objects; LLM-emitted structures must map onto stored records through validation — the model can never write a price directly.
- A **verifier** step checks numbers (price consistency, landed-cost math, discount claims) before anything is rendered or alerted on.
- Ranking is commission-independent: no affiliate/commission field influences score; scoring features are configurable per category (YAML).
- Reviews/evidence: store links, facts and scores — never copied review text.

## Consequences

- "LLM never produces facts" is enforced by type boundaries, not prompt discipline.
- Any future feature that surfaces a number must add/extend an evidence row or the verifier rejects it.
- Slightly more storage (evidence rows) in exchange for traceability; DuckDB can be attached over the SQLite file later for analytics without moving data.
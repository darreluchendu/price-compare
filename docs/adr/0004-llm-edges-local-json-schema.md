# 0004 — LLM edges: local Strata json_schema + Pydantic AI

Status: accepted (2026-12-17, ticket .scratch/mvp/issues/05-lock-stack-and-category.md)

## Context

The tool uses an LLM only at the edges: intent-parsing (query → structured filter), explainer generation (why this recommendation), and verifier assistance. Hosted LLM APIs would add cost/privacy dependencies; the box already runs llama-swap → strata.py serve on an RX 7800 XT with an OpenAI-compatible API (`.scratch/mvp/research/01-best-modern-stack.md`, Strata docs DETAILS.md).

## Decision

- Server: existing **llama-swap/strata** `/v1/chat/completions` with `response_format: {"type":"json_schema", ...}`. Constraints accepted as-is: schema prompting + **server-side validation, NOT grammar-constrained decoding**; one generation per request; malformed output → HTTP 502 `error.code: structured_output_failed`; root must be a JSON object; local `#` refs only; JSON formats cannot combine with tools/MCP; `jsonschema>=4.23,<5` installed in the strata env for strict validation.
- Client: **Pydantic AI** (`OpenAIChatModel` at the llama-swap base URL, `output_type=<PydanticModel>`) — schema-validated structured output with built-in retry on validation failure, which covers the 502 path.
- Concrete model: **not pre-locked**. Picked at build time via `strata bench` on the engine's direct port; edge calls are serialized against the single GPU (ingestion is mostly non-LLM). qwen4 is the agent's own session model — evicting it thrashes sessions, so edge traffic rides whatever profile wins the bench.
- Schemas kept small; validate-after-generate retry budgets configured per edge call.

## Consequences

- No new serving infrastructure; no per-token cost; data stays local.
- Occasional `structured_output_failed` 502s are expected and absorbed by Pydantic AI retries; keep schemas minimal to reduce them.
- GPU contention rule is architectural: never run an LLM-edge call concurrently with a model load/unload job.
- If local quality proves insufficient for an edge, switching that edge to a hosted API is an explicit owner decision (would need a new ADR).
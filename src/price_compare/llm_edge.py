"""LLM edges (ADR 0004/0007): typed schemas only — the LLM never produces prices or verdicts.

Both agents talk to the OpenAI-compatible endpoint (llama-swap → Strata) using
`json_schema` structured output; pydantic-ai validates after generate and retries
on schema failure. Model choice comes from the caller (strata bench), never hardcoded.
"""

from __future__ import annotations

import re
import time
from collections.abc import Sequence
from typing import Literal

import httpx
from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.settings import ModelSettings

DEFAULT_BASE_URL = "http://127.0.0.1:9292/v1"

# Deterministic pre-tagging so the reranker sees an explicit derivative signal
# (small local models under-weight it in the raw title otherwise).
_DERIVATIVE_RE = re.compile(
    r"(fc points|fifa points|v-bucks|vbucks|robux|credits? pack|season pass|"
    r"\bdlc\b|expansion pass|apps on google play|google play|app store|"
    r"football coins|ultimate team bundle)",
    re.I,
)


class RelevanceBatch(BaseModel):
    """Indices of candidates that could plausibly BE the queried product."""

    relevant: list[int] = Field(default_factory=list)


class SearchFilters(BaseModel):
    size_in: float | None = Field(default=None, gt=0, le=100)
    resolution: Literal["4k", "qhd", "fhd"] | None = None
    panel: Literal["ips", "oled", "qdoled", "va", "tn"] | None = None
    refresh_hz: int | None = Field(default=None, ge=30, le=500)
    max_price_minor: int | None = Field(default=None, ge=0)


class SearchIntent(BaseModel):
    category: str = "monitors"
    query: str = Field(min_length=1)
    filters: SearchFilters = Field(default_factory=SearchFilters)


INTENT_INSTRUCTIONS = (
    "You convert a shopping request into a typed search intent for a price-comparison tool.\n"
    "Extract only attributes explicitly stated or strongly implied by the user's words.\n"
    "Never invent prices, model numbers, or product names. Leave unknown fields null.\n"
    'Example: "a 27 inch 4k ips monitor under £300" -> size_in=27, resolution="4k", '
    'panel="ips", max_price_minor=30000.'
)

EXPLAINER_INSTRUCTIONS = (
    "You explain a price finding using ONLY the stored evidence rows in the user message.\n"
    "Never state prices, discounts, or availability that are not in the evidence.\n"
    "If the evidence is insufficient, say so. Be concise."
)

RERANK_INSTRUCTIONS = (
    "You filter and rank search results for a price-comparison tool.\n"
    "Given the user's query and numbered candidate products, return ONLY the indices of\n"
    "candidates that could plausibly BE the product the query names — same product type\n"
    "or model family. Synonyms, abbreviations and common misspellings count as matches.\n"
    "Be strict: when in doubt, EXCLUDE. A generic product of the same broad category\n"
    "(e.g. any serum for a brand-name query) is NOT relevant.\n"
    "Rank the complete/base product first. Derivative listings — in-game currency or\n"
    "point packs, DLC, season passes, free apps, merchandise, accessories — rank last,\n"
    "and EXCLUDE them entirely when the query does not mention them.\n"
    "A free (£0) app-store listing is not a purchasable product: EXCLUDE it unless the\n"
    "query asks for free software.\n"
    "Candidates marked [derivative] are in-game currency packs, DLC, season passes,\n"
    "free apps or merchandise: keep them only if the query mentions such an add-on,\n"
    "and always rank them after the base product.\n"
    "When the query names a platform (PC, Steam, Xbox, PS5, Switch), keep listings\n"
    "for that platform first; drop other platforms only when the query's platform\n"
    "has no match among the candidates. A candidate's [platform] tag is authoritative.\n"
    "When the query asks for a console or device itself, drop accessory-only listings\n"
    "(controllers, headsets, cases, cables, skins) unless the query names the accessory.\n"
    'Example — query "fc 27", candidates:\n'
    "0. EA FC 27 - 1050 FC Points Key [derivative]\n"
    "1. EA SPORTS FC 27 (full game, Steam key)\n"
    "2. FC 27 Soccer Mobile - Google Play [derivative]\n"
    "The only correct answer is: 1\n"
    "Never add commentary, prices, or products that are not listed."
)


def make_rerank_agent(
    *,
    model_name: str,
    base_url: str = DEFAULT_BASE_URL,
    api_key: str = "not-needed",
    retries: int = 1,
) -> Agent[None, RelevanceBatch]:
    """Query + candidate names → indices to keep. Strict, typed, one retry."""
    provider = OpenAIProvider(base_url=base_url, api_key=api_key)
    # Greedy decoding: ranking must be reproducible for the eval harness.
    model = OpenAIChatModel(model_name, provider=provider, settings=ModelSettings(temperature=0.0))
    return Agent[None, RelevanceBatch](
        model,
        output_type=RelevanceBatch,
        instructions=RERANK_INSTRUCTIONS,
        retries=retries,
    )


_RESOLVED_MODEL: tuple[float, str] | None = None


def resolve_model(
    configured: str | None,
    *,
    base_url: str = DEFAULT_BASE_URL,
    ttl_s: float = 300.0,
) -> str | None:
    """Configured name wins; else the endpoint's current model id (cached).

    Model keys drift under llama-swap (never hardcode them) — asking the
    endpoint is the only stable source. Failure returns None so rerank
    degrades instead of crashing the request.
    """
    if configured:
        return configured
    global _RESOLVED_MODEL
    now = time.monotonic()
    if _RESOLVED_MODEL is not None and now - _RESOLVED_MODEL[0] < ttl_s:
        return _RESOLVED_MODEL[1]
    name: str | None = None
    try:
        resp = httpx.get(f"{base_url}/models", timeout=2.0)
        resp.raise_for_status()
        models = resp.json().get("data") or []
        if models:
            name = str(models[0].get("id"))
    except Exception:  # endpoint down/unreachable: degrade, never raise into the request
        name = None
    if name is not None:
        _RESOLVED_MODEL = (now, name)
    return name


def rerank_relevant(
    query: str,
    names: Sequence[str],
    *,
    model_name: str | None = None,
    base_url: str = DEFAULT_BASE_URL,
) -> list[int] | None:
    """Strict LLM relevance filter: indices to keep, best match first.

    None means "the LLM could not run" — callers keep the deterministic
    token-gated results as-is instead of showing nothing (ADR 0004:
    augmentation, never a hard dependency). Never invents products: only
    indices into ``names`` survive.
    """
    model = resolve_model(model_name, base_url=base_url)
    if model is None or not names:
        return None
    agent = make_rerank_agent(model_name=model, base_url=base_url)
    listing = "\n".join(
        f"{i}. {name}" + (" [derivative]" if _DERIVATIVE_RE.search(name) else "")
        for i, name in enumerate(names)
    )
    try:
        result = agent.run_sync(f"Query: {query}\nCandidates:\n{listing}")
    except Exception:  # endpoint/schema/deadline failure: fall back to gate-only
        return None
    seen: set[int] = set()
    ordered: list[int] = []
    for idx in result.output.relevant:
        if 0 <= idx < len(names) and idx not in seen:
            seen.add(idx)
            ordered.append(idx)
    return ordered


def make_intent_agent(
    *,
    model_name: str,
    base_url: str = DEFAULT_BASE_URL,
    api_key: str = "not-needed",
    retries: int = 2,
) -> Agent[None, SearchIntent]:
    """Query → SearchIntent. Validate-after-generate with `retries` schema retries."""
    provider = OpenAIProvider(base_url=base_url, api_key=api_key)
    model = OpenAIChatModel(model_name, provider=provider)
    return Agent[None, SearchIntent](
        model,
        output_type=SearchIntent,
        instructions=INTENT_INSTRUCTIONS,
        retries=retries,
    )


def make_explainer_agent(
    *,
    model_name: str,
    base_url: str = DEFAULT_BASE_URL,
    api_key: str = "not-needed",
    retries: int = 1,
) -> Agent[None, str]:
    """Evidence rows → narrative. Output is plain text; numbers come from the evidence only."""
    provider = OpenAIProvider(base_url=base_url, api_key=api_key)
    model = OpenAIChatModel(model_name, provider=provider)
    return Agent[None, str](
        model,
        output_type=str,
        instructions=EXPLAINER_INSTRUCTIONS,
        retries=retries,
    )

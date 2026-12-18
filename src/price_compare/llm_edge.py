"""LLM edges (ADR 0004/0007): typed schemas only — the LLM never produces prices or verdicts.

Both agents talk to the OpenAI-compatible endpoint (llama-swap → Strata) using
`json_schema` structured output; pydantic-ai validates after generate and retries
on schema failure. Model choice comes from the caller (strata bench), never hardcoded.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

DEFAULT_BASE_URL = "http://127.0.0.1:9292/v1"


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

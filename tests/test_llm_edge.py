from __future__ import annotations

import pytest
from pydantic import ValidationError

from price_compare.llm_edge import (
    SearchFilters,
    SearchIntent,
    make_explainer_agent,
    make_intent_agent,
)


def test_search_intent_roundtrip() -> None:
    intent = SearchIntent.model_validate(
        {
            "query": "27 inch 4k ips monitor under £300",
            "filters": {
                "size_in": 27,
                "resolution": "4k",
                "panel": "ips",
                "max_price_minor": 30000,
            },
        }
    )
    assert intent.category == "monitors"
    assert intent.filters.size_in == 27
    assert intent.filters.resolution == "4k"
    assert intent.filters.max_price_minor == 30000


def test_filters_defaults_and_bounds() -> None:
    filters = SearchFilters()
    assert filters.size_in is None and filters.panel is None
    with pytest.raises(ValidationError):
        SearchFilters(refresh_hz=999)
    with pytest.raises(ValidationError):
        SearchFilters(resolution="8k")  # type: ignore[arg-type]


def test_json_schema_is_strata_compatible() -> None:
    """Root object schema with a closed enum — the shape Strata json_schema accepts."""
    schema = SearchIntent.model_json_schema()
    assert schema["type"] == "object"
    # Nested models land in $defs (referenced via $ref); Optional[Literal] wraps
    # the enum in anyOf alongside null.
    props = schema["$defs"]["SearchFilters"]["properties"]
    resolution = props["resolution"]
    enum_values: set[str] = set()
    for part in resolution.get("anyOf", [resolution]):
        if "enum" in part:
            enum_values |= set(part["enum"])
    assert enum_values == {"4k", "qhd", "fhd"}


def test_agents_construct_offline() -> None:
    intent_agent = make_intent_agent(model_name="test-model")
    assert intent_agent.output_type is SearchIntent
    explainer = make_explainer_agent(model_name="test-model")
    assert explainer.output_type is not None

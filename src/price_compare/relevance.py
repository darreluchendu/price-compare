"""Query↔result relevance (issue #5): deterministic token gate, always on.

Pricespy's category navigation used to dump a whole /c/<slug> listing as hits
whenever ONE weak word matched the slug — a "fitbit" search returned a hair
serum. This gate removes any result whose name shares no content word with
the query before we spend budget fetching its offers.

The optional LLM rerank (``llm_edge.rerank_relevant``) is augmentation on top:
selection only, never prices or verdicts (ADR 0004). This module never calls
the network; on any doubt it can only REMOVE results, never invent them.
"""

from __future__ import annotations

import re

# Filler words that would otherwise make every query "match" everything.
_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "the",
        "and",
        "or",
        "for",
        "with",
        "of",
        "in",
        "on",
        "at",
        "to",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "this",
        "that",
        "these",
        "those",
        "i",
        "you",
        "it",
        "its",
        "my",
        "your",
        "our",
        "their",
        "his",
        "her",
        "we",
        "they",
        "he",
        "she",
        "them",
        "us",
        "do",
        "does",
        "did",
        "will",
        "would",
        "can",
        "could",
        "shall",
        "should",
        "may",
        "might",
        "must",
        "not",
        "no",
        "nor",
        "only",
        "just",
        "very",
        "really",
        "best",
        "top",
        "cheap",
        "buy",
        "deal",
        "deals",
        "price",
        "prices",
        "compare",
        "shopping",
    ]
)


def content_tokens(text: str) -> frozenset[str]:
    """Lowercased tokens worth matching on: >=2 chars, not a stopword.

    Keeps short alphanumeric tokens ("4k", "lg", "27") — brands and model
    fragments live there — but drops single letters and filler words.
    """
    return frozenset(
        w for w in re.split(r"[^a-z0-9]+", text.lower()) if len(w) >= 2 and w not in _STOPWORDS
    )


def tokens_overlap(query: str, candidate: str) -> bool:
    """True when query and candidate share at least one content token."""
    return bool(content_tokens(query) & content_tokens(candidate))

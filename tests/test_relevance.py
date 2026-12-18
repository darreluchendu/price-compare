"""Unit tests for the deterministic relevance gate (issue #5)."""

from __future__ import annotations

from price_compare.relevance import content_tokens, tokens_overlap


def test_serum_is_not_a_fitbit() -> None:
    # The live repro: pricespy's category dump returned hair products for this.
    assert not tokens_overlap(
        "google fitbit air",
        "The Ordinary Multi-Peptide Serum for Hair Density 60ml",
    )


def test_monitor_query_matches_monitor_result() -> None:
    assert tokens_overlap(
        "27 inch 4k ips monitor under £300",
        'LG 27GP850-B 27" QHD Gaming Monitor',
    )


def test_short_brand_and_model_tokens_survive() -> None:
    # "lg"/"4k" are two chars but meaningful; single letters and stopwords are not.
    assert tokens_overlap("lg 27", "LG UltraFine 27-inch 4K")
    assert "4k" in content_tokens("4K UHD TV")
    assert "lg" in content_tokens("LG OLED")


def test_stopwords_alone_never_match() -> None:
    assert not tokens_overlap("the best deal for you", "Samsung Galaxy S25")
    assert content_tokens("for the best") == frozenset()


def test_game_key_queries() -> None:
    assert tokens_overlap("fc 27", "EA Sports FC 27 Ultimate Edition Xbox Live Key")
    assert not tokens_overlap("fc 27", "Call of Duty Black Ops 7 Xbox Key")

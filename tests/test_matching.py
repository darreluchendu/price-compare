from __future__ import annotations

from price_compare.matching import (
    extract_monitor_attrs,
    match_candidate,
    normalize_code,
)

TARGET_TEXT = 'Dell S2725QS 27-inch 4K IPS 120Hz monitor'


def test_normalize_code_strips_and_uppers() -> None:
    assert normalize_code("088-4116 4942 98") == "0884116494298"
    assert normalize_code("ge271q-p") == "GE271QP"
    assert normalize_code(None) is None
    assert normalize_code("---") is None


def test_gtin_exact_match_wins_over_different_names() -> None:
    result = match_candidate(
        "totally different listing name",
        candidate_gtin="088 4116 4942 98",
        target_gtin="0884116494298",
        target_text="unrelated text",
    )
    assert result is not None
    assert result.status == "gtin"
    assert result.score == 1.0


def test_mpn_normalized_exact_match() -> None:
    result = match_candidate(
        "Some 4K monitor",
        candidate_mpn="GE271Q-P",
        target_mpn="ge271qp",
        target_text="irrelevant",
    )
    assert result is not None
    assert result.status == "mpn"


def test_attribute_match_full() -> None:
    result = match_candidate(
        'DELL UltraSharp 27" 4K IPS Monitor 120Hz',
        target_text=TARGET_TEXT,
    )
    assert result is not None
    assert result.status == "attributes"
    assert result.score == 1.0
    assert len(result.reasons) == 4


def test_resolution_conflict_returns_none() -> None:
    assert (
        match_candidate('32" QHD 144Hz VA gaming monitor', target_text=TARGET_TEXT) is None
    )


def test_size_conflict_returns_none() -> None:
    assert (
        match_candidate('32-inch 4K IPS 120Hz monitor', target_text=TARGET_TEXT) is None
    )


def test_panel_conflict_qdoled_vs_oled() -> None:
    text = '27" 4K QD-OLED 240Hz'
    assert match_candidate('27" 4K OLED 240Hz', target_text=text) is None


def test_partial_below_threshold_returns_none() -> None:
    # Only resolution matches out of 4 comparable attrs -> 0.25 < 0.5.
    assert match_candidate("Mystery brand 4K display", target_text=TARGET_TEXT) is None


def test_no_comparable_attrs_returns_none() -> None:
    assert match_candidate("A random gadget", target_text="A random gadget name") is None


def test_qdoled_not_mistaken_for_oled() -> None:
    attrs = extract_monitor_attrs('27" 4K QD-OLED 240Hz')
    assert attrs.panel == "qdoled"
    assert attrs.resolution == "4k"
    assert attrs.refresh_hz == 240
    assert attrs.size_in == 27.0
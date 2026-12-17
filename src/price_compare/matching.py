"""Deterministic watchlist matching (ADR 0007): GTIN/MPN exact first, attribute-score fallback."""

from __future__ import annotations

import re
from dataclasses import dataclass

_SIZE_RE = re.compile(r"(\d{2}(?:\.\d)?)\s*-?\s*(?:\"|″|inch(?:es)?\b|\bin\b)")
_RESOLUTION_RES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("4k", re.compile(r"\b4k\b|3840\s*[x×]\s*2160|\buhd\b", re.I)),
    ("qhd", re.compile(r"\bqhd\b|\bwqhd\b|2560\s*[x×]\s*1440|\b1440p\b", re.I)),
    ("fhd", re.compile(r"\bfhd\b|1920\s*[x×]\s*1080|\b1080p\b|full\s*hd", re.I)),
)
# QD-OLED checked before OLED so the more specific label wins.
_PANEL_RES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("qdoled", re.compile(r"\bqd-?oled\b", re.I)),
    ("oled", re.compile(r"\boled\b", re.I)),
    ("ips", re.compile(r"\bips\b", re.I)),
    ("va", re.compile(r"\bva\b", re.I)),
    ("tn", re.compile(r"\btn\b", re.I)),
)
_REFRESH_RE = re.compile(r"(\d{3})\s*hz", re.I)

MATCH_THRESHOLD = 0.5


def normalize_code(code: str | None) -> str | None:
    """GTIN/MPN normalisation: strip non-alphanumerics, uppercase."""
    if code is None:
        return None
    cleaned = re.sub(r"[^A-Za-z0-9]", "", code).upper()
    return cleaned or None


@dataclass(frozen=True)
class MonitorAttrs:
    size_in: float | None = None
    resolution: str | None = None
    panel: str | None = None
    refresh_hz: int | None = None


@dataclass(frozen=True)
class MatchResult:
    status: str  # gtin | mpn | attributes
    score: float
    reasons: tuple[str, ...] = ()


def extract_monitor_attrs(name: str) -> MonitorAttrs:
    size_in: float | None = None
    m = _SIZE_RE.search(name)
    if m:
        size_in = float(m.group(1))
    resolution: str | None = None
    for label, rx in _RESOLUTION_RES:
        if rx.search(name):
            resolution = label
            break
    panel: str | None = None
    for label, rx in _PANEL_RES:
        if rx.search(name):
            panel = label
            break
    refresh_hz: int | None = None
    m = _REFRESH_RE.search(name)
    if m:
        refresh_hz = int(m.group(1))
    return MonitorAttrs(size_in=size_in, resolution=resolution, panel=panel, refresh_hz=refresh_hz)


def match_candidate(
    candidate_name: str,
    *,
    candidate_gtin: str | None = None,
    candidate_mpn: str | None = None,
    target_gtin: str | None = None,
    target_mpn: str | None = None,
    target_text: str,
) -> MatchResult | None:
    """Decide whether `candidate_name` (from a Hit/Offer) is the watchlisted product.

    Returns None when there is no match or the evidence is too weak to score.
    """
    c_gtin, t_gtin = normalize_code(candidate_gtin), normalize_code(target_gtin)
    if c_gtin is not None and c_gtin == t_gtin:
        return MatchResult(status="gtin", score=1.0, reasons=("gtin exact match",))
    c_mpn, t_mpn = normalize_code(candidate_mpn), normalize_code(target_mpn)
    if c_mpn is not None and c_mpn == t_mpn:
        return MatchResult(status="mpn", score=1.0, reasons=("mpn exact match",))

    c_attrs = extract_monitor_attrs(candidate_name)
    t_attrs = extract_monitor_attrs(target_text)

    # A contradicting required attribute means a different product/variant.
    conflicts: list[str] = []
    if (
        c_attrs.size_in is not None
        and t_attrs.size_in is not None
        and abs(c_attrs.size_in - t_attrs.size_in) > 0.1
    ):
        conflicts.append(f"size {c_attrs.size_in}in != {t_attrs.size_in}in")
    if (
        c_attrs.resolution is not None
        and t_attrs.resolution is not None
        and c_attrs.resolution != t_attrs.resolution
    ):
        conflicts.append(f"resolution {c_attrs.resolution} != {t_attrs.resolution}")
    if (
        c_attrs.panel is not None
        and t_attrs.panel is not None
        and c_attrs.panel != t_attrs.panel
    ):
        conflicts.append(f"panel {c_attrs.panel} != {t_attrs.panel}")
    if (
        c_attrs.refresh_hz is not None
        and t_attrs.refresh_hz is not None
        and c_attrs.refresh_hz != t_attrs.refresh_hz
    ):
        conflicts.append(f"refresh {c_attrs.refresh_hz}Hz != {t_attrs.refresh_hz}Hz")
    if conflicts:
        return None

    matched = 0
    comparable = 0
    reasons: list[str] = []
    pairs = (
        ("size_in", c_attrs.size_in, t_attrs.size_in),
        ("resolution", c_attrs.resolution, t_attrs.resolution),
        ("panel", c_attrs.panel, t_attrs.panel),
        ("refresh_hz", c_attrs.refresh_hz, t_attrs.refresh_hz),
    )
    for label, c_val, t_val in pairs:
        if t_val is None:
            continue
        comparable += 1
        if c_val == t_val:
            matched += 1
            reasons.append(f"{label}={t_val}")
    if comparable == 0:
        return None
    score = matched / comparable
    if score < MATCH_THRESHOLD:
        return None
    return MatchResult(status="attributes", score=score, reasons=tuple(reasons))
"""Checks on the answer text and screen (spec rules SR-02, SR-04, SR-09, SR-10, SR-14, SR-16)."""

from __future__ import annotations

import re

import pandas as pd

from .compare import numbers_close

_UNITS = {
    "cr": 1e7,
    "crore": 1e7,
    "crores": 1e7,
    "l": 1e5,
    "lakh": 1e5,
    "lakhs": 1e5,
    "lac": 1e5,
    "k": 1e3,
    "thousand": 1e3,
    "m": 1e6,
    "mn": 1e6,
    "million": 1e6,
}
_NUM = re.compile(
    r"(?P<neg>[-−])?\s*(?P<cur>₹|rs\.?|inr)?\s*(?P<num>\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"\s*(?P<unit>crores?|cr|lakhs?|lac|l|k|thousand|mn|million|m)?\b\s*(?P<pct>%)?",
    re.IGNORECASE,
)
_DATE_LIKE = re.compile(r"\b\d{1,2}\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\b|\b20\d\d\b", re.I)
CAUSAL = ("because", "due to", "caused by", "driven by", "as a result of", "owing to", "led to")
LAG_WORDS = (
    "data complete through",
    "complete through",
    "data lag",
    "lag",
    "latest data",
    "available up to",
    "available till",
    "data till",
    "data until",
    "not yet loaded",
)
PROXY_WORDS = ("sell-out", "sell out", "sellout", "mrp", "proxy")
NO_DATA_WORDS = (
    "no data",
    "not available",
    "no records",
    "couldn't find",
    "could not find",
    "no matching",
    "nothing to show",
    "isn't available",
    "is not available",
)


def extract_numbers(text: str) -> list[tuple[float, bool]]:
    """(value in base units, is_percent) for every number in the text, ignoring years and day numbers in dates."""
    clean = _DATE_LIKE.sub(" ", text)
    out = []
    for m in _NUM.finditer(clean):
        raw = m.group("num").replace(",", "")
        try:
            v = float(raw)
        except ValueError:
            continue
        unit = (m.group("unit") or "").lower()
        v *= _UNITS.get(unit, 1)
        if m.group("neg"):
            v = -v
        out.append((v, bool(m.group("pct"))))
    return out


def unbacked_numbers(
    text: str, frames: list[pd.DataFrame], tol_pct: float = 1.0, ignore_small: float = 10
) -> list[float]:
    """Numbers in the answer that do not appear (within rounding) anywhere in the query results.

    Displayed values are rounded (₹4.2 L), so the tolerance is wider than for table comparison.
    Small counts (<10, e.g. "top 5") are ignored.
    """
    pool: list[float] = []
    for df in frames:
        for col in df.columns:
            s = pd.to_numeric(df[col], errors="coerce").dropna()
            pool.extend(float(x) for x in s.tolist())
        pool.append(float(len(df)))
    bad = []
    for v, is_pct in extract_numbers(text):
        if abs(v) < ignore_small and not is_pct:
            continue
        # a rounded display value: allow error up to half the last shown unit, at least tol_pct
        if not any(
            numbers_close(v, p, tol_pct) or numbers_close(v, p, 2.5 if abs(v) >= 1e5 else tol_pct) for p in pool
        ):
            bad.append(v)
    return bad


def has_causal_language(text: str) -> list[str]:
    low = text.lower()
    return [w for w in CAUSAL if w in low]


def mentions_lag(text: str) -> bool:
    low = text.lower()
    return any(w in low for w in LAG_WORDS)


def mentions_no_data(text: str) -> bool:
    low = text.lower()
    return any(w in low for w in NO_DATA_WORDS)


def mentions_proxy(text: str) -> bool:
    """SR-02: a product/category/city value must be labelled as sell-out at MRP."""
    low = text.lower()
    return any(w in low for w in PROXY_WORDS)


def latency_target(seconds: float, multi_task: bool) -> str | None:
    """SR-16: per-answer guard. Medians are checked across the run in the report; here we flag the hard limits."""
    if seconds >= 120:
        return f"SR-16: answer took {seconds:.0f}s (turn limit is 120 s)"
    if multi_task and seconds > 45:
        return f"SR-16: multi-part answer took {seconds:.0f}s (p95 target 45 s)"
    return None

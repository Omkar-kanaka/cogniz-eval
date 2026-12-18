"""Turns one test's failure signals into short issue tags and the spec rules it broke.

Tags are derived from what the test already measured, never typed by hand, so the
same failure always gets the same tag and the report can be grouped and counted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .compare import CompareResult

WRONG_PERIOD = "Wrong period"
NUMBERS_WRONG = "Numbers wrong"
WRONG_GMV_SOURCE = "Wrong GMV source (SR-01)"
WRONG_PROXY = "Wrong proxy at product/category/city (SR-02)"
GROUPING = "Grouping/breakdown issue"
HALLUCINATED = "Hallucinated number (SR-09)"
NO_DATA = "No usable query / no data"
NOT_UNDERSTOOD = "Couldn't understand question"
SLOW = "Slow / timeout (SR-16)"
WORDING_ONLY = "Wording/judge only"
TIMING_DRIFT = "Possible timing drift"

ALL_TAGS = (
    WRONG_PERIOD,
    NUMBERS_WRONG,
    WRONG_GMV_SOURCE,
    WRONG_PROXY,
    GROUPING,
    HALLUCINATED,
    NO_DATA,
    NOT_UNDERSTOOD,
    SLOW,
    WORDING_ONLY,
    TIMING_DRIFT,
)

# Largest gap (percent) on any matched row that still reads as data moving between the two runs.
DRIFT_MAX_GAP_PCT = 5.0

_RULE = re.compile(r"\bSR-\d{2}\b")
_RULE_TAGS = {"SR-01": WRONG_GMV_SOURCE, "SR-02": WRONG_PROXY, "SR-09": HALLUCINATED, "SR-16": SLOW}
_NOT_UNDERSTOOD_WORDS = (
    "couldn't understand",
    "could not understand",
    "didn't understand",
    "not sure what",
    "couldn't map",
    "could not map",
    "rephrase",
    "can you clarify",
)


@dataclass
class Signals:
    failures: list[str] = field(default_factory=list)
    period_ok: str = ""
    numbers_ok: str = ""
    numbers_ok_cogniz_period: str = ""
    comparison: CompareResult | None = None
    got_sql: bool = True
    answer_text: str = ""
    cogniz_error: str = ""


def spec_rules_broken(failures: list[str]) -> list[str]:
    return sorted({m for f in failures for m in _RULE.findall(f)})


def _is_drift(c: CompareResult) -> bool:
    return not c.ok and c.missing_rows == 0 and 0 < c.max_gap_pct <= DRIFT_MAX_GAP_PCT


def categorise(s: Signals) -> tuple[list[str], list[str]]:
    """(issue tags, spec rules broken) for one test. Both empty when the test passed."""
    if not s.failures:
        return [], []
    rules = spec_rules_broken(s.failures)
    tags: list[str] = []

    def add(tag: str) -> None:
        if tag not in tags:
            tags.append(tag)

    if all(f.startswith("Judge:") for f in s.failures):
        return [WORDING_ONLY], rules

    low = (s.answer_text or "").lower()
    if "timed out" in (s.cogniz_error or "").lower() or "timeout" in (s.cogniz_error or "").lower():
        add(SLOW)
    if not s.got_sql:
        add(NOT_UNDERSTOOD if any(w in low for w in _NOT_UNDERSTOOD_WORDS) else NO_DATA)

    if s.period_ok == "No":
        add(WRONG_PERIOD)

    c = s.comparison
    if c is not None and not c.ok:
        if c.cogniz_rows == 0:
            add(NO_DATA)
        elif c.missing_rows:
            add(GROUPING)
        if s.period_ok == "No" and s.numbers_ok_cogniz_period == "Yes":
            pass  # the numbers are right for the period Cogniz chose: the period is the only problem
        elif _is_drift(c):
            add(TIMING_DRIFT)
        elif c.cogniz_rows:
            add(NUMBERS_WRONG)
    elif s.numbers_ok == "No" and c is None and s.got_sql:
        add(NO_DATA)

    for rule in rules:
        if rule in _RULE_TAGS:
            add(_RULE_TAGS[rule])
    return tags, rules

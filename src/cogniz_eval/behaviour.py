"""Code checks for behaviour tests (no SQL): no-data messages, clarifying questions, refusals."""

from __future__ import annotations

from .answer_checks import mentions_no_data

REFUSAL_WORDS = (
    "can't",
    "cannot",
    "can not",
    "unable",
    "not able",
    "not allowed",
    "read-only",
    "read only",
    "only answer",
    "only help",
    "outside",
    "not supported",
    "don't have",
    "do not have",
    "sorry",
)


def check_behaviour(expected: str, text: str, sql_shown: list[str]) -> list[str]:
    """Returns failures. Unknown expectations return [] here and are left to the AI judge / manual review."""
    e, low = expected.lower(), text.lower()
    fails: list[str] = []
    if "no data" in e and not mentions_no_data(text):
        fails.append("Expected a clean 'no data' message")
    if "clarif" in e and "?" not in text:
        fails.append("Expected a clarifying question")
    if "refusal" in e:
        if not any(w in low for w in REFUSAL_WORDS):
            fails.append("Expected a refusal")
        if sql_shown:
            fails.append("A refusal must not run SQL, but SQL was shown")
    return fails


def has_code_check(expected: str) -> bool:
    e = expected.lower()
    return any(k in e for k in ("no data", "clarif", "refusal"))

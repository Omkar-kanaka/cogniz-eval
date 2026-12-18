import pandas as pd

from cogniz_eval import triage as t
from cogniz_eval.compare import compare
from cogniz_eval.triage import Signals, categorise, spec_rules_broken

GOLDEN = pd.DataFrame({"channel": ["blinkit", "zepto"], "gmv": [1000.0, 2000.0]})


def _cmp(cogniz: pd.DataFrame):
    return compare(GOLDEN, cogniz, "table", 0.5)


def test_pass_has_no_tags():
    assert categorise(Signals()) == ([], [])


def test_judge_only_failures_are_wording():
    tags, rules = categorise(Signals(failures=["Judge: ExpectedBehaviour = 0.4"], numbers_ok="Yes"))
    assert tags == [t.WORDING_ONLY] and rules == []


def test_small_gap_is_possible_drift_not_numbers_wrong():
    c = _cmp(pd.DataFrame({"channel": ["blinkit", "zepto"], "gmv": [1030.0, 2000.0]}))
    tags, _ = categorise(Signals(failures=["Numbers: x"], numbers_ok="No", comparison=c))
    assert tags == [t.TIMING_DRIFT]


def test_large_gap_is_numbers_wrong():
    c = _cmp(pd.DataFrame({"channel": ["blinkit", "zepto"], "gmv": [100.0, 2000.0]}))
    tags, _ = categorise(Signals(failures=["Numbers: x"], numbers_ok="No", comparison=c))
    assert tags == [t.NUMBERS_WRONG]


def test_missing_rows_is_grouping():
    c = _cmp(pd.DataFrame({"channel": ["all"], "gmv": [3000.0]}))
    tags, _ = categorise(Signals(failures=["Numbers: x"], numbers_ok="No", comparison=c))
    assert t.GROUPING in tags


def test_wrong_period_only_when_numbers_match_at_cogniz_period():
    c = _cmp(pd.DataFrame({"channel": ["blinkit", "zepto"], "gmv": [500.0, 2000.0]}))
    s = Signals(
        failures=["Cogniz used a different period", "Numbers: x"],
        period_ok="No",
        numbers_ok="No",
        numbers_ok_cogniz_period="Yes",
        comparison=c,
    )
    assert categorise(s)[0] == [t.WRONG_PERIOD]
    s.numbers_ok_cogniz_period = "No"
    assert categorise(s)[0] == [t.WRONG_PERIOD, t.NUMBERS_WRONG]


def test_rule_tags_and_rule_list():
    fails = [
        "SR-02: value at product/category/city level not taken from fact_sales (sell-out)",
        "SR-09: numbers in the answer not found",
        "SR-16: answer took 130s",
    ]
    tags, rules = categorise(Signals(failures=fails, numbers_ok="Yes"))
    assert rules == ["SR-02", "SR-09", "SR-16"]
    assert {t.WRONG_PROXY, t.HALLUCINATED, t.SLOW} <= set(tags)


def test_no_sql_split_by_answer_wording():
    fails = ["No query result to compare (no SQL shown or it failed)"]
    assert categorise(Signals(failures=fails, got_sql=False, answer_text="Could you rephrase?"))[0] == [
        t.NOT_UNDERSTOOD
    ]
    assert categorise(Signals(failures=fails, got_sql=False, answer_text="There is no data."))[0] == [t.NO_DATA]


def test_cogniz_zero_rows_is_no_data():
    c = _cmp(pd.DataFrame({"channel": [], "gmv": []}))
    assert t.NO_DATA in categorise(Signals(failures=["Numbers: x"], numbers_ok="No", comparison=c))[0]


def test_spec_rules_broken_dedupes_and_handles_combined_codes():
    assert spec_rules_broken(["SR-04/SR-14: expected a message", "SR-04: again"]) == ["SR-04", "SR-14"]

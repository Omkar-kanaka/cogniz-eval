"""One test per row of the master file. See conftest.py for how to run."""

from __future__ import annotations

import json

import pandas as pd
import pytest

from cogniz_eval import answer_checks as ac
from cogniz_eval.behaviour import check_behaviour, has_code_check
from cogniz_eval.bq_runner import expand
from cogniz_eval.compare import compare
from cogniz_eval.date_resolver import resolve
from cogniz_eval.sql_checks import check_cogniz_sql

pytestmark = pytest.mark.cogniz


def _fmt(df: pd.DataFrame | None, n: int = 15) -> str:
    if df is None:
        return ""
    return df.head(n).to_csv(index=False)[:4000] + (f"... ({len(df)} rows)" if len(df) > n else "")


def _period_text(a, b) -> str:
    return f"{a}..{b}" if a else ""


def _cogniz_period_ok(params: dict, period) -> str:
    if period.start is None or not params:
        return "n/a"
    dates = {v for v in params.values() if hasattr(v, "year")}
    if not dates:
        return "n/a"
    ok = period.start in dates and (period.end in dates or period.data_through in dates)
    return "Yes" if ok else "No"


def test_case(case, settings, mode, run_date, shared_sql, bq, feed_latest, cogniz, recorder):
    row = recorder.new(case.id, case.prompt)
    period = resolve(case.time_expr, case.cmp_expr, run_date, case.feeds, feed_latest)
    row.period = (
        _period_text(period.start, period.end)
        + (" (no data)" if period.no_data else "")
        + (" (lag expected)" if period.lag_expected else "")
    )
    row.cmp_period = _period_text(period.cmp_start, period.cmp_end)
    row.multi_task = " vs " in case.prompt.lower() or case.prompt.lower().startswith("compare")

    # ---------- 1. golden ----------
    golden = None
    if not case.is_behaviour and not period.no_data:
        try:
            golden = bq.run(expand(case.golden_sql, shared_sql), period.params(), label=f"golden_{case.id}")
            row.golden = _fmt(golden)
        except Exception as e:
            row.result, row.reason = "BLOCKED", f"Golden SQL failed: {e}"
            pytest.fail(row.reason) if case.can_fail else pytest.skip(row.reason)

    if mode == "golden-only":
        if golden is not None and golden.empty:
            row.result, row.reason = "REPORT-ONLY", "Golden returned 0 rows for the resolved period"
        else:
            row.result = "PASS"
        return

    # ---------- 2. ask Cogniz ----------
    ans = cogniz.ask(case.prompt, case.id, case.chat_group, case.turn)
    row.answer, row.seconds, row.screenshot = ans.full_text[:5000], ans.seconds, ans.screenshot
    row.sql = "\n\n".join(ans.sql)[:8000]
    row.params = json.dumps({k: str(v) for k, v in ans.params.items()})
    row.period_ok = _cogniz_period_ok(ans.params, period)
    failures: list[str] = []
    if ans.error:
        failures.append(f"Cogniz: {ans.error}")
    t = ac.latency_target(ans.seconds, row.multi_task)
    if t:
        failures.append(t)

    # ---------- 3. checks ----------
    if case.is_behaviour or period.no_data:
        b = check_behaviour(case.expected if not period.no_data else "no data", ans.full_text, ans.sql)
        if (
            period.no_data
            and period.lag_expected
            and not (ac.mentions_lag(ans.full_text) or ac.mentions_no_data(ans.full_text))
        ):
            b.append("SR-04/SR-14: expected a 'data complete through …' or 'no data' message")
        failures += b
        row.behaviour_ok = "No" if b else ("Yes" if has_code_check(case.expected) or period.no_data else "Judge/manual")
    else:
        rule_fails: list[str] = []
        for q in ans.sql:
            rule_fails += check_cogniz_sql(q, case.spec_rules, allow_legacy=(case.id == "TC-073"))
        frames = []
        for i, q in enumerate(ans.sql):
            try:
                frames.append(bq.run(q, ans.params, label=f"cogniz_{case.id}_{i}"))
            except Exception as e:
                rule_fails.append(f"Cogniz SQL could not be re-run with its parameters: {str(e)[:150]}")
        row.cogniz = "\n---\n".join(_fmt(f) for f in frames)
        if row.period_ok == "No":
            failures.append(f"Cogniz used a different period than {row.period}")
        if frames:
            results = [compare(golden, f, case.compare_mode, case.tolerance_pct) for f in frames]
            best = min(results, key=lambda r: (not r.ok, len(r.problems)))
            row.numbers_ok = "Yes" if best.ok else "No"
            if not best.ok:
                failures.append("Numbers: " + best.summary())
            bad = ac.unbacked_numbers(ans.text, [*frames, golden])
            if bad:
                rule_fails.append(f"SR-09: numbers in the answer not found in the results: {bad[:6]}")
        else:
            row.numbers_ok = "No"
            failures.append("No query result to compare (no SQL shown or it failed)")
        if "SR-10" in case.spec_rules and ac.has_causal_language(ans.text):
            rule_fails.append(f"SR-10: causal wording {ac.has_causal_language(ans.text)}")
        if period.lag_expected and not ac.mentions_lag(ans.full_text):
            rule_fails.append("SR-04: data-lag warning expected (feed is behind)")
        row.rule_failures = "\n".join(rule_fails)
        failures += rule_fails
        row.behaviour_ok = "Judge/manual"

    # ---------- 4. AI judge (optional) ----------
    if settings.judge_enabled and ans.text:
        from cogniz_eval.judge import judge_answer

        scores = judge_answer(settings, case.prompt, ans.full_text, row.cogniz or row.golden, case.expected)
        row.judge = json.dumps(scores)
        for k, v in scores.items():
            if isinstance(v, float) and v < (0.8 if k == "FaithfulnessMetric" else 0.7):
                failures.append(f"Judge: {k} = {v}")

    # ---------- 5. verdict ----------
    row.reason = "\n".join(failures)
    if not failures:
        row.result = "PASS"
    elif case.can_fail:
        row.result = "FAIL"
        pytest.fail("\n".join(failures), pytrace=False)
    else:
        row.result = "REPORT-ONLY"

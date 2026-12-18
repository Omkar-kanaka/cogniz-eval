"""One test per row of the master file. See conftest.py for how to run."""

from __future__ import annotations

import json
import logging
import time

import pandas as pd
import pytest

from cogniz_eval import answer_checks as ac
from cogniz_eval.behaviour import check_behaviour, has_code_check
from cogniz_eval.bq_runner import expand
from cogniz_eval.compare import CompareResult, compare
from cogniz_eval.date_resolver import Period, cmp_for, resolve
from cogniz_eval.sql_checks import check_cogniz_sql
from cogniz_eval.triage import Signals, categorise

pytestmark = pytest.mark.cogniz
log = logging.getLogger("cogniz")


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


def _best(results: list[CompareResult]) -> CompareResult:
    return min(results, key=lambda r: (not r.ok, len(r.problems)))


def _recheck_at_cogniz_period(
    case, period: Period, params: dict, frames: list[pd.DataFrame], bq, shared_sql: dict
) -> tuple[str, str]:
    """Re-run the golden SQL ending on the date Cogniz used; returns (numbers match?, report note)."""
    candidates = [v for v in params.values() if hasattr(v, "year") and v <= period.end]
    cogniz_end = max(candidates) if candidates else None
    if not cogniz_end or cogniz_end == period.end:
        return "", ""
    cs, ce = cmp_for(case.cmp_expr, period.start, cogniz_end)
    params2 = {
        k: v
        for k, v in {"start": period.start, "end": cogniz_end, "cmp_start": cs, "cmp_end": ce}.items()
        if v is not None
    }
    try:
        log.info("%s | re-running golden at Cogniz's own period %s..%s...", case.id, period.start, cogniz_end)
        golden2 = bq.run(expand(case.golden_sql, shared_sql), params2, label=f"golden2_{case.id}")
    except Exception as e:  # diagnostic only: never block the test on it
        log.warning("%s | could not re-run golden at Cogniz's own period: %s", case.id, str(e)[:150])
        return "", ""
    ok = _best([compare(golden2, f, case.compare_mode, case.tolerance_pct) for f in frames]).ok
    verdict = "DO" if ok else "do NOT"
    return ("Yes" if ok else "No"), f"(Numbers {verdict} match at Cogniz's own period {period.start}..{cogniz_end})"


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
    t_start = time.monotonic()
    log.info("%s | %s", case.id, case.prompt)
    log.info("%s | period %s%s", case.id, row.period or "n/a", f" vs {row.cmp_period}" if row.cmp_period else "")

    # ---------- 1. golden ----------
    golden = None
    if not case.is_behaviour and not period.no_data:
        try:
            log.info("%s | running golden SQL on BigQuery...", case.id)
            golden = bq.run(expand(case.golden_sql, shared_sql), period.params(), label=f"golden_{case.id}")
            row.golden = _fmt(golden)
            log.info("%s | golden returned %d row(s)", case.id, len(golden))
        except Exception as e:
            row.result, row.reason = "BLOCKED", f"Golden SQL failed: {e}"
            log.error("%s | BLOCKED: golden SQL failed: %s", case.id, str(e)[:200])
            pytest.fail(row.reason) if case.can_fail else pytest.skip(row.reason)

    if mode == "golden-only":
        if golden is not None and golden.empty:
            row.result, row.reason = "REPORT-ONLY", "Golden returned 0 rows for the resolved period"
        else:
            row.result = "PASS"
        log.info("%s | %s (golden-only)", case.id, row.result)
        return

    # ---------- 2. ask Cogniz ----------
    log.info("%s | asking Cogniz (waits up to %ss)...", case.id, settings.answer_timeout_s)
    ans = cogniz.ask(case.prompt, case.id, case.chat_group, case.turn)
    log.info(
        "%s | Cogniz answered in %ss: %s", case.id, ans.seconds, (ans.text or ans.error).replace(chr(10), " ")[:150]
    )
    log.info(
        "%s | captured %d SQL quer%s, params %s",
        case.id,
        len(ans.sql),
        "y" if len(ans.sql) == 1 else "ies",
        {k: str(v) for k, v in ans.params.items()} or "none",
    )
    row.answer, row.seconds, row.screenshot = ans.full_text[:5000], ans.seconds, ans.screenshot
    row.sql = "\n\n".join(ans.sql)[:8000]
    row.params = json.dumps({k: str(v) for k, v in ans.params.items()})
    row.period_ok = _cogniz_period_ok(ans.params, period)
    failures: list[str] = []
    notes: list[str] = []  # shown in the report, never fail the test
    comparison: CompareResult | None = None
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
                log.info("%s | re-running Cogniz SQL %d on BigQuery...", case.id, i + 1)
                frames.append(bq.run(q, ans.params, label=f"cogniz_{case.id}_{i}"))
            except Exception as e:
                log.warning("%s | Cogniz SQL %d could not be re-run: %s", case.id, i + 1, str(e)[:150])
                rule_fails.append(f"Cogniz SQL could not be re-run with its parameters: {str(e)[:150]}")
        row.cogniz = "\n---\n".join(_fmt(f) for f in frames)
        if row.period_ok == "No":
            failures.append(f"Cogniz used a different period than {row.period}")
        if frames:
            results = [compare(golden, f, case.compare_mode, case.tolerance_pct) for f in frames]
            best = _best(results)
            comparison = best
            row.numbers_ok = "Yes" if best.ok else "No"
            log.info("%s | numbers match golden: %s", case.id, row.numbers_ok)
            if not best.ok:
                failures.append("Numbers: " + best.summary())
            # Only for tests already failing on period: tells "wrong period" apart from "wrong numbers".
            if row.period_ok == "No":
                row.numbers_ok_cogniz_period, note = _recheck_at_cogniz_period(
                    case, period, ans.params, frames, bq, shared_sql
                )
                if note:
                    notes.append(note)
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
        if "SR-02" in case.spec_rules and ans.text and not ac.mentions_proxy(ans.full_text):
            rule_fails.append("SR-02: answer does not say the value is sell-out at MRP (proxy)")
        rule_fails = list(dict.fromkeys(rule_fails))  # one line per problem when Cogniz ran several queries
        row.rule_failures = "\n".join(rule_fails)
        failures += rule_fails
        row.behaviour_ok = "Judge/manual"

    # ---------- 4. AI judge (optional) ----------
    if settings.judge_enabled and ans.text:
        from cogniz_eval.judge import judge_answer

        log.info("%s | AI judge (%s) scoring the answer, this takes a few minutes...", case.id, settings.judge_model)
        scores = judge_answer(settings, case.prompt, ans.full_text, row.cogniz or row.golden, case.expected)
        row.judge = json.dumps(scores)
        log.info("%s | judge scores: %s", case.id, scores)
        for k, v in scores.items():
            if isinstance(v, float) and v < (0.8 if k == "FaithfulnessMetric" else 0.7):
                failures.append(f"Judge: {k} = {v}")

    # ---------- 5. verdict ----------
    row.reason = "\n".join(failures + notes)
    tags, rules = categorise(
        Signals(
            failures=failures,
            period_ok=row.period_ok,
            numbers_ok=row.numbers_ok,
            numbers_ok_cogniz_period=row.numbers_ok_cogniz_period,
            comparison=comparison,
            got_sql=bool(ans.sql),
            answer_text=ans.full_text,
            cogniz_error=ans.error or "",
        )
    )
    row.issue_category = ", ".join(tags)
    row.spec_rules_broken = ", ".join(rules)
    verdict = "PASS" if not failures else ("FAIL" if case.can_fail else "REPORT-ONLY")
    log.info(
        "%s | %s in %.0fs%s",
        case.id,
        verdict,
        time.monotonic() - t_start,
        "" if not failures else " | " + " / ".join(f.replace(chr(10), " ")[:120] for f in failures),
    )
    if not failures:
        row.result = "PASS"
    elif case.can_fail:
        row.result = "FAIL"
        pytest.fail("\n".join(failures), pytrace=False)
    else:
        row.result = "REPORT-ONLY"

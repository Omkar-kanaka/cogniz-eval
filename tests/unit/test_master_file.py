import re

from cogniz_eval.bq_runner import assert_read_only, expand
from cogniz_eval.config import ROOT
from cogniz_eval.date_resolver import _main
from cogniz_eval.test_cases import load_cases, load_shared_sql, select

MASTER = ROOT / "data" / "Cogniz_Automation_Master.xlsx"


def test_master_file_loads_and_is_consistent():
    cases = load_cases(MASTER)
    shared = load_shared_sql(MASTER)
    assert len(cases) == 100 and len({c.id for c in cases}) == 100
    runnable = select(cases, "all")
    assert len(runnable) >= 80
    for c in runnable:
        if c.is_behaviour:
            continue
        sql = expand(c.golden_sql, shared)
        assert not re.search(r"'\d{4}-\d{2}-\d{2}'", sql), f"{c.id}: fixed date left in golden SQL"
        assert_read_only(sql)
        if c.time_expr not in ("all_time", "none", "latest_snapshot", "latest_complete_month"):
            _main(c.time_expr, __import__("datetime").date(2026, 12, 15), __import__("datetime").date(2026, 12, 15))


def test_smoke_suite_and_multi_turn():
    cases = load_cases(MASTER)
    smoke = select(cases, "smoke")
    assert 15 <= len(smoke) <= 30
    mt = [c for c in cases if c.chat_group]
    assert [c.turn for c in mt] == [1, 2, 3]

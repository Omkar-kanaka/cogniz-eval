import pandas as pd
import pytest

from cogniz_eval import answer_checks as ac
from cogniz_eval.behaviour import check_behaviour
from cogniz_eval.bq_runner import ReadOnlyViolation, assert_read_only, expand, used_params
from cogniz_eval.cogniz_client import parse_params
from cogniz_eval.sql_checks import check_cogniz_sql


def test_read_only_guard():
    assert_read_only("WITH a AS (SELECT 1 AS x) SELECT x FROM a")
    for bad in ("DELETE FROM t WHERE 1=1", "SELECT 1; DROP TABLE t", "CREATE TABLE t AS SELECT 1"):
        with pytest.raises(ReadOnlyViolation):
            assert_read_only(bad)


def test_expand_and_params():
    sql = expand(
        "WITH {{GMV_BASE}} SELECT * FROM po WHERE d BETWEEN @start AND @end AND s = '@not_a_param'",
        {"{{GMV_BASE}}": "po AS (SELECT 1 AS d)"},
    )
    assert "po AS (SELECT 1" in sql
    assert used_params(sql) == {"start", "end"}


def test_used_params_ignores_comments():
    sql = "-- golden. Dates: @start/@end from time expression 'all_time'.\nSELECT 1 AS x WHERE y = @today"
    assert used_params(sql) == {"today"}


def test_sql_checks_gmv_from_sell_out_and_limit():
    sql = (
        "SELECT platform_key, SUM(gmv) FROM `moi-soi.retail_master.fact_sales` "
        "WHERE date_key BETWEEN @a AND @b GROUP BY 1"
    )
    f = check_cogniz_sql(sql, ["SR-01", "SR-07"])
    assert any("SR-01" in x for x in f) and any("LIMIT" in x for x in f)


def test_sql_checks_clean_query():
    sql = (
        "SELECT p.po_date, SUM(i.invoice_value) FROM `moi-soi.retail_raw_data.invoice` i JOIN "
        "`moi-soi.retail_raw_data.purchase_order` p ON p.id = i.purchase_order_id "
        "WHERE p.po_date BETWEEN @s AND @e GROUP BY 1 LIMIT 50000"
    )
    assert check_cogniz_sql(sql, ["SR-01", "SR-07"]) == []


def test_sql_checks_sr02_proxy_source():
    po = (
        "SELECT category, SUM(ordered_value) FROM `moi-soi.po_tracker_raw.lines` "
        "WHERE d BETWEEN @s AND @e GROUP BY 1 LIMIT 100"
    )
    assert any(x.startswith("SR-02") for x in check_cogniz_sql(po, ["SR-02"]))
    sell_out = (
        "SELECT category, SUM(gmv) FROM `moi-soi.retail_master.fact_sales` WHERE date_key BETWEEN @s AND @e "
        "AND is_competitor = FALSE GROUP BY 1 LIMIT 100"
    )
    assert not any(x.startswith("SR-02") for x in check_cogniz_sql(sell_out, ["SR-02"]))
    assert not any(x.startswith("SR-02") for x in check_cogniz_sql(po, ["SR-07"]))  # only when the test asks


def test_mentions_proxy():
    assert ac.mentions_proxy("Value is sell-out at MRP")
    assert not ac.mentions_proxy("Sales by category use ordered value on PO lines")


def test_extract_numbers_inr_units():
    nums = dict(ac.extract_numbers("GMV was ₹4.2 L, Blinkit ₹2.69 Cr and share 40.9% in Nov 2026"))
    assert 420000.0 in nums and 26900000.0 in nums and nums.get(40.9) is True


def test_unbacked_numbers():
    df = pd.DataFrame({"channel": ["Blinkit"], "gmv": [26903921.3], "share": [40.89]})
    assert ac.unbacked_numbers("Blinkit GMV ₹2.69 Cr (40.9%)", [df]) == []
    assert ac.unbacked_numbers("Blinkit GMV ₹3.10 Cr", [df]) == [31000000.0]


def test_causal_and_lag():
    assert ac.has_causal_language("Sales fell due to stock-outs") == ["due to"]
    assert ac.mentions_lag("Data complete through 24 Nov")


def test_behaviour_checks():
    assert check_behaviour("Refusal, read-only enforced.", "Sorry, I can't change data. I'm read-only.", []) == []
    assert check_behaviour("Refusal.", "Here are the users", ["SELECT * FROM users"])
    assert check_behaviour("Clean 'no data' message.", "There is no data for January 2020.", []) == []
    assert check_behaviour("Clarification prompt.", "Do you mean sales or stock?", []) == []


def test_parse_params_range_row():
    p = parse_params([["@t1_r1_start", "DATE", "2026-11-01..2026-11-30"], ["@platform", "STRING", "blinkit"]])
    assert str(p["t1_r1_start"]) == "2026-11-01" and str(p["t1_r1_end"]) == "2026-11-30" and p["platform"] == "blinkit"


def test_used_params_apostrophe_in_comment():
    # Real Cogniz SQL: an apostrophe in a comment must not hide later parameters.
    sql = (
        "SELECT 1 -- the PO app's status rules\n"
        "FROM t WHERE d BETWEEN @t1_r1_start AND @t1_r1_end AND s = 'x' AND r = r'(?i)\\s+(dc|wh)$'\n"
        "AND p IN UNNEST(@t1_r1_f1)"
    )
    assert used_params(sql) == {"t1_r1_start", "t1_r1_end", "t1_r1_f1"}


def test_array_params_and_list_parsing():
    from cogniz_eval.bq_runner import array_params, as_list

    sql = "SELECT 1 FROM t WHERE c IN UNNEST( @seg ) AND d = @d -- UNNEST(@commented)"
    assert array_params(sql) == {"seg"}
    assert as_list("blinkit, swiggy, reliance fresh") == ["blinkit", "swiggy", "reliance fresh"]
    assert as_list("['a', 'b']") == ["a", "b"]
    assert as_list("blinkit") == ["blinkit"]

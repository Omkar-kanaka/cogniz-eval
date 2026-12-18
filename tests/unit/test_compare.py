import pandas as pd

from cogniz_eval.compare import compare


def test_table_matches_with_different_column_names_and_order():
    g = pd.DataFrame({"channel": ["Blinkit", "Zepto"], "gmv": [269.04e5, 114.61e5]})
    c = pd.DataFrame({"Platform": ["Zepto", "Blinkit"], "GMV (₹)": [114.61e5, 269.04e5], "rank": [2, 1]})
    assert compare(g, c, "table").ok


def test_number_outside_tolerance_fails():
    g = pd.DataFrame({"channel": ["Blinkit"], "gmv": [100.0]})
    c = pd.DataFrame({"channel": ["Blinkit"], "gmv": [102.0]})
    r = compare(g, c, "table", tol_pct=0.5)
    assert not r.ok and "not matched" in r.summary()


def test_percent_vs_fraction_matches():
    g = pd.DataFrame({"city": ["Mumbai"], "listing_pct": [69.7]})
    c = pd.DataFrame({"city": ["mumbai"], "listing": [0.697]})
    assert compare(g, c).ok


def test_missing_row_fails():
    g = pd.DataFrame({"channel": ["Blinkit", "DMart"], "gmv": [1.0e6, 2.0e6]})
    c = pd.DataFrame({"channel": ["Blinkit"], "gmv": [1.0e6]})
    r = compare(g, c)
    assert not r.ok and "dmart" in r.summary()


def test_ranked_order_matters():
    g = pd.DataFrame({"sku": ["A", "B"], "units": [10.0, 5.0]})
    c = pd.DataFrame({"sku": ["B", "A"], "units": [5.0, 10.0]})
    assert compare(g, c, "table").ok
    assert not compare(g, c, "ranked").ok


def test_value_mode():
    g = pd.DataFrame({"total_gmv": [5209529.08]})
    c = pd.DataFrame({"gmv": [5209529.0], "pos": [303]})
    assert compare(g, c, "value").ok


def test_cogniz_empty_fails():
    g = pd.DataFrame({"x": ["a"], "v": [1.0]})
    assert not compare(g, pd.DataFrame(), "table").ok


def test_gap_and_missing_row_counts():
    g = pd.DataFrame({"channel": ["Blinkit", "DMart"], "gmv": [1000.0, 2000.0]})
    c = pd.DataFrame({"channel": ["Blinkit"], "gmv": [1040.0]})
    r = compare(g, c)
    assert r.missing_rows == 1 and round(r.max_gap_pct, 1) == 3.8

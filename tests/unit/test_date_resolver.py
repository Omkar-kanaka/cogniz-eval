from datetime import date

from cogniz_eval.date_resolver import resolve


def fresh(today):
    return {k: today for k in ("invoice", "po_intake", "sell_out", "stock", "pricing")}


def test_last_month_mid_month():
    p = resolve("last_month", "", date(2026, 12, 15), ["invoice"], fresh(date(2026, 12, 15)))
    assert (p.start, p.end) == (date(2026, 11, 1), date(2026, 11, 30))


def test_last_month_in_january():
    p = resolve("last_month", "", date(2027, 1, 10), ["invoice"], fresh(date(2027, 1, 10)))
    assert (p.start, p.end) == (date(2026, 12, 1), date(2026, 12, 31))


def test_mtd_on_first_day():
    p = resolve("this_month_to_date", "prev_month_same_days", date(2027, 1, 1), ["invoice"], fresh(date(2027, 1, 1)))
    assert (p.start, p.end, p.cmp_start, p.cmp_end) == (
        date(2027, 1, 1),
        date(2027, 1, 1),
        date(2026, 12, 1),
        date(2026, 12, 1),
    )


def test_mtd_on_31st_compares_with_shorter_month():
    p = resolve("this_month_to_date", "prev_month_same_days", date(2027, 3, 31), ["invoice"], fresh(date(2027, 3, 31)))
    assert (p.cmp_start, p.cmp_end) == (date(2027, 2, 1), date(2027, 2, 28))


def test_last_quarter_on_quarter_start():
    p = resolve("last_quarter", "", date(2027, 4, 1), ["invoice"], fresh(date(2027, 4, 1)))
    assert (p.start, p.end) == (date(2027, 1, 1), date(2027, 3, 31))


def test_ytd_vs_last_year():
    p = resolve(
        "this_year_to_date", "last_year_same_period", date(2026, 12, 15), ["invoice"], fresh(date(2026, 12, 15))
    )
    assert (p.start, p.end, p.cmp_start, p.cmp_end) == (
        date(2026, 1, 1),
        date(2026, 12, 15),
        date(2025, 1, 1),
        date(2025, 12, 15),
    )


def test_named_month_rolls_back_a_year():
    p = resolve("named_month:8", "", date(2027, 3, 5), ["po_intake"], fresh(date(2027, 3, 5)))
    assert (p.start, p.end) == (date(2026, 8, 1), date(2026, 8, 31))


def test_last_30_days_ends_yesterday():
    p = resolve("last_n_days:30", "", date(2026, 12, 2), ["sell_out"], fresh(date(2026, 12, 2)))
    assert (p.start, p.end) == (date(2026, 11, 2), date(2026, 12, 1))


def test_stalled_stock_feed_this_month_has_no_data():
    latest = fresh(date(2026, 12, 15))
    latest["stock"] = date(2026, 11, 24)
    p = resolve("this_month_to_date", "", date(2026, 12, 15), ["stock"], latest)
    assert p.no_data and p.lag_expected


def test_stalled_feed_clips_last_month():
    latest = fresh(date(2026, 12, 15))
    latest["stock"] = date(2026, 11, 24)
    p = resolve("last_month", "", date(2026, 12, 15), ["stock"], latest)
    assert (p.start, p.end) == (date(2026, 11, 1), date(2026, 11, 24)) and p.lag_expected


def test_latest_complete_month_with_stalled_pricing_is_october():
    latest = fresh(date(2026, 12, 15))
    latest["pricing"] = date(2026, 11, 24)
    p = resolve("latest_complete_month", "", date(2026, 12, 15), ["pricing"], latest)
    assert (p.start, p.end) == (date(2026, 10, 1), date(2026, 10, 31))


def test_latest_complete_month_normal_feed():
    latest = fresh(date(2026, 12, 15))
    latest["invoice"] = date(2026, 12, 14)
    p = resolve("latest_complete_month", "", date(2026, 12, 15), ["invoice"], latest)
    assert (p.start, p.end) == (date(2026, 11, 1), date(2026, 11, 30)) and not p.lag_expected


def test_snapshot_uses_latest_stock_day():
    latest = fresh(date(2026, 12, 15))
    latest["stock"] = date(2026, 11, 24)
    p = resolve("latest_snapshot", "", date(2026, 12, 15), ["stock"], latest)
    assert p.start == p.end == date(2026, 11, 24)


def test_future_fixed_period_is_no_data():
    p = resolve("fixed:2027-03-01..2027-03-31", "", date(2026, 12, 15), ["po_intake"], fresh(date(2026, 12, 15)))
    assert p.no_data


def test_params_only_include_set_values():
    p = resolve("last_month", "", date(2026, 12, 15), ["invoice"], fresh(date(2026, 12, 15)))
    assert set(p.params()) == {"today", "start", "end"}


def test_cmp_for_follows_a_shorter_end():
    from cogniz_eval.date_resolver import cmp_for

    assert cmp_for("last_year_same_period", date(2026, 1, 1), date(2026, 12, 17)) == (
        date(2025, 1, 1),
        date(2025, 12, 17),
    )
    assert cmp_for("", date(2026, 1, 1), date(2026, 12, 17)) == (None, None)

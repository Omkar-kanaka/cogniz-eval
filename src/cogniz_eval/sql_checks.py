"""Code checks on the SQL Cogniz shows in "How this was calculated" (spec rules SR-01, SR-02, SR-05, SR-06, SR-07)."""

from __future__ import annotations

import re

import sqlglot
from sqlglot import exp

ROW_CAP = 50_000


def check_cogniz_sql(sql: str, spec_rules: list[str], allow_legacy: bool = False) -> list[str]:
    failures: list[str] = []
    if not sql or not sql.strip():
        return ["SR-07: no SQL shown in 'How this was calculated'"]
    try:
        stmts = [s for s in sqlglot.parse(sql, read="bigquery") if s is not None]
    except sqlglot.errors.ParseError as e:
        return [f"SR-07: SQL does not parse ({str(e)[:120]})"]
    if len(stmts) != 1 or not isinstance(stmts[0], (exp.Select, exp.Union)):
        failures.append("SR-07: not a single read-only SELECT")
        return failures
    tree = stmts[0]
    low = re.sub(r"\s+", " ", sql.lower())

    # SR-07: row limit present and <= 50,000 on the outer query
    lim = tree.args.get("limit")
    if lim is None:
        failures.append("SR-07: outer query has no LIMIT")
    else:
        try:
            n = int(lim.expression.name)
            if n > ROW_CAP:
                failures.append(f"SR-07: LIMIT {n} is above {ROW_CAP}")
        except (AttributeError, ValueError):
            pass
    # SR-07: dates as named parameters, not literals
    if re.search(r"'\d{4}-\d{2}-\d{2}'", sql) and "@" not in sql:
        failures.append("SR-07: dates are written as literals, not @named parameters")
    # SR-01: GMV / sales must be invoiced value, not sell-out
    if "SR-01" in spec_rules:
        if "fact_sales" in low and "invoice_value" not in low:
            failures.append("SR-01: GMV/sales taken from fact_sales (sell-out) instead of invoice.invoice_value")
        if "invoice_value" in low and "invoice_date" in low and "po_date" not in low:
            failures.append("SR-01: invoiced value dated by invoice_date instead of po_date")
    # SR-02: value at product/category/city level must be sell-out at MRP (the master file tags only those tests)
    if "SR-02" in spec_rules and "fact_sales" not in low:
        failures.append("SR-02: value at product/category/city level not taken from fact_sales (sell-out)")
    # legacy tracker
    if "fact_purchase_order" in low and not allow_legacy:
        failures.append("Uses the old fact_purchase_order tracker")
    # SR-06: own-brand filter on retail_master facts
    if (
        "SR-06" not in spec_rules
        and re.search(r"retail_master\.fact_(sales|availability)", low)
        and "is_competitor" not in low
    ):
        failures.append("SR-06: own-brand (is_competitor = FALSE) filter missing")
    # SR-05: stock must not be summed over time
    sums_stock = re.search(r"sum\s*\(\s*[\w.]*(soh_fe_be|usable_stock)", low)
    single_day = re.search(r"date_key\s*=\s*", low) or "max(date_key)" in low
    if "SR-05" in spec_rules and sums_stock and not single_day:
        failures.append("SR-05: stock appears to be summed over several days")
    return failures

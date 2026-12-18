"""Compares the golden result with Cogniz's result without relying on column names.

Rows are matched on their text values (channel, city, month ...); numbers are matched within a tolerance.
A percentage stored as 0.25 in one result and 25 in the other still matches.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime

import pandas as pd


@dataclass
class CompareResult:
    ok: bool
    problems: list[str] = field(default_factory=list)
    matched_rows: int = 0
    golden_rows: int = 0
    cogniz_rows: int = 0
    missing_rows: int = 0
    max_gap_pct: float = 0.0  # largest gap on a matched row's unmatched number, vs its nearest Cogniz number

    def summary(self) -> str:
        head = f"{self.matched_rows}/{self.golden_rows} golden rows matched (Cogniz has {self.cogniz_rows})"
        return head if self.ok else head + ": " + "; ".join(self.problems[:8])


def _norm_text(v) -> str:
    if isinstance(v, (date, datetime, pd.Timestamp)):
        return pd.Timestamp(v).strftime("%Y-%m-%d")
    s = str(v).strip().lower()
    s = re.sub(r"\s+", " ", s)
    return s


def _is_number(v) -> bool:
    if v is None or isinstance(v, bool):
        return False
    if isinstance(v, (int, float)) and not (isinstance(v, float) and math.isnan(v)):
        return True
    try:
        from decimal import Decimal

        return isinstance(v, Decimal)
    except ImportError:
        return False


def split_row(row: pd.Series) -> tuple[tuple[str, ...], list[float]]:
    keys, nums = [], []
    for v in row.tolist():
        if v is None or (isinstance(v, float) and math.isnan(v)):
            continue
        if _is_number(v):
            nums.append(float(v))
        else:
            t = _norm_text(v)
            try:  # numbers that arrived as text ("1,234.5")
                nums.append(float(t.replace(",", "")))
            except ValueError:
                keys.append(t)
    return tuple(keys), nums


def numbers_close(a: float, b: float, tol_pct: float) -> bool:
    for x in (b, b * 100, b / 100):  # fraction vs percent
        if a == x:
            return True
        if abs(a - x) <= max(abs(a), abs(x)) * tol_pct / 100 + 1e-9:
            return True
        if abs(a) < 1 and abs(a - x) < 0.01:  # tiny values, rounding
            return True
    return False


def gap_pct(a: float, b: float) -> float:
    scale = max(abs(a), abs(b))
    return 0.0 if scale == 0 else abs(a - b) / scale * 100


def _row_matches(g_nums: list[float], c_nums: list[float], tol_pct: float) -> list[float]:
    """Golden numbers that have no close number in the Cogniz row."""
    return [g for g in g_nums if not any(numbers_close(g, c, tol_pct) for c in c_nums)]


def compare(
    golden: pd.DataFrame,
    cogniz: pd.DataFrame,
    mode: str = "table",
    tol_pct: float = 0.5,
    ignore_keys: set[str] | None = None,
) -> CompareResult:
    ignore_keys = {k.lower() for k in (ignore_keys or set())}
    res = CompareResult(ok=True, golden_rows=len(golden), cogniz_rows=len(cogniz))
    if golden.empty and cogniz.empty:
        res.matched_rows = 0
        return res
    if golden.empty:
        res.ok = False
        res.problems.append("Golden returned no rows but Cogniz returned some")
        return res
    if cogniz.empty:
        res.ok = False
        res.problems.append("Cogniz returned no rows")
        return res

    c_rows = [split_row(r) for _, r in cogniz.iterrows()]

    if mode == "value":
        g_keys, g_nums = split_row(golden.iloc[0])
        all_c = [n for _, nums in c_rows for n in nums]
        miss = _row_matches(g_nums, all_c, tol_pct)
        res.matched_rows = 0 if miss else 1
        if miss:
            res.ok = False
            res.max_gap_pct = max(min(gap_pct(g, c) for c in all_c) for g in miss) if all_c else 100.0
            res.problems.append(f"value(s) {miss} not found in Cogniz result")
        return res

    used: set[int] = set()
    order: list[int] = []
    for gi, (_, grow) in enumerate(golden.iterrows()):
        g_keys, g_nums = split_row(grow)
        g_keyset = set(g_keys) - ignore_keys
        cand = [j for j, (ck, _) in enumerate(c_rows) if j not in used and g_keyset <= set(ck)]
        if not cand:
            res.ok = False
            res.missing_rows += 1
            res.problems.append(f"row {' | '.join(g_keys) or gi} missing in Cogniz")
            continue
        best, best_miss = cand[0], _row_matches(g_nums, c_rows[cand[0]][1], tol_pct)
        for j in cand[1:]:
            if not best_miss:
                break
            miss = _row_matches(g_nums, c_rows[j][1], tol_pct)
            if len(miss) < len(best_miss):
                best, best_miss = j, miss
        used.add(best)
        order.append(best)
        if best_miss:
            res.ok = False
            c_nums = c_rows[best][1]
            if c_nums:
                res.max_gap_pct = max(res.max_gap_pct, max(min(gap_pct(g, c) for c in c_nums) for g in best_miss))
            else:
                res.max_gap_pct = max(res.max_gap_pct, 100.0)
            res.problems.append(f"row {' | '.join(g_keys)}: golden {best_miss} not matched (Cogniz {c_rows[best][1]})")
        else:
            res.matched_rows += 1

    extra = len(c_rows) - len(used)
    if extra and mode != "ranked":
        res.problems.append(f"note: Cogniz has {extra} extra row(s)")  # extra rows alone do not fail
    if mode == "ranked" and order != sorted(order):
        res.ok = False
        res.problems.append("rows are not in the golden order (ranking differs)")
    return res

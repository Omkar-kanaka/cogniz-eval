"""Turn a time expression ("last_month", "this_year_to_date" ...) into real dates for one run.

Used for both sides of a test so Cogniz and the golden SQL are compared on the same period,
whatever day the automation runs.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta

# Normal delay (days) before a day's data is fully loaded, per feed. A feed later than this is "lagging".
EXPECTED_LAG_DAYS = {
    "invoice": 1,
    "po_intake": 1,
    "sell_out": 2,
    "stock": 2,
    "pricing": 2,
    "legacy_fulfilment": 1,
    "none": 0,
}


@dataclass
class Period:
    start: date | None = None
    end: date | None = None
    cmp_start: date | None = None
    cmp_end: date | None = None
    today: date | None = None
    data_through: date | None = None
    lag_expected: bool = False  # answer must show a data-lag warning (SEGMENT_DATA_LAG)
    no_data: bool = False  # requested period has no data at all: test the message, not numbers
    notes: list[str] = field(default_factory=list)

    def params(self) -> dict:
        """BigQuery named parameters for the golden SQL (only the ones that are set)."""
        p = {
            "today": self.today,
            "start": self.start,
            "end": self.end,
            "cmp_start": self.cmp_start,
            "cmp_end": self.cmp_end,
        }
        return {k: v for k, v in p.items() if v is not None}


def _month_end(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y += d.year
    m += 1
    return d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1]))


def _quarter_start(d: date) -> date:
    return date(d.year, 3 * ((d.month - 1) // 3) + 1, 1)


def _main(expr: str, today: date, data_through: date) -> tuple[date | None, date | None]:
    if expr in ("all_time", "none"):
        return None, None
    if expr == "this_month_to_date":
        return today.replace(day=1), today
    if expr == "last_month":
        end = today.replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end
    if expr == "this_quarter_to_date":
        return _quarter_start(today), today
    if expr == "last_quarter":
        end = _quarter_start(today) - timedelta(days=1)
        return _quarter_start(end), end
    if expr == "this_year_to_date":
        return date(today.year, 1, 1), today
    if expr.startswith("last_n_days:"):
        n = int(expr.split(":")[1])
        end = today - timedelta(days=1)
        return end - timedelta(days=n - 1), end
    if expr.startswith("last_n_months:"):  # n full months before the current month
        n = int(expr.split(":")[1])
        end = today.replace(day=1) - timedelta(days=1)
        return _add_months(today.replace(day=1), -n), end
    if expr.startswith("named_month:"):  # "in August" = the most recent August that has started
        m = int(expr.split(":")[1])
        y = today.year if m <= today.month else today.year - 1
        s = date(y, m, 1)
        return s, _month_end(s)
    if expr.startswith("fixed:"):
        a, b = expr.split(":", 1)[1].split("..")
        return date.fromisoformat(a), date.fromisoformat(b)
    if expr == "latest_complete_month":  # spec default: latest month complete for every selected feed
        last = (
            data_through
            if data_through == _month_end(data_through)
            else data_through.replace(day=1) - timedelta(days=1)
        )
        return last.replace(day=1), last
    if expr == "latest_snapshot":  # stock is a snapshot: the latest loaded day
        return data_through, data_through
    raise ValueError(f"Unknown time expression: {expr}")


def _cmp(expr: str, start: date, end: date) -> tuple[date | None, date | None]:
    if not expr:
        return None, None
    if expr == "prev_month_same_days":
        cs = _add_months(start, -1)
        ce = _add_months(end, -1) if end.day <= calendar.monthrange(cs.year, cs.month)[1] else _month_end(cs)
        return cs, min(ce, _month_end(cs))
    if expr == "last_year_same_period":
        return _add_months(start, -12), _add_months(end, -12)
    if expr == "prev_quarter_same_length":
        cs = _add_months(start, -3)
        return cs, cs + (end - start)
    if expr == "last_quarter":
        e = _quarter_start(start) - timedelta(days=1)
        return _quarter_start(e), e
    raise ValueError(f"Unknown comparison expression: {expr}")


def cmp_for(expr: str, start: date, end: date) -> tuple[date | None, date | None]:
    """Recompute a comparison period for a different start/end (e.g. Cogniz's own chosen end date)."""
    return _cmp(expr, start, end)


def resolve(expr: str, cmp_expr: str, today: date, feeds: list[str], feed_latest: dict[str, date]) -> Period:
    """feeds: the data feeds the test uses; feed_latest: latest loaded date per feed (queried at run start)."""
    feeds = [f for f in feeds if f and f != "none"]
    data_through = min([feed_latest[f] for f in feeds] + [today]) if feeds else today
    p = Period(today=today, data_through=data_through)
    lagging = [f for f in feeds if (today - feed_latest[f]).days > EXPECTED_LAG_DAYS.get(f, 1)]

    start, end = _main(expr, today, data_through)
    if start is None or end is None:
        return p
    cs, ce = _cmp(cmp_expr, start, end)

    fixed_past = expr.startswith(("fixed:", "named_month:"))
    if start > data_through:  # nothing loaded yet for this period
        p.no_data = True
        p.lag_expected = bool(lagging) or not fixed_past
        p.notes.append(f"No data in {start}..{end}; data loaded through {data_through}.")
    elif end > data_through:  # clip to what is loaded; shorten the comparison by the same amount
        cut = (end - data_through).days
        end = data_through
        if ce is not None:
            ce = ce - timedelta(days=cut)
        p.lag_expected = bool(lagging)
        p.notes.append(f"Period clipped to data loaded through {data_through}.")
    p.start, p.end, p.cmp_start, p.cmp_end = start, end, cs, ce
    if lagging:
        p.notes.append("Lagging feed(s): " + ", ".join(lagging))
    return p

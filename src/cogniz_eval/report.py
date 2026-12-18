"""Writes one results_<run id>.xlsx per run (columns as in the master file's Results_Template sheet)."""

from __future__ import annotations

import statistics
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from .triage import ALL_TAGS


@dataclass
class ResultRow:
    run_id: str
    run_date: str
    test_id: str
    prompt: str
    period: str = ""
    cmp_period: str = ""
    answer: str = ""
    sql: str = ""
    params: str = ""
    period_ok: str = ""
    golden: str = ""
    cogniz: str = ""
    numbers_ok: str = ""
    numbers_ok_cogniz_period: str = ""
    behaviour_ok: str = ""
    rule_failures: str = ""
    seconds: float | None = None
    screenshot: str = ""
    judge: str = ""
    result: str = ""
    reason: str = ""
    issue_category: str = ""
    spec_rules_broken: str = ""
    multi_task: bool = False


# (header, ResultRow field, column width): one place defines order, so columns can't drift apart.
LAYOUT: list[tuple[str, str, int]] = [
    ("Run ID", "run_id", 18),
    ("Run date", "run_date", 11),
    ("Test ID", "test_id", 9),
    ("Prompt", "prompt", 40),
    ("Resolved period", "period", 22),
    ("Compare period", "cmp_period", 22),
    ("Cogniz answer", "answer", 50),
    ("Cogniz SQL", "sql", 50),
    ("Cogniz parameters", "params", 30),
    ("Cogniz period matches?", "period_ok", 12),
    ("Golden result", "golden", 40),
    ("Cogniz result", "cogniz", 40),
    ("Numbers match?", "numbers_ok", 12),
    ("Numbers match at Cogniz's own period?", "numbers_ok_cogniz_period", 12),
    ("Expected behaviour met?", "behaviour_ok", 12),
    ("Spec rule failures", "rule_failures", 40),
    ("Response time (s)", "seconds", 10),
    ("Screenshot", "screenshot", 30),
    ("DeepEval / Ragas scores", "judge", 30),
    ("Result (PASS / FAIL / BLOCKED / REPORT-ONLY)", "result", 14),
    ("Failure reason", "reason", 60),
    ("Issue category", "issue_category", 30),
    ("Spec rules broken", "spec_rules_broken", 14),
]
COLUMNS = [h for h, _, _ in LAYOUT]
RESULT_COL = COLUMNS.index("Result (PASS / FAIL / BLOCKED / REPORT-ONLY)")
FILL = {"PASS": "C6EFCE", "FAIL": "F8CBAD", "BLOCKED": "FFE699", "REPORT-ONLY": "DDEBF7", "SKIPPED": "EDEDED"}
EXCEL_CELL_MAX = 32000


def tag_counts(rows: list[ResultRow]) -> Counter[str]:
    counts: Counter[str] = Counter()
    for r in rows:
        counts.update(t.strip() for t in r.issue_category.split(",") if t.strip())
    return counts


@dataclass
class Recorder:
    run_id: str
    run_date: str
    rows: list[ResultRow] = field(default_factory=list)

    def new(self, test_id: str, prompt: str) -> ResultRow:
        r = ResultRow(self.run_id, self.run_date, test_id, prompt)
        self.rows.append(r)
        return r

    def write(self, folder: Path) -> Path:
        folder.mkdir(parents=True, exist_ok=True)
        wb = Workbook()
        ws = wb.active
        ws.title = "Results"
        ws.append(COLUMNS)
        for r in self.rows:
            values = [getattr(r, attr) for _, attr, _ in LAYOUT]
            ws.append([(v[:EXCEL_CELL_MAX] if isinstance(v, str) else v) for v in values])
        for c in ws[1]:
            c.font = Font(name="Arial", bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="1F3864")
            c.alignment = Alignment(wrap_text=True)
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.font = Font(name="Arial", size=9)
                c.alignment = Alignment(wrap_text=True, vertical="top")
            res = row[RESULT_COL].value or ""
            if res in FILL:
                row[RESULT_COL].fill = PatternFill("solid", fgColor=FILL[res])
        for i, (_, _, width) in enumerate(LAYOUT, 1):
            ws.column_dimensions[ws.cell(1, i).column_letter].width = width
        ws.freeze_panes = "D2"

        s = wb.create_sheet("Summary", 0)
        counts = {k: sum(1 for r in self.rows if r.result == k) for k in FILL}
        times = [r.seconds for r in self.rows if r.seconds]
        single = [r.seconds for r in self.rows if r.seconds and not r.multi_task]
        multi = [r.seconds for r in self.rows if r.seconds and r.multi_task]
        tags = tag_counts(self.rows)
        lines = [
            ("Run ID", self.run_id),
            ("Run date", self.run_date),
            ("Tests", len(self.rows)),
            *counts.items(),
            (
                "Median answer time, single-task (s) — target ≤ 12",
                round(statistics.median(single), 1) if single else "—",
            ),
            ("Median answer time, multi-part (s) — target ≤ 20", round(statistics.median(multi), 1) if multi else "—"),
            ("Slowest answer (s)", max(times) if times else "—"),
            ("", ""),
            ("Issue category (tests tagged)", ""),
            *[(t, tags.get(t, 0)) for t in ALL_TAGS],
        ]
        for k, v in lines:
            s.append([k, v])
        s.column_dimensions["A"].width = 52
        s.column_dimensions["B"].width = 22
        for row in s.iter_rows():
            for c in row:
                c.font = Font(name="Arial", size=10, bold=(c.column == 1))
        path = folder / f"results_{self.run_id}.xlsx"
        wb.save(path)
        return path

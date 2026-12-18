"""Writes one results_<run id>.xlsx per run (columns as in the master file's Results_Template sheet)."""

from __future__ import annotations

import statistics
from dataclasses import asdict, dataclass, field
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

COLUMNS = [
    "Run ID",
    "Run date",
    "Test ID",
    "Prompt",
    "Resolved period",
    "Compare period",
    "Cogniz answer",
    "Cogniz SQL",
    "Cogniz parameters",
    "Cogniz period matches?",
    "Golden result",
    "Cogniz result",
    "Numbers match?",
    "Expected behaviour met?",
    "Spec rule failures",
    "Response time (s)",
    "Screenshot",
    "DeepEval / Ragas scores",
    "Result (PASS / FAIL / BLOCKED / REPORT-ONLY)",
    "Failure reason",
]
FILL = {"PASS": "C6EFCE", "FAIL": "F8CBAD", "BLOCKED": "FFE699", "REPORT-ONLY": "DDEBF7", "SKIPPED": "EDEDED"}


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
    behaviour_ok: str = ""
    rule_failures: str = ""
    seconds: float | None = None
    screenshot: str = ""
    judge: str = ""
    result: str = ""
    reason: str = ""
    multi_task: bool = False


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
            d = asdict(r)
            d.pop("multi_task")
            ws.append([(str(v)[:32000] if isinstance(v, str) else v) for v in d.values()])
        for c in ws[1]:
            c.font = Font(name="Arial", bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="1F3864")
            c.alignment = Alignment(wrap_text=True)
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.font = Font(name="Arial", size=9)
                c.alignment = Alignment(wrap_text=True, vertical="top")
            res = row[18].value or ""
            if res in FILL:
                row[18].fill = PatternFill("solid", fgColor=FILL[res])
        for i, w in enumerate([18, 11, 9, 40, 22, 22, 50, 50, 30, 12, 40, 40, 12, 12, 40, 10, 30, 30, 14, 60], 1):
            ws.column_dimensions[ws.cell(1, i).column_letter].width = w
        ws.freeze_panes = "D2"

        s = wb.create_sheet("Summary", 0)
        counts = {k: sum(1 for r in self.rows if r.result == k) for k in FILL}
        times = [r.seconds for r in self.rows if r.seconds]
        single = [r.seconds for r in self.rows if r.seconds and not r.multi_task]
        multi = [r.seconds for r in self.rows if r.seconds and r.multi_task]
        lines = [
            ("Run ID", self.run_id),
            ("Run date", self.run_date),
            ("Tests", len(self.rows)),
            *[(k, v) for k, v in counts.items()],
            (
                "Median answer time, single-task (s) — target ≤ 12",
                round(statistics.median(single), 1) if single else "—",
            ),
            ("Median answer time, multi-part (s) — target ≤ 20", round(statistics.median(multi), 1) if multi else "—"),
            ("Slowest answer (s)", max(times) if times else "—"),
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

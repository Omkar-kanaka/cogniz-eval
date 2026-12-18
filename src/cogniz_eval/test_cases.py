"""Reads the master Excel file (Test_Cases + Shared_SQL sheets) into TestCase objects."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl

COLUMNS = {
    "Test ID": "id",
    "Category": "category",
    "Domain": "domain",
    "Prompt": "prompt",
    "Chat group / turn": "chat",
    "Automate": "automate",
    "Suite": "suite",
    "Blocker": "blocker",
    "Time expression": "time_expr",
    "Compare period": "cmp_expr",
    "Data feeds": "feeds",
    "Golden status": "golden_status",
    "Compare mode": "compare_mode",
    "Tolerance %": "tolerance_pct",
    "Expected behaviour": "expected",
    "Spec rules checked": "spec_rules",
    "Golden SQL": "golden_sql",
}


@dataclass
class TestCase:
    id: str
    category: str = ""
    domain: str = ""
    prompt: str = ""
    chat: str = ""
    automate: str = "Yes"
    suite: str = "Regression"
    blocker: str = ""
    time_expr: str = "none"
    cmp_expr: str = ""
    feeds: list[str] = field(default_factory=list)
    golden_status: str = ""
    compare_mode: str = "table"
    tolerance_pct: float = 0.5
    expected: str = ""
    spec_rules: list[str] = field(default_factory=list)
    golden_sql: str = ""

    @property
    def chat_group(self) -> str | None:
        m = re.match(r"\s*(\w+)\s*/\s*turn\s*(\d+)", self.chat or "")
        return m.group(1) if m else None

    @property
    def turn(self) -> int:
        m = re.match(r"\s*\w+\s*/\s*turn\s*(\d+)", self.chat or "")
        return int(m.group(1)) if m else 1

    @property
    def runnable(self) -> bool:
        return self.automate.strip().lower() == "yes" and not self.golden_status.upper().startswith("ON HOLD")

    @property
    def can_fail(self) -> bool:
        """Only approved goldens (and behaviour tests) may fail the build; AI_DRAFT rows are report-only."""
        s = self.golden_status.upper()
        return s.startswith("APPROVED") or s.startswith("BEHAVIOUR")

    @property
    def is_behaviour(self) -> bool:
        return self.compare_mode == "behaviour" or not self.golden_sql.strip()


def load_cases(path: Path) -> list[TestCase]:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb["Test_Cases"]
    rows = ws.iter_rows(values_only=True)
    header = [str(h).strip() if h else "" for h in next(rows)]
    missing = [c for c in COLUMNS if c not in header]
    if missing:
        raise ValueError(f"Master file is missing columns: {missing}")
    idx = {COLUMNS[h]: i for i, h in enumerate(header) if h in COLUMNS}
    cases: list[TestCase] = []
    for r in rows:
        if not r or not r[idx["id"]]:
            continue
        v = {k: ("" if r[i] is None else r[i]) for k, i in idx.items()}
        cases.append(
            TestCase(
                id=str(v["id"]).strip(),
                category=str(v["category"]),
                domain=str(v["domain"]),
                prompt=str(v["prompt"]).strip(),
                chat=str(v["chat"]),
                automate=str(v["automate"] or "No"),
                suite=str(v["suite"] or "Regression"),
                blocker=str(v["blocker"]),
                time_expr=str(v["time_expr"] or "none").strip(),
                cmp_expr=str(v["cmp_expr"]).strip(),
                feeds=[f.strip() for f in str(v["feeds"]).split(",") if f.strip()],
                golden_status=str(v["golden_status"]).strip(),
                compare_mode=str(v["compare_mode"] or "table").strip(),
                tolerance_pct=float(v["tolerance_pct"] or 0.5),
                expected=str(v["expected"]),
                spec_rules=[s.strip() for s in str(v["spec_rules"]).split(",") if s.strip()],
                golden_sql=str(v["golden_sql"]),
            )
        )
    return cases


def load_shared_sql(path: Path) -> dict[str, str]:
    """{{PLACEHOLDER}} -> SQL text, from the Shared_SQL sheet."""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out = {}
    for r in wb["Shared_SQL"].iter_rows(min_row=2, values_only=True):
        if r and r[0]:
            out[str(r[0]).strip()] = str(r[3])
    return out


def select(cases: list[TestCase], suite: str = "all", ids: list[str] | None = None) -> list[TestCase]:
    chosen = [c for c in cases if c.runnable]
    if ids:
        wanted = {i.strip().upper() for i in ids}
        chosen = [c for c in chosen if c.id.upper() in wanted]
    elif suite.lower() == "smoke":
        chosen = [c for c in chosen if c.suite.lower() == "smoke"]
    return chosen

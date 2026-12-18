"""Asks Cogniz a prompt in the browser (Playwright) and reads what the user sees.

Sign in once with `python scripts/login.py`; the saved session (auth/state.json) is reused.
Selectors live in config/selectors.yaml so a UI change only needs a config edit.
"""

from __future__ import annotations

import contextlib
import re
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from .config import ROOT, Settings


@dataclass
class CognizAnswer:
    prompt: str
    text: str = ""
    tables: list[list[list[str]]] = field(default_factory=list)  # each table: rows of cell texts (row 0 = header)
    chips: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    sql: list[str] = field(default_factory=list)  # one per query shown
    params: dict[str, object] = field(default_factory=dict)  # @name -> value (dates parsed)
    seconds: float = 0.0
    screenshot: str = ""
    error: str = ""
    timed_out: bool = False

    @property
    def full_text(self) -> str:
        return "\n".join([self.text, *self.chips, *self.warnings])


def load_selectors(path: Path | None = None) -> dict[str, str]:
    with open(path or ROOT / "config" / "selectors.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def parse_params(rows: list[list[str]]) -> dict[str, object]:
    """Parameter table rows -> {name: value}.

    A range '2026-11-01..2026-11-30' (or 'to') also gives name_start/name_end.
    """
    out: dict[str, object] = {}
    for r in rows:
        cells = [c.strip() for c in r if c and c.strip()]
        if len(cells) < 2:
            continue
        name = cells[0].lstrip("@").strip()  # Cogniz shows "@ t1_r1_start" (with a space)
        val = cells[-1]
        dates = _DATE.findall(val)
        if len(dates) == 2:
            # Cogniz shows one row for a range, e.g. @t1_r1_start = 2026-11-01..2026-11-30, while the SQL
            # uses @t1_r1_start and @t1_r1_end.
            a, b = date.fromisoformat(dates[0]), date.fromisoformat(dates[1])
            base = re.sub(r"_(start|end)$", "", name)
            out[base + "_start"] = a
            out[base + "_end"] = b
            if base == name:
                out[name + "_range"] = f"{a}..{b}"
        elif len(dates) == 1:
            out[name] = date.fromisoformat(dates[0])
        else:
            out[name] = val
    return out


class CognizClient:
    def __init__(self, settings: Settings, screenshot_dir: Path):
        self.s = settings
        self.sel = load_selectors()
        self.shots = screenshot_dir
        self.shots.mkdir(parents=True, exist_ok=True)
        # Playwright objects, set by start(); typed Any because playwright is imported lazily.
        self._pw: Any = None
        self._browser: Any = None
        self._ctx: Any = None
        self.page: Any = None
        self.current_group: str | None = None

    # ---------- lifecycle ----------
    def start(self) -> CognizClient:
        from playwright.sync_api import sync_playwright

        if not self.s.cogniz_auth_state.exists():
            raise RuntimeError("No saved Cogniz login. Run: python scripts/login.py")
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=self.s.headless)
        self._ctx = self._browser.new_context(
            storage_state=str(self.s.cogniz_auth_state), viewport={"width": 1440, "height": 1000}
        )
        self.page = self._ctx.new_page()
        self.page.goto(self.s.cogniz_url, wait_until="domcontentloaded")
        return self

    def close(self) -> None:
        for x in (self._ctx, self._browser):
            with contextlib.suppress(Exception):
                x and x.close()
        if self._pw:
            self._pw.stop()

    # ---------- helpers ----------
    def _texts(self, selector: str, root=None) -> list[str]:
        loc = (root or self.page).locator(selector)
        return [t.strip() for t in loc.all_inner_texts() if t.strip()]

    def _tables(self, root) -> list[list[list[str]]]:
        out = []
        for t in root.locator(self.sel["tables"]).all():
            rows = []
            for tr in t.locator("tr").all():
                rows.append([c.strip() for c in tr.locator("th, td").all_inner_texts()])
            if rows:
                out.append(rows)
        return out

    def new_chat(self) -> None:
        self.page.locator(self.sel["new_chat_button"]).first.click()
        self.page.locator(self.sel["prompt_input"]).first.wait_for(state="visible", timeout=15000)

    # ---------- main ----------
    def ask(self, prompt: str, test_id: str, chat_group: str | None = None, turn: int = 1) -> CognizAnswer:
        """New chat for every test, except later turns of the same chat group (multi-turn tests)."""
        ans = CognizAnswer(prompt=prompt)
        page = self.page
        if not (chat_group and turn > 1 and self.current_group == chat_group):
            self.new_chat()
        self.current_group = chat_group
        before = page.locator(self.sel["answer_block"]).count()
        box = page.locator(self.sel["prompt_input"]).first
        box.fill(prompt)
        t0 = time.monotonic()
        page.locator(self.sel["send_button"]).first.click()
        try:
            page.wait_for_function(
                "([sel, n]) => document.querySelectorAll(sel).length > n",
                arg=[self.sel["answer_block"].split(",")[-1].strip(), before],
                timeout=30000,
            )
            block = page.locator(self.sel["answer_block"]).last
            block.locator(self.sel["answer_done"]).first.wait_for(timeout=self.s.answer_timeout_s * 1000)
        except Exception as e:  # timeout or a selector that needs updating
            ans.timed_out = True
            ans.error = f"No complete answer within {self.s.answer_timeout_s}s ({type(e).__name__})"
        ans.seconds = round(time.monotonic() - t0, 1)
        block = page.locator(self.sel["answer_block"]).last
        try:
            ans.text = "\n".join(dict.fromkeys(self._texts(self.sel["insight_text"], block))) or block.inner_text()
            # Results are charts: switch each one to its table view so the numbers can be read.
            if self.sel.get("view_as_table"):
                for btn in block.locator(self.sel["view_as_table"]).all():
                    with contextlib.suppress(Exception):
                        btn.click(timeout=3000)
                page.wait_for_timeout(500)
            ans.tables = self._tables(block)
            ans.warnings = self._texts(self.sel["warnings"], block)
            errs = self._texts(self.sel["error_message"], block)
            if errs and not ans.error:
                ans.error = " | ".join(errs)
            chips = self._texts(self.sel["chips"], block)
            toggle = block.locator(self.sel["how_calculated_toggle"]).first
            if toggle.count():
                toggle.click()
                # The drawer opens outside the answer card, so read it from the page.
                drawer = page.locator(self.sel.get("drawer", "body")).last
                drawer.wait_for(state="visible", timeout=10000)
                if self.sel.get("sql_details"):
                    # Unfold "SQL behind this answer" directly: a click can be lost while the drawer slides in.
                    drawer.locator(self.sel["sql_details"]).evaluate_all("els => els.forEach(e => { e.open = true; })")
                sql_loc = drawer.locator(self.sel["sql_block"])
                with contextlib.suppress(Exception):
                    sql_loc.first.wait_for(state="attached", timeout=5000)
                # text_content works even if the block is folded or still animating (inner_text would be empty).
                ans.sql = [t.strip() for t in sql_loc.all_text_contents() if t.strip()]
                chips += self._texts(self.sel["chips"], drawer)
                for prm in drawer.locator(self.sel["params_table"]).all():
                    rows = [
                        [(c or "").strip() for c in tr.locator("th, td").all_text_contents()]
                        for tr in prm.locator("tr").all()
                    ]
                    ans.params.update(parse_params(rows[1:]))
                close = page.locator(self.sel["drawer_close"]).first if self.sel.get("drawer_close") else None
                if close is not None and close.count():
                    close.click()
                else:
                    page.keyboard.press("Escape")
            ans.chips = list(dict.fromkeys(chips))
        except Exception as e:
            ans.error = (ans.error + " | " if ans.error else "") + f"Could not read answer: {e}"
        shot = self.shots / f"{test_id}.png"
        try:
            block.screenshot(path=str(shot))
        except Exception:
            page.screenshot(path=str(shot), full_page=True)
        ans.screenshot = str(shot)
        return ans

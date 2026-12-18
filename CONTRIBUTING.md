# Contributing

Two kinds of change happen here; they follow different paths.

## 1. Test cases and golden SQL (Excel, no code)

All tests live in `data/Cogniz_Automation_Master.xlsx`, sheet `Test_Cases`.

- **New test:** add a row with a new `TC-xxx` id. Fill `Prompt`, `Time expression`, `Data feeds`,
  `Compare mode`, `Tolerance %`, `Expected behaviour`, `Spec rules checked` and `Golden SQL`.
- **Golden SQL rules:** never hard-code dates. Use `@start` / `@end` (and `@cmp_start` / `@cmp_end`, `@today`)
  from the time expression. Reuse `{{PLACEHOLDER}}` snippets from `Shared_SQL` instead of copying them.
  Group at the grain the prompt asks for ("SKUs" means one row per pack, "products" sums pack sizes: SR-26).
- **Golden status:** new goldens start as `AI_DRAFT` (REPORT-ONLY: reported, never fails the run). Only a
  reviewed golden becomes `APPROVED`, so it can fail the build.
- **Changing an expected behaviour:** add a dated line to `Review note` saying what changed and who confirmed it.
- **Check before committing:**
  ```powershell
  pytest tests/unit/test_master_file.py                               # sheet structure is valid
  pytest tests/test_cogniz.py --mode golden-only --ids TC-xxx         # the golden runs on BigQuery
  pytest tests/test_cogniz.py --ids TC-xxx                            # live, against Cogniz
  ```

## 2. Framework code (Python)

### Setup
```powershell
pip install -r requirements.txt
pip install -e ".[dev]"
pre-commit install
```

### Before opening a pull request
All of these must pass. There is no CI yet, so this is the gate:
```powershell
pre-commit run --all-files
python -m mypy
pytest tests/unit --cov
```

### Standards
- **Every change to a check comes with a unit test** in `tests/unit/` that fails without the change.
  Unit tests never touch the network: build small `pandas.DataFrame`s instead of calling BigQuery.
- **Checks are deterministic code; the AI judge only scores wording.** Never let an LLM decide whether
  numbers match.
- **Read-only, always.** Any SQL the framework runs goes through `BigQueryRunner.run`, which allows only a
  single `SELECT`. Don't add another path to BigQuery.
- **A new spec-rule check** reports a line starting with its rule id (`"SR-xx: ..."`) so the
  *Spec rules broken* column picks it up. If it deserves its own issue tag, add it to `triage.py`
  and to the tag table in the README.
- **A new report column** is one line in `report.LAYOUT` plus a field on `ResultRow`; nothing else.
- Type hints on new functions; `ruff` and `mypy` clean. Comments explain *why*, not *what*.
- **Secrets never enter git:** `.env`, key JSON files and `auth/` are blocked by a pre-commit hook.
  Don't bypass hooks with `--no-verify`.

### Branches and commits
- Branch from `main`: `feat/<topic>`, `fix/<topic>`, `test/<topic>`, `docs/<topic>`, `chore/<topic>`.
- Commit messages: [Conventional Commits](https://www.conventionalcommits.org/), e.g.
  `feat(checks): flag SR-02 when category GMV is not sell-out`. One logical change per commit; keep pure
  formatting in its own commit so reviewers can skip it.
- Update `CHANGELOG.md` under *Unreleased* for anything a user of the report would notice.

### Review checklist (for reviewers)
- [ ] Does the change make a test pass or fail for the right reason? Is there a unit test proving it?
- [ ] Could it produce a false PASS? (Worse than a false FAIL: it hides a Cogniz bug.)
- [ ] Does any SQL path bypass the read-only guard or the byte cap?
- [ ] Are master-file edits explained in `Review note`?
- [ ] No credentials, reports, screenshots or logs in the diff.

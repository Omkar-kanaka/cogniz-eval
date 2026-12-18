# cogniz-eval

Automated QA for the **Cogniz** chatbot (Moi Soi). For every test in the master Excel file it:

1. works out the dates for today ("last month", "this year", …), allowing for late data feeds;
2. asks Cogniz the question in a real browser (Playwright) and reads the answer, tables, chips, SQL and parameters;
3. runs the **golden SQL** on BigQuery for the same dates (read-only, 10 GiB cap);
4. compares the numbers, checks the spec rules (SR-xx) and the expected behaviour;
5. optionally scores the wording with an AI judge (DeepEval / Ragas, via the Gemini API);
6. writes `reports/results_<run>.xlsx` with PASS / FAIL / BLOCKED / REPORT-ONLY per test, plus screenshots.

The tests live in **`data/Cogniz_Automation_Master.xlsx`** (sheet *Test_Cases*). You add or change tests there, not in code.

## New here? Start with this

In plain terms: Cogniz is a chatbot that answers business questions ("what was last month's GMV?") by
writing and running its own SQL. We don't trust that blindly — for each test case we **also** run a
known-correct SQL query (the "golden" query, written and reviewed by hand) for the same question and
same dates, then check that Cogniz's numbers match. We also check Cogniz followed various rules (used the
right tables, didn't invent numbers, warned about stale data, etc). No two runs use fixed dates, so the
same test still makes sense next month.

You do **not** need to read or write Python to add or change a test — that happens in the Excel file
(`data/Cogniz_Automation_Master.xlsx`, sheet `Test_Cases`). You only need the setup below to *run* the suite.

## Prerequisites / access you'll need

- **Python 3.11+** on your machine.
- **Network access** to the Cogniz instance (`COGNIZ_URL` in `.env`, an internal address) and a **Cogniz login**
  of your own.
- **A Google Cloud service-account key** (or `gcloud` login) for the `moi-soi` BigQuery project, with:
  - `BigQuery Job User` on the project
  - `BigQuery Data Viewer` on the datasets used by the golden queries
  (ask whoever administers the project's IAM for this; it only needs read access, never write)
- **A Gemini API key** from [Google AI Studio](https://aistudio.google.com/) — only if you'll turn on the
  AI judge (`JUDGE_ENABLED=true`), optional for a first run.

## Setup (Windows, PowerShell, once)

```powershell
cd C:\QA-BE\cogniz-eval
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt   # exact versions known to work
pip install -e ".[dev]"           # the package itself + lint/type/test tools
playwright install chromium
copy .env.example .env        # then edit .env: service-account key path, Cogniz URL
python scripts/login.py       # sign in to Cogniz once; the session is saved in auth\state.json
```

`scripts/login.py` opens a real browser window pointed at Cogniz — sign in there by hand, then press Enter
in the terminal. It saves your session to `auth/state.json` so later runs don't need to sign in again.
Re-run it whenever that saved login expires (you'll see Cogniz-related auth errors in a run if it has).

## First run — check everything is wired up

Run these in order; each one checks a different layer, so if something's broken you'll know which:

```powershell
pytest tests/unit                                             # framework self-test, no network
pytest tests/test_cogniz.py --mode golden-only --suite all    # every golden SQL on BigQuery, no Cogniz/browser
pytest tests/test_cogniz.py --suite smoke                     # live: asks Cogniz, compares to goldens (21 tests)
```

If `tests/unit` fails, it's a local Python/dependency problem — nothing touched the network yet.
If `--mode golden-only` fails, it's BigQuery access/credentials or a golden query problem.
If `--suite smoke` fails, it's most likely Cogniz itself, your selectors, or an actual regression.

## Running

```powershell
pytest tests/unit                                             # framework self-test, no network
pytest tests/test_cogniz.py --mode golden-only --suite all    # run every golden on BigQuery for today, no Cogniz
pytest tests/test_cogniz.py --suite smoke                     # live smoke run (21 tests)
pytest tests/test_cogniz.py --suite all                       # full regression (all automated tests)
pytest tests/test_cogniz.py --ids TC-001,TC-062               # selected tests
pytest tests/test_cogniz.py --mode golden-only --run-date 2027-01-01 --ids TC-004   # try a date edge case
python scripts/ragas_report.py reports\results_<run>.xlsx     # optional Ragas scores on a finished run
```

Every run writes `reports/results_<run>.xlsx` (one row per test, with reasons and screenshots) — that's the
file to open after a run to see what passed/failed and why.

## How dates stay correct on any day

Golden SQL never contains fixed dates. Each test has a **Time expression** (`last_month`, `this_year_to_date`,
`latest_complete_month`, …) that `date_resolver.py` turns into `@start` / `@end` (and `@cmp_start` / `@cmp_end`,
`@today`) at run time. The latest loaded day of each feed is read from BigQuery first:

- period runs past the loaded data → it is cut to the loaded day and a **data-lag warning** is expected;
- period has no data at all → the test expects a clean **"no data / data complete through …"** message, no numbers;
- golden and Cogniz always run in the same run, so late-arriving POs never cause false failures.

## Results

| Result | Meaning |
|---|---|
| PASS | numbers match the golden (within the tolerance) and every check passed |
| FAIL | an APPROVED golden or behaviour test found a problem; the reason column says which |
| BLOCKED | the golden itself could not run |
| REPORT-ONLY | a problem on a test whose golden is not yet approved (AI_DRAFT): reported, never fails the run |

## Reading the report

Each failed row has three columns that answer "what kind of problem is this?" without reading SQL:

- **Issue category**: one or more short tags, set by code from what the test measured (`triage.py`), so the
  same problem always gets the same tag. Filter or sort on it; the *Summary* sheet counts each tag.
- **Spec rules broken**: the SR-xx numbers from the master file's *Spec_Rules* sheet that this answer broke.
- **Numbers match at Cogniz's own period?**: filled only when Cogniz chose a different period. The golden is
  re-run ending on Cogniz's date. *Yes* means the period is the only problem; *No* means the numbers are wrong too.

| Tag | What it means | First thing to check |
|---|---|---|
| Wrong period | Cogniz answered for different dates than expected | Is Cogniz's date choice reasonable (e.g. data lag)? |
| Numbers wrong | Numbers differ even for the same period | Cogniz SQL vs golden SQL |
| Wrong GMV source (SR-01) | Channel/total GMV not from invoiced value | Cogniz SQL tables |
| Wrong proxy at product/category/city (SR-02) | Not sell-out at MRP, or not labelled as a proxy | Cogniz SQL tables and the answer text |
| Grouping/breakdown issue | Golden rows missing in Cogniz (wrong "by X", merged rows, different names) | Row labels in both results |
| Hallucinated number (SR-09) | A number in the answer is not in any query result | Answer text vs result |
| No usable query / no data | No SQL, or Cogniz's SQL returned no rows | Screenshot |
| Couldn't understand question | No SQL and Cogniz asked to rephrase | Prompt wording |
| Slow / timeout (SR-16) | Over the speed target or timed out | Response time |
| Wording/judge only | Numbers fine; only the AI judge scored the wording low | Judge scores |
| Possible timing drift | Same rows, every gap ≤ 5%: data probably changed between runs | Re-run the test |

Tags are a starting point for triage, not a verdict: confirm a real bug from the SQL before reporting it.

## Adding or changing a test

Open `data/Cogniz_Automation_Master.xlsx`, sheet `Test_Cases`, and add a row. Useful other sheets in the
same file:

- `Shared_SQL` — reusable SQL snippets a golden query can pull in with `{{PLACEHOLDER}}`
- `Time_Expressions` — the vocabulary `date_resolver.py` understands (`last_month`, `this_year_to_date`, …)
- `Feeds` — which data feed(s) a test depends on, used to detect data lag
- `Spec_Rules` — the SR-xx rule checks (`sql_checks.py`, `answer_checks.py`) a test can be checked against
- `Results_Template` — the shape of the report `report.py` writes

No code change is needed for an ordinary new test. You'd only touch Python if you're adding a genuinely
new *kind* of check.

Rules for golden SQL:

- Never hard-code dates: use `@start` / `@end` (and `@cmp_start` / `@cmp_end`, `@today`) from the time expression.
- Reuse `{{PLACEHOLDER}}` snippets from `Shared_SQL` instead of copying them.
- Group at the grain the prompt asks for: "SKUs" means one row per pack size, "products" sums pack sizes (SR-26).
- New goldens start as `AI_DRAFT` (reported, never fail the run); only a reviewed golden becomes `APPROVED`.
- When you change an expected behaviour, add a dated line to `Review note` saying what changed and who confirmed it.

Check a new or changed test before committing:

```powershell
pytest tests/unit/test_master_file.py                         # the sheet structure is valid
pytest tests/test_cogniz.py --mode golden-only --ids TC-xxx   # the golden runs on BigQuery
pytest tests/test_cogniz.py --ids TC-xxx                      # live, against Cogniz
```

## Layout

```
data/Cogniz_Automation_Master.xlsx   tests, shared SQL, time expressions, feeds, spec rules
config/selectors.yaml                CSS selectors for the Cogniz UI
src/cogniz_eval/
  config.py            settings from .env
  test_cases.py        reads the master file
  date_resolver.py     time expression -> dates
  bq_runner.py          read-only BigQuery runner, feed freshness, {{SHARED_SQL}} expansion
  cogniz_client.py      Playwright: ask Cogniz, read answer / tables / chips / SQL / parameters
  compare.py            golden vs Cogniz result (rows by text values, numbers within tolerance)
  sql_checks.py         spec checks on Cogniz SQL (SELECT only, LIMIT, @params, GMV source, own-brand filter)
  answer_checks.py      numbers in the answer backed by results, causal words, lag / no-data wording, latency
  behaviour.py          no-data, clarification and refusal checks
  triage.py             failure signals -> issue tags + spec rules broken
  judge.py              optional DeepEval judge on Gemini (API key)
  report.py             results_<run>.xlsx
tests/conftest.py, tests/test_cogniz.py   the end-to-end tests
tests/unit/                                framework unit tests
scripts/login.py, scripts/ragas_report.py
```

## Development

For changes to the Python code (not needed to add tests in Excel).

```powershell
pre-commit install                # once per clone: checks run on every commit
python -m ruff check .            # lint
python -m ruff format .           # format
python -m mypy                    # type check src/
pytest tests/unit --cov           # unit tests with coverage
```

The pre-commit hooks also block commits of `.env`, service-account keys, `moi_soi.json`, `auth/` logins and
anything containing a private key. There is no CI yet: run the commands above before opening a pull request.

- Every change to a check comes with a unit test in `tests/unit/` (small DataFrames, never the network).
- Numbers are checked by code only; the AI judge scores wording, never whether numbers match.
- All SQL goes through `BigQueryRunner.run` (single `SELECT` only, byte cap): don't add another path to BigQuery.
- A new spec-rule check reports a line starting with its id (`"SR-xx: ..."`) so *Spec rules broken* picks it up.
- A new report column is one line in `report.LAYOUT` plus a field on `ResultRow`.
- Don't bypass the hooks with `--no-verify`.

## BigQuery access: two separate things

- **The test suite itself** talks to BigQuery directly through the `google-cloud-bigquery` Python library
  (see `bq_runner.py`) — that's what actually runs golden and Cogniz SQL during a test run. It enforces
  read-only access in code (only a single `SELECT` is allowed) on top of the service account's own
  read-only IAM roles.
- **`.mcp.json`** is unrelated to the test suite — it's a [Claude Code](https://claude.com/claude-code) project
  config that lets Claude Code connect to the same BigQuery project interactively, for exploring or drafting
  SQL in chat. It's not required to run `pytest`. It's gitignored (not committed), so if you use Claude Code
  here, copy the committed `.mcp.json.example` to `.mcp.json` to get the same connector:
  ```powershell
  copy .mcp.json.example .mcp.json
  ```

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| `FileNotFoundError: GOOGLE_APPLICATION_CREDENTIALS points to a missing file` | Fix the path in `.env`, or leave it blank to use `gcloud auth application-default login` |
| `Request had insufficient authentication scopes` / BigQuery permission errors | Your service account is missing `BigQuery Job User` or `BigQuery Data Viewer` |
| Cogniz steps fail / selectors don't find anything | Cogniz's UI changed, or your login expired — re-run `python scripts/login.py`, then check `config/selectors.yaml` against the real page (F12) |
| A golden query errors with "Only SELECT is allowed" or similar | The golden SQL itself needs fixing in the master file — this is a deliberate safety check, not a bug |
| `--run-date` option raises a usage error | It only works with `--mode golden-only`; Cogniz itself always answers for *today*, so a live run can't be backdated |

## Before the first live run (project status)

- **Selectors:** `config/selectors.yaml` holds selectors taken from the real Cogniz page — re-check them if
  the UI changes, or ask the dev team to add `data-testid` attributes (new-chat, chat-input, send,
  assistant-message, answer-done, insight, assumption-chip, warning, sql, params) so tests don't break on
  a redesign.
- **On hold:** 8 fill-rate tests wait for one agreed fill-rate definition; TC-074 needs its golden rewritten.
- **Assumptions to confirm with the steward:** TC-022 (channel type fallback), TC-096 ("units sold").

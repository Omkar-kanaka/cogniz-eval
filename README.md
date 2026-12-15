# cogniz-eval

Automated QA for the **Cogniz** chatbot (Moi Soi). For every test in the master Excel file it:

1. works out the dates for today ("last month", "this year", …), allowing for late data feeds;
2. asks Cogniz the question in a real browser (Playwright) and reads the answer, tables, chips, SQL and parameters;
3. runs the **golden SQL** on BigQuery for the same dates (read-only, 10 GiB cap);
4. compares the numbers, checks the spec rules (SR-xx) and the expected behaviour;
5. optionally scores the wording with an AI judge (DeepEval / Ragas on Vertex AI);
6. writes `reports/results_<run>.xlsx` with PASS / FAIL / BLOCKED / REPORT-ONLY per test, plus screenshots.

The tests live in **`data/Cogniz_Automation_Master.xlsx`** (sheet *Test_Cases*). You add or change tests there, not in code.

## Setup (Windows, PowerShell, once)

```powershell
cd C:\QA-BE\cogniz-eval
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
copy .env.example .env        # then edit .env: service-account key path, Cogniz URL
python scripts/login.py       # sign in to Cogniz once; the session is saved in auth\state.json
```

The organisation **service account** (path in `GOOGLE_APPLICATION_CREDENTIALS`) needs:
- BigQuery: `BigQuery Job User` on `moi-soi` and `BigQuery Data Viewer` on the datasets (read-only is enough);
- AI judge (only if `JUDGE_ENABLED=true`): `Vertex AI User`.

## Running

```powershell
pytest tests/unit                                             # framework self-test, no network (33 tests)
pytest tests/test_cogniz.py --mode golden-only --suite all    # run every golden on BigQuery for today, no Cogniz
pytest tests/test_cogniz.py --suite smoke                     # live smoke run (21 tests)
pytest tests/test_cogniz.py --suite all                       # full regression (all automated tests)
pytest tests/test_cogniz.py --ids TC-001,TC-062               # selected tests
pytest tests/test_cogniz.py --mode golden-only --run-date 2027-01-01 --ids TC-004   # try a date edge case
python scripts/ragas_report.py reports\results_<run>.xlsx     # optional Ragas scores on a finished run
```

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

## Layout

```
data/Cogniz_Automation_Master.xlsx   tests, shared SQL, time expressions, feeds, spec rules
config/selectors.yaml                CSS selectors for the Cogniz UI (fill in from the real page)
src/cogniz_eval/
  config.py            settings from .env
  test_cases.py        reads the master file
  date_resolver.py     time expression -> dates
  bq_runner.py         read-only BigQuery runner, feed freshness, {{SHARED_SQL}} expansion
  cogniz_client.py     Playwright: ask Cogniz, read answer / tables / chips / SQL / parameters
  compare.py           golden vs Cogniz result (rows by text values, numbers within tolerance)
  sql_checks.py        spec checks on Cogniz SQL (SELECT only, LIMIT, @params, GMV source, own-brand filter)
  answer_checks.py     numbers in the answer backed by results, causal words, lag / no-data wording, latency
  behaviour.py         no-data, clarification and refusal checks
  judge.py             optional DeepEval judge on Vertex AI
  report.py            results_<run>.xlsx
tests/conftest.py, tests/test_cogniz.py   the end-to-end tests
tests/unit/                                framework unit tests
scripts/login.py, scripts/ragas_report.py
```

## Before the first live run

- **Selectors:** `config/selectors.yaml` holds first guesses. Inspect Cogniz (F12) and replace them, or ask the dev
  team to add `data-testid` attributes (new-chat, chat-input, send, assistant-message, answer-done, insight,
  assumption-chip, warning, sql, params).
- **On hold:** 8 fill-rate tests wait for one agreed fill-rate definition; TC-074 needs its golden rewritten.
- **Assumptions to confirm with the steward:** TC-022 (channel type fallback), TC-096 ("units sold").

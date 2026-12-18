# Changelog

All notable changes to this project are documented here. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Report column **Issue category**: short tags set by code (`triage.py`): Wrong period, Numbers wrong, Wrong GMV
  source (SR-01), Wrong proxy at product/category/city (SR-02), Grouping/breakdown issue, Hallucinated number
  (SR-09), No usable query / no data, Couldn't understand question, Slow / timeout (SR-16), Wording/judge only,
  Possible timing drift. The Summary sheet counts each tag.
- Report column **Spec rules broken**: the SR-xx ids an answer broke.
- Report column **Numbers match at Cogniz's own period?**: when Cogniz picks different dates, the golden is
  re-run on Cogniz's dates (only for those tests), separating "wrong period" from "wrong numbers".
- SR-02 checks: Cogniz SQL for product/category/city value must read `fact_sales` (sell-out), and the answer
  must say the value is sell-out at MRP.
- `pyproject.toml` packaging with `[judge]` and `[dev]` extras; ruff, mypy and pre-commit configuration;
  a pre-commit hook that blocks credentials and logins from being committed.
- `CONTRIBUTING.md`, this changelog, a pull-request template.

### Changed
- `requirements.txt` is now an exact-version lock of a working environment; version ranges live in `pyproject.toml`.
- pytest settings moved from `pytest.ini` into `pyproject.toml`.
- Report columns are defined in one place (`report.LAYOUT`), so adding a column can no longer misalign others.
- Master file: 15 tests with no period in the prompt now expect month-to-date (confirmed 17 Dec 2026), not the
  latest complete month.

### Fixed
- Feed freshness check now fails with a clear message when a feed table has no loaded dates, instead of a
  `NaT` error.
- A judge metric that returns no score is recorded as an error instead of raising mid-loop.

### Known limitations
- The "Cogniz insights" panel (data-lag, incomplete coverage notes) is not opened or captured by `cogniz_client.py`.
- `Cogniz SQL` is cut to 8,000 characters in the report; long queries lose their final SELECT.
- The invoice feed can include today's partial day in the expected period while Cogniz stops at yesterday;
  shows as "Wrong period" with numbers matching at Cogniz's own period.
- Golden SQL to revisit: TC-086 returns months for a yearly-total prompt; TC-091/092/093 group by product
  for a "SKUs" prompt.
- No CI pipeline yet; run the checks in CONTRIBUTING.md before a pull request.

## [0.1.0] - 2026-12-15

### Added
- First version: master test file, date resolver, read-only BigQuery runner, Playwright capture of Cogniz,
  comparison and spec-rule checks, optional DeepEval judge, Excel report.

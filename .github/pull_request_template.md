## What changed and why
<!-- One or two sentences. Link the Cogniz bug / test IDs this relates to. -->

## Type
- [ ] Framework code (Python)
- [ ] Master file (tests, golden SQL, expected behaviour)
- [ ] Docs / tooling only

## Evidence
<!-- Paste the output, or attach the report. -->
- [ ] `pre-commit run --all-files` passes
- [ ] `python -m mypy` passes
- [ ] `pytest tests/unit --cov` passes (new or changed checks have a unit test)
- [ ] Live run on the affected tests: `pytest tests/test_cogniz.py --ids ...` (report attached or summarised)

## Master file changes
<!-- Test IDs touched and what changed. Each needs a dated line in its Review note. Write "None" if none. -->

## Risk
- [ ] Could this turn a real Cogniz failure into a PASS? If yes, explain why that is correct.
- [ ] No credentials, reports, screenshots or logs in the diff.

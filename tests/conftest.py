"""pytest wiring: reads the master file, resolves dates for the run, and shares BigQuery / Cogniz sessions.

Examples (PowerShell, from the repo folder):
  pytest tests/test_cogniz.py --mode golden-only --suite smoke      # check goldens on BigQuery, no Cogniz
  pytest tests/test_cogniz.py --suite smoke                         # live: ask Cogniz, compare with goldens
  pytest tests/test_cogniz.py --ids TC-001,TC-062                   # just these tests
  pytest tests/unit                                                 # framework unit tests (no network)
"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from cogniz_eval.config import get_settings
from cogniz_eval.report import Recorder
from cogniz_eval.test_cases import load_cases, load_shared_sql, select


def pytest_addoption(parser):
    g = parser.getgroup("cogniz")
    g.addoption(
        "--suite",
        default="smoke",
        choices=["smoke", "regression", "all"],
        help="smoke = Suite column 'Smoke'; regression/all = every automated test",
    )
    g.addoption("--ids", default="", help="comma-separated Test IDs, e.g. TC-001,TC-062 (overrides --suite)")
    g.addoption(
        "--mode",
        default="live",
        choices=["live", "golden-only"],
        help="golden-only runs only the golden SQL on BigQuery (no Cogniz)",
    )
    g.addoption("--run-date", default="", help="YYYY-MM-DD; golden-only mode only (Cogniz always uses today)")
    g.addoption("--master", default="", help="path to the master Excel file (default from .env)")


@pytest.fixture(scope="session")
def settings():
    return get_settings()


def _master(config):
    s = get_settings()
    return config.getoption("--master") or s.master_file


def pytest_generate_tests(metafunc):
    if "case" in metafunc.fixturenames:
        cfg = metafunc.config
        cases = load_cases(_master(cfg))
        ids = [i for i in cfg.getoption("--ids").split(",") if i.strip()]
        chosen = select(cases, cfg.getoption("--suite"), ids)
        metafunc.parametrize("case", chosen, ids=[c.id for c in chosen])


@pytest.fixture(scope="session")
def mode(pytestconfig):
    return pytestconfig.getoption("--mode")


@pytest.fixture(scope="session")
def run_date(pytestconfig, settings, mode) -> date:
    raw = pytestconfig.getoption("--run-date")
    if raw:
        if mode != "golden-only":
            raise pytest.UsageError("--run-date only works with --mode golden-only (Cogniz always answers for today)")
        return date.fromisoformat(raw)
    return datetime.now(ZoneInfo(settings.timezone)).date()


@pytest.fixture(scope="session")
def shared_sql(pytestconfig):
    return load_shared_sql(_master(pytestconfig))


@pytest.fixture(scope="session")
def bq(settings):
    from cogniz_eval.bq_runner import BigQueryRunner

    runner = BigQueryRunner(settings)
    print(f"\nBigQuery identity: {runner.identity}")
    return runner


@pytest.fixture(scope="session")
def feed_latest(bq, run_date):
    return bq.feed_latest(run_date)


@pytest.fixture(scope="session")
def recorder(pytestconfig, run_date, mode):
    rec = Recorder(
        run_id=datetime.now().strftime("%Y%m%d_%H%M%S") + ("_golden" if mode == "golden-only" else ""),
        run_date=str(run_date),
    )
    pytestconfig.stash["recorder"] = rec
    return rec


@pytest.fixture(scope="session")
def cogniz(settings, mode, recorder):
    if mode != "live":
        yield None
        return
    from cogniz_eval.cogniz_client import CognizClient

    client = CognizClient(settings, settings.reports_dir / f"screens_{recorder.run_id}").start()
    yield client
    client.close()


def pytest_sessionfinish(session, exitstatus):
    rec = session.config.stash.get("recorder", None)
    if rec and rec.rows:
        path = rec.write(get_settings().reports_dir)
        print(f"\nResults written to {path}")


def pytest_configure(config):
    # Live logs (pytest.ini log_cli) show our "cogniz" progress lines; keep libraries' own chatter out of them.
    import logging

    for name in (
        "httpx",
        "httpcore",
        "urllib3",
        "google",
        "google_genai",
        "langchain",
        "langchain_google_genai",
        "deepeval",
        "openai",
        "asyncio",
        "playwright",
    ):
        logging.getLogger(name).setLevel(logging.WARNING)

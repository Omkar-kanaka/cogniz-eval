"""Runs SQL on BigQuery: read-only, with a byte cap, named date parameters and shared-SQL placeholders."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any, cast

import pandas as pd
import sqlglot
from sqlglot import exp

from .config import Settings

# Table and date column used to find each feed's latest loaded day.
FEED_SQL = {
    "invoice": (
        "SELECT MAX(po_date) FROM `{p}.retail_raw_data.purchase_order` WHERE NOT is_deleted AND po_date <= @today"
    ),
    "po_intake": "SELECT MAX(po_date) FROM `{p}.retail_raw_data.po_headers` WHERE NOT is_deleted AND po_date <= @today",
    "sell_out": "SELECT MAX(date_key) FROM `{p}.retail_master.fact_sales` WHERE date_key <= @today",
    "stock": "SELECT MAX(date_key) FROM `{p}.retail_master.fact_availability` WHERE date_key <= @today",
    "pricing": "SELECT MAX(date_key) FROM `{p}.retail_master.fact_discounting` WHERE date_key <= @today",
    "legacy_fulfilment": "SELECT MAX(date_key) FROM `{p}.retail_master.fact_purchase_order` WHERE date_key <= @today",
}

_PLACEHOLDER = re.compile(r"\{\{\s*(\w+)\s*\}\}")
_PARAM = re.compile(r"@(\w+)")


class ReadOnlyViolation(Exception):
    pass


def expand(sql: str, shared: dict[str, str]) -> str:
    """Replace {{PO_TRACKER}} / {{GMV_BASE}} with the text from the Shared_SQL sheet."""

    def sub(m):
        key = "{{" + m.group(1) + "}}"
        if key not in shared:
            raise KeyError(f"Unknown shared SQL placeholder {key}")
        return shared[key]

    return _PLACEHOLDER.sub(sub, sql)


def assert_read_only(sql: str) -> None:
    """Allow exactly one SELECT (WITH ... SELECT included). Anything else is refused before it reaches BigQuery."""
    try:
        stmts = [s for s in sqlglot.parse(sql, read="bigquery") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise ReadOnlyViolation(f"SQL does not parse: {e}") from e
    if len(stmts) != 1:
        raise ReadOnlyViolation(f"Expected 1 statement, found {len(stmts)}")
    s = stmts[0]
    if not isinstance(s, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        raise ReadOnlyViolation(f"Only SELECT is allowed, got {type(s).__name__}")
    for bad in (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Drop, exp.Create, exp.Alter):
        if s.find(bad):
            raise ReadOnlyViolation(f"{bad.__name__} found inside the query")


# Comments and quoted strings, read left to right in ONE pass: whichever starts first wins. (Removing strings
# first broke on an apostrophe inside a comment, e.g. "-- the PO app's status rules", which hid later @params.)
_SKIP = re.compile(r"--[^\n]*|#[^\n]*|/\*.*?\*/|'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"|`[^`]*`", re.S)


def _strip_comments_and_strings(sql: str) -> str:
    return _SKIP.sub(lambda m: "''" if m.group(0)[0] in "'\"" else " ", sql)


def used_params(sql: str) -> set[str]:
    return set(_PARAM.findall(_strip_comments_and_strings(sql)))


def array_params(sql: str) -> set[str]:
    """Parameters the SQL uses as a list: IN UNNEST(@x)."""
    return set(re.findall(r"UNNEST\s*\(\s*@(\w+)\s*\)", _strip_comments_and_strings(sql), re.I))


def as_list(v) -> list[str]:
    """Cogniz shows a list parameter as text: 'blinkit, swiggy, zepto' (or ['a', 'b'])."""
    if isinstance(v, (list, tuple)):
        return [str(x) for x in v]
    s = str(v).strip()
    if s.startswith("[") and s.endswith("]"):
        s = s[1:-1]
    return [x.strip().strip("'\"") for x in s.split(",") if x.strip().strip("'\"")]


# OAuth scope for running query jobs. "bigquery.readonly" cannot create jobs and fails with
# "Request had insufficient authentication scopes". Read-only is enforced instead by assert_read_only()
# (every statement must be a single SELECT) and by the identity's IAM roles (Job User + Data Viewer).
BQ_SCOPES = ["https://www.googleapis.com/auth/bigquery"]


def describe_identity(creds) -> str:
    return getattr(creds, "service_account_email", None) or getattr(creds, "account", None) or type(creds).__name__


class BigQueryRunner:
    def __init__(self, settings: Settings):
        import google.auth
        from google.cloud import bigquery

        from .config import ROOT

        self._bq = bigquery
        self.settings = settings
        if settings.google_credentials:
            path = Path(settings.google_credentials)
            path = path if path.is_absolute() else ROOT / path
            if not path.exists():
                raise FileNotFoundError(f"GOOGLE_APPLICATION_CREDENTIALS points to a missing file: {path}")
            # works for a service-account key and for a gcloud user credentials file
            creds, _ = google.auth.load_credentials_from_file(str(path), scopes=BQ_SCOPES)
            self.identity = f"key file {path.name} ({describe_identity(creds)})"
        else:
            creds, _ = google.auth.default(scopes=BQ_SCOPES)  # gcloud auth application-default login
            self.identity = f"application-default login ({describe_identity(creds)})"
        self.client = bigquery.Client(project=settings.bq_project, location=settings.bq_location, credentials=creds)

    def _params(self, sql: str, values: dict) -> list[Any]:
        out: list[Any] = []
        arrays = array_params(sql)
        for name in sorted(used_params(sql)):
            if name not in values or values[name] is None:
                raise ValueError(f"SQL needs @{name} but no value was resolved for it")
            v = values[name]
            if name in arrays:
                out.append(self._bq.ArrayQueryParameter(name, "STRING", as_list(v)))
            elif isinstance(v, date):
                out.append(self._bq.ScalarQueryParameter(name, "DATE", v))
            elif isinstance(v, bool):
                out.append(self._bq.ScalarQueryParameter(name, "BOOL", v))
            elif isinstance(v, int):
                out.append(self._bq.ScalarQueryParameter(name, "INT64", v))
            elif isinstance(v, float):
                out.append(self._bq.ScalarQueryParameter(name, "FLOAT64", v))
            elif isinstance(v, (list, tuple)):
                out.append(self._bq.ArrayQueryParameter(name, "STRING", [str(x) for x in v]))
            else:
                out.append(self._bq.ScalarQueryParameter(name, "STRING", str(v)))
        return out

    def run(self, sql: str, params: dict | None = None, label: str = "golden") -> pd.DataFrame:
        assert_read_only(sql)
        job_config = self._bq.QueryJobConfig(
            query_parameters=self._params(sql, params or {}),
            maximum_bytes_billed=self.settings.bq_max_bytes,
            use_legacy_sql=False,
            labels={"app": "cogniz-eval", "kind": re.sub(r"[^a-z0-9_-]", "_", label.lower())[:60]},
        )
        job = self.client.query(sql, job_config=job_config)
        df = job.result(timeout=300).to_dataframe(create_bqstorage_client=False)
        df.attrs["bytes_billed"] = job.total_bytes_billed
        return df

    def feed_latest(self, today: date) -> dict[str, date]:
        out: dict[str, date] = {}
        for feed, q in FEED_SQL.items():
            df = self.run(q.format(p=self.settings.bq_project), {"today": today}, label=f"feed_{feed}")
            val = df.iloc[0, 0]
            if val is None or pd.isna(val):
                raise RuntimeError(
                    f"Feed '{feed}' has no loaded dates on or before {today}: check {q.split('FROM')[1]}"
                )
            out[feed] = val if isinstance(val, date) else pd.Timestamp(cast(Any, val)).date()
        return out

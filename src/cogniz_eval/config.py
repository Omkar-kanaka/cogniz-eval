"""All settings come from .env (see .env.example), so nothing secret lives in code."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


def _bool(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "y")


def _path(name: str, default: str) -> Path:
    p = Path(os.getenv(name, default).split("#")[0].strip())
    return p if p.is_absolute() else ROOT / p


@dataclass(frozen=True)
class Settings:
    cogniz_url: str
    cogniz_auth_state: Path
    headless: bool
    answer_timeout_s: int
    google_credentials: str | None
    bq_project: str
    bq_location: str
    bq_max_bytes: int
    judge_enabled: bool
    judge_model: str
    gemini_api_key: str | None
    judge_provider: str  # "vertex" (service-account key) or "api_key" (GEMINI_API_KEY)
    judge_credentials: Path | None  # service-account key JSON for the judge (Vertex AI)
    vertex_project: str | None  # empty = the key file's own project_id
    vertex_location: str
    master_file: Path
    reports_dir: Path
    timezone: str


def _clean(name: str, default: str = "") -> str:
    return os.getenv(name, default).split("#")[0].strip()


def get_settings() -> Settings:
    return Settings(
        cogniz_url=_clean("COGNIZ_URL", "http://192.168.1.230:8080").rstrip("/"),
        cogniz_auth_state=_path("COGNIZ_AUTH_STATE", "auth/state.json"),
        headless=_bool("HEADLESS"),
        answer_timeout_s=int(_clean("ANSWER_TIMEOUT_S", "120")),
        google_credentials=_clean("GOOGLE_APPLICATION_CREDENTIALS") or None,
        bq_project=_clean("BQ_PROJECT", "moi-soi"),
        bq_location=_clean("BQ_LOCATION", "asia-south1"),
        bq_max_bytes=int(_clean("BQ_MAX_BYTES", str(10 * 1024**3))),
        judge_enabled=_bool("JUDGE_ENABLED"),
        judge_model=_clean("JUDGE_MODEL", "gemini-3.5-flash-lite"),
        gemini_api_key=_clean("GEMINI_API_KEY") or None,
        judge_provider=_clean("JUDGE_PROVIDER", "api_key").lower(),
        judge_credentials=_path("JUDGE_CREDENTIALS", "") if _clean("JUDGE_CREDENTIALS") else None,
        vertex_project=_clean("VERTEX_PROJECT") or None,
        vertex_location=_clean("VERTEX_LOCATION", "global"),
        master_file=_path("MASTER_FILE", "data/Cogniz_Automation_Master.xlsx"),
        reports_dir=_path("REPORTS_DIR", "reports"),
        timezone=_clean("TIMEZONE", "Asia/Kolkata"),
    )

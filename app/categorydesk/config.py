"""Settings from env. .env lives at the repo root (/Users/NS/build-with-gemini/.env).

Model IDs (checked 2026-12-01 against the Gemini API docs, which now live under aistudio.google.com):
  - Live API docs:        https://ai.google.dev/gemini-api/docs/live  (-> https://aistudio.google.com/docs/live-api)
  - Live tools docs:      https://ai.google.dev/gemini-api/docs/live-tools (-> .../live-api/tools)
  - Session management:   https://ai.google.dev/gemini-api/docs/live-session (-> .../live-api/session-management)
  - Models page:          https://ai.google.dev/gemini-api/docs/models (-> https://aistudio.google.com/docs/models)
Both defaults are overridable with MODEL_LIVE / MODEL_TEXT.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

APP_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = APP_DIR.parent
WEB_DIR = APP_DIR / "web"

load_dotenv(REPO_DIR / ".env", override=False)

DEFAULT_MODEL_LIVE = "gemini-3.8-live"
DEFAULT_MODEL_TEXT = "gemini-3.8-flash"


@dataclass(frozen=True)
class Settings:
    api_key: str
    mode: str  # "mock" | "live"
    model_live: str
    model_text: str
    voice: str
    db_path: Path


def get_settings() -> Settings:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    mode = os.environ.get("MODE", "").strip().lower()
    if mode not in ("mock", "live"):
        mode = "live" if key else "mock"
    if mode == "live" and not key:
        mode = "mock"
    return Settings(
        api_key=key,
        mode=mode,
        model_live=os.environ.get("MODEL_LIVE", "").strip() or DEFAULT_MODEL_LIVE,
        model_text=os.environ.get("MODEL_TEXT", "").strip() or DEFAULT_MODEL_TEXT,
        voice=os.environ.get("VOICE", "").strip() or "Kore",
        db_path=Path(os.environ.get("DB_PATH", "").strip() or APP_DIR / "data" / "categorydesk.db"),
    )

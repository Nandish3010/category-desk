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

# Backend: Vertex AI when running on Cloud Run (K_SERVICE) or when GOOGLE_CLOUD_PROJECT is set explicitly (billed to that project, ADC
# locally, the service account in prod); otherwise GEMINI_API_KEY (AI Studio), else mock mode. GOOGLE_GENAI_USE_VERTEXAI=0/1 overrides
# the choice. There is no built-in project: a local Vertex run must name its own GOOGLE_CLOUD_PROJECT (see .env.example).
# The Live model on Vertex is regional (asia-south1); text models are global.
DEFAULT_MODEL_LIVE = "gemini-3.8-live"
DEFAULT_MODEL_LIVE_API_KEY = "gemini-4-live"  # AI Studio path only: it honours the en-in-*/hi-in-* voice ids that 3.8 ignores
DEFAULT_MODEL_TEXT = "gemini-3.8-flash"


def use_vertex() -> bool:
    explicit = os.environ.get("GOOGLE_GENAI_USE_VERTEXAI")
    if explicit is not None and explicit.strip() != "":
        return explicit.strip().lower() not in ("0", "false", "no")
    return bool(os.environ.get("K_SERVICE", "").strip() or os.environ.get("GOOGLE_CLOUD_PROJECT", "").strip())


@dataclass(frozen=True)
class Settings:
    api_key: str
    mode: str  # "mock" | "live"
    model_live: str
    model_text: str
    voice: str
    db_path: Path
    vertex: bool = True
    project: str = ""  # GOOGLE_CLOUD_PROJECT; empty on Cloud Run lets the client pick it up from the environment
    location_live: str = "asia-south1"
    location_text: str = "global"

    @property
    def live_ready(self) -> bool:
        """A real model backend is configured: Vertex (credentials come from ADC / the service account) or an API key."""
        return self.vertex or bool(self.api_key)


def get_settings() -> Settings:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    vertex = use_vertex()
    mode = os.environ.get("MODE", "").strip().lower()
    if mode not in ("mock", "live"):
        # no explicit MODE: live when there is an API key, or on Cloud Run (K_SERVICE) / with an explicit GOOGLE_CLOUD_PROJECT on Vertex
        mode = "live" if (key and not vertex) or (vertex and (os.environ.get("K_SERVICE") or os.environ.get("GOOGLE_CLOUD_PROJECT") or key)) else "mock"
    if mode == "live" and not vertex and not key:
        mode = "mock"
    return Settings(
        api_key=key,
        mode=mode,
        model_live=os.environ.get("MODEL_LIVE", "").strip() or (DEFAULT_MODEL_LIVE if vertex else DEFAULT_MODEL_LIVE_API_KEY),
        model_text=os.environ.get("MODEL_TEXT", "").strip() or DEFAULT_MODEL_TEXT,
        voice=os.environ.get("VOICE", "").strip() or "Kore",
        db_path=Path(os.environ.get("DB_PATH", "").strip() or APP_DIR / "data" / "categorydesk.db"),
        vertex=vertex,
        project=os.environ.get("GOOGLE_CLOUD_PROJECT", "").strip(),
        location_live=os.environ.get("VERTEX_LOCATION_LIVE", "").strip() or "asia-south1",
        location_text=os.environ.get("VERTEX_LOCATION", "").strip() or "global",
    )


def genai_client(live: bool = False):
    """google-genai client for the configured backend. live=True picks the regional Live endpoint (asia-south1) on Vertex."""
    from google import genai
    from google.genai import types

    s = get_settings()
    if s.vertex:
        return genai.Client(vertexai=True, project=s.project or None, location=s.location_live if live else s.location_text)
    return genai.Client(api_key=s.api_key, http_options=types.HttpOptions(api_version="v1beta") if live else None)

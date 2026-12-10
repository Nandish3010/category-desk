"""Small shared helpers (ids, timestamps, JSON) and the SQLite file location.

All state access goes through categorydesk.store (see store/base.py); this module no longer runs SQL.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import config

_path: Path | None = None


def set_path(p: Path | str | None) -> None:
    global _path
    _path = Path(p) if p else None


def get_path() -> Path:
    return _path or config.get_settings().db_path


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:6].upper()}"


def jdumps(o: Any) -> str:
    return json.dumps(o, ensure_ascii=False)


def jloads(s: Any, default: Any = None) -> Any:
    """Decode a JSON string; objects that are already decoded pass through."""
    if s is None or s == "":
        return default
    if not isinstance(s, str):
        return s
    try:
        return json.loads(s)
    except (TypeError, ValueError):
        return default

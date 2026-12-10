"""Demo gate and spend caps for the public Cloud Run URL.

- DEMO_PASSCODE (env, from Secret Manager on Cloud Run): when set, write REST calls (X-Demo-Passcode header)
  and /ws/call (passcode in the start message) need it. Unset = open, as in local dev and tests.
  Reading /api/state, /api/agents and /ws/events stays public (read-only console).
- Per-call limit MAX_CALL_MINUTES (default 10): the call is hung up when it is reached.
- Daily cap MAX_CALL_MINUTES_PER_DAY (default 120): call seconds are summed per UTC day in the store
  (`usage` table / collection, kept across /api/reset) and new calls are refused once it is used up.
"""

from __future__ import annotations

import hmac
import os

from fastapi import Header, HTTPException

from . import db
from .store import get_store


def passcode() -> str:
    return os.environ.get("DEMO_PASSCODE", "").strip()


def required() -> bool:
    return bool(passcode())


def check(given: str | None) -> bool:
    want = passcode()
    return not want or hmac.compare_digest(want.encode(), (given or "").strip().encode())


def require_passcode(x_demo_passcode: str | None = Header(default=None)) -> None:
    if not check(x_demo_passcode):
        raise HTTPException(status_code=401, detail="Demo passcode required")


def _minutes(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default


def max_call_seconds() -> float:
    return _minutes("MAX_CALL_MINUTES", 10) * 60


def daily_cap_seconds() -> float:
    return _minutes("MAX_CALL_MINUTES_PER_DAY", 120) * 60


def today() -> str:
    return db.now()[:10]


def remaining_today_seconds() -> float:
    row = get_store().get("usage", today())
    return daily_cap_seconds() - float((row or {}).get("call_seconds") or 0)


def record_call(seconds: float) -> None:
    get_store().add_usage(today(), max(0.0, seconds))

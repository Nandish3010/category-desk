"""Demo gate and spend caps for the public Cloud Run URL.

- DEMO_PASSCODE (env, from Secret Manager on Cloud Run): write REST calls (X-Demo-Passcode header) and /ws/call (passcode
  in the start message) need it. Any alphanumeric passcode of any length works. Unset = open for local dev and tests, but on
  Cloud Run (K_SERVICE set) an unset passcode FAILS CLOSED: calls and writes are refused.
  Reading /api/state, /api/agents and /ws/events stays public (read-only console).
- OPEN_DEMO=1 (the hackathon deployment): visitors need no passcode to place calls, upload document photos, approve / reject /
  undo, create plays or generate briefs (require_visitor / may_write). Every cap below still applies, per deployment. The
  passcode stays the key for admin routes (POST /api/reset) and for the unredacted policy numbers; with OPEN_DEMO on and no
  passcode set, those are simply unavailable (fail closed) and redaction stays on for everyone.
- Brute force: failed passcode attempts are counted per client IP (first X-Forwarded-For hop) and globally in an
  in-process sliding window (AUTH_MAX_FAILURES per AUTH_WINDOW_SECONDS per IP, AUTH_GLOBAL_MAX_FAILURES overall); past that
  every attempt, right or wrong, is answered with 429 until the window clears.
- Per-call limit MAX_CALL_MINUTES (default 10): the call is hung up when it is reached.
- Daily cap MAX_CALL_MINUTES_PER_DAY (default 120): the maximum call time is RESERVED atomically in the store (`usage` table,
  kept across /api/reset) when a call starts and the unused part is refunded at the end, so concurrent calls cannot
  oversubscribe it and an instance that is killed mid-call still has its reservation counted.
- MAX_CONCURRENT_CALLS (default 3): live calls are tracked as leases (`call_leases`, with an expiry) in the store, so the
  limit holds across Cloud Run instances and a killed instance's lease times out by itself.
- MAX_BRIEFS_PER_DAY (default 30): cap on billed Gemini brief generations per UTC day (usage row `brief-<day>`).
"""

from __future__ import annotations

import hmac
import os
import threading
import time
from collections import deque
from datetime import UTC, datetime, timedelta

from fastapi import Header, HTTPException, Request

from . import db
from .store import Txn, get_store


def passcode() -> str:
    return os.environ.get("DEMO_PASSCODE", "").strip()


def on_cloud_run() -> bool:
    return bool(os.environ.get("K_SERVICE", "").strip())


def open_demo() -> bool:
    """OPEN_DEMO=1: calls and console writes are open to visitors (capped); admin routes and private numbers stay passcode-only."""
    return os.environ.get("OPEN_DEMO", "").strip().lower() in ("1", "true", "yes", "on")


def required() -> bool:
    """True when the passcode guards anything (private numbers at least), so readers are redacted until they prove it."""
    return bool(passcode()) or on_cloud_run() or open_demo()


def misconfigured() -> bool:
    """Deployed (Cloud Run) or open-demo without a passcode: nothing admin-only or private may be allowed."""
    return (on_cloud_run() or open_demo()) and not passcode()


def check(given: str | None) -> bool:
    """Pure comparison (no rate limiting): see attempt() for the throttled version."""
    want = passcode()
    if not want:
        return not (on_cloud_run() or open_demo())
    g = given.strip() if isinstance(given, str) else ""
    return hmac.compare_digest(want.encode(), g.encode())


# ---------------- brute-force throttle ----------------

_lock = threading.Lock()
_fail_by_ip: dict[str, deque[float]] = {}
_fail_all: deque[float] = deque()


def _num(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default


def _window() -> float:
    return _num("AUTH_WINDOW_SECONDS", 600)


def reset_limits() -> None:
    with _lock:
        _fail_by_ip.clear()
        _fail_all.clear()


def _prune(q: deque[float], now: float) -> None:
    w = _window()
    while q and now - q[0] > w:
        q.popleft()


def locked_out(ip: str) -> bool:
    now = time.monotonic()
    with _lock:
        q = _fail_by_ip.setdefault(ip or "?", deque())
        _prune(q, now)
        _prune(_fail_all, now)
        return len(q) >= _num("AUTH_MAX_FAILURES", 10) or len(_fail_all) >= _num("AUTH_GLOBAL_MAX_FAILURES", 100)


def _record_failure(ip: str) -> None:
    now = time.monotonic()
    with _lock:
        _fail_by_ip.setdefault(ip or "?", deque()).append(now)
        _fail_all.append(now)


def client_ip(request_or_ws) -> str:
    """First X-Forwarded-For hop (the client as seen by Cloud Run's front end), else the socket peer."""
    headers = getattr(request_or_ws, "headers", None)
    xff = (headers.get("x-forwarded-for", "") if headers is not None else "").split(",")[0].strip()
    if xff:
        return xff
    client = getattr(request_or_ws, "client", None)
    return getattr(client, "host", "") or "?"


def attempt(given: str | None, ip: str) -> str:
    """Throttled passcode check. Returns "ok", "bad", "locked" or "unconfigured" (Cloud Run without DEMO_PASSCODE)."""
    if misconfigured():
        return "unconfigured"
    if not passcode():
        return "ok"
    if locked_out(ip):
        return "locked"
    if check(given):
        return "ok"
    _record_failure(ip)
    return "bad"


MESSAGES = {
    "bad": "Demo passcode required to place a call. The console is read-only without it.",
    "locked": "Too many wrong passcodes. Try again in a few minutes.",
    "unconfigured": "This deployment has no demo passcode configured, so calls and changes are disabled.",
    "admin_unconfigured": "This action needs the admin passcode, which is not configured on this deployment.",
}


def require_passcode(request: Request, x_demo_passcode: str | None = Header(default=None)) -> None:
    res = attempt(x_demo_passcode, client_ip(request))
    if res == "ok":
        return
    if res == "locked":
        raise HTTPException(status_code=429, detail=MESSAGES["locked"], headers={"Retry-After": str(int(_window()))})
    if res == "unconfigured":
        raise HTTPException(status_code=503, detail=MESSAGES["unconfigured"])
    raise HTTPException(status_code=401, detail="Demo passcode required")


def require_visitor(request: Request, x_demo_passcode: str | None = Header(default=None)) -> None:
    """Dependency for visitor-level writes (approve / undo / plays / document photos): open in OPEN_DEMO mode, else the passcode.

    Only the passcode-free path is skipped; the daily / per-call / concurrency / brief / document caps live elsewhere and still apply."""
    if open_demo():
        return
    require_passcode(request, x_demo_passcode)


def may_write(request: Request, given: str | None) -> bool:
    """Soft visitor-level check (briefs): True in OPEN_DEMO mode, else only with a valid passcode."""
    return open_demo() or is_authorized(request, given)


def is_authorized(request: Request, given: str | None) -> bool:
    """Soft check for routes that degrade instead of failing: True only with a valid passcode (counts failures, honours lockout)."""
    if not (given or "").strip() and passcode():
        return False
    return attempt(given, client_ip(request)) == "ok"


# ---------------- call minutes: reservation, refund, concurrency ----------------


def _minutes(name: str, default: float) -> float:
    return _num(name, default)


def max_call_seconds() -> float:
    return _minutes("MAX_CALL_MINUTES", 10) * 60


def daily_cap_seconds() -> float:
    return _minutes("MAX_CALL_MINUTES_PER_DAY", 120) * 60


def max_concurrent_calls() -> int:
    return max(1, int(_num("MAX_CONCURRENT_CALLS", 3)))


def today() -> str:
    return db.now()[:10]


def remaining_today_seconds() -> float:
    row = get_store().get("usage", today())
    return daily_cap_seconds() - float((row or {}).get("call_seconds") or 0)


def record_call(seconds: float) -> None:
    get_store().add_usage(today(), max(0.0, seconds))


def reserve_call(call_id: str) -> dict:
    """Atomically take up to max_call_seconds from today's budget and a concurrency slot.

    Returns {"ok": True, "seconds", "day"} or {"ok": False, "reason": "busy" | "budget"}."""
    day = today()
    now = datetime.now(UTC)
    hold = max_call_seconds()

    def fn(t: Txn) -> dict:
        row = t.get("usage", day) or {"id": day, "call_seconds": 0.0, "calls": 0}
        leases = t.find("call_leases")
        live = [x for x in leases if x["until"] > now.isoformat(timespec="seconds")]
        remaining = daily_cap_seconds() - float(row["call_seconds"] or 0)
        if len(live) >= max_concurrent_calls():
            return {"ok": False, "reason": "busy"}
        if remaining < 1:
            return {"ok": False, "reason": "budget"}
        secs = min(hold, remaining)
        for x in leases:
            if x not in live:
                t.delete("call_leases", x["id"])
        t.put("call_leases", {"id": call_id, "until": (now + timedelta(seconds=hold + 60)).isoformat(timespec="seconds")})
        t.put("usage", {"id": day, "call_seconds": float(row["call_seconds"] or 0) + secs, "calls": int(row["calls"] or 0) + 1})
        return {"ok": True, "seconds": secs, "day": day}

    return get_store().transaction(fn)


def settle_call(call_id: str, day: str, reserved: float, used: float) -> None:
    """Refund the unused part of the reservation and release the concurrency lease."""
    refund = reserved - max(0.0, min(used, reserved))

    def fn(t: Txn) -> None:
        row = t.get("usage", day)
        lease = t.get("call_leases", call_id)
        if row:
            t.put("usage", {**row, "call_seconds": max(0.0, float(row["call_seconds"] or 0) - refund)})
        if lease:
            t.delete("call_leases", call_id)

    get_store().transaction(fn)


def take_generation(kind: str = "brief", cap_env: str = "MAX_BRIEFS_PER_DAY", default_cap: int = 30) -> bool:
    """Count one billed Gemini generation against today's cap (usage row `<kind>-<day>`); False when the cap is used up."""
    rid = f"{kind}-{today()}"
    cap = int(_num(cap_env, default_cap))

    def fn(t: Txn) -> bool:
        row = t.get("usage", rid) or {"id": rid, "call_seconds": 0.0, "calls": 0}
        if int(row["calls"] or 0) >= cap:
            return False
        t.put("usage", {**row, "calls": int(row["calls"] or 0) + 1})
        return True

    return get_store().transaction(fn)

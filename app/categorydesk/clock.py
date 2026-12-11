"""Wall clock for time-based rules (ad-slot holds), with an offset so tests can move time forward."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

_offset = timedelta(0)


def now() -> datetime:
    return datetime.now(UTC) + _offset


def now_iso() -> str:
    return now().isoformat(timespec="seconds")


def parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def advance(**kw: float) -> None:
    """Move the clock forward (tests): advance(hours=49)."""
    global _offset
    _offset += timedelta(**kw)


def reset() -> None:
    global _offset
    _offset = timedelta(0)


IST = timezone(timedelta(hours=5, minutes=30))


def ist(ts: str | datetime | None) -> str:
    """User-facing time in India Standard Time, for emails and screens: '13 Dec, 8:35 AM IST'. Timestamps without a zone are UTC."""
    if not ts:
        return ""
    dt = ts if isinstance(ts, datetime) else parse(ts)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    loc = dt.astimezone(IST)
    return f"{loc.day} {loc:%b}, {loc.hour % 12 or 12}:{loc:%M} {'AM' if loc.hour < 12 else 'PM'} IST"

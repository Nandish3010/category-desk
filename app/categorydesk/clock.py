"""Wall clock for time-based rules (ad-slot holds), with an offset so tests can move time forward."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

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

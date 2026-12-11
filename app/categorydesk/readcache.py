"""Tiny TTL cache for the argument-less console read endpoints (/api/growth/*, /api/overview, /api/supply).

Each of those recomputes from many store reads on every poll; with a public URL that is an easy way to burn Firestore reads.
READ_CACHE_TTL seconds (default 5; 0 disables, as in the test suite). Any bus.publish() (a state change) clears it, so the
console never shows older data than the 5 s window even without a publish."""

from __future__ import annotations

import functools
import os
import threading
import time
from collections.abc import Callable
from typing import Any

_lock = threading.Lock()
_entries: dict[str, tuple[float, Any]] = {}
_key_locks: dict[str, threading.Lock] = {}


def ttl() -> float:
    try:
        return float(os.environ.get("READ_CACHE_TTL", "") or 5)
    except ValueError:
        return 5.0


def clear() -> None:
    with _lock:
        _entries.clear()


def cached(name: str) -> Callable:
    def deco(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def wrapper(*a: Any, **k: Any) -> Any:
            t = ttl()
            if t <= 0 or a or k:
                return fn(*a, **k)
            with _lock:
                hit = _entries.get(name)
                if hit and time.monotonic() - hit[0] < t:
                    return hit[1]
                kl = _key_locks.setdefault(name, threading.Lock())
            with kl:  # one recompute at a time; the rest wait for it and reuse the result
                with _lock:
                    hit = _entries.get(name)
                    if hit and time.monotonic() - hit[0] < t:
                        return hit[1]
                value = fn()
                with _lock:
                    _entries[name] = (time.monotonic(), value)
                return value

        return wrapper

    return deco

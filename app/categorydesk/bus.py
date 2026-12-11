"""In-process pub/sub for /ws/events. Thread-safe: publish() may be called from any thread."""

from __future__ import annotations

import asyncio
import threading
from typing import Any

from . import readcache

_subs: dict[asyncio.Queue, asyncio.AbstractEventLoop] = {}
_lock = threading.Lock()


def subscribe() -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue(maxsize=1000)
    with _lock:
        _subs[q] = asyncio.get_running_loop()
    return q


def unsubscribe(q: asyncio.Queue) -> None:
    with _lock:
        _subs.pop(q, None)


def _put(q: asyncio.Queue, msg: dict[str, Any]) -> None:
    try:
        q.put_nowait(msg)
    except asyncio.QueueFull:
        pass


def publish(msg: dict[str, Any]) -> None:
    readcache.clear()  # something changed: the cached console reads are stale
    with _lock:
        items = list(_subs.items())
    for q, loop in items:
        try:
            loop.call_soon_threadsafe(_put, q, msg)
        except RuntimeError:
            pass  # loop closed

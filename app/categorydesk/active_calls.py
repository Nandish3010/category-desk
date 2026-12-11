"""Calls running on THIS server process (call id -> context). The document-photo endpoint needs the live call to inject the result into;
Cloud Run runs the WebSocket and the upload on the same instance when session affinity holds, otherwise the upload is refused with a retry hint."""

from __future__ import annotations

import asyncio

from .session import CallContext

_active: dict[str, CallContext] = {}


def register(ctx: CallContext) -> None:
    ctx.doc_lock = asyncio.Lock()
    _active[ctx.call_id] = ctx


def unregister(call_id: str) -> None:
    _active.pop(call_id, None)


def get(call_id: str) -> CallContext | None:
    c = _active.get(call_id)
    return c if c is not None and not c.ended else None


def clear() -> None:
    _active.clear()

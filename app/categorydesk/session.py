"""Per-call context shared by tools, live.py and mock_live.py."""

from __future__ import annotations

import json
import threading
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from starlette.websockets import WebSocket, WebSocketDisconnect


@dataclass
class CallContext:
    call_id: str
    agent: str
    counterparty: dict[str, Any]
    task: dict[str, Any] | None = None
    mode: str = "mock"
    allowed_tools: set[str] | None = None  # None = no restriction (tests)
    send: Callable[[dict], Awaitable[None]] | None = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    approval_ids: list[str] = field(default_factory=list)
    transcript: list[dict[str, str]] = field(default_factory=list)
    ended: bool = False
    end_summary: str = ""
    agreement_recorded: bool = False  # Anchor: record_agreement succeeded on this call (the closing recap exists only then)
    require_evidence: bool = False  # live vendor calls: a write must be backed by the caller's own words (see grounding.py)
    pending: dict[str, str] = field(default_factory=lambda: {"caller": "", "agent": ""})  # transcript text of the turn in progress
    # Document photos (docs_api.py): inject(notice) puts a console notice into the running model session (live.py / mock_live.py set it);
    # doc_uploads counts this call's uploads against MAX_DOC_UPLOADS_PER_CALL; doc_lock serialises them.
    inject: Callable[[dict[str, str]], Awaitable[None]] | None = None
    doc_uploads: int = 0
    doc_lock: Any = None
    tool_lock: Any = field(default_factory=threading.RLock)  # tools.common.run_tool: one tool at a time per call, so calls of one model turn run in order


def make_ctx(agent: str = "harbor", counterparty_id: str = "DRV-07", call_id: str = "CALL-TEST") -> CallContext:
    from .store import get_store

    cp = get_store().get("counterparties", counterparty_id) or {"id": counterparty_id}
    return CallContext(call_id=call_id, agent=agent, counterparty=cp)


async def safe_send(ws: WebSocket, msg: dict) -> bool:
    try:
        await ws.send_json(msg)
        return True
    except Exception:
        return False


async def safe_send_bytes(ws: WebSocket, data: bytes) -> bool:
    try:
        await ws.send_bytes(data)
        return True
    except Exception:
        return False


async def iter_client(ws: WebSocket) -> AsyncIterator[tuple[str, Any]]:
    """Yield ("audio", bytes) | ("text", str) | ("stop", None); ends on disconnect."""
    while True:
        try:
            msg = await ws.receive()
        except (WebSocketDisconnect, RuntimeError):
            yield ("stop", None)
            return
        if msg.get("type") == "websocket.disconnect":
            yield ("stop", None)
            return
        if msg.get("bytes") is not None:
            yield ("audio", msg["bytes"])
        elif msg.get("text") is not None:
            try:
                data = json.loads(msg["text"])
            except ValueError:
                continue
            kind = data.get("type")
            if kind == "text" and str(data.get("text", "")).strip():
                yield ("text", str(data["text"]))
            elif kind == "stop":
                yield ("stop", None)
                return


class Transcriber:
    """Accumulates transcript deltas per role and emits CUMULATIVE text for the current turn."""

    def __init__(self, ctx: CallContext):
        self.ctx = ctx
        self.cur = {"caller": "", "agent": ""}

    async def _emit(self, role: str, final: bool) -> None:
        if self.ctx.send:
            await self.ctx.send({"type": "transcript", "role": role, "text": self.cur[role], "final": final})

    async def delta(self, role: str, text: str) -> None:
        if not text:
            return
        self.cur[role] += text
        self.ctx.pending[role] = self.cur[role]
        await self._emit(role, False)

    async def finish(self, role: str) -> None:
        if self.cur[role].strip():
            self.cur[role] = self.cur[role].strip()
            self.ctx.transcript.append({"role": role, "text": self.cur[role]})
            await self._emit(role, True)
        self.cur[role] = ""
        self.ctx.pending[role] = ""

    async def finish_all(self) -> None:
        await self.finish("caller")
        await self.finish("agent")

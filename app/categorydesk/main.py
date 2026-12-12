"""FastAPI: REST under /api, WebSockets /ws/call and /ws/events, static console at "/"."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlsplit

import anyio
from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from . import active_calls, agents, bus, config, db, gate, guard, memory, preload, redact, seed
from .docs_api import router as docs_router
from .growth import GrowthDataNotLoaded
from .growth import service as growth_service
from .growth.api import adsales_router
from .growth.api import router as growth_router
from .overview import router as overview_router
from .session import CallContext, safe_send
from .state import build_state
from .store import get_store
from .supply_api import router as supply_router
from .telephony import router as telephony_router
from .tools import common

log = logging.getLogger("categorydesk")
HOLD_SWEEP_SECONDS = 60


async def _expire_holds_forever() -> None:
    """Unconfirmed ad-slot holds are released here (once a minute) instead of on every console GET."""
    while True:
        await asyncio.sleep(HOLD_SWEEP_SECONDS)
        try:
            await asyncio.to_thread(growth_service.expire_holds)
        except Exception:  # noqa: BLE001
            log.exception("expire_holds sweep failed")


@asynccontextmanager
async def lifespan(_: FastAPI):
    await asyncio.to_thread(seed.ensure_seeded)
    stop = None
    if get_store().remote_bus:  # Firestore: relay events/approvals written by any instance to our /ws/events clients
        stop = get_store().start_listeners(common.relay)
    sweeper = asyncio.create_task(_expire_holds_forever())
    yield
    sweeper.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await sweeper
    if stop:
        stop()


app = FastAPI(title="Category Desk", lifespan=lifespan)


@app.exception_handler(GrowthDataNotLoaded)
async def _growth_not_loaded(request, exc):
    """The active category pack has no growth dataset: the Growth tab shows a clear message instead of a 500."""
    return JSONResponse({"ok": False, "growth_data_loaded": False, "error": str(exc)})


app.include_router(growth_router)  # /api/growth/* (read-only, Growth tab)
app.include_router(adsales_router)  # /api/adsales/confirm/{token}: the link in the deal-summary email
app.include_router(overview_router)  # /api/overview: manager command center
app.include_router(supply_router)  # /api/supply: replenishment and price-gap panel (Growth tab)
app.include_router(docs_router)  # /api/calls/{call_id}/document: Gemini reads a document photo during a Beacon or Harbor call
app.include_router(telephony_router)  # /twilio/*, /exotel/stream (must precede the static mount)


def _runner():
    s = config.get_settings()
    if s.mode == "live":
        from . import live

        return live
    from . import mock_live

    return mock_live


# ---------------- REST ----------------


@app.get("/api/state")
def api_state(full: bool = Depends(redact.full_access)):
    return redact.view({**build_state(), "passcode_required": gate.required() and not gate.open_demo(), "open_demo": gate.open_demo()}, full)  # no passcode: rule limits and floors are redacted


@app.get("/api/health")
def api_health():
    """Liveness for monitors (Cloud Run reserves /healthz, so this lives under /api). Cheap: no store access."""
    return {"ok": True}


@app.get("/api/config")
def api_config():
    """Public, read-only: whether visitors may call without a passcode (OPEN_DEMO) and the caps to show in small print. No secrets."""
    return {"open_demo": gate.open_demo(),
            "caps": {"call_minutes": gate.max_call_seconds() / 60, "call_minutes_per_day": gate.daily_cap_seconds() / 60,
                     "concurrent_calls": gate.max_concurrent_calls()}}  # fmt: skip


class Auth(BaseModel):
    passcode: str = ""


@app.post("/api/auth")
def api_auth(body: Auth, request: Request):
    res = gate.attempt(body.passcode, gate.client_ip(request))
    if res == "locked":
        raise HTTPException(status_code=429, detail=gate.MESSAGES["locked"], headers={"Retry-After": str(int(gate._window()))})
    return {"ok": res == "ok", "passcode_required": gate.required()}


@app.get("/api/agents")
def api_agents():
    out = []
    for a in agents.AGENTS.values():
        cps = [{k: c[k] for k in ("id", "name", "kind", "language")}
               for c in get_store().find("counterparties", order_by="id") if c["kind"] in a["kinds"]]
        out.append({"id": a["id"], "name": a["name"], "role": a["role"], "goal": a["goal"], "tools": agents.tool_names(a["id"]),
                    "counterparties": cps})  # fmt: skip
    return out


@app.get("/api/pack")
def api_pack():
    """The active category pack (CATEGORY_PACK): category wording, subcategories, attributes, onboarding documents."""
    from .packs import get_pack

    return get_pack().public()


class Decision(BaseModel):
    decision: str
    note: str = ""
    overrides: dict[str, Any] | None = None


@app.post("/api/approvals/{approval_id}", dependencies=[Depends(gate.require_visitor)])
def api_decide(approval_id: str, body: Decision):
    r = common.decide_approval_row(approval_id, body.decision, body.note, body.overrides)
    if not r.get("ok"):
        err = r.get("error", "")
        raise HTTPException(status_code=404 if err.startswith("No approval") else 409 if "already" in err else 400, detail=err)
    return r


@app.post("/api/events/{event_id}/undo", dependencies=[Depends(gate.require_visitor)])
def api_undo(event_id: int):
    r = common.undo_event(event_id)
    if not r.get("ok"):
        raise HTTPException(status_code=409, detail=r["error"])
    return r


@app.post("/api/reset", dependencies=[Depends(gate.require_passcode)])
def api_reset():
    seed.reset()
    bus.publish({"type": "state_changed"})
    return {"ok": True}


@app.get("/api/relationships")
def api_relationships(full: bool = Depends(redact.full_access)):
    """Relationship card data for every counterparty except the manager."""
    from . import relationships

    st = get_store()
    return redact.view([relationships.profile(c["id"], st) for c in st.find("counterparties", order_by="id")
                        if c["kind"] in ("vendor", "brand", "driver", "warehouse")], full)  # fmt: skip


@app.get("/api/relationships/{counterparty_id}")
def api_relationship(counterparty_id: str, full: bool = Depends(redact.full_access)):
    from . import relationships

    p = relationships.profile(counterparty_id)
    if not p:
        raise HTTPException(status_code=404, detail="No such counterparty")
    return redact.view(p, full)


@app.get("/api/meetings/{meeting_id}/brief")
async def api_meeting_brief(request: Request, meeting_id: str, refresh: bool = False, x_demo_passcode: str | None = Header(default=None)):
    """Brief for a leadership meeting (generated once, cached on the meeting row).

    Generating (refresh, or the first brief of a meeting) is a billed Gemini call plus a store write: it needs the passcode (or OPEN_DEMO) and
    is capped per day (MAX_BRIEFS_PER_DAY). Without them the cached brief, or the template brief, is served and nothing is written."""
    from . import relationships

    def work() -> dict[str, Any] | None:
        m = get_store().get("meetings", meeting_id)
        if not m:
            return None
        generate = False
        if (refresh or relationships.cached_brief(m["vendor_id"]) is None) and gate.may_write(request, x_demo_passcode):
            generate = gate.take_generation()
        out = relationships.get_brief(m["vendor_id"], refresh=refresh, generate=generate)
        return {"meeting": out["meeting"] or m, "brief": out["brief"], "facts": out["facts"]}

    out = await run_in_threadpool(work)  # blocking Gemini call and store I/O stay off the event loop
    if out is None:
        raise HTTPException(status_code=404, detail="No such meeting")
    return out


# ---------------- WebSockets ----------------


def _origin_ok(ws: Any) -> bool:
    """Browsers always send Origin on a WebSocket handshake: when PUBLIC_BASE_URL is set it must match it (or ALLOWED_ORIGINS).
    A missing Origin (the local scripts, the phone bridge) is allowed; a mismatching one never is."""
    headers = getattr(ws, "headers", None)
    origin = headers.get("origin") if headers is not None else None
    base = os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")
    if not origin or not base:
        return True
    allowed = {base, *(x.strip().rstrip("/") for x in os.environ.get("ALLOWED_ORIGINS", "").split(",") if x.strip())}

    def norm(u: str) -> tuple[str, str]:
        p = urlsplit(u)
        return p.scheme.lower(), p.netloc.lower()

    return norm(origin) in {norm(a) for a in allowed}


@app.websocket("/ws/events")
async def ws_events(ws: WebSocket):
    if not _origin_ok(ws):
        await ws.close(code=1008)
        return
    await ws.accept()
    q = bus.subscribe()
    full = not gate.required()  # a browser cannot send headers on a WebSocket: the console sends {"type":"auth","passcode":...} after connecting

    async def reader(scope: anyio.CancelScope) -> None:
        nonlocal full
        try:
            while True:
                raw = await ws.receive_text()  # raises WebSocketDisconnect when the client leaves
                try:
                    m = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(m, dict) and m.get("type") == "auth" and isinstance(m.get("passcode"), str) and not full:
                    full = gate.attempt(m["passcode"], gate.client_ip(ws)) == "ok"
        except (WebSocketDisconnect, RuntimeError):
            scope.cancel()

    async def writer(scope: anyio.CancelScope) -> None:
        try:
            while True:
                msg = await q.get()
                await ws.send_json(redact.view(msg, full))
        except (WebSocketDisconnect, RuntimeError):
            scope.cancel()

    try:
        async with anyio.create_task_group() as tg:
            tg.start_soon(reader, tg.cancel_scope)
            tg.start_soon(writer, tg.cancel_scope)
    finally:
        bus.unsubscribe(q)


START_TIMEOUT_SECONDS = 10


async def _wait_for_start(ws: Any) -> dict | None:
    """Read frames until a JSON object `start` arrives; None on stop / disconnect. Non-object and malformed frames are ignored."""
    while True:
        msg = await ws.receive()
        if msg.get("type") == "websocket.disconnect":
            return None
        if msg.get("text"):
            try:
                data = json.loads(msg["text"])
            except ValueError:
                continue
            if not isinstance(data, dict):
                continue
            if data.get("type") == "stop":
                return None
            if data.get("type") == "start":
                return data


def _str(x: Any) -> str:
    return x if isinstance(x, str) else ""


@app.websocket("/ws/call")
async def ws_call(ws: WebSocket):
    if not _origin_ok(ws):
        await ws.close(code=1008)
        return
    await ws.accept()
    latencies: list[float] = []  # response times reported on this socket, stored on the "Call ended" event

    def send(m):
        if m.get("type") == "latency" and isinstance(m.get("ms"), int | float):
            latencies.append(m["ms"])
        return safe_send(ws, m)

    try:
        try:
            start = await asyncio.wait_for(_wait_for_start(ws), START_TIMEOUT_SECONDS)
        except TimeoutError:
            await send({"type": "error", "message": "No start message received; closing."})
            await ws.close()
            return
        if start is None:
            with contextlib.suppress(Exception):
                await ws.close()
            return
        if not getattr(ws, "trusted", False) and not gate.open_demo():  # OPEN_DEMO: no passcode, the caps below still apply. The phone bridge authenticates the carrier itself (signature / stream key)
            res = gate.attempt(start.get("passcode") if isinstance(start.get("passcode"), str) else "", gate.client_ip(ws))
            if res != "ok":
                await send({"type": "error", "message": gate.MESSAGES.get(res, gate.MESSAGES["bad"])})
                await ws.close()
                return
        agent_id = _str(start.get("agent"))
        cp_id = _str(start.get("counterparty_id"))
        agent = agents.AGENTS.get(agent_id)
        st = get_store()
        cp = await asyncio.to_thread(st.get, "counterparties", cp_id)
        if not agent or not cp:
            await send({"type": "error", "message": "Unknown agent or counterparty."})
            await ws.close()
            return
        task = None
        if _str(start.get("task_id")):
            task = await asyncio.to_thread(st.get, "tasks", start["task_id"])
            if task and (task.get("agent") != agent_id or task.get("counterparty_id") != cp["id"]):
                task = None  # a task is only for its own agent and counterparty: its text goes into a prompt, so it cannot be pointed at another call
    except Exception:  # noqa: BLE001  a malformed start must never crash the handler
        log.exception("ws_call start handling failed")
        with contextlib.suppress(Exception):
            await ws.close()
        return

    settings = config.get_settings()
    call_id = db.new_id("CALL")
    try:
        res = await asyncio.to_thread(gate.reserve_call, call_id)  # atomic: daily minutes + concurrent-call slot
    except Exception:  # noqa: BLE001
        log.exception("call reservation failed")
        res = {"ok": False, "reason": "error"}
    if not res["ok"]:
        msg = {"busy": "The line is busy: too many calls are running. Try again in a few minutes.",
               "budget": "Daily call budget is used up. Try again tomorrow."}.get(res["reason"], "Could not start the call. Try again shortly.")
        await send({"type": "error", "message": msg})
        await ws.close()
        return
    reserved, day = float(res["seconds"]), res["day"]
    ctx = CallContext(call_id=call_id, agent=agent_id, counterparty=cp, task=task, mode=settings.mode,
                      allowed_tools=set(guard.tools_for(agent_id, cp, agents.tool_names(agent_id))), send=send)  # fmt: skip
    started = time.monotonic()
    prior_status = task["status"] if task else None
    entry = None
    active_calls.register(ctx)  # the document-photo endpoint finds the running call here
    try:
        mem = await asyncio.to_thread(memory.load, cp["id"])
        await asyncio.to_thread(st.put, "calls", {"id": call_id, "agent": agent_id, "counterparty_id": cp["id"],
                                                  "task_id": task["id"] if task else None, "mode": settings.mode,
                                                  "started": db.now(), "ended": None, "transcript": []})  # fmt: skip
        if task:
            await asyncio.to_thread(st.update, "tasks", task["id"], {"status": "in_progress"})
        await asyncio.to_thread(common.log_event, call_id, agent_id, "call",
                                f"Call started: {agent['name']} ↔ {cp['name']}", {"counterparty_id": cp["id"]})
        bus.publish({"type": "state_changed"})
        await send({"type": "call_started", "call_id": call_id, "agent": agent_id, "counterparty": cp,
                    "memory": mem["latest"], "mode": settings.mode})  # fmt: skip
        context = await asyncio.to_thread(preload.build, agent_id, cp, task, call_id)
        si = agents.system_instruction(agent_id, cp, memory.prompt_text(mem), task, context)
        opening = agents.connect_message(agent_id, cp, task)
        async with asyncio.timeout(max(1.0, reserved)):
            await _runner().run_call(ws, ctx, si, opening)
    except TimeoutError:
        await send({"type": "error", "message": f"Call time limit reached ({reserved / 60:.0f} min); hanging up."})
    except (WebSocketDisconnect, asyncio.CancelledError):
        pass
    except Exception:  # noqa: BLE001  report generically, keep the detail in the server log, then still close the call cleanly
        log.exception("call %s failed", call_id)
        await send({"type": "error", "message": "The call hit an error on the server and was ended."})
    finally:
        active_calls.unregister(call_id)
        try:
            entry = await asyncio.shield(memory.write_entry(ctx, ctx.transcript))
        except Exception:  # noqa: BLE001
            log.exception("memory write failed for %s", call_id)
            await send({"type": "error", "message": "The call summary could not be saved."})
        with contextlib.suppress(Exception):
            await asyncio.to_thread(st.update, "calls", call_id, {"ended": db.now(), "transcript": ctx.transcript})
        ran = bool(ctx.transcript) or ctx.ended  # the call really happened: someone spoke, or the agent hung up
        if task:
            with contextlib.suppress(Exception):
                await asyncio.to_thread(st.update, "tasks", task["id"], {"status": "done" if ran else prior_status})
        try:  # refund the unused reservation and free the concurrency slot
            await asyncio.to_thread(gate.settle_call, call_id, day, reserved, time.monotonic() - started)
        except Exception:  # noqa: BLE001
            log.exception("could not settle call usage for %s", call_id)
        with contextlib.suppress(Exception):
            await asyncio.to_thread(common.log_event, call_id, agent_id, "call", f"Call ended: {agent['name']} ↔ {cp['name']}",
                                    {"summary": ctx.end_summary, "memory": entry, "latency_ms": latencies})
        try:  # deal-summary email for any ad package this call put on hold (within minutes of the call ending)
            await asyncio.to_thread(growth_service.finalize_call_deals, call_id)
        except Exception:  # noqa: BLE001
            log.exception("deal-summary email failed for %s", call_id)
            await send({"type": "error", "message": "The deal-summary email could not be sent."})
        bus.publish({"type": "state_changed"})
        await send({"type": "call_ended", "call_id": call_id, "memory": entry})
        # clean shutdown: a last message the client can rely on, then a normal close frame (1000)
        await send({"type": "closing", "code": 1000, "reason": "call ended", "call_id": call_id})
        try:
            await ws.close(code=1000, reason="call ended")
        except Exception:
            pass


app.mount("/", StaticFiles(directory=str(config.WEB_DIR), html=True, check_dir=False), name="web")

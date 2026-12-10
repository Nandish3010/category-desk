"""FastAPI: REST under /api, WebSockets /ws/call and /ws/events, static console at "/"."""

from __future__ import annotations

import asyncio
import json
import time
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import agents, bus, config, db, gate, memory, preload, seed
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


@asynccontextmanager
async def lifespan(_: FastAPI):
    await asyncio.to_thread(seed.ensure_seeded)
    stop = None
    if get_store().remote_bus:  # Firestore: relay events/approvals written by any instance to our /ws/events clients
        stop = get_store().start_listeners(common.relay)
    yield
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
def api_state():
    return {**build_state(), "passcode_required": gate.required()}


class Auth(BaseModel):
    passcode: str = ""


@app.post("/api/auth")
def api_auth(body: Auth):
    return {"ok": gate.check(body.passcode), "passcode_required": gate.required()}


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


@app.post("/api/approvals/{approval_id}", dependencies=[Depends(gate.require_passcode)])
def api_decide(approval_id: str, body: Decision):
    r = common.decide_approval_row(approval_id, body.decision, body.note, body.overrides)
    if not r.get("ok"):
        raise HTTPException(status_code=409 if "already" in r.get("error", "") else 400, detail=r["error"])
    return r


@app.post("/api/events/{event_id}/undo", dependencies=[Depends(gate.require_passcode)])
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
def api_relationships():
    """Relationship card data for every counterparty except the manager."""
    from . import relationships

    st = get_store()
    return [relationships.profile(c["id"], st) for c in st.find("counterparties", order_by="id") if c["kind"] in ("vendor", "brand", "driver", "warehouse")]


@app.get("/api/relationships/{counterparty_id}")
def api_relationship(counterparty_id: str):
    from . import relationships

    p = relationships.profile(counterparty_id)
    if not p:
        raise HTTPException(status_code=404, detail="No such counterparty")
    return p


@app.get("/api/meetings/{meeting_id}/brief")
def api_meeting_brief(meeting_id: str, refresh: bool = False):
    """Brief for a leadership meeting (generated once, cached on the meeting row)."""
    from . import relationships

    m = get_store().get("meetings", meeting_id)
    if not m:
        raise HTTPException(status_code=404, detail="No such meeting")
    out = relationships.get_brief(m["vendor_id"], refresh=refresh)
    return {"meeting": out["meeting"] or m, "brief": out["brief"], "facts": out["facts"]}


# ---------------- WebSockets ----------------


@app.websocket("/ws/events")
async def ws_events(ws: WebSocket):
    await ws.accept()
    q = bus.subscribe()
    try:
        while True:
            msg = await q.get()
            await ws.send_json(msg)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        bus.unsubscribe(q)


@app.websocket("/ws/call")
async def ws_call(ws: WebSocket):
    await ws.accept()
    latencies: list[float] = []  # response times reported on this socket, stored on the "Call ended" event

    def send(m):
        if m.get("type") == "latency" and isinstance(m.get("ms"), int | float):
            latencies.append(m["ms"])
        return safe_send(ws, m)

    try:
        start = None
        while start is None:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                return
            if msg.get("text"):
                data = json.loads(msg["text"])
                if data.get("type") == "stop":
                    await ws.close()
                    return
                if data.get("type") == "start":
                    start = data
        if not gate.check(start.get("passcode")):
            await send({"type": "error", "message": "Demo passcode required to place a call. The console is read-only without it."})
            await ws.close()
            return
        if gate.remaining_today_seconds() <= 0:
            await send({"type": "error", "message": "Daily call budget is used up. Try again tomorrow."})
            await ws.close()
            return
        agent_id = start.get("agent")
        agent = agents.AGENTS.get(agent_id)
        st = get_store()
        cp = await asyncio.to_thread(st.get, "counterparties", start.get("counterparty_id") or "")
        if not agent or not cp:
            await send({"type": "error", "message": f"Unknown agent or counterparty: {agent_id} / {start.get('counterparty_id')}"})
            await ws.close()
            return
        task = None
        if start.get("task_id"):
            task = await asyncio.to_thread(st.get, "tasks", start["task_id"])
    except (WebSocketDisconnect, ValueError):
        return

    settings = config.get_settings()
    mem = await asyncio.to_thread(memory.load, cp["id"])
    call_id = db.new_id("CALL")
    ctx = CallContext(call_id=call_id, agent=agent_id, counterparty=cp, task=task, mode=settings.mode,
                      allowed_tools=set(agents.tool_names(agent_id)), send=send)  # fmt: skip
    started = time.monotonic()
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
    limit = max(1.0, min(gate.max_call_seconds(), await asyncio.to_thread(gate.remaining_today_seconds)))
    try:
        async with asyncio.timeout(limit):
            await _runner().run_call(ws, ctx, si, opening)
    except TimeoutError:
        await send({"type": "error", "message": f"Call time limit reached ({limit / 60:.0f} min); hanging up."})
    except (WebSocketDisconnect, asyncio.CancelledError):
        pass
    except Exception as e:  # report, then still close the call cleanly
        await send({"type": "error", "message": f"Call error: {e}"})
    finally:
        entry = None
        try:
            entry = await asyncio.shield(memory.write_entry(ctx, ctx.transcript))
        except Exception as e:
            await send({"type": "error", "message": f"Memory write failed: {e}"})
        await asyncio.to_thread(st.update, "calls", call_id, {"ended": db.now(), "transcript": ctx.transcript})
        if task:
            await asyncio.to_thread(st.update, "tasks", task["id"], {"status": "done"})
        await asyncio.to_thread(gate.record_call, time.monotonic() - started)
        await asyncio.to_thread(common.log_event, call_id, agent_id, "call", f"Call ended: {agent['name']} ↔ {cp['name']}",
                                {"summary": ctx.end_summary, "memory": entry, "latency_ms": latencies})
        try:  # deal-summary email for any ad package this call put on hold (within minutes of the call ending)
            await asyncio.to_thread(growth_service.finalize_call_deals, call_id)
        except Exception as e:  # noqa: BLE001
            await send({"type": "error", "message": f"Deal-summary email failed: {e}"})
        bus.publish({"type": "state_changed"})
        await send({"type": "call_ended", "call_id": call_id, "memory": entry})
        # clean shutdown: a last message the client can rely on, then a normal close frame (1000)
        await send({"type": "closing", "code": 1000, "reason": "call ended", "call_id": call_id})
        try:
            await ws.close(code=1000, reason="call ended")
        except Exception:
            pass


app.mount("/", StaticFiles(directory=str(config.WEB_DIR), html=True, check_dir=False), name="web")

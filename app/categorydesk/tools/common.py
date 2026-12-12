"""Tool registry, event log, approvals, undo, and the common tools (recall_memory, end_call)."""

from __future__ import annotations

import inspect
import re
import typing
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .. import bus, db, readcache
from ..growth import GrowthDataNotLoaded
from ..session import CallContext
from ..store import Txn, get_store

REFUSE = "read back and get a yes first"
_TYPES = {str: "STRING", int: "INTEGER", float: "NUMBER", bool: "BOOLEAN"}


@dataclass
class ToolSpec:
    name: str
    fn: Callable
    write: bool
    description: str
    params: list[dict[str, Any]] = field(default_factory=list)


TOOLS: dict[str, ToolSpec] = {}
APPLIERS: dict[str, Callable[[Txn, dict], tuple[dict, str]]] = {}


def _parse_doc(fn: Callable) -> tuple[str, dict[str, str]]:
    doc = inspect.getdoc(fn) or ""
    head, _, args = doc.partition("Args:")
    descs = {m.group(1): m.group(2).strip() for m in re.finditer(r"^\s*(\w+):\s*(.+)$", args, re.M)}
    return " ".join(head.split()), descs


def tool(write: bool = False):
    def deco(fn: Callable) -> Callable:
        desc, pdesc = _parse_doc(fn)
        hints = typing.get_type_hints(fn)
        params = []
        for i, (pname, p) in enumerate(inspect.signature(fn).parameters.items()):
            if i == 0:
                continue  # ctx
            params.append({
                "name": pname,
                "type": _TYPES.get(hints.get(pname, str), "STRING"),
                "description": pdesc.get(pname, pname),
                "required": p.default is inspect.Parameter.empty,
            })  # fmt: skip
        TOOLS[fn.__name__] = ToolSpec(fn.__name__, fn, write, desc, params)
        return fn

    return deco


def register_applier(kind: str):
    def deco(fn):
        APPLIERS[kind] = fn
        return fn

    return deco


# Note-taking tools: the model needs no spoken follow-up from their result. Declared NON_BLOCKING and answered with SILENT
# scheduling (live.py) so the result is added to the context WITHOUT triggering a new spoken turn (otherwise the model
# talks again after every note: "I have noted that", which is how 2-3 agent turns in a row happened).
SILENT_TOOLS = {"log_promise", "mark_promise", "log_vendor_insight", "log_concession", "share_insight", "end_call"}


def declarations(names: list[str]) -> list[dict[str, Any]]:
    """Function declarations (google-genai FunctionDeclaration dicts) for the named tools."""
    out = []
    for n in names:
        s = TOOLS[n]
        decl: dict[str, Any] = {"name": s.name, "description": s.description}
        if n in SILENT_TOOLS:
            decl["behavior"] = "NON_BLOCKING"
        if s.params:
            decl["parameters"] = {
                "type": "OBJECT",
                "properties": {p["name"]: {"type": p["type"], "description": p["description"]} for p in s.params},
                "required": [p["name"] for p in s.params if p["required"]],
            }
        out.append(decl)
    return out


NOT_RECORDED = "Nothing was recorded. Do not say it was noted or done; ask again."


def refuse() -> dict[str, Any]:
    return {"ok": False, "error": REFUSE}


# ---------------- events ----------------


def event_row(r: dict) -> dict:
    return {
        "id": r["id"], "ts": r["ts"], "call_id": r["call_id"], "agent": r["agent"], "type": r["type"],
        "title": r["title"], "payload": db.jloads(r["payload"], {}) or {}, "undo": db.jloads(r["undo"]) or None,
        "undone": bool(r["undone"]),
    }  # fmt: skip


def announce(msg: dict) -> None:
    """Broadcast to /ws/events. With STORE=firestore, event and approval messages come back through the
    Firestore snapshot listeners (so every instance delivers them once); state_changed stays local."""
    if get_store().remote_bus and msg.get("type") in ("event", "approval"):
        return
    bus.publish(msg)


def relay(kind: str, row: dict) -> None:
    """Snapshot-listener callback (STORE=firestore): a change made by any instance -> this instance's /ws/events clients."""
    if kind == "event":
        bus.publish({"type": "event", "event": event_row(row)})
    else:
        bus.publish({"type": "approval", "approval": approval_row(row)})
    bus.publish({"type": "state_changed"})


def log_event(call_id: str | None, agent: str | None, type_: str, title: str, payload: dict | None = None,
              undo: dict | None = None) -> dict:  # fmt: skip
    ts = db.now()
    eid = get_store().insert_event({"ts": ts, "call_id": call_id, "agent": agent, "type": type_, "title": title,
                                    "payload": payload or {}, "undo": undo or None, "undone": 0})  # fmt: skip
    row = {"id": eid, "ts": ts, "call_id": call_id, "agent": agent, "type": type_, "title": title,
           "payload": payload or {}, "undo": undo, "undone": False}  # fmt: skip
    announce({"type": "event", "event": row})
    return row


def approval_row(r: dict) -> dict:
    return {**r, "payload": db.jloads(r["payload"], {}) or {}}


def create_approval(ctx: CallContext | None, kind: str, agent: str, payload: dict, check: dict, summary: str) -> dict:
    aid = db.new_id("APR")
    payload = {**payload, "check": check, "summary": summary}
    call_id = ctx.call_id if ctx else None
    st = get_store()
    st.put("approvals", {"id": aid, "kind": kind, "agent": agent, "call_id": call_id, "payload": payload,
                         "rule": check["rule"], "status": "pending", "note": "", "ts": db.now()})  # fmt: skip
    row = approval_row(st.get("approvals", aid))
    if ctx:
        ctx.approval_ids.append(aid)
    announce({"type": "approval", "approval": row})
    return row


def approval_result(row: dict, check: dict) -> dict[str, Any]:
    return {
        "ok": False,
        "approval_required": True,
        "approval_id": row["id"],
        "rule": check["rule"],
        "label": check["label"],
        "message": f"{check['message']} This needs the category manager's OK ({check['label']}); "
        "tell the caller it has been sent for approval, naming the rule in plain words.",
        "_event_type": "approval",
    }


# Fields a manager may change when approving, per approval kind (value type: "num" or "str"). Anything else is refused.
OVERRIDE_KEYS: dict[str, dict[str, str]] = {
    "agreement": {"margin_pct": "num", "credit_days": "num", "moq_units": "num", "promo_funding_pct": "num"},
    "short_shipment": {"qty_actual": "num"},
    "grn_short": {"qty_received": "num"},
    "po_vendor_qty": {"qty_cartons": "num"},
    "po_submit": {},
    "onboarding_status": {"status": "str"},
    "price_change": {"new_price_inr": "num"},
    "asset_discount": {"discount_pct": "num"},
}


def check_overrides(kind: str, overrides: dict) -> str | None:
    """None when every override is an allowed key of this approval kind with a sensible value, else the error text."""
    allowed = OVERRIDE_KEYS.get(kind, {})
    for k, v in overrides.items():
        if k not in allowed:
            return f"Cannot override '{k}' on a {kind} approval" + (f" (allowed: {', '.join(allowed)})" if allowed else " (nothing can be overridden)")
        if allowed[k] == "num" and (isinstance(v, bool) or not isinstance(v, int | float) or v < 0):
            return f"Override '{k}' must be a non-negative number"
        if allowed[k] == "str" and not isinstance(v, str):
            return f"Override '{k}' must be text"
    return None


def decide_approval_row(approval_id: str, decision: str, note: str = "", overrides: dict | None = None,
                        ctx: CallContext | None = None) -> dict[str, Any]:  # fmt: skip
    if decision not in ("approve", "reject"):
        return {"ok": False, "error": "decision must be approve or reject"}
    st = get_store()
    call_id = ctx.call_id if ctx else None
    agent = ctx.agent if ctx else None

    def run(t: Txn) -> dict[str, Any]:
        ap = t.get("approvals", approval_id)
        if not ap:
            return {"ok": False, "error": f"No approval {approval_id}"}
        if ap["status"] != "pending":
            return {"ok": False, "error": f"Approval {approval_id} is already {ap['status']}"}
        payload = db.jloads(ap["payload"], {})
        if decision == "reject":
            t.update("approvals", approval_id, {"status": "rejected", "note": note})
            return {"ok": True, "ap": ap, "payload": payload, "undo": None, "title": None}
        if overrides:
            bad = check_overrides(ap["kind"], overrides)
            if bad:
                return {"ok": False, "error": bad}
            payload["args"] = {**payload.get("args", {}), **overrides}
        applier = APPLIERS.get(ap["kind"])
        if not applier:
            return {"ok": False, "error": f"No handler for approval kind {ap['kind']}"}
        undo, title = applier(t, payload.get("args", {}))
        t.update("approvals", approval_id, {"status": "approved", "note": note, "payload": payload})
        return {"ok": True, "ap": ap, "payload": payload, "undo": undo, "title": title}

    try:
        res = st.transaction(run)  # an exception rolls the whole transaction back
    except (KeyError, ValueError, TypeError) as e:
        return {"ok": False, "error": f"Could not apply this approval with those values ({type(e).__name__})"}
    if not res["ok"]:
        return res
    ap, payload, undo, title = res["ap"], res["payload"], res["undo"], res["title"]
    if decision == "reject":
        log_event(call_id, agent or ap["agent"], "approval", f"Approval {approval_id} rejected ({ap['rule']})",
                  {"approval_id": approval_id, "decision": "reject", "note": note})  # fmt: skip
    else:
        log_event(call_id, agent or ap["agent"], "write", f"{title} (approval {approval_id} approved)",
                  {"approval_id": approval_id, "decision": "approve", "note": note, "args": payload.get("args")}, undo)  # fmt: skip
    row = approval_row(st.get("approvals", approval_id))
    announce({"type": "approval", "approval": row})
    bus.publish({"type": "state_changed"})
    return {"ok": True, "approval": row, "applied": title}


def undo_event(event_id: int) -> dict[str, Any]:
    st = get_store()

    def run(t: Txn) -> dict[str, Any]:
        ev = t.get("events", event_id)
        if not ev:
            return {"ok": False, "error": "No such event"}
        undo = db.jloads(ev["undo"])
        if not undo:
            return {"ok": False, "error": "This event cannot be undone"}
        if ev["undone"]:
            return {"ok": False, "error": "Already undone"}
        pl = db.jloads(ev["payload"], {}) or {}
        ap = t.get("approvals", pl["approval_id"]) if pl.get("approval_id") and pl.get("decision") == "approve" else None  # read before writing
        t.apply_undo(undo)
        t.update("events", event_id, {"undone": 1})
        if ap and ap["status"] == "approved":  # the approved action was reversed: the approval no longer stands
            t.update("approvals", ap["id"], {"status": "undone"})
        return {"ok": True, "ev": ev}

    res = st.transaction(run)
    if not res["ok"]:
        return res
    ev = res["ev"]
    row = event_row(st.get("events", event_id))
    announce({"type": "event", "event": row})
    log_event(ev["call_id"], ev["agent"], "undo", f"Undid: {ev['title']}", {"event_id": event_id})
    bus.publish({"type": "state_changed"})
    return {"ok": True, "event": row}


# ---------------- tool runner ----------------


def run_tool(ctx: CallContext, name: str, args: dict[str, Any] | None) -> dict[str, Any]:
    """Run one tool. Serialised per call (ctx.tool_lock): a decision tool must see the writes of the tool before it, even when the
    model emitted both in one turn (live.py also runs a turn's calls one after another, in the order given)."""
    with ctx.tool_lock:
        return _run_tool(ctx, name, args)


def _run_tool(ctx: CallContext, name: str, args: dict[str, Any] | None) -> dict[str, Any]:
    args = dict(args or {})
    spec = TOOLS.get(name)
    if spec is None or (ctx.allowed_tools is not None and name not in ctx.allowed_tools):
        result: dict[str, Any] = {"ok": False, "error": f"Unknown tool {name}"}
        ctx.tool_calls.append({"name": name, "args": args, "result": result})
        return result
    kwargs = {}
    hints = typing.get_type_hints(spec.fn)
    for p in spec.params:
        if p["name"] in args and args[p["name"]] is not None:
            v = args[p["name"]]
            t = hints.get(p["name"], str)
            if t is int and isinstance(v, float):
                if v != v or v in (float("inf"), float("-inf")):  # NaN / infinity can never be a quantity
                    result = {"ok": False, "error": f"{p['name']} is not a valid number; ask the caller to say it again. Nothing was recorded."}
                    ctx.tool_calls.append({"name": name, "args": args, "result": result})
                    return result
                v = int(v)
            elif t is bool and isinstance(v, str):
                v = v.strip().lower() in ("true", "yes", "1")
            kwargs[p["name"]] = v
    from .. import guard as access

    guard = access.check_call(ctx, name, kwargs)  # role, ownership, ranges, cleaned free text: decided here, never by the model
    if guard is None and spec.write and kwargs.get("confirmed") and (
            ctx.require_evidence or (ctx.mode == "live" and name in access.STRICT_MANAGER_WRITES)):
        from .. import grounding

        guard = grounding.check_write(ctx, name, kwargs)  # a write needs the caller's own words and a clear yes (manager writes too, on live calls)
    elif guard is None and name in ("log_promise", "log_concession") and ctx.require_evidence:
        from .. import grounding

        guard = grounding.check_promise(ctx, kwargs)
    elif guard is None and name == "end_call" and ctx.require_evidence:
        from .. import grounding

        guard = grounding.check_end_call(ctx)
    try:
        result = guard if guard is not None else spec.fn(ctx, **kwargs)
    except GrowthDataNotLoaded as e:
        result = {"ok": False, "growth_data_loaded": False, "error": str(e)}
    except TypeError as e:
        result = {"ok": False, "error": f"Bad arguments: {e}"}
    except Exception as e:  # tool bug must not kill the call
        result = {"ok": False, "error": f"Tool failed: {e}"}
    if spec.write:
        readcache.clear()  # a write happened: no console read cached before it may feed the next decision
    if spec.write and result.get("ok") is False and not result.get("approval_required"):
        result.pop("ok_hint", None)
        result["nothing_recorded"] = True
        err = str(result.get("error") or "")
        if "Nothing was recorded" not in err:  # the model must not announce an action the tool refused
            result["error"] = (err + " " if err else "") + NOT_RECORDED
    undo = result.pop("_undo", None)
    title = result.pop("_title", None) or _default_title(name, kwargs)
    etype = result.pop("_event_type", None) or ("write" if undo else "tool")
    payload = {"args": kwargs, "result": result}
    log_event(ctx.call_id, ctx.agent, etype, title, payload, undo)  # the manager's timeline keeps the full result
    if etype in ("write", "approval") or spec.write:
        bus.publish({"type": "state_changed"})
    shown = access.scrub_result(ctx, result)  # the model on a vendor-facing call never sees the floor or the walk-away price
    ctx.tool_calls.append({"name": name, "args": kwargs, "result": shown})
    return shown


def _default_title(name: str, kwargs: dict) -> str:
    key = next((str(v) for k, v in kwargs.items() if k not in ("confirmed", "note") and v not in (None, "")), "")
    return f"{name} {key}".strip()


# ---------------- common tools ----------------


@tool()
def recall_memory(ctx: CallContext, counterparty_id: str) -> dict[str, Any]:
    """Recall what was discussed in earlier calls with this counterparty (recent entries and open commitments).

    Args:
        counterparty_id: Counterparty id such as DRV-07 or PAWPURE.
    """
    from .. import memory

    mem = memory.load(counterparty_id)
    return {"ok": True, "counterparty_id": counterparty_id, "entries": mem["entries"],
            "open_commitments": mem["open_commitments"]}  # fmt: skip


@tool()
def end_call(ctx: CallContext, summary_hint: str = "") -> dict[str, Any]:
    """End the call. Every call must finish with this: after the promises are restated and goodbye is said, call it in that same turn. Never leave a call open.

    Args:
        summary_hint: One short sentence on what was achieved.
    """
    ctx.ended = True
    ctx.end_summary = summary_hint
    out = {"ok": True, "message": "Call will end after your goodbye.",
           "closing_note": "Say one short goodbye sentence in the language the caller is speaking now (their last words), then stop. "
                                "Do not add new topics, offers or promises; nothing more can be recorded after the caller's goodbye."}
    if ctx.agent == "anchor" and ctx.require_evidence and not ctx.agreement_recorded:
        out["close_instruction"] = ("No agreement was recorded on this call. Close plainly with only this (in the caller's language): "
                                    "'Let me check with my manager and call you back today.' Do not recap any terms, do not promise anything else.")
    return out


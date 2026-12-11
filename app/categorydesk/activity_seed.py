"""Seed call history for the command center, so the dashboard is not empty after a reset.

Earlier-today and yesterday calls (2-3 per agent) with short transcripts, "Call started" / "Call ended" events (summary and
latency_ms list) and a few read-only tool events each, plus ONE pending approval created through the real path
(rules check -> create_approval). Counterparties come from the active pack's ids, so every pack works. No tasks, packages,
outbox rows or campaigns are seeded. Dates are relative to today so the data stays fresh.
"""

from __future__ import annotations

import os
from datetime import timedelta

from . import clock, config, db, rules
from .agents import AGENTS
from .packs import get_pack

# (agent, pack id role, minutes ago for "today" calls | None for yesterday, minutes long, hours ago when yesterday,
#  caller line, agent line, summary, tool names, latency ms)
CALLS: list[dict] = [
    {
        "agent": "anchor",
        "role": "new_cp",
        "ago": 150,
        "mins": 4,
        "tools": ["get_vendor_terms", "evaluate_offer"],
        "caller": "We can only do a slightly lower margin this quarter.",
        "agent_line": "Understood. Let me check where that sits against our limits.",
        "summary": "Discussed the new terms; the offer sits below the margin floor, so it went to the manager for approval.",
        "lat": [620, 710, 540, 880, 1010],
        "approval": True,
    },
    {
        "agent": "anchor",
        "role": "strong_cp",
        "ago": 95,
        "mins": 3,
        "tools": ["get_vendor_terms", "evaluate_offer"],
        "caller": "Can we extend payment to forty five days?",
        "agent_line": "Thirty days is our maximum, but I can offer a faster settlement in return for volume.",
        "summary": "Held credit at the 30 day maximum and traded a volume commitment instead.",
        "lat": [480, 530, 700, 610],
    },
    {
        "agent": "anchor",
        "role": "risk_cp",
        "yesterday_h": 26,
        "mins": 5,
        "tools": ["get_vendor_terms"],
        "caller": "The payment dispute is still bothering my team.",
        "agent_line": "I hear you. It is with the category manager and I will revert with a date.",
        "summary": "Acknowledged the open payment dispute and promised to revert with a date.",
        "lat": [760, 820, 1190, 940, 1380],
    },
    {
        "agent": "beacon",
        "role": "new_cp",
        "ago": 120,
        "mins": 4,
        "tools": ["get_application", "get_doc_checklist"],
        "caller": "Our remaining documents will be ready next week.",
        "agent_line": "Thank you. I will note the date and keep the application as conditional.",
        "summary": "Checked the onboarding documents and recorded a promised date for the missing ones.",
        "lat": [510, 590, 640, 720],
    },
    {
        "agent": "beacon",
        "role": "risk_cp",
        "yesterday_h": 29,
        "mins": 3,
        "tools": ["get_application"],
        "caller": "We have already sent everything, please check again.",
        "agent_line": "Our record shows all documents received. I will confirm with the manager.",
        "summary": "Confirmed every document is on file and said the approval recommendation goes to the manager.",
        "lat": [450, 560, 610],
    },
    {
        "agent": "harbor",
        "role": "driver_cp",
        "ago": 75,
        "mins": 2,
        "tools": ["get_po", "get_free_slots"],
        "caller": "I am about an hour away from the warehouse.",
        "agent_line": "Thank you. Your dock slot is held; please keep the vehicle number handy.",
        "summary": "Driver confirmed he is an hour out; the dock slot stays as planned.",
        "lat": [470, 520, 600, 560, 650],
    },
    {
        "agent": "harbor",
        "role": "warehouse_cp",
        "ago": 45,
        "mins": 3,
        "tools": ["get_po"],
        "caller": "Send me the quantity and slot in one message.",
        "agent_line": "Will do. I will share both together after this call.",
        "summary": "Agreed to send the warehouse the quantity and slot together before each inward.",
        "lat": [500, 540, 780, 690],
    },
    {
        "agent": "harbor",
        "role": "driver_cp",
        "yesterday_h": 31,
        "mins": 1,
        "tools": [],
        "caller": "",
        "agent_line": "Hello, this is a call about your delivery today.",
        "summary": "The driver did not stay on the line, so nothing was agreed.",
        "lat": [900, 1400],
    },
    {
        "agent": "compass",
        "role": "manager_cp",
        "ago": 170,
        "mins": 6,
        "tools": ["asset_inventory", "growth_plan"],
        "caller": "How is the ad inventory looking this month?",
        "agent_line": "Here is where inventory and the growth plan stand right now.",
        "summary": "Walked the manager through ad inventory and the current growth plan.",
        "lat": [830, 920, 1010, 760, 880, 1100],
    },
    {
        "agent": "compass",
        "role": "manager_cp",
        "yesterday_h": 28,
        "mins": 4,
        "tools": ["pick_brands_to_pitch"],
        "caller": "Which brands should we pitch first?",
        "agent_line": "I would start with the brand that has the strongest pitch score.",
        "summary": "Ranked the brands to pitch for ad slots.",
        "lat": [700, 650, 880, 720],
    },
]


def _ts(dt) -> str:
    return dt.isoformat(timespec="seconds")


def _start_time(c: dict, now, since_midnight: int):
    """Start of the call: minutes before now for today's calls, hours before now for yesterday's. When the day is only a few
    minutes old, today's calls move to yesterday so nothing is dated in the future."""
    if "yesterday_h" in c:
        return now - timedelta(hours=max(c["yesterday_h"], (since_midnight // 60) + 3))
    ago = c["ago"]
    if since_midnight - 5 < 20:
        return now - timedelta(hours=(since_midnight // 60) + 4 + ago // 60)
    return now - timedelta(minutes=min(ago, since_midnight - 5))


def populate(st) -> None:
    # DEMO_HISTORY=0 skips the call history (tests/conftest.py sets it: most tests expect an empty event log after reset).
    if os.environ.get("DEMO_HISTORY", "1").strip().lower() in ("0", "false", "no"):
        return
    now = clock.now()
    since_midnight = now.hour * 60 + now.minute
    pk = get_pack()
    ids = pk.ids
    mode = config.get_settings().mode
    cps = {c["id"]: c for c in st.find("counterparties")}
    approval_call: tuple[str, str] | None = None
    for i, c in enumerate(CALLS, 1):
        cp = cps.get(ids[c["role"]])
        if cp is None:
            continue
        name = AGENTS[c["agent"]]["name"]
        start = _start_time(c, now, since_midnight)
        end = start + timedelta(minutes=c["mins"])
        cid = f"CALL-ACT{i:02d}"
        transcript = [{"role": "agent", "text": c["agent_line"]}]
        if c["caller"]:
            transcript.insert(0, {"role": "caller", "text": c["caller"]})
            transcript.append({"role": "caller", "text": "Okay, thank you."})
            transcript.append({"role": "agent", "text": "Thank you. Goodbye."})
        st.put("calls", {"id": cid, "agent": c["agent"], "counterparty_id": cp["id"], "task_id": None, "mode": mode,
                         "started": _ts(start), "ended": _ts(end), "transcript": transcript})  # fmt: skip
        st.insert_event({"ts": _ts(start), "call_id": cid, "agent": c["agent"], "type": "call",
                         "title": f"Call started: {name} ↔ {cp['name']}", "payload": {"counterparty_id": cp["id"], "seeded": True}, "undo": None, "undone": 0})  # fmt: skip
        step = (c["mins"] * 60 - 20) // (len(c["tools"]) + 1)
        for j, tname in enumerate(c["tools"], 1):
            st.insert_event({"ts": _ts(start + timedelta(seconds=10 + step * j)), "call_id": cid, "agent": c["agent"], "type": "tool",
                             "title": f"{tname} {cp['id']}", "payload": {"args": {"counterparty_id": cp["id"]}, "result": {"ok": True}, "seeded": True},
                             "undo": None, "undone": 0})  # fmt: skip
        if c.get("approval"):
            approval_call = (cid, c["agent"])
        st.insert_event({"ts": _ts(end), "call_id": cid, "agent": c["agent"], "type": "call",
                         "title": f"Call ended: {name} ↔ {cp['name']}",
                         "payload": {"summary": c["summary"], "memory": None, "latency_ms": c["lat"], "seeded": True}, "undo": None, "undone": 0})  # fmt: skip
    if approval_call:
        _seed_pending_approval(st, ids, *approval_call, now)


def _seed_pending_approval(st, ids: dict, call_id: str, agent: str, now) -> None:
    """One agreement just under the margin floor, filed the way Anchor files it (rules check -> create_approval)."""
    from .session import make_ctx
    from .tools import anchor  # noqa: F401  (registers the "agreement" applier used when the manager approves)
    from .tools.common import create_approval

    vid = ids["new_vendor"]
    vendor = st.get("vendors", vid)
    if vendor is None:
        return
    neg = rules.playbook()["negotiation"]
    margin = neg["margin_floor_pct"] - 1.5
    credit, moq, promo = neg["max_credit_days"], 300, neg["promo_funding_target_pct"]
    ev = rules.evaluate_offer(margin, credit, moq, promo)
    if ev["ok"]:
        return
    args = {
        "vendor_id": vid,
        "margin_pct": margin,
        "credit_days": credit,
        "moq_units": moq,
        "promo_funding_pct": promo,
        "call_id": call_id,
    }
    ctx = make_ctx(agent, ids["new_cp"], call_id=call_id)
    chk = ev["violations"][0]
    ap = create_approval(ctx, "agreement", agent, {"args": args, "vendor": vendor["name"], "vendor_id": vid, "violations": ev["violations"]},
                         chk, f"Agreement with {vendor['name']}: {margin:g}% / {credit}d / MOQ {moq}")  # fmt: skip
    row = st.get("approvals", ap["id"])  # mark as sample history (payload is a JSON column, so no schema change)
    if row is not None:
        pl = row["payload"] if isinstance(row["payload"], dict) else db.jloads(row["payload"], {})
        st.put("approvals", {**row, "payload": {**pl, "seeded": True}})
    st.insert_event({"ts": _ts(now), "call_id": call_id, "agent": agent, "type": "approval",
                     "title": f"record_agreement {vendor['name']} {margin:g}% / {credit}d → approval needed",
                     "payload": {"args": args, "result": {"approval_id": ap["id"], "rule": chk["rule"]}, "seeded": True}, "undo": None, "undone": 0})  # fmt: skip

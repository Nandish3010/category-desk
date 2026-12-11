"""Relationship tools for the vendor-facing agents (Beacon, Anchor, Harbor) and, for briefs, Compass.

Note-taking tools (log_promise, mark_promise, log_vendor_insight, log_concession) change no business state and
need no spoken yes; they are undoable from the timeline. propose_leadership_meeting books something with the
vendor, so it needs the read-back and yes like every other write.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from .. import db, rules
from .. import relationships as rel
from ..session import CallContext
from ..store import get_store
from .common import refuse, tool


def _rs(ident: str) -> dict | None:
    return rel.resolve(ident)


def _vendor_id(ident: str) -> tuple[str | None, str | None]:
    r = _rs(ident)
    return (r["vendor_id"], r["cp"]["id"]) if r else (None, None)


def _same_vendor_or_none(ctx: CallContext, vendor_id: str | None) -> str | None:
    """Rule no_competitor_data: on a call with a vendor/brand contact, only that vendor's own data may be read."""
    cp = ctx.counterparty or {}
    if cp.get("kind") in ("vendor", "brand") and cp.get("org_id") and vendor_id and cp["org_id"] != vendor_id:
        return "Not allowed: that is another brand's data (rule no_competitor_data). Only this vendor's own data can be used on this call."
    return None


@tool()
def relationship_profile(ctx: CallContext, counterparty: str) -> dict[str, Any]:
    """Get the relationship profile for a counterparty: how to address them, language, best time, personal notes, health score with its drivers, open promises both ways, last interactions, insights exchanged and any planned leadership meeting.

    Args:
        counterparty: Counterparty id (PAWPURE), vendor id (V-PAW) or name.
    """
    r = _rs(counterparty)
    if not r:
        return {"ok": False, "error": f"No counterparty {counterparty}"}
    err = _same_vendor_or_none(ctx, r["vendor_id"])
    if err and r["cp"]["id"] != ctx.counterparty.get("id"):
        return {"ok": False, "error": err, "rule": "relationship.no_competitor_data"}
    p = rel.profile(r["cp"]["id"])
    return {"ok": True, **p, "_title": f"relationship_profile {r['cp']['name'].split(' (')[0]}"}


@tool()
def log_promise(ctx: CallContext, counterparty: str, direction: str, text: str, due: str = "") -> dict[str, Any]:
    """Log a promise made on this call, after restating it to the caller. direction is 'ours' (we promised them) or 'theirs' (they promised us).

    Args:
        counterparty: Counterparty id (PAWPURE, DRV-07) or name.
        direction: ours if WE promised, theirs if THEY promised.
        text: The promise in one short sentence.
        due: Due date as YYYY-MM-DD if one was agreed, else empty.
    """
    r = _rs(counterparty)
    if not r:
        return {"ok": False, "error": f"No counterparty {counterparty}"}
    if direction not in ("ours", "theirs"):
        return {"ok": False, "error": "direction must be ours or theirs"}
    pid = db.new_id("PRM")
    get_store().put("promises", {"id": pid, "counterparty_id": r["cp"]["id"], "direction": direction, "text": text,
                                 "due": due or None, "status": "open", "call_id": ctx.call_id, "ts": db.now()})  # fmt: skip
    return {"ok": True, "promise_id": pid, "direction": direction, "text": text, "due": due or None,
            "_undo": {"delete": [{"table": "promises", "key": {"id": pid}}]},
            "_title": f"log_promise ({direction}) {text[:60]}"}  # fmt: skip


@tool()
def mark_promise(ctx: CallContext, promise_id: str, status: str) -> dict[str, Any]:
    """Mark an earlier promise as kept or broken once the caller says what happened. Use the promise id from the relationship summary.

    Args:
        promise_id: Promise id such as PRM-AB12CD.
        status: kept or broken.
    """
    if status not in ("kept", "broken"):
        return {"ok": False, "error": "status must be kept or broken"}
    st = get_store()
    p = st.get("promises", promise_id.strip())
    if not p:
        return {"ok": False, "error": f"No promise {promise_id}"}
    snap = st.snapshot("promises", p["id"])
    st.update("promises", p["id"], {"status": status})
    return {"ok": True, "promise_id": p["id"], "status": status, "_undo": {"restore": [snap]},
            "_title": f"mark_promise {status}: {p['text'][:50]}"}  # fmt: skip


@tool()
def share_insight(ctx: CallContext, vendor: str) -> dict[str, Any]:
    """Pick one true, safe insight to share with this vendor on this call (their own numbers or an anonymised category trend). Python chooses it; share exactly its meaning, add nothing. Also says which kind of insight to ask for in return.

    Args:
        vendor: Vendor id (V-PAW), counterparty id (PAWPURE) or name.
    """
    vendor_id, _ = _vendor_id(vendor)
    if not vendor_id:
        return {"ok": False, "error": f"No vendor {vendor}"}
    err = _same_vendor_or_none(ctx, vendor_id)
    if err:
        return {"ok": False, "error": err, "rule": "relationship.no_competitor_data"}
    pick = rel.pick_insight(vendor_id)
    tag = rel.ask_back_tag(vendor_id)
    if not pick:
        return {"ok": True, "insight": None, "message": "Nothing new and safe to share right now.", "ask_back": rel.TAG_ASKS[tag], "ask_back_tag": tag}
    row = rel.log_insight(vendor_id, "shared", pick["tag"], pick["text"], pick["key"], ctx.call_id)
    return {"ok": True, "insight": pick["text"], "ask_back": rel.TAG_ASKS[tag], "ask_back_tag": tag,
            "_undo": {"delete": [{"table": "insights", "key": {"id": row["id"]}}]},
            "_title": f"share_insight {pick['text'][:70]}"}  # fmt: skip


@tool()
def log_vendor_insight(ctx: CallContext, vendor: str, tag: str, text: str) -> dict[str, Any]:
    """Save something useful the vendor told us (a launch, price change, supply problem, festive plan, competitor sighting or their own target). Tag it. Surfaces to Compass for growth plans.

    Args:
        vendor: Vendor id (V-PAW), counterparty id (PAWPURE) or name.
        tag: One of launch, pricing, supply_risk, festive, competition, target.
        text: What they said, in one factual sentence.
    """
    vendor_id, _ = _vendor_id(vendor)
    if not vendor_id:
        return {"ok": False, "error": f"No vendor {vendor}"}
    if tag not in rel.TAGS:
        return {"ok": False, "error": f"tag must be one of {', '.join(rel.TAGS)}"}
    row = rel.log_insight(vendor_id, "received", tag, text, "", ctx.call_id)
    return {"ok": True, "insight_id": row["id"], "tag": tag, "_undo": {"delete": [{"table": "insights", "key": {"id": row["id"]}}]},
            "_title": f"log_vendor_insight [{tag}] {text[:60]}"}  # fmt: skip


@tool()
def relationship_readiness(ctx: CallContext, vendor: str) -> dict[str, Any]:
    """Check whether this relationship is ready for a step up (leadership meeting) or needs one to repair it. Call this whenever a senior or leadership meeting comes up, before agreeing to anything. Python decides from the health score, growth, broken promises and disputes.

    Args:
        vendor: Vendor id, counterparty id or name.
    """
    vendor_id, _ = _vendor_id(vendor)
    if not vendor_id:
        return {"ok": False, "error": f"No vendor {vendor}"}
    err = _same_vendor_or_none(ctx, vendor_id)
    if err:
        return {"ok": False, "error": err, "rule": "relationship.no_competitor_data"}
    r = rel.readiness(vendor_id)
    r["_title"] = f"relationship_readiness {vendor}: {r.get('verdict')}"
    return r


@tool(write=True)
def propose_leadership_meeting(ctx: CallContext, vendor: str, purpose: str, slot: str, confirmed: bool = False) -> dict[str, Any]:
    """Book a leadership meeting between the vendor's founder or sales head and our category head, at a slot the vendor contact agreed. Call relationship_readiness first. Read the purpose and slot back and get a yes first. Never tell the caller a meeting is agreed unless this succeeded; if you cannot book it, say you will raise it with the category manager and log that as our promise.

    Args:
        vendor: Vendor id, counterparty id or name.
        purpose: Why the meeting, in one short sentence (for example: annual plan and exclusive launch).
        slot: The agreed day and time as spoken, for example 'Tuesday 16 Dec, 4 pm'.
        confirmed: True only after the vendor contact said a clear yes to the read-back.
    """
    if not confirmed:
        return refuse()
    vendor_id, cp_id = _vendor_id(vendor)
    if not vendor_id:
        return {"ok": False, "error": f"No vendor {vendor}"}
    st = get_store()
    existing = [m for m in st.find("meetings", {"vendor_id": vendor_id}) if m["status"] in ("scheduled", "proposed")]
    v = st.get("vendors", vendor_id)
    asked = next((m for m in existing if m["status"] == "proposed"), None)
    if asked and len(existing) == 1:
        # The category manager asked Compass for this meeting; the vendor contact has now agreed a time.
        tid = db.new_id("TSK")
        snap = st.snapshot("meetings", asked["id"])
        st.update("meetings", asked["id"], {"slot": slot, "status": "scheduled", "call_id": ctx.call_id})
        st.put("tasks", {"id": tid, "agent": "compass", "counterparty_id": "MGR-01",
                         "goal": f"Prepare for leadership meeting with {v['name'] if v else vendor_id} ({slot}): {asked['purpose']}. Brief: meeting_brief.",
                         "status": "open", "created_by": ctx.agent, "ts": db.now()})  # fmt: skip
        return {"ok": True, "meeting_id": asked["id"], "vendor": v["name"] if v else vendor_id, "slot": slot, "purpose": asked["purpose"],
                "agreed_requested_meeting": True,
                "_undo": {"restore": [snap], "delete": [{"table": "tasks", "key": {"id": tid}}]},
                "_title": f"propose_leadership_meeting {v['name'] if v else vendor_id}: agreed {slot}"}  # fmt: skip
    if existing:
        return {"ok": False, "error": f"A leadership meeting is already planned: {existing[0]['slot']}.", "meeting_id": existing[0]["id"]}
    if (ctx.counterparty or {}).get("kind") in ("vendor", "brand") :
        r = rel.readiness(vendor_id)  # decided in Python: a caller cannot talk the agent into booking a senior's time
        if not (r.get("ok") and r.get("propose_meeting")):
            return {"ok": False, "not_ready": True,
                    "error": "A leadership meeting is not warranted for this relationship right now (the relationship check says so). Do not book it and do not promise it: "
                             "say you will raise it with the category manager and log that as our promise. Nothing was recorded."}
    mid, tid = db.new_id("MTG"), db.new_id("TSK")
    st.put("meetings", {"id": mid, "vendor_id": vendor_id, "purpose": purpose, "slot": slot, "status": "scheduled",
                        "call_id": ctx.call_id, "brief": None, "ts": db.now()})  # fmt: skip
    st.put("tasks", {"id": tid, "agent": "compass", "counterparty_id": "MGR-01",
                     "goal": f"Prepare for leadership meeting with {v['name'] if v else vendor_id} ({slot}): {purpose}. Brief: meeting_brief.",
                     "status": "open", "created_by": ctx.agent, "ts": db.now()})  # fmt: skip
    return {"ok": True, "meeting_id": mid, "vendor": v["name"] if v else vendor_id, "slot": slot, "purpose": purpose,
            "_undo": {"delete": [{"table": "meetings", "key": {"id": mid}}, {"table": "tasks", "key": {"id": tid}}]},
            "_title": f"propose_leadership_meeting {v['name'] if v else vendor_id}: {slot}"}  # fmt: skip


@tool()
def meeting_brief(ctx: CallContext, vendor: str) -> dict[str, Any]:
    """Prepare the brief for a leadership meeting with a vendor: business with us, what they told us, asks both ways, and how to impress them (3 numbers, joint growth proposal, recognition, pitfalls), and presentation prep (slide-by-slide outline with the numbers for each slide, the story to tell, likely questions with answers, and the ask to close on). Numbers come from Python; the text is written by the text model. Takes a few seconds; for the category manager, not for use during a vendor call.

    Args:
        vendor: Vendor id, counterparty id or name.
    """
    vendor_id, _ = _vendor_id(vendor)
    if not vendor_id:
        return {"ok": False, "error": f"No vendor {vendor}"}
    err = _same_vendor_or_none(ctx, vendor_id)
    if err:
        return {"ok": False, "error": err, "rule": "relationship.no_competitor_data"}
    out = rel.get_brief(vendor_id)
    b = out["brief"]
    return {"ok": True, "vendor": out["facts"]["vendor"]["name"], "headline": b.get("headline"), "how_to_impress": b.get("how_to_impress"),
            "our_asks": b.get("our_asks"), "their_asks": b.get("their_asks"), "meeting": (out["meeting"] or {}).get("slot"),
            "presentation": b.get("presentation"), "_title": f"meeting_brief {out['facts']['vendor']['name']}"}  # fmt: skip


@tool()
def suggest_meeting_slots(ctx: CallContext, vendor: str, when: str = "") -> dict[str, Any]:
    """For the category manager: check whether the relationship is ready for a leadership meeting and propose up to three slots that suit the vendor's contact (their best time to call). Say plainly if it is not ready. Offer the slots, then read one back before request_leadership_meeting.

    Args:
        vendor: Vendor id, counterparty id or name (for example PawPure).
        when: What the manager said about timing, for example 'next week' or 'Tuesday'; empty for the next few days.
    """
    vendor_id, cp_id = _vendor_id(vendor)
    if not vendor_id:
        return {"ok": False, "error": f"No vendor {vendor}"}
    r = rel.readiness(vendor_id)
    v = get_store().get("vendors", vendor_id)
    pending = rel.pending_meeting(vendor_id)
    return {"ok": True, "vendor": v["name"] if v else vendor_id, "readiness": r.get("verdict"), "health_score": r.get("health_score"),
            "reasons": r.get("reasons"), "existing_meeting": r.get("existing_meeting"), "waiting_for_vendor": bool(pending),
            "slots": rel.suggest_slots(vendor_id, when), "vendor_agent": rel.vendor_agent_for(vendor_id),
            "note": "Readiness is advice: the manager can still go ahead when it is not_yet.",
            "_title": f"suggest_meeting_slots {v['name'] if v else vendor_id}: {r.get('verdict')}"}  # fmt: skip


@tool(write=True)
def request_leadership_meeting(ctx: CallContext, vendor: str, purpose: str, slots: str, confirmed: bool = False) -> dict[str, Any]:
    """For the category manager: set up a leadership meeting between the vendor's founder or sales head and our category head. Creates the meeting (waiting for the vendor) and a task for Anchor or Beacon to agree the time with the vendor contact. Read the vendor, purpose and slot back and get a yes first.

    Args:
        vendor: Vendor id, counterparty id or name.
        purpose: Why the meeting, in one short sentence (for example: annual plan and exclusive launch).
        slots: The slot the manager chose, optionally followed by alternatives, separated by semicolons (for example 'Tuesday 16 Dec, 4 pm; Wednesday 17 Dec, 4 pm').
        confirmed: True only after the manager said a clear yes to the read-back.
    """
    if not confirmed:
        return refuse()
    vendor_id, cp_id = _vendor_id(vendor)
    if not vendor_id or not cp_id:
        return {"ok": False, "error": f"No vendor {vendor}"}
    options = [x.strip() for x in slots.split(";") if x.strip()]
    if not options:
        return {"ok": False, "error": "Give at least one slot."}
    st = get_store()
    existing = [m for m in st.find("meetings", {"vendor_id": vendor_id}) if m["status"] in ("scheduled", "proposed")]
    if existing:
        return {"ok": False, "error": f"A leadership meeting is already planned: {existing[0]['slot']}.", "meeting_id": existing[0]["id"]}
    v = st.get("vendors", vendor_id)
    name = v["name"] if v else vendor_id
    agent = rel.vendor_agent_for(vendor_id)
    mid, tid = db.new_id("MTG"), db.new_id("TSK")
    st.put("meetings", {"id": mid, "vendor_id": vendor_id, "purpose": purpose, "slot": options[0], "status": "proposed",
                        "call_id": ctx.call_id, "brief": None, "ts": db.now()})  # fmt: skip
    goal = (f"Agree a time for a leadership meeting between {name}'s founder or sales head and our category head. Purpose: {purpose}. "
            f"Our proposed slot: {options[0]}" + (f"; alternatives: {'; '.join(options[1:])}" if len(options) > 1 else "")
            + ". Offer the slots, let them pick or counter, read the agreed day and time back, and after a yes call propose_leadership_meeting with that slot.")  # fmt: skip
    st.put("tasks", {"id": tid, "agent": agent, "counterparty_id": cp_id, "goal": goal, "status": "open", "created_by": ctx.agent, "ts": db.now()})
    return {"ok": True, "meeting_id": mid, "task_id": tid, "vendor": name, "status": "proposed", "slot": options[0], "alternatives": options[1:],
            "purpose": purpose, "vendor_agent": agent, "message": f"{agent.title()} will agree the time with {name}.",
            "_undo": {"delete": [{"table": "meetings", "key": {"id": mid}}, {"table": "tasks", "key": {"id": tid}}]},
            "_title": f"request_leadership_meeting {name}: {options[0]} via {agent}"}  # fmt: skip


# ---------------- Anchor: win-win ----------------


@tool()
def get_trade_levers(ctx: CallContext, vendor: str, margin_pct: float) -> dict[str, Any]:
    """Win-win negotiation: given the margin the vendor is offering, list the non-price value we can trade for the margin gap (faster payment, homepage slot, launch support, bigger PO). Python sizes the package; offer these before you push on price.

    Args:
        vendor: Vendor id or name.
        margin_pct: The margin percentage the vendor is currently offering.
    """
    from .anchor import _vendor

    v = _vendor(vendor)
    if not v:
        return {"ok": False, "error": f"No vendor {vendor}"}
    err = _same_vendor_or_none(ctx, v["id"])
    if err:
        return {"ok": False, "error": err, "rule": "relationship.no_competitor_data"}
    neg = rules.playbook()["negotiation"]
    gap = round(max(0.0, neg["margin_target_pct"] - margin_pct), 2)
    terms = get_store().get("terms", v["id"]) or {}
    credit = terms.get("credit_days", neg["max_credit_days"])
    package, covered = [], 0.0
    for lv in rules.playbook()["win_win"]["levers"]:
        if covered >= gap:  # gap 0: target already met, nothing to trade for
            break
        give = lv["give"].format(pay_days=lv.get("pay_days", ""), credit_days=min(credit, neg["max_credit_days"]))
        package.append({"lever": lv["name"], "we_give": give, "worth_margin_pts": lv["worth_margin_pts"]})
        covered += lv["worth_margin_pts"]
    return {"ok": True, "vendor_id": v["id"], "margin_offered_pct": margin_pct, "margin_target_pct": neg["margin_target_pct"],
            "margin_floor_pct": neg["margin_floor_pct"], "gap_pts": gap, "package": package, "covers_pts": round(covered, 1),
            "guidance": "Trade value for margin one lever at a time, ask for margin in return, thank them for every yes. "
                        "Never go below the floor and never burn the relationship to win a point.",  # fmt: skip
            "_title": f"get_trade_levers {v['name']} gap {gap}pts"}  # fmt: skip


@tool()
def log_concession(ctx: CallContext, vendor: str, direction: str, what: str) -> dict[str, Any]:
    """Log a concession in the negotiation. direction is 'given' (we gave something) or 'received' (the vendor gave something).

    Args:
        vendor: Vendor id, counterparty id or name.
        direction: given or received.
        what: What was conceded, in one short sentence (for example: homepage slot for one week).
    """
    r = _rs(vendor)
    contact = rel.vendor_contact(r["vendor_id"]) if r and r["vendor_id"] else (r["cp"] if r else None)
    if not r or not contact:
        return {"ok": False, "error": f"No vendor {vendor}"}
    if direction not in ("given", "received"):
        return {"ok": False, "error": "direction must be given or received"}
    eid = db.new_id("REL")
    get_store().put("rel_events", {"id": eid, "counterparty_id": contact["id"], "ts": db.now(), "kind": "concession",
                                   "data": {"direction": direction, "what": what, "call_id": ctx.call_id,
                                            "date": date.today().isoformat()}})  # fmt: skip
    return {"ok": True, "concession_id": eid, "direction": direction, "what": what,
            "_undo": {"delete": [{"table": "rel_events", "key": {"id": eid}}]},
            "_title": f"log_concession ({direction}) {what[:60]}"}  # fmt: skip

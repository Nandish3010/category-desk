"""Call-start context: everything the agent would otherwise fetch with lookup tools on its first turns.

Putting the PO, the free slots, the terms and the relationship summary into the system instruction removes
the get_po / get_free_slots / get_vendor_terms / relationship_profile round trips (about 4 of the ~6 tool calls
per call in the telephony report). Blocking store reads: call build() via asyncio.to_thread.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from . import performance, rules, untrusted
from . import relationships as rel
from .store import get_store

MAX_FREE = 6


def active_po(cp: dict, task_goal: str = "") -> dict | None:
    """The PO this counterparty's call is about: named in the task, else their open PO, else the next one due."""
    st = get_store()
    m = re.search(r"PO-\d+", task_goal or "")
    if m:
        po = st.get("purchase_orders", m.group(0))
        if po:
            return po
    kind = cp.get("kind")
    if kind == "driver":
        where: dict[str, Any] = {"driver_id": cp["id"]}
    elif kind in ("vendor", "brand"):
        where = {"vendor_id": cp.get("org_id")}
    else:
        where = {}
    pos = [p for p in st.find("purchase_orders", where or None, order_by="eta") if p["status"] not in ("grn_done", "draft")]  # a draft PO is only picked when the task names it
    return pos[0] if pos else None


def po_context(cp: dict, task_goal: str = "") -> str:
    po = active_po(cp, task_goal)
    st = get_store()
    if not po:
        return "No open purchase order found for this counterparty."
    slot = st.get("dock_slots", po["slot_id"]) if po["slot_id"] else None
    vendor = st.get("vendors", po["vendor_id"])
    day = slot["date"] if slot else (date.today() + timedelta(days=1)).isoformat()
    free = st.find("dock_slots", {"date": day, "po_id": None}, order_by="start")[:MAX_FREE]
    tol = rules.playbook()["inward"]["short_shipment_tolerance_pct"]
    lines = [
        "The call is about this purchase order. You already know it: NEVER ask for the PO number; refer to it naturally "
        "(the items and the slot time). Do not call get_po or get_free_slots unless something changed during the call.",
        f"- PO {po['id']} from {untrusted.clean(vendor['name'] if vendor else po['vendor_id'], 80)}: {untrusted.clean(po['items'], 160)}; {po['qty_ordered']} cartons ordered, "
        f"{po['qty_dispatched']} dispatched so far, status {po['status']}; vehicle {untrusted.clean(po['vehicle_no'] or 'unknown', 24)}; ETA {untrusted.clean(po['eta'], 32)}.",
        f"- Booked dock slot: {slot['start']}-{slot['end']} on {slot['date']} (slot id {slot['id']})." if slot else "- No dock slot booked yet.",
        "- Free dock slots on that day (offer ONLY these, by their TIME; ids are for the tool only): "
        + (", ".join(f"{s['start']} (id {s['id']})" for s in free) or "none") + ".",
        "Slot talk: 'X ke baad' / 'after X' means they will arrive at or after X, so offer the nearest free slot starting at or "
        "after X (a free slot at exactly X counts); if 11:30 is in the list above it IS available, never say it is not. Offer the "
        "choices by time ('11:30 ya 2 baje'), read the chosen time back ('11:30 wala slot de dun?'), and only after their yes call "
        "reschedule_slot with that slot's id.",
        f"Quantity: if the cartons on the truck or received are FEWER than {po['qty_ordered']} ordered, you MUST use flag_short_shipment "
        f"(never update_dispatch); shortfalls above {tol}% go to the manager for approval automatically.",
        "Order of work: ETA and slot first, then quantity, then ONE notify_warehouse call with the final slot and quantity, then goodbye.",
    ]
    return "\n".join(lines)


def anchor_context(cp: dict) -> str:
    st = get_store()
    vid = cp.get("org_id")
    terms = st.get("terms", vid) if vid else None
    if not terms:
        return ""
    offers = st.find("offers", {"vendor_id": vid}, order_by="ts", desc=True, limit=3)
    neg = rules.playbook()["negotiation"]
    gap = round(max(0.0, neg["margin_target_pct"] - terms["margin_pct"]), 1)
    levers = "; ".join(f"{lv['name']}: {lv['give'].format(pay_days=lv.get('pay_days', ''), credit_days=min(terms['credit_days'], neg['max_credit_days']))}"
                       for lv in rules.playbook()["win_win"]["levers"])  # fmt: skip
    lines = [
        "Negotiation facts (current, from the database; do not call get_vendor_terms or get_targets just to read these):",
        f"- Current terms: {terms['margin_pct']}% margin, {terms['credit_days']} credit days, MOQ {terms['moq_units']}, promo funding "
        f"{terms['promo_funding_pct']}% (status {terms['status']}).",
        "- Latest offers: " + "; ".join(f"{o['by']}: {o['margin_pct']}% / {o['credit_days']}d / MOQ {o['moq_units']} / promo {o['promo_funding_pct']}%" for o in offers),
        f"- Playbook: margin target {neg['margin_target_pct']}%, max credit {neg['max_credit_days']} days, MOQ ceiling "
        f"{neg['moq_ceiling_units']}, promo funding target {neg['promo_funding_target_pct']}%. Gap to target margin: {gap} points. "
        "The lowest margin we can accept is deliberately NOT given to you: the tools decide it (evaluate_offer, record_agreement) and you can neither state nor guess it.",
        f"- Your opening ask: margin {neg['margin_target_pct']}% with the payment days as they are today. Put THAT on the table first (not the current terms), after a short warm-up and once they are ready to talk.",
        "How to negotiate: open at our margin target and at the current credit days, and do not volunteer any of the following. Trade ONLY when they push, "
        "one small item at a time, and always ask for margin in return: " + levers + ". Never say the target or these numbers as 'playbook'; "
        "say 'our policy allows up to' only for the payment days. Run evaluate_offer on every number they put on the table and follow its next_move "
        "(never accept their first counter). Log what each side gives with log_concession; use get_trade_levers only when you must give something. "
        "Never burn the relationship to win a point; thank them for each yes. The closing recap comes only from the recorded agreement.",
    ]
    return "\n".join(lines)


def beacon_context(cp: dict) -> str:
    from .tools import beacon

    st = get_store()
    app = None
    for a in st.find("brand_applications"):
        if a["brand"].lower() in cp["name"].lower() or a["id"] == cp.get("id"):
            app = beacon._app(a["id"])
            break
    if not app:
        return ""
    need = rules.mandatory_docs(app["category"])
    states = {d: rules.doc_state(app["docs"].get(d)) for d in need}
    out = ("Application (current; do not call get_application / get_doc_checklist just to read this):\n"
           f"- {app['brand']} ({app['category']}), status {app['status']}. Mandatory documents: "
           + ", ".join(f"{d.replace('_', ' ')}={s}" for d, s in states.items()) + ".")  # fmt: skip
    v = next((x for x in st.find("vendors") if x["name"].lower() == app["brand"].lower()), None)
    dsp = beacon.dispute_context(v["id"]) if v else ""
    return out + ("\n" + dsp if dsp else "")


def relationship_context(agent_id: str, cp: dict, call_id: str | None) -> str:
    """Relationship summary + the one insight to share and what to ask back + leadership readiness hint."""
    if cp.get("kind") == "manager":
        return ""
    st = get_store()
    parts = [untrusted.block("relationship record", rel.summary_text(cp["id"], st))]
    vendor_facing = cp.get("kind") in ("vendor", "brand") and cp.get("org_id")
    if vendor_facing:
        vid = cp["org_id"]
        pick = rel.pick_insight(vid, ops=st)
        tag = rel.ask_back_tag(vid, st)
        sc = performance.vendor_scorecard(vid, st) if agent_id == "harbor" else {}
        if sc.get("has_history") and not all(sc["meets_targets"].values()):
            pick = None  # below target: talk about delivery performance (above) instead of swapping insights
            parts.append("This vendor is below our delivery targets: after the order business, discuss their delivery performance as described above (one number, the cause, "
                         "one corrective action with a date). Do NOT do the insight exchange on this call, and do not share any insight.")
        if pick:
            parts.append(f"Insight to share this call (checked true and safe; share only this, in your own words, once, at a natural moment): {untrusted.clean(pick['text'], 300)} "
                         "The moment you share it, call share_insight(vendor) once: that records it as shared.")
        parts.append(f"Then ask them for one insight back, naturally: {rel.TAG_ASKS[tag]}. When they answer, save it with log_vendor_insight (tag {tag}).")
        r = rel.readiness(vid, st)
        if r.get("ok") and r["propose_meeting"] and r["verdict"] == "ready":
            parts.append("Leadership meeting: this relationship is READY for a step up (" + " ".join(r["reasons"]) + ") If it fits naturally late in the call, "
                         "you may suggest a STRATEGIC meeting (a joint plan, exclusive launch or annual review). Call relationship_readiness first, get a day "
                         "and time, read it back, and only after their yes call propose_leadership_meeting.")  # fmt: skip
        else:
            parts.append("Leadership meeting: do not suggest one. Routine issues (payments, damaged goods, late documents, slots) you solve yourself "
                         "or log as a promise with a date. Only if the caller asks for a senior meeting, call relationship_readiness first.")
    return "\n".join(p for p in parts if p)


def _supply_po_text(cp: dict, goal: str) -> str:
    """Round 4: when the call is about a replenishment PO (a draft or submitted one from stock planning), add the confirmation instructions."""
    from . import supply_context

    po = active_po(cp, goal)
    return supply_context.harbor_po_context(po) if po else ""


def build(agent_id: str, cp: dict, task: dict | None, call_id: str | None = None) -> str:
    """Compact context block appended to the system instruction (blocking; run in a thread)."""
    goal = (task or {}).get("goal", "")
    sections = []
    if agent_id == "harbor":
        sections.append(_supply_po_text(cp, goal) or po_context(cp, goal))  # a replenishment PO call has its own instructions
        if cp.get("kind") in ("vendor", "brand") and cp.get("org_id"):
            sections.append(performance.context_text(cp["org_id"], get_store()))
    elif agent_id == "anchor":
        sections.append(anchor_context(cp))
        perf = performance.context_text(cp.get("org_id") or "", get_store()) if cp.get("org_id") else ""
        if perf:
            sections.append(perf + "\nUse these only as leverage when it fits (for example asking for margin back for the shortfalls); never as a threat, and never volunteer them before they push on terms.")
    elif agent_id == "beacon":
        sections.append(beacon_context(cp))
    elif agent_id == "compass" and cp.get("kind") in ("vendor", "brand"):
        sections.append(performance.context_text(cp.get("org_id") or "", get_store()) or "No delivery history is available for this vendor.")
        sections.append(rel.summary_text(cp["id"], get_store()))
    elif agent_id == "compass":
        from .growth import context as growth_context

        sections.append(growth_context.context_for(cp, task))
        if cp.get("kind") == "manager":
            from . import supply_context

            sections.append(supply_context.compass_context())  # Round 4: stock-outs and prices
    if agent_id in ("beacon", "anchor", "harbor"):
        sections.append(relationship_context(agent_id, cp, call_id))
    return "\n\n".join(s for s in sections if s)

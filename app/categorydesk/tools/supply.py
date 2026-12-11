"""Replenishment tools (Round 4): stock-out risks, draft and submit purchase orders, vendor confirmation of a draft PO.

Python computes every number (replenishment.py). Reads: get_stockout_risks, preview_po. Writes (read-back + confirmed): draft_po, submit_po
(a PO above the value limit or off the forecast goes to the manager's approvals), confirm_po_with_vendor (Harbor: logs only what the
vendor said). A draft PO is a purchase_orders row with status "draft" plus a supply_pos row with its SKU lines.
"""

from __future__ import annotations

import re
import time
from datetime import date, timedelta
from typing import Any

from .. import db, pricing, replenishment, rules
from ..growth.calc import inr
from ..session import CallContext
from ..store import Ops, Txn, get_store
from .common import approval_result, create_approval, refuse, register_applier, tool

NO_DATA = {"ok": False, "supply_data_loaded": False,
           "error": "Replenishment data is not loaded for this category pack, so stock-out risks and purchase orders are not available. "
                    "Say so plainly; do not invent stock figures."}  # fmt: skip


# ---------------- helpers ----------------


def _norm(x: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (x or "").lower()).strip()


def resolve_sku(ops: Ops, text: str) -> dict | None:
    """A SKU by id, or by a unique part of its name."""
    t = (text or "").strip()
    row = ops.get("supply_skus", t.upper())
    if row:
        return row
    hits = [s for s in ops.find("supply_skus", order_by="id") if _norm(t) and _norm(t) in _norm(s["name"])]
    return hits[0] if len(hits) == 1 else None


def resolve_vendor(ops: Ops, text: str) -> dict | None:
    t = (text or "").strip()
    row = ops.get("vendors", t.upper())
    if row:
        return row
    hits = [v for v in ops.find("vendors") if _norm(t) and (_norm(t) in _norm(v["name"]) or _norm(v["name"]).startswith(_norm(t).split(" ")[0]))]
    return hits[0] if len(hits) == 1 else None


def _harbor_task(ops: Ops, po_id: str, vendor_id: str) -> dict[str, Any] | None:
    """The ready-made create_task arguments for Harbor to confirm a PO with its vendor (never guess the counterparty id)."""
    cp = pricing.vendor_contact(ops, vendor_id)
    return {"agent": "harbor", "counterparty_id": cp, "goal": f"Confirm {po_id}: ask the vendor how many cartons they will send and the dispatch date, "
            "and log what they say."} if cp else None  # fmt: skip


def _brief(r: dict, contact: str | None = None) -> dict[str, Any]:
    return {"vendor_counterparty_id": contact, **{
        "sku_id": r["sku_id"], "name": r["name"], "vendor": r["vendor"], "severity": r["severity"], "on_hand_units": r["on_hand_units"],
        "inbound_units": r["inbound_units"], "inbound_po": [i["po_id"] for i in r["inbound"]], "avg_daily_units": r["avg_daily_units"],
        "trend_pct_per_week": r["trend_pct_per_week"], "stockout_in_days": r["stockout_in_days"], "stockout_date": r["stockout_date"],
        "lead_time_days": r["lead_time_days"], "reorder_point_units": r["reorder_point_units"], "reorder_needed": r["reorder_needed"],
        "suggested_units": r["suggested_units"], "suggested_cartons": r["suggested_cartons"], "case_pack": r["case_pack"],
        "vendor_moq_units": r["vendor_moq_units"], "suggested_order_value_text": inr(r["suggested_order_value_inr"]),
        "sales_at_risk_text": inr(r["sales_at_risk_inr"]), "draft_po": r["draft_po"], "why": r["why"],
    }}  # fmt: skip


def _has_data(ops: Ops | None = None) -> bool:
    """Is replenishment data loaded? Read outside any transaction. A momentarily empty table while the pack HAS supply data means a
    reset is re-seeding (here or on another instance): wait for the local reset to finish and re-read a few times before saying no."""
    from .. import seed
    from ..packs import get_pack

    st = get_store()
    for attempt in range(4):
        if st.find("supply_skus", limit=1):
            return True
        if not get_pack().supply:
            return False  # this category pack has no replenishment data at all
        with seed.RESET_LOCK:  # blocks while a reset on this instance is running
            pass
        if attempt < 3:
            time.sleep(0.25)
    return False


def _next_po_id(ops: Ops) -> str:
    nums = [int(m.group(1)) for p in ops.find("purchase_orders") if (m := re.fullmatch(r"PO-(\d+)", p["id"]))]
    return f"PO-{max(nums + [2041]) + 1}"


def _items_text(lines: list[dict]) -> str:
    if len(lines) == 1:
        return f"{lines[0]['name']} ({lines[0]['units']} units)"
    return f"{len(lines)} items: " + "; ".join(f"{ln['name']} ({ln['units']} units)" for ln in lines)


def _plan(ops: Ops, target: str, qty_units: int) -> dict[str, Any]:
    """Resolve target (SKU or vendor) and build the PO lines. {"ok": False, ...} on a problem."""
    rows = {r["sku_id"]: r for r in replenishment.assess_all(ops)}
    sku = resolve_sku(ops, target)
    vendor = None
    if sku:
        picked = [rows[sku["id"]]]
        vendor = ops.get("vendors", sku["vendor_id"])
    else:
        vendor = resolve_vendor(ops, target)
        if not vendor:
            return {"ok": False, "error": f"No SKU or vendor matches '{target}'."}
        if qty_units:
            return {"ok": False, "error": "A quantity applies to one SKU. Name the SKU, or leave the quantity out to use the suggested quantities."}
        picked = [r for r in rows.values() if r["vendor_id"] == vendor["id"] and r["suggested_units"] > 0]
        if not picked:
            return {"ok": False, "error": f"Nothing to reorder from {vendor['name']}: every SKU is above its reorder point."}
    if sku and not qty_units and not picked[0]["suggested_units"]:
        return {"ok": False, "error": f"No order is suggested for {sku['name']}: stock plus orders on the way ({picked[0]['position_units']} units) is above "
                                      f"its reorder point ({picked[0]['reorder_point_units']}). Give a quantity to draft one anyway."}  # fmt: skip
    facts = replenishment._vendor_facts(ops, vendor["id"])
    built = replenishment.build_lines(picked, facts, qty_units or None)
    if not built["lines"]:
        return {"ok": False, "error": "Nothing to order."}
    if qty_units:
        for ln in built["lines"]:  # a manager-chosen quantity is judged against the suggested one (nothing suggested: any quantity is off-forecast)
            base = rows[ln["sku_id"]]["suggested_units"]
            ln["suggested_units"] = max(base, replenishment.round_up(facts["moq_units"], ln["case_pack"])) if base else 0
    return {"ok": True, "vendor": vendor, "facts": facts, "built": built, "rows": rows}


def _preview(plan: dict[str, Any]) -> dict[str, Any]:
    b = plan["built"]
    checks = replenishment.po_checks({"lines": b["lines"], "value_inr": b["value_inr"]})
    fails = [x["message"] for x in (checks["value"], checks["forecast"]) if not x["ok"]]
    return {
        "vendor": plan["vendor"]["name"], "vendor_id": plan["vendor"]["id"],
        "lines": [{"sku_id": ln["sku_id"], "name": ln["name"], "units": ln["units"], "cartons": ln["cartons"], "case_pack": ln["case_pack"],
                   "suggested_units": ln["suggested_units"], "line_value_text": inr(ln["line_value_inr"])} for ln in b["lines"]],  # fmt: skip
        "total_units": b["total_units"], "total_cartons": b["cartons"], "value_inr": b["value_inr"], "value_text": inr(b["value_inr"]),
        "lead_time_days": plan["facts"]["lead_time_days"], "vendor_moq_units": plan["facts"]["moq_units"], "moq_note": b["moq_note"],
        "will_need_manager_ok_on_submit": not checks["ok"], "why_manager_ok": fails,
        "off_forecast_lines": checks["off_forecast_lines"],
    }  # fmt: skip


# ---------------- reads ----------------


@tool()
def get_stockout_risks(ctx: CallContext, within_days: int = 7, vendor: str = "") -> dict[str, Any]:
    """Which SKUs are about to run out? Ranked stock-out risk list with days of cover, stock-out date, reorder point, suggested order quantity (case-pack rounded) and its value, counting stock already on order. Use for 'what is going out of stock this week?'.

    Args:
        within_days: Look-ahead window in days; 7 means this week.
        vendor: Optional vendor id or name to look at one vendor only.
    """
    ops = get_store()
    if not _has_data(ops):
        return NO_DATA
    v = None
    if vendor:
        v = resolve_vendor(ops, vendor)
        if not v:
            return {"ok": False, "error": f"No vendor matches '{vendor}'."}
    r = replenishment.risks(int(within_days), v["id"] if v else "", ops)
    contacts = {x["vendor_id"]: pricing.vendor_contact(ops, x["vendor_id"]) for x in r["stocks_out_in_window"] + r["reorder_soon"]}
    return {"ok": True, "within_days": r["within_days"], "stocks_out_in_window": [_brief(x, contacts[x["vendor_id"]]) for x in r["stocks_out_in_window"][:8]],
            "reorder_soon": [_brief(x, contacts[x["vendor_id"]]) for x in r["reorder_soon"][:6]], "counts": r["counts"], "method": r["method"],
            "_title": f"get_stockout_risks {within_days}d {v['name'] if v else ''}".strip()}  # fmt: skip


@tool()
def preview_po(ctx: CallContext, target: str, qty_units: int = 0) -> dict[str, Any]:
    """Preview a purchase order WITHOUT saving it: lines in units and cartons, total value, MOQ top-up, and whether it will need the manager's OK on submit. Use it to read the order back before draft_po.

    Args:
        target: A SKU id or name for one SKU, or a vendor id or name to order everything that is at its reorder point from that vendor.
        qty_units: Optional units for a single SKU (rounded up to the case pack); 0 uses the suggested quantity.
    """
    ops = get_store()
    if not _has_data(ops):
        return NO_DATA
    plan = _plan(ops, target, int(qty_units))
    if not plan["ok"]:
        return plan
    return {"ok": True, **_preview(plan), "vendor_counterparty_id": pricing.vendor_contact(ops, plan["vendor"]["id"]), "_title": f"preview_po {target} {qty_units or ''}".strip()}


# ---------------- writes ----------------


@tool(write=True)
def draft_po(ctx: CallContext, target: str, qty_units: int = 0, confirmed: bool = False) -> dict[str, Any]:
    """Create a DRAFT purchase order (nothing is sent to the vendor yet). Preview it, read the vendor, items, units or cartons and value back to the manager and get a clear yes first.

    Args:
        target: A SKU id or name for one SKU, or a vendor id or name to order everything at its reorder point from that vendor.
        qty_units: Optional units for a single SKU (rounded up to the case pack); 0 uses the suggested quantity.
        confirmed: True only after the manager said a clear yes to the read-back.
    """
    if not confirmed:
        return refuse()
    ops = get_store()
    if not _has_data(ops):
        return NO_DATA
    plan = _plan(ops, target, int(qty_units))
    if not plan["ok"]:
        return plan
    b, v, facts = plan["built"], plan["vendor"], plan["facts"]
    pv = _preview(plan)

    def run(t: Txn) -> dict[str, Any]:
        po_id = _next_po_id(t)
        eta = (replenishment.today() + timedelta(days=facts["lead_time_days"])).isoformat() + "T10:00"
        t.put("purchase_orders", {"id": po_id, "vendor_id": v["id"], "items": _items_text(b["lines"]), "qty_ordered": b["cartons"], "qty_dispatched": 0,
                                  "qty_received": 0, "status": "draft", "slot_id": None, "vehicle_no": None, "driver_id": None, "eta": eta})  # fmt: skip
        t.put("supply_pos", {"id": po_id, "vendor_id": v["id"], "lines": b["lines"], "total_units": b["total_units"], "value_inr": b["value_inr"],
                             "suggested_units": sum(ln["suggested_units"] for ln in b["lines"]), "status": "draft", "vendor_qty_cartons": None,
                             "vendor_dispatch_date": None, "approval_id": None, "created_ts": db.now(), "note": b["moq_note"]})  # fmt: skip
        return {"po_id": po_id}

    po_id = ops.transaction(run)["po_id"]
    return {"ok": True, "po_id": po_id, "status": "draft", **{k: pv[k] for k in ("vendor", "lines", "total_units", "total_cartons", "value_text", "moq_note",
            "will_need_manager_ok_on_submit", "why_manager_ok")},  # fmt: skip
            "vendor_counterparty_id": pricing.vendor_contact(ops, v["id"]), "harbor_task": _harbor_task(ops, po_id, v["id"]),
            "message": "Draft saved. It is not sent to the vendor until submit_po." + (" Submitting it will need the manager's OK." if pv["will_need_manager_ok_on_submit"] else ""),
            "_undo": {"delete": [{"table": "purchase_orders", "key": {"id": po_id}}, {"table": "supply_pos", "key": {"id": po_id}}]},
            "_title": f"draft_po {po_id} {v['name']} {pv['value_text']}"}  # fmt: skip


def _apply_submit(t: Txn, args: dict) -> tuple[dict, str]:
    po_id = args["po_id"]
    po = t.get("purchase_orders", po_id)
    sp = t.get("supply_pos", po_id)
    facts = replenishment._vendor_facts(t, po["vendor_id"])
    snaps = [t.snapshot("purchase_orders", po_id), t.snapshot("supply_pos", po_id)]
    eta = (replenishment.today() + timedelta(days=facts["lead_time_days"])).isoformat() + "T10:00"
    t.update("purchase_orders", po_id, {"status": "raised", "eta": eta})
    t.update("supply_pos", po_id, {"status": "submitted"})
    return {"restore": [s for s in snaps if s]}, f"submit_po {po_id} ({sp['total_units']} units, {inr(sp['value_inr'])})"


@tool(write=True)
def submit_po(ctx: CallContext, po_id: str, confirmed: bool = False) -> dict[str, Any]:
    """Submit a draft purchase order to the vendor. A PO above the value limit, or with a quantity far from the forecast, goes to the category manager's approvals instead. Read the PO back and get a clear yes first.

    Args:
        po_id: Draft purchase order id returned by draft_po, for example PO-2042.
        confirmed: True only after the manager said a clear yes to the read-back.
    """
    if not confirmed:
        return refuse()
    ops = get_store()
    pid = po_id.strip().upper()
    po, sp = ops.get("purchase_orders", pid), ops.get("supply_pos", pid)
    if not po or not sp:
        return {"ok": False, "error": f"No draft purchase order {po_id}."}
    if sp["status"] in ("submitted", "vendor_confirmed", "vendor_differs") or po["status"] != "draft":
        return {"ok": False, "error": f"{pid} is already submitted (status {po['status']})."}
    if sp["status"] == "pending_approval" and sp.get("approval_id"):
        ap = ops.get("approvals", sp["approval_id"])
        if ap and ap["status"] == "pending":
            return {"ok": False, "approval_required": True, "approval_id": ap["id"],
                    "error": f"{pid} is already waiting for the category manager's OK ({ap['id']})."}  # fmt: skip
    checks = replenishment.po_checks(sp)
    vendor = ops.get("vendors", po["vendor_id"]) or {}
    if not checks["ok"]:
        fail = checks["failing"]
        both = [x["label"] for x in (checks["value"], checks["forecast"]) if not x["ok"]]
        summary = (f"Submit {pid} to {vendor.get('name', po['vendor_id'])}: {_items_text(sp['lines'])}, {inr(sp['value_inr'])}"
                   + (f" ({' and '.join(both)})" if len(both) > 1 else ""))  # fmt: skip
        payload = {"args": {"po_id": pid}, "po_id": pid, "vendor_id": po["vendor_id"], "vendor": vendor.get("name"),
                   "value_inr": sp["value_inr"], "lines": sp["lines"], "off_forecast_lines": checks["off_forecast_lines"]}  # fmt: skip
        ap = create_approval(ctx, "po_submit", ctx.agent, payload, fail, summary)
        ops.update("supply_pos", pid, {"status": "pending_approval", "approval_id": ap["id"]})
        r = approval_result(ap, fail)
        r.update({"po_id": pid, "value_text": inr(sp["value_inr"]), "off_forecast_lines": checks["off_forecast_lines"],
                  "harbor_task": _harbor_task(ops, pid, po["vendor_id"]),
                  "_title": f"submit_po {pid} {inr(sp['value_inr'])} → approval needed"})  # fmt: skip
        return r
    undo, title = ops.transaction(lambda t: _apply_submit(t, {"po_id": pid}))
    return {"ok": True, "po_id": pid, "status": "submitted", "value_text": inr(sp["value_inr"]), "message": "Purchase order submitted to the vendor.",
            "harbor_task": _harbor_task(ops, pid, po["vendor_id"]),
            "_undo": undo, "_title": title}  # fmt: skip


register_applier("po_submit")(_apply_submit)


def _vendor_check(po: dict, qty_cartons: int) -> dict[str, Any]:
    """Vendor's confirmed cartons against the PO. Fewer within the shortage tolerance, or equal, is fine; more or much fewer needs the manager."""
    ordered = int(po["qty_ordered"])
    if qty_cartons <= ordered:
        return rules.check_short_shipment(ordered, qty_cartons)
    tol = rules.playbook()["inward"]["short_shipment_tolerance_pct"]
    return rules._res(False, "inward.short_shipment_tolerance_pct", tol, round((qty_cartons - ordered) / ordered * 100, 2),
                      f"The vendor wants to send {qty_cartons} cartons, more than the {ordered} ordered.")  # fmt: skip


def _apply_vendor_qty(t: Txn, args: dict) -> tuple[dict, str]:
    """The manager accepts the vendor's quantity: the PO and its lines are scaled to it."""
    po_id, qty = args["po_id"], int(args["qty_cartons"])
    po, sp = t.get("purchase_orders", po_id), t.get("supply_pos", po_id)
    snaps = [t.snapshot("purchase_orders", po_id), t.snapshot("supply_pos", po_id)]
    ordered = max(1, int(po["qty_ordered"]))
    lines = [dict(ln) for ln in sp["lines"]]
    for ln in lines:
        cartons = max(1, round(ln["cartons"] * qty / ordered))
        ln.update({"cartons": cartons, "units": cartons * ln["case_pack"], "line_value_inr": int(round(cartons * ln["case_pack"] * ln["unit_cost_inr"]))})
    t.update("supply_pos", po_id, {"lines": lines, "total_units": sum(ln["units"] for ln in lines), "value_inr": sum(ln["line_value_inr"] for ln in lines),
                                   "status": "vendor_confirmed", "note": f"quantity changed to the vendor's {qty} cartons with the manager's OK"})  # fmt: skip
    t.update("purchase_orders", po_id, {"qty_ordered": sum(ln["cartons"] for ln in lines), "items": _items_text(lines)})
    return {"restore": [s for s in snaps if s]}, f"accept vendor quantity {po_id}: {qty} cartons"


register_applier("po_vendor_qty")(_apply_vendor_qty)


@tool(write=True)
def confirm_po_with_vendor(ctx: CallContext, po_id: str, qty_cartons: int, dispatch_date: str, confirmed: bool = False) -> dict[str, Any]:
    """Log what the VENDOR said about a purchase order: how many cartons they will send and the date they will dispatch. Only record what the vendor stated; never offer or suggest a quantity or date yourself. Read both back to the vendor and get a clear yes first.

    Args:
        po_id: Purchase order id from your instructions, for example PO-2042.
        qty_cartons: Cartons the vendor says they will dispatch.
        dispatch_date: The dispatch date the vendor gave, as YYYY-MM-DD.
        confirmed: True only after the vendor said a clear yes to the read-back.
    """
    if not confirmed:
        return refuse()
    ops = get_store()
    pid = po_id.strip().upper()
    po, sp = ops.get("purchase_orders", pid), ops.get("supply_pos", pid)
    cp = ctx.counterparty or {}
    if cp.get("kind") not in ("vendor", "brand", "driver") or cp.get("org_id") != (po or {}).get("vendor_id"):
        return {"ok": False, "error": f"No replenishment purchase order {po_id}."}  # only the vendor's own people log what the vendor said
    if not po or not sp:
        return {"ok": False, "error": f"No replenishment purchase order {po_id}."}  # another vendor's PO looks like a missing one
    if sp["status"] not in ("submitted", "vendor_confirmed", "vendor_differs"):
        return {"ok": False, "error": f"{pid} has not been submitted to the vendor yet (status {sp['status']}), so there is nothing for them to confirm."}
    try:
        d = date.fromisoformat(dispatch_date.strip()[:10])
    except ValueError:
        return {"ok": False, "error": "dispatch_date must be a date as YYYY-MM-DD; ask the vendor to say the date again."}
    today = replenishment.today()
    if d < today or d > today + timedelta(days=60):
        return {"ok": False, "error": f"{d.isoformat()} is not a sensible dispatch date (today is {today.isoformat()}); ask the vendor to repeat it."}
    if qty_cartons <= 0:
        return {"ok": False, "error": "qty_cartons must be more than zero."}
    ordered = int(po["qty_ordered"])
    same = qty_cartons == ordered
    # does their date beat the shelf running empty? (arrival taken as the dispatch date)
    rows = {r["sku_id"]: r for r in replenishment.assess_all(ops)}
    late = []
    for ln in sp["lines"]:
        r = rows.get(ln["sku_id"])
        if r and r["stockout_date"] and d.isoformat() > r["stockout_date"]:
            late.append({"sku": ln["name"], "stockout_date": r["stockout_date"]})
    fields = {"vendor_qty_cartons": qty_cartons, "vendor_dispatch_date": d.isoformat(), "status": "vendor_confirmed" if same else "vendor_differs"}
    snap = ops.snapshot("supply_pos", pid)
    ops.update("supply_pos", pid, fields)
    out: dict[str, Any] = {"ok": True, "po_id": pid, "vendor_qty_cartons": qty_cartons, "ordered_cartons": ordered, "matches_order": same,
                           "vendor_dispatch_date": d.isoformat(), "dispatch_after_stockout": late, "po_status": po["status"],
                           "_undo": {"restore": [snap]}, "_title": f"confirm_po_with_vendor {pid} {qty_cartons} cartons, dispatch {d.isoformat()}"}  # fmt: skip
    if same:
        out["message"] = "Vendor confirmed the quantity and dispatch date."
    else:
        chk = _vendor_check(po, qty_cartons)
        out["message"] = (f"Logged: the vendor says {qty_cartons} cartons, the PO says {ordered}. The PO is unchanged. Do not agree to the difference; "
                          "say the category manager will confirm it.")  # fmt: skip
        if not chk["ok"]:
            ap = create_approval(ctx, "po_vendor_qty", ctx.agent, {"args": {"po_id": pid, "qty_cartons": qty_cartons}, "po_id": pid, "vendor_id": po["vendor_id"]},
                                 chk, f"Accept vendor quantity on {pid}: {qty_cartons} cartons against {ordered} ordered")  # fmt: skip
            out.update({k: v for k, v in approval_result(ap, chk).items() if k in ("approval_required", "approval_id", "rule", "label")})
            out["message"] += f" It needs the category manager's OK ({chk['label']})."
    if late:
        out["message"] += " Their dispatch date is after the shelf is expected to run out: say so plainly and ask if it can be earlier, without promising anything."
    return out

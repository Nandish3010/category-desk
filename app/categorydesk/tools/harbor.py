"""Harbor (Inward) tools."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from .. import db, rules
from ..session import CallContext
from ..store import Ops, Txn, get_store
from .common import approval_result, create_approval, refuse, register_applier, tool


def _po(po_id: str, ops: Ops | None = None) -> dict | None:
    return (ops or get_store()).get("purchase_orders", po_id.strip().upper())


def _lookup(ctx: CallContext, po_id: str) -> dict | None:
    """The PO, but only when this call's counterparty may see it: a vendor, brand or driver only gets its own vendor's POs
    (the warehouse lead and the manager see all). A PO of another vendor looks exactly like a PO that does not exist."""
    po = _po(po_id)
    cp = ctx.counterparty or {}
    if po and cp.get("kind") in ("vendor", "brand", "driver") and cp.get("org_id") and po["vendor_id"] != cp["org_id"]:
        return None
    return po


def _bad_qty(qty: Any, ordered: int) -> dict[str, Any] | None:
    """Range check before any write: a whole number from 0 to the quantity ordered."""
    if isinstance(qty, bool) or not isinstance(qty, int | float) or qty != int(qty) or not 0 <= qty <= int(ordered):
        return {"ok": False, "error": f"Quantity must be a whole number between 0 and {ordered} (the quantity ordered); ask the caller to say it again."}
    return None


def _tomorrow() -> str:
    return (date.today() + timedelta(days=1)).isoformat()


def _slot_label(slot: dict) -> str:
    return f"{slot['start']}-{slot['end']}"


@tool()
def get_po(ctx: CallContext, po_id: str) -> dict[str, Any]:
    """Look up a purchase order: vendor, items, quantities, status, slot, vehicle, driver and ETA.

    Args:
        po_id: Purchase order id, for example PO-2041.
    """
    po = _lookup(ctx, po_id)
    if not po:
        return {"ok": False, "error": f"No purchase order {po_id}"}
    st = get_store()
    slot = st.get("dock_slots", po["slot_id"]) if po["slot_id"] else None
    vendor = st.get("vendors", po["vendor_id"])
    drv = st.get("counterparties", po["driver_id"]) if po["driver_id"] else None
    drv = {k: drv[k] for k in ("id", "name", "language")} if drv else None
    return {"ok": True, "po": po, "vendor": vendor, "slot": slot, "driver": drv,
            "_title": f"get_po {po['id']}"}  # fmt: skip


@tool()
def get_free_slots(ctx: CallContext, date: str = "", not_before: str = "") -> dict[str, Any]:
    """List free dock slots for a date (default tomorrow), optionally only those starting at or after a time.

    Args:
        date: Date as YYYY-MM-DD; empty means tomorrow.
        not_before: Earliest start time as HH:MM, for example 11:00; empty means any time.
    """
    day = date or _tomorrow()
    rows = get_store().find("dock_slots", {"date": day, "po_id": None}, order_by="start")
    if not_before:
        rows = [r for r in rows if r["start"] >= not_before]
    return {"ok": True, "date": day, "free_slots": rows, "_title": f"get_free_slots {day} {not_before}".strip()}


@tool(write=True)
def update_dispatch(ctx: CallContext, po_id: str, qty_dispatched: int, vehicle_no: str = "", eta: str = "",
                    confirmed: bool = False) -> dict[str, Any]:  # fmt: skip
    """Record the vehicle number, ETA or a full-quantity dispatch for a PO. NEVER use this when the cartons on the truck are fewer than ordered: a shortfall (for example 80 of 100) must go through flag_short_shipment. Read back and get a yes first.

    Args:
        po_id: Purchase order id.
        qty_dispatched: Cartons on the truck; must equal the quantity ordered (fewer than ordered: use flag_short_shipment instead).
        vehicle_no: Vehicle registration number, if told.
        eta: ETA as ISO date-time or HH:MM, if told.
        confirmed: True only after the caller said a clear yes to the read-back.
    """
    if not confirmed:
        return refuse()
    po = _lookup(ctx, po_id)
    if not po:
        return {"ok": False, "error": f"No purchase order {po_id}"}
    bad = _bad_qty(qty_dispatched, po["qty_ordered"])
    if bad:
        return bad
    if qty_dispatched < po["qty_ordered"]:
        return {"ok": False, "error": f"{qty_dispatched} is fewer than the {po['qty_ordered']} ordered: this is a short shipment. "
                                      "Call flag_short_shipment with the actual quantity instead (do not use update_dispatch).",
                "use_tool": "flag_short_shipment"}  # fmt: skip

    def run(t: Txn) -> dict | None:
        cur = t.get("purchase_orders", po["id"])
        fields = {"qty_dispatched": qty_dispatched, "status": "dispatched" if cur["status"] == "raised" else cur["status"]}
        if vehicle_no:
            fields["vehicle_no"] = vehicle_no
        if eta:
            fields["eta"] = eta
        snap = t.snapshot("purchase_orders", po["id"])
        t.update("purchase_orders", po["id"], fields)
        return snap

    snap = get_store().transaction(run)
    return {"ok": True, "po_id": po["id"], "qty_dispatched": qty_dispatched, "_undo": {"restore": [snap]},
            "_title": f"update_dispatch {po['id']} qty {qty_dispatched}"}  # fmt: skip


class SlotTaken(Exception):
    """Raised inside the reschedule transaction (rolls it back) when the slot was booked by someone else in the meantime."""


def _apply_reschedule(t: Txn, args: dict) -> tuple[dict, str]:
    """Atomic: free the old slot, book the new one, update the PO (all reads first, then writes)."""
    po = _po(args["po_id"], t)
    new = t.get("dock_slots", args["slot_id"])
    if not new or (new["po_id"] and new["po_id"] != po["id"]):  # re-checked inside the transaction: two callers cannot take the same slot
        raise SlotTaken(f"Slot {args['slot_id']} is no longer free")
    snaps = [t.snapshot("purchase_orders", po["id"]), t.snapshot("dock_slots", new["id"])]
    if po["slot_id"]:
        snaps.append(t.snapshot("dock_slots", po["slot_id"]))
        t.update("dock_slots", po["slot_id"], {"po_id": None})
    t.update("dock_slots", new["id"], {"po_id": po["id"]})
    t.update("purchase_orders", po["id"], {"slot_id": new["id"], "status": "rescheduled", "eta": f"{new['date']}T{new['start']}"})
    return {"restore": [s for s in snaps if s]}, f"reschedule_slot {po['id']} → {new['start']}"


@tool(write=True)
def reschedule_slot(ctx: CallContext, po_id: str, slot_id: str, confirmed: bool = False) -> dict[str, Any]:
    """Move a PO to a different free dock slot. Read the new time back and get a yes first.

    Args:
        po_id: Purchase order id.
        slot_id: Id of a free slot returned by get_free_slots, for example SL-1130.
        confirmed: True only after the caller said a clear yes to the read-back.
    """
    if not confirmed:
        return refuse()
    po = _lookup(ctx, po_id)
    if not po:
        return {"ok": False, "error": f"No purchase order {po_id}"}
    slot = get_store().get("dock_slots", slot_id)
    chk = rules.check_slot_free(slot)
    if not chk["ok"]:
        return {"ok": False, "error": chk["message"], "rule": chk["rule"]}
    try:
        undo, title = get_store().transaction(lambda t: _apply_reschedule(t, {"po_id": po["id"], "slot_id": slot_id}))
    except SlotTaken as e:
        return {"ok": False, "error": f"{e}: pick another free slot (call get_free_slots again).", "rule": "slot_free"}
    return {"ok": True, "po_id": po["id"], "new_slot": _slot_label(slot), "date": slot["date"],
            "_undo": undo, "_title": title}  # fmt: skip


def _apply_short(t: Txn, args: dict) -> tuple[dict, str]:
    po = _po(args["po_id"], t)
    snap = t.snapshot("purchase_orders", po["id"])
    t.update("purchase_orders", po["id"], {"qty_dispatched": args["qty_actual"]})
    return {"restore": [snap]}, f"flag_short_shipment {po['id']} {args['qty_actual']}/{po['qty_ordered']}"


def _challan_evidence(ctx: CallContext, po: dict, qty: int) -> dict | None:
    """The delivery-challan photo read on THIS call for this PO, when its cartons equal the quantity being filed (shown to the manager on the approval)."""
    rows = [r for r in get_store().find("doc_evidence", {"call_id": ctx.call_id}, order_by="ts", desc=True)
            if r["kind"] == "challan" and r["ref_id"] == po["id"] and (r.get("checks") or {}).get("challan_qty") == qty]
    if not rows:
        return None
    r = rows[0]
    return {"evidence_id": r["id"], "summary": r["summary"], "invoice_no": (r["extracted"] or {}).get("invoice_no", ""),
            "invoice_date": (r["extracted"] or {}).get("invoice_date", "")}


@tool(write=True)
def flag_short_shipment(ctx: CallContext, po_id: str, qty_actual: int, confirmed: bool = False) -> dict[str, Any]:
    """Use this whenever the driver, vendor or warehouse says fewer cartons than ordered are coming or were received (quantity below the PO quantity, for example 80 of 100). Records the shortfall; beyond the tolerance it goes to the manager for approval automatically. Read back and get a yes first.

    Args:
        po_id: Purchase order id.
        qty_actual: Cartons actually being delivered.
        confirmed: True only after the caller said a clear yes to the read-back.
    """
    if not confirmed:
        return refuse()
    po = _lookup(ctx, po_id)
    if not po:
        return {"ok": False, "error": f"No purchase order {po_id}"}
    bad = _bad_qty(qty_actual, po["qty_ordered"])
    if bad:
        return bad
    chk = rules.check_short_shipment(po["qty_ordered"], qty_actual)
    args = {"po_id": po["id"], "qty_actual": qty_actual}
    challan = _challan_evidence(ctx, po, qty_actual)
    if not chk["ok"]:
        vendor = get_store().get("vendors", po["vendor_id"])
        ap = create_approval(ctx, "short_shipment", ctx.agent, {"args": args, "po_id": po["id"],
                             "vendor": vendor["name"] if vendor else po["vendor_id"], **({"challan": challan} if challan else {})},  # fmt: skip
                             chk, f"Short shipment on {po['id']}: {qty_actual} of {po['qty_ordered']}" + (" (challan photo checked)" if challan else ""))
        r = approval_result(ap, chk)
        r["_title"] = f"flag_short_shipment {po['id']} {qty_actual}/{po['qty_ordered']} → approval needed"
        r["short_pct"] = chk["value"]
        return r
    undo, title = get_store().transaction(lambda t: _apply_short(t, args))
    return {"ok": True, "po_id": po["id"], "short_pct": chk["value"], "message": chk["message"],
            "_undo": undo, "_title": title}  # fmt: skip


@tool(write=True)
def notify_warehouse(ctx: CallContext, po_id: str, message: str, confirmed: bool = False) -> dict[str, Any]:
    """Send a note to the warehouse lead about a PO (new slot, quantity, GRN request).

    Args:
        po_id: Purchase order id.
        message: What the warehouse lead must know, in one or two short sentences.
        confirmed: True only after the caller agreed the warehouse should be told.
    """
    if not confirmed:
        return refuse()
    po = _lookup(ctx, po_id)
    if not po:
        return {"ok": False, "error": f"No purchase order {po_id}"}
    tid = db.new_id("TSK")
    get_store().put("tasks", {"id": tid, "agent": "harbor", "counterparty_id": "WH-01", "goal": f"[{po['id']}] {message}",
                              "status": "open", "created_by": ctx.agent, "ts": db.now()})  # fmt: skip
    return {"ok": True, "task_id": tid, "notified": "WH-01", "po_id": po["id"],
            "_undo": {"delete": [{"table": "tasks", "key": {"id": tid}}]},
            "_title": f"notify_warehouse {po['id']}: {message[:60]}"}  # fmt: skip


def _apply_grn(t: Txn, args: dict) -> tuple[dict, str]:
    po = _po(args["po_id"], t)
    snap = t.snapshot("purchase_orders", po["id"])
    t.update("purchase_orders", po["id"], {"qty_received": args["qty_received"], "status": "grn_done"})
    return {"restore": [snap]}, f"record_grn {po['id']} {args['qty_received']}/{po['qty_ordered']}"


@tool(write=True)
def record_grn(ctx: CallContext, po_id: str, qty_received: int, confirmed: bool = False) -> dict[str, Any]:
    """Record the goods received note: cartons actually received at the dock. Large shortfalls need approval.

    Args:
        po_id: Purchase order id.
        qty_received: Cartons received.
        confirmed: True only after the warehouse lead said a clear yes to the read-back.
    """
    if not confirmed:
        return refuse()
    po = _lookup(ctx, po_id)
    if not po:
        return {"ok": False, "error": f"No purchase order {po_id}"}
    bad = _bad_qty(qty_received, po["qty_ordered"])
    if bad:
        return bad
    chk = rules.check_short_shipment(po["qty_ordered"], qty_received)
    args = {"po_id": po["id"], "qty_received": qty_received}
    if not chk["ok"]:
        vendor = get_store().get("vendors", po["vendor_id"])
        ap = create_approval(ctx, "grn_short", ctx.agent, {"args": args, "po_id": po["id"],
                             "vendor": vendor["name"] if vendor else po["vendor_id"]},  # fmt: skip
                             chk, f"GRN short on {po['id']}: {qty_received} of {po['qty_ordered']}")
        r = approval_result(ap, chk)
        r["_title"] = f"record_grn {po['id']} {qty_received}/{po['qty_ordered']} → approval needed"
        return r
    undo, title = get_store().transaction(lambda t: _apply_grn(t, args))
    return {"ok": True, "po_id": po["id"], "qty_received": qty_received, "_undo": undo, "_title": title}


register_applier("short_shipment")(_apply_short)
register_applier("grn_short")(_apply_grn)

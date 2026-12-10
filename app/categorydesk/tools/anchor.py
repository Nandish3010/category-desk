"""Anchor (Negotiation) tools."""

from __future__ import annotations

from typing import Any

from .. import db, rules
from ..session import CallContext
from ..store import Ops, Txn, get_store
from .common import approval_result, create_approval, refuse, register_applier, tool


def _vendor(ident: str, ops: Ops | None = None) -> dict | None:
    ident = ident.strip()
    ops = ops or get_store()
    return ops.get("vendors", ident) or next((v for v in ops.find("vendors") if v["name"].lower() == ident.lower()), None)


@tool()
def get_vendor_terms(ctx: CallContext, vendor: str) -> dict[str, Any]:
    """Get the vendor's current terms and the history of offers (read from the database, not from memory).

    Args:
        vendor: Vendor id (V-PAW) or name (PawPure).
    """
    v = _vendor(vendor)
    if not v:
        return {"ok": False, "error": f"No vendor {vendor}"}
    cp = ctx.counterparty or {}
    if cp.get("kind") in ("vendor", "brand") and cp.get("org_id") and cp["org_id"] != v["id"]:  # no_competitor_data
        return {"ok": False, "rule": "relationship.no_competitor_data",
                "error": "Not allowed: that is another brand's terms. Only this vendor's own terms can be used on this call."}
    st = get_store()
    terms = st.get("terms", v["id"])
    offers = st.find("offers", {"vendor_id": v["id"]}, order_by="ts", desc=True, limit=6)
    return {"ok": True, "vendor": v, "terms": terms, "offers": offers, "_title": f"get_vendor_terms {v['name']}"}


@tool()
def get_targets(ctx: CallContext) -> dict[str, Any]:
    """Get the negotiation targets and limits from the playbook (margin target and floor, credit days, MOQ, promo funding)."""
    return {"ok": True, "targets": rules.playbook()["negotiation"], "_title": "get_targets negotiation playbook"}


@tool()
def evaluate_offer(ctx: CallContext, vendor: str, margin_pct: float, credit_days: int, moq_units: int,
                   promo_funding_pct: float = 0, by: str = "vendor") -> dict[str, Any]:  # fmt: skip
    """Check an offer against the playbook limits and log it in the offer history. Does not change agreed terms.

    Args:
        vendor: Vendor id or name.
        margin_pct: Margin percentage offered.
        credit_days: Credit days offered or asked.
        moq_units: Minimum order quantity in units.
        promo_funding_pct: Promo funding percentage offered.
        by: Who made the offer: vendor or agent.
    """
    v = _vendor(vendor)
    if not v:
        return {"ok": False, "error": f"No vendor {vendor}"}
    ev = rules.evaluate_offer(margin_pct, credit_days, moq_units, promo_funding_pct)
    by = "agent" if by == "agent" else "vendor"
    get_store().put("offers", {"id": db.new_id("OFR"), "vendor_id": v["id"], "call_id": ctx.call_id, "margin_pct": margin_pct,
                               "credit_days": credit_days, "moq_units": moq_units, "promo_funding_pct": promo_funding_pct,
                               "by": by, "ts": db.now()})  # fmt: skip
    neg = rules.playbook()["negotiation"]
    ev["counter_suggestion"] = {
        "margin_pct": max(margin_pct, neg["margin_target_pct"]) if not ev["meets_margin_target"] else margin_pct,
        "credit_days": min(credit_days, neg["max_credit_days"]),
        "moq_units": min(moq_units, neg["moq_ceiling_units"]),
        "promo_funding_pct": max(promo_funding_pct, neg["promo_funding_target_pct"]),
    }
    ev["_title"] = f"evaluate_offer {v['name']} {margin_pct}% / {credit_days}d / MOQ {moq_units}"
    return {"within_limits": ev.pop("ok"), "ok": True, "vendor_id": v["id"], **ev}


def _apply_agreement(t: Txn, args: dict) -> tuple[dict, str]:
    ts = db.now()
    snap = t.snapshot("terms", args["vendor_id"])
    oid = db.new_id("OFR")
    t.put("terms", {"vendor_id": args["vendor_id"], "margin_pct": args["margin_pct"], "credit_days": args["credit_days"],
                    "moq_units": args["moq_units"], "promo_funding_pct": args["promo_funding_pct"], "status": "agreed",
                    "updated_at": ts})  # fmt: skip
    t.put("offers", {"id": oid, "vendor_id": args["vendor_id"], "call_id": args.get("call_id"), "margin_pct": args["margin_pct"],
                     "credit_days": args["credit_days"], "moq_units": args["moq_units"],
                     "promo_funding_pct": args["promo_funding_pct"], "by": "agent", "ts": ts})  # fmt: skip
    undo: dict[str, Any] = {"delete": [{"table": "offers", "key": {"id": oid}}]}
    if snap:
        undo["restore"] = [snap]
    else:
        undo["delete"].append({"table": "terms", "key": {"vendor_id": args["vendor_id"]}})
    return undo, (f"record_agreement {args['vendor_id']} {args['margin_pct']}% / {args['credit_days']}d"
                  f" / promo {args['promo_funding_pct']}%")  # fmt: skip


@tool(write=True)
def record_agreement(ctx: CallContext, vendor: str, margin_pct: float, credit_days: int, moq_units: int,
                     promo_funding_pct: float = 0, confirmed: bool = False) -> dict[str, Any]:  # fmt: skip
    """Record the agreed terms with a vendor. Offers outside the playbook limits go to the manager for approval.

    Args:
        vendor: Vendor id or name.
        margin_pct: Agreed margin percentage.
        credit_days: Agreed credit days.
        moq_units: Agreed minimum order quantity.
        promo_funding_pct: Agreed promo funding percentage.
        confirmed: True only after the vendor said a clear yes to the read-back of all terms.
    """
    if not confirmed:
        return refuse()
    v = _vendor(vendor)
    if not v:
        return {"ok": False, "error": f"No vendor {vendor}"}
    args = {"vendor_id": v["id"], "margin_pct": margin_pct, "credit_days": credit_days, "moq_units": moq_units,
            "promo_funding_pct": promo_funding_pct, "call_id": ctx.call_id}  # fmt: skip
    ev = rules.evaluate_offer(margin_pct, credit_days, moq_units, promo_funding_pct)
    if not ev["ok"]:
        chk = ev["violations"][0]
        ap = create_approval(ctx, "agreement", ctx.agent,
                             {"args": args, "vendor": v["name"], "vendor_id": v["id"], "violations": ev["violations"]},
                             chk, f"Agreement with {v['name']}: {margin_pct}% / {credit_days}d / MOQ {moq_units}")  # fmt: skip
        r = approval_result(ap, chk)
        r["violations"] = [x["rule"] for x in ev["violations"]]
        r["_title"] = f"record_agreement {v['name']} {margin_pct}% / {credit_days}d → approval needed"
        return r
    undo, title = get_store().transaction(lambda t: _apply_agreement(t, args))
    return {"ok": True, "vendor_id": v["id"], "terms": {k: args[k] for k in ("margin_pct", "credit_days", "moq_units", "promo_funding_pct")},
            "_undo": undo, "_title": title}  # fmt: skip


register_applier("agreement")(_apply_agreement)

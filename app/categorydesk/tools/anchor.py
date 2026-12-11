"""Anchor (Negotiation) tools."""

from __future__ import annotations

import math
from typing import Any

from .. import db, rules
from ..session import CallContext
from ..store import Ops, Txn, get_store
from .common import approval_result, create_approval, refuse, register_applier, tool


def _vendor(ident: str, ops: Ops | None = None) -> dict | None:
    ident = ident.strip()
    ops = ops or get_store()
    return ops.get("vendors", ident) or next((v for v in ops.find("vendors") if v["name"].lower() == ident.lower()), None)


def _own_vendor_only(ctx: CallContext, v: dict) -> dict[str, Any] | None:
    """A vendor-side contact may only negotiate and record its own vendor's terms (checked in Python, whatever the model was told)."""
    cp = ctx.counterparty or {}
    if cp.get("kind") in ("vendor", "brand", "brand_marketing", "driver", "warehouse") and cp.get("org_id") != v["id"]:
        return {"ok": False, "rule": "relationship.no_competitor_data",
                "error": "Not allowed: that is another brand's terms. Only this vendor's own terms can be used on this call."}
    return None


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
    neg = dict(rules.playbook()["negotiation"])
    if (ctx.counterparty or {}).get("kind") != "manager":
        neg.pop("margin_floor_pct", None)  # the walk-away number is never put in front of the model on a vendor call: it cannot be talked out of it
    return {"ok": True, "targets": neg, "_title": "get_targets negotiation playbook"}


CREDIT_DAY_COST_PTS = 1.0 / 9  # a lever in the playbook: paying 9 days earlier (30 to 21) is worth about 1 margin point to us
STEP_PTS = 0.5  # we come down from our target in half-point steps, one per round


def next_move(margin_pct: float, credit_days: int, current_credit_days: int, rnd: int) -> dict[str, Any]:
    """What to do with the vendor's offer, decided in Python: open at target, never take the first counter, concede in small
    steps, always ask for something back, hold the floor. Faster payment (fewer credit days) costs us, so it is netted off the margin."""
    neg = rules.playbook()["negotiation"]
    target, floor = neg["margin_target_pct"], neg["margin_floor_pct"]
    days_given = max(0, current_credit_days - credit_days)
    net = round(margin_pct - days_given * CREDIT_DAY_COST_PTS, 2)  # margin equivalent after the faster-payment concession
    ask = max(floor + 1, round(target - STEP_PTS * (rnd - 1), 1))  # our ask this round: target, then half a point lower each round
    base: dict[str, Any] = {"net_margin_equivalent_pct": net, "our_ask_this_round_pct": ask, "round": rnd}
    if net < floor:
        return {**base, "action": "decline", "counter_margin_pct": ask,
                "say": "That is below what I can take to my manager. Hold; offer a non-price trade (not a lower margin) and ask for a higher margin.",
                "give_in_return": None}
    if rnd == 1 and net >= target:
        return {**base, "action": "accept_after_one_pause", "counter_margin_pct": None,
                "say": "At or above target. Say you need a moment to check, then accept warmly; do not add any extra concession."}
    if rnd == 1:
        return {**base, "action": "counter", "counter_margin_pct": target,
                "say": f"Do NOT accept their first offer. Say you need to check, then counter at {target}% and give a reason (their growth with us). "
                       "Offer nothing yet; if they say they cannot, ask what they need.",
                "give_in_return": None}
    if net >= ask:
        return {**base, "action": "accept_with_trade", "counter_margin_pct": None,
                "say": "This is acceptable. Take it; thank them. Give at most one small non-price item, and only if they asked for it.",
                "give_in_return": "one small lever if they asked"}
    return {**base, "action": "counter_small_step", "counter_margin_pct": ask,
            "say": f"Come down only a little, to {ask}%, and only for something in return: if they hold {ask}% you can give ONE small non-price item "
                   "(use the trade levers tool). Say it as a trade: 'if I do this for you, can you do that for me?'",
            "give_in_return": "one lever, only after they agree to the margin"}


@tool()
def evaluate_offer(ctx: CallContext, vendor: str, margin_pct: float, credit_days: int, moq_units: int,
                   promo_funding_pct: float = 0, by: str = "vendor") -> dict[str, Any]:  # fmt: skip
    """Check an offer against the playbook limits, log it, and get the next negotiation move (counter, accept or decline). Does not change agreed terms.

    Args:
        vendor: Vendor id or name.
        margin_pct: Margin percentage offered.
        credit_days: Credit days offered or asked.
        moq_units: Minimum order quantity in units.
        promo_funding_pct: Promo funding percentage offered.
        by: Who made the offer: vendor or agent.

    The result carries next_move: what to do (counter, accept, decline), the margin to ask for and what to say. Follow it.
    """
    v = _vendor(vendor)
    if not v:
        return {"ok": False, "error": f"No vendor {vendor}"}
    own = _own_vendor_only(ctx, v)
    if own:
        return own
    ev = rules.evaluate_offer(margin_pct, credit_days, moq_units, promo_funding_pct)
    by = "agent" if by == "agent" else "vendor"
    rnd = 1 + sum(1 for o in get_store().find("offers", {"vendor_id": v["id"], "call_id": ctx.call_id}) if o["by"] == "vendor") if by == "vendor" else 0
    terms_now = get_store().get("terms", v["id"]) or {}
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
    within = ev.pop("ok")
    nm = next_move(margin_pct, credit_days, terms_now.get("credit_days", credit_days), rnd) if by == "vendor" else None
    return {"within_limits": within, "ok": True, "vendor_id": v["id"], "vendor_round": rnd or None, "next_move": nm, **ev}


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


def _hold_the_line(ctx: CallContext, vendor_id: str, margin_pct: float, credit_days: int, current_credit_days: int) -> dict[str, Any] | None:
    """Refuse an agreement below what this stage of the negotiation allows (same arithmetic as next_move): no caving in one step."""
    neg = rules.playbook()["negotiation"]
    rnd = sum(1 for o in get_store().find("offers", {"vendor_id": vendor_id, "call_id": ctx.call_id}) if o["by"] == "vendor")
    net = margin_pct - max(0, current_credit_days - credit_days) * CREDIT_DAY_COST_PTS
    ask = neg["margin_target_pct"] if rnd < 1 else max(neg["margin_floor_pct"] + 1, round(neg["margin_target_pct"] - STEP_PTS * (rnd - 1), 1))
    if net + 1e-9 >= ask:
        return None
    cut = max(0, current_credit_days - credit_days)
    need_margin = math.ceil((ask + cut * CREDIT_DAY_COST_PTS - 1e-9) * 2) / 2  # same days, smallest half-point margin that works
    spare = margin_pct - ask  # points of margin we can pay for with credit days
    keep_cut = max(0, int(spare / CREDIT_DAY_COST_PTS + 1e-9))  # same margin, the most days we can bring forward
    opt_b_days = current_credit_days - keep_cut if keep_cut > 0 else current_credit_days
    near = (f"Closest acceptable: (A) {need_margin:g}% margin with {credit_days} days, or (B) {margin_pct:g}% margin with {opt_b_days} days"
            + ("" if keep_cut > 0 else " (no payment days to give at that margin)") + ".")
    return {"ok": False, "not_agreed": True, "propose_instead": {"a": {"margin_pct": need_margin, "credit_days": credit_days},
                                                                   "b": {"margin_pct": margin_pct, "credit_days": opt_b_days}},
            "error": f"Do not agree these terms yet: with {margin_pct}% margin and {credit_days} days they are worth {net:.1f}% to us, and at this stage we need "
                     f"{ask}%. {near} Go back to the vendor NOW in the same turn with one of these as a small, friendly trade and ask for something in return "
                     "(for example the homepage slot we gave stays if they meet it). Never say 'I spoke too soon', never say it was agreed, and do not drop the "
                     "negotiation. Run evaluate_offer on anything new they say. If they refuse both, say you will check with your manager and call back today."}


def agreement_recap(new: dict[str, Any], old: dict[str, Any] | None) -> dict[str, Any]:
    """The closing recap, built ONLY from the recorded agreement: what changed (with the numbers) and what stays as it is (no numbers)."""
    old = old or {}
    labels = {"margin_pct": ("margin", "{}%"), "credit_days": ("payment", "{} days"), "moq_units": ("minimum order", "{} units"),
              "promo_funding_pct": ("promo funding", "{}%")}  # fmt: skip
    changed, same = [], []
    for k, (label, fmt) in labels.items():
        val = new.get(k)
        if val is None:
            continue
        if old.get(k) is None or float(old[k]) != float(val):
            changed.append(f"{label} {fmt.format(f'{float(val):g}')}")
        else:
            same.append(label)
    text = "Agreed: " + (", ".join(changed) if changed else "no change to the terms") + "."
    if same:
        text += f" {' and '.join(same).capitalize()} {'stays' if len(same) == 1 else 'stay'} as {'it is' if len(same) == 1 else 'they are'}."
    return {"recap": text, "changed": changed, "unchanged": same}


@tool(write=True)
def record_agreement(ctx: CallContext, vendor: str, margin_pct: float, credit_days: int, moq_units: int = -1,
                     promo_funding_pct: float = -1, confirmed: bool = False) -> dict[str, Any]:  # fmt: skip
    """Record the agreed terms with a vendor. Offers outside the playbook limits go to the manager for approval.

    Args:
        vendor: Vendor id or name.
        margin_pct: Agreed margin percentage.
        credit_days: Agreed credit days.
        moq_units: Agreed minimum order quantity; leave out (or -1) if MOQ was not discussed, it then stays as it is.
        promo_funding_pct: Agreed promo funding percentage; leave out (or -1) if not discussed, it then stays as it is.
        confirmed: True only after the vendor said a clear yes to the read-back of the terms discussed.
    """
    if not confirmed:
        return refuse()
    for name, val, hi in (("credit_days", credit_days, 180), ("margin_pct", margin_pct, 100)):  # range-check before anything is written
        if isinstance(val, bool) or not isinstance(val, int | float) or not 0 <= val <= hi:
            return {"ok": False, "error": f"{name} must be between 0 and {hi}; ask the vendor to repeat the figure."}
    v = _vendor(vendor)
    if not v:
        return {"ok": False, "error": f"No vendor {vendor}"}
    own = _own_vendor_only(ctx, v)
    if own:
        return own
    old = get_store().get("terms", v["id"]) or {}
    discussed = {"margin_pct": margin_pct, "credit_days": credit_days,
                 "moq_units": moq_units if moq_units >= 0 else None, "promo_funding_pct": promo_funding_pct if promo_funding_pct >= 0 else None}  # fmt: skip
    if ctx.require_evidence:  # live vendor call: hold the line in code, not only in the prompt
        stop = _hold_the_line(ctx, v["id"], margin_pct, credit_days, int(old.get("credit_days", credit_days)))
        if stop:
            return stop
    moq_units = moq_units if moq_units >= 0 else int(old.get("moq_units", 0))
    promo_funding_pct = promo_funding_pct if promo_funding_pct >= 0 else float(old.get("promo_funding_pct", 0))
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
    ctx.agreement_recorded = True
    rc = agreement_recap(discussed, old)
    return {"ok": True, "vendor_id": v["id"], "terms": {k: args[k] for k in ("margin_pct", "credit_days", "moq_units", "promo_funding_pct")},
            **rc, "recap_instruction": "For the closing recap say ONLY the recap text above (in the caller's language). Do not add any other term, number or promise.",
            "_undo": undo, "_title": title}  # fmt: skip


register_applier("agreement")(_apply_agreement)

"""Pricing and competitor-watch tools (Round 4): get_price_gaps (read) and propose_price_change (write, always to approvals).

Python computes the gaps, the margin impact and the suggested action (pricing.py). A price change is never applied on the call: it goes to the
category manager's approvals with its margin impact, citing the margin floor when the new price breaks it. Compass can hand "ask the vendor
to fund a price match" to Anchor with create_task (the task goal comes back ready-made in vendor_ask).
"""

from __future__ import annotations

from typing import Any

from .. import pricing, replenishment, rules
from ..growth.calc import inr
from ..session import CallContext
from ..store import Txn, get_store
from .common import approval_result, create_approval, refuse, register_applier, tool
from .supply import NO_DATA, _has_data, resolve_sku, resolve_vendor


def _brief(g: dict[str, Any]) -> dict[str, Any]:
    m = g.get("match") or {}
    out = {
        "sku_id": g["sku_id"], "name": g["name"], "vendor": g["vendor"], "our_price_inr": g["our_price_inr"], "our_margin_pct": g["our_margin_pct"],
        "lowest_competitor": g["lowest_competitor"], "average_competitor_price_inr": g["average_competitor_price_inr"], "gap_pct": g["gap_pct"],
        "position": g["position"], "competitors": g["competitors"], "action": g["action"], "suggested_price_inr": g["suggested_price_inr"],
        "urgent": g["urgent"], "reasoning": g["reasoning"], "weekly_units": g["weekly_units"], "elasticity_guess": g["elasticity_guess"],
        "stock_is_short": g["stock_is_short"],
    }  # fmt: skip
    if m:
        out["if_we_match"] = {k: m[k] for k in ("new_price_inr", "new_margin_pct", "weekly_units_after", "weekly_margin_change_inr", "below_margin_floor")}
        out["if_we_match"]["weekly_margin_change_text"] = inr(m["weekly_margin_change_inr"])
    if g.get("vendor_funding"):
        f = g["vendor_funding"]
        out["vendor_funding"] = {**f, "total_text": inr(f["total_inr"])}
        out["vendor_ask"] = g.get("vendor_ask")
    if g.get("raise"):
        out["if_we_raise"] = {k: g["raise"][k] for k in ("new_price_inr", "new_margin_pct", "weekly_margin_change_inr")}
    return out


@tool()
def get_price_gaps(ctx: CallContext, min_gap_pct: float = -1.0, vendor: str = "") -> dict[str, Any]:
    """Competitor price-gap report: where we are costlier or cheaper than the lowest of three competitors by more than the alert threshold, the margin if we matched, and one suggested action (match, hold, promo, raise or ask the vendor to fund a match) with reasoning. Use for 'what is our price position?'.

    Args:
        min_gap_pct: Only report gaps larger than this percent; omit (or pass -1) for the playbook threshold.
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
    r = pricing.gaps(float(min_gap_pct), v["id"] if v else "", ops)
    return {"ok": True, "threshold_pct": r["threshold_pct"], "margin_floor_pct": r["margin_floor_pct"], "gaps": [_brief(g) for g in r["gaps"][:8]],
            "in_line_skus": r["in_line"], "watched_skus": r["watched_skus"], "note": r["note"],
            "how_to_act": "match/promo/raise: use propose_price_change (always needs the manager's OK). ask_vendor_funding: read the vendor_ask task goal back and "
                          "use create_task with agent anchor and the counterparty_id given.",  # fmt: skip
            "_title": f"get_price_gaps {v['name'] if v else ''}".strip()}  # fmt: skip


def _apply_price(t: Txn, args: dict) -> tuple[dict, str]:
    sid, price = args["sku_id"], float(args["new_price_inr"])
    snaps = [t.snapshot("supply_skus", sid), t.snapshot("price_watch", sid)]
    g = t.get("g_skus", sid)  # growth data keeps its own copy of the price (pet care)
    if g:
        snaps.append(t.snapshot("g_skus", sid))
    sku, pw = t.get("supply_skus", sid), t.get("price_watch", sid)
    old = sku["price_inr"]
    t.update("supply_skus", sid, {"price_inr": price})
    if pw:
        hist = list(pw.get("our_history") or [])
        t.update("price_watch", sid, {"our_history": (hist[:-1] if hist else []) + [price]})
    if g:
        t.update("g_skus", sid, {"price_inr": int(round(price))})
    return {"restore": [s for s in snaps if s]}, f"price change {sku['name']}: Rs {old:.0f} to Rs {price:.0f}"


register_applier("price_change")(_apply_price)


@tool(write=True)
def propose_price_change(ctx: CallContext, sku: str, new_price_inr: float, reason: str = "", confirmed: bool = False) -> dict[str, Any]:
    """Propose a new selling price for a SKU. It is never applied on the call: it always goes to the category manager's approvals with its margin impact, and a price below the margin floor says so. Read the SKU, old and new price and margin back and get a clear yes first.

    Args:
        sku: SKU id or name, for example MUN-T1.
        new_price_inr: Proposed selling price in rupees.
        reason: One short sentence on why (for example the competitor price being matched).
        confirmed: True only after the manager said a clear yes to the read-back.
    """
    if not confirmed:
        return refuse()
    ops = get_store()
    if not _has_data(ops):
        return NO_DATA
    row = resolve_sku(ops, sku)
    if not row:
        return {"ok": False, "error": f"No SKU matches '{sku}'."}
    price = round(float(new_price_inr), 2)
    if price <= 0:
        return {"ok": False, "error": "The new price must be more than zero."}
    if price == float(row["price_inr"]):
        return {"ok": False, "error": f"{row['name']} is already priced at Rs {price:.0f}."}
    a = next((x for x in replenishment.assess_all(ops) if x["sku_id"] == row["id"]), None)
    ev = pricing.evaluate_change(row, price, (a["avg_daily_units"] if a else 0) * 7)
    sc, floor = ev["scenario"], ev["floor_check"]
    old = float(row["price_inr"])
    if not floor["ok"]:
        check = floor  # below the margin floor: the approval cites the floor
    else:
        check = rules._res(False, "pricing.manager_review", None, price,
                           f"A price change from Rs {old:.0f} to Rs {price:.0f} (margin {pricing.margin_pct(old, row['cost_inr'])}% to {sc['new_margin_pct']}%).")  # fmt: skip
    summary = (f"Price change: {row['name']} Rs {old:.0f} to Rs {price:.0f}, margin {pricing.margin_pct(old, row['cost_inr'])}% to {sc['new_margin_pct']}%, "
               f"about {'+' if sc['weekly_margin_change_inr'] >= 0 else ''}{inr(sc['weekly_margin_change_inr'])} a week")  # fmt: skip
    impact = {**sc, "elasticity_guess": row["elasticity"], "old_price_inr": old, "old_margin_pct": pricing.margin_pct(old, row["cost_inr"])}
    payload = {"args": {"sku_id": row["id"], "new_price_inr": price}, "sku": row["name"], "vendor_id": row["vendor_id"], "reason": reason, "margin_impact": impact}
    ap = create_approval(ctx, "price_change", ctx.agent, payload, check, summary)
    r = approval_result(ap, check)
    r.update({"sku": row["name"], "old_price_inr": old, "new_price_inr": price, "new_margin_pct": sc["new_margin_pct"], "old_margin_pct": impact["old_margin_pct"],
              "below_margin_floor": not floor["ok"], "weekly_margin_change_text": inr(sc["weekly_margin_change_inr"]),
              "weekly_units_before": sc["weekly_units_before"], "weekly_units_after": sc["weekly_units_after"], "note": ev["note"],
              "_title": f"propose_price_change {row['id']} Rs {old:.0f} to Rs {price:.0f} → approval needed"})  # fmt: skip
    return r

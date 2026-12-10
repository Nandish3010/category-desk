"""Competitor price-gap maths (Round 4). Pure Python; the model explains these numbers and acts through tools.

For every watched SKU: our price against the lowest competitor, the margin and weekly margin if we matched, and one suggested action
with its reasoning. Elasticity is a GUESS per SKU (units change by (new price / old price) ^ elasticity); every output says so.

Action rules, first match wins (gap = how much costlier we are than the lowest competitor; X = playbook pricing.gap_alert_pct):
- Costlier by more than X and stock is short (it runs out before a new order could land): HOLD. Discounting would only sell out faster.
- Costlier by more than X and matching would take the margin below the margin floor (negotiation.margin_floor_pct): ASK THE VENDOR TO FUND
  the difference per unit (never match below the floor on our own).
- Costlier by more than X and matching raises weekly margin (the extra units pay for the lower price): MATCH.
- Costlier by at least promo_gap_pct and matching lowers weekly margin: PROMO, a short price match for promo_days to defend volume.
- Costlier by more than X, smaller gap, matching lowers margin: HOLD, the gap is small and matching gives margin away.
- Cheaper than the lowest competitor by more than X and a small rise adds margin: RAISE.
- Anything else: HOLD (in line with the market).
"""

from __future__ import annotations

from typing import Any

from . import replenishment, rules
from .store import Ops, get_store

DISCLAIMER = "Elasticity is a guess per SKU; demand is the replenishment forecast. Quote the margin impact as an estimate."


def cfg() -> dict[str, Any]:
    return rules.playbook()["pricing"]


def margin_floor() -> float:
    return float(rules.playbook()["negotiation"]["margin_floor_pct"])


def margin_pct(price: float, cost: float) -> float:
    return round((price - cost) / price * 100, 1) if price else 0.0


def units_ratio(old: float, new: float, elasticity: float) -> float:
    if not old or not new:
        return 1.0
    return max(0.2, min(3.0, (new / old) ** elasticity))


def scenario(price: float, new_price: float, cost: float, weekly_units: float, elasticity: float) -> dict[str, Any]:
    """Weekly units and margin before and after moving the price (constant elasticity)."""
    ratio = units_ratio(price, new_price, elasticity)
    after_units = weekly_units * ratio
    before_margin = weekly_units * (price - cost)
    after_margin = after_units * (new_price - cost)
    return {"new_price_inr": new_price, "new_margin_pct": margin_pct(new_price, cost), "margin_per_unit_before_inr": round(price - cost, 1),
            "margin_per_unit_after_inr": round(new_price - cost, 1), "weekly_units_before": round(weekly_units), "weekly_units_after": round(after_units),
            "weekly_margin_before_inr": round(before_margin), "weekly_margin_after_inr": round(after_margin),
            "weekly_margin_change_inr": round(after_margin - before_margin), "below_margin_floor": margin_pct(new_price, cost) < margin_floor()}  # fmt: skip


def competitor_moves(competitors: list[dict]) -> list[dict[str, Any]]:
    """Each competitor's price now and its change over the last 3 weeks."""
    out = []
    for c in competitors:
        hist = c.get("history") or []
        ago = hist[-4] if len(hist) >= 4 else c["price"]
        out.append({"name": c["name"], "price_inr": c["price"], "change_3_weeks_pct": round((c["price"] - ago) / ago * 100, 1) if ago else 0.0})
    return out


def analyze(sku: dict, watch: dict, weekly_units: float, stock_short: bool, stockout_in_days: float | None = None) -> dict[str, Any]:
    c = cfg()
    gap_x = float(c["gap_alert_pct"])
    price, cost, e = float(sku["price_inr"]), float(sku["cost_inr"]), float(sku["elasticity"])
    comps = watch["competitors"]
    lowest = min(comps, key=lambda x: x["price"])
    avg = sum(x["price"] for x in comps) / len(comps)
    gap = round((price / lowest["price"] - 1) * 100, 1)
    position = "costlier" if gap > gap_x else "cheaper" if gap < -gap_x else "in line"
    base = {
        "sku_id": sku["id"], "name": sku["name"], "vendor_id": sku["vendor_id"], "our_price_inr": price, "cost_inr": cost,
        "our_margin_pct": margin_pct(price, cost), "lowest_competitor": {"name": lowest["name"], "price_inr": lowest["price"]},
        "average_competitor_price_inr": round(avg), "gap_pct": gap, "gap_vs_average_pct": round((price / avg - 1) * 100, 1), "position": position,
        "competitors": competitor_moves(comps), "elasticity_guess": e, "weekly_units": round(weekly_units),
        "weekly_revenue_inr": round(weekly_units * price), "stock_is_short": stock_short, "margin_floor_pct": margin_floor(),
        "price_history_weeks": watch.get("our_history") or [],
    }  # fmt: skip
    match = scenario(price, lowest["price"], cost, weekly_units, e) if lowest["price"] != price else None
    out = {**base, "match": match, "action": "hold", "suggested_price_inr": price, "reasoning": [], "vendor_funding": None, "urgent": False}
    why: list[str] = out["reasoning"]
    if position == "costlier" and match:
        out["urgent"] = gap >= float(c["urgent_gap_pct"])
        why.append(f"We are {gap:.1f}% costlier than {lowest['name']} (Rs {lowest['price']:.0f} against our Rs {price:.0f}).")
        if stock_short:
            out["action"] = "hold"
            why.append(f"Stock is short (about {stockout_in_days:.0f} days left), so a lower price would only sell out sooner. Restock first.")
            out["urgent"] = False
        elif match["below_margin_floor"]:
            per_unit = max(0.0, cost - lowest["price"] * (1 - margin_floor() / 100))
            weeks = int(c["funding_weeks"])
            out["action"] = "ask_vendor_funding"
            out["vendor_funding"] = {"per_unit_inr": round(per_unit, 1), "weekly_inr": round(per_unit * match["weekly_units_after"]), "weeks": weeks,
                                     "total_inr": round(per_unit * match["weekly_units_after"] * weeks), "match_price_inr": lowest["price"]}  # fmt: skip
            out["suggested_price_inr"] = lowest["price"]
            why.append(f"Matching leaves a {match['new_margin_pct']}% margin, below our {margin_floor():.0f}% floor, so we cannot match on our own.")
            why.append(f"The vendor would need to fund about Rs {per_unit:.1f} a unit (about Rs {out['vendor_funding']['weekly_inr']} a week) to keep us at the floor.")
        elif match["weekly_margin_change_inr"] >= 0:
            out["action"] = "match"
            out["suggested_price_inr"] = lowest["price"]
            why.append(f"Matching keeps the margin at {match['new_margin_pct']}% and, if demand responds as guessed, adds about Rs {match['weekly_margin_change_inr']} a week "
                       f"({match['weekly_units_before']} to {match['weekly_units_after']} units).")  # fmt: skip
        elif gap >= float(c["promo_gap_pct"]):
            out["action"] = "promo"
            out["suggested_price_inr"] = lowest["price"]
            days = int(c["promo_days"])
            why.append(f"Matching costs about Rs {-match['weekly_margin_change_inr']} a week of margin, but the gap is wide enough that shoppers will switch.")
            why.append(f"Run it as a {days} day promo at Rs {lowest['price']:.0f} (about Rs {round(-match['weekly_margin_change_inr'] * days / 7)} of margin given up), then review.")
        else:
            out["action"] = "hold"
            why.append(f"Matching would give away about Rs {-match['weekly_margin_change_inr']} a week of margin for a small gap, so hold and watch.")
    elif position == "cheaper":
        target = round(lowest["price"] * 0.99)
        target = min(target, round(price * 1.10))
        rise = scenario(price, float(target), cost, weekly_units, e) if target > price else None
        why.append(f"We are {-gap:.1f}% cheaper than the lowest competitor ({lowest['name']} at Rs {lowest['price']:.0f}).")
        if rise and rise["weekly_margin_change_inr"] > 0:
            out["action"], out["suggested_price_inr"], out["raise"] = "raise", float(target), rise
            why.append(f"Raising to Rs {target} adds about Rs {rise['weekly_margin_change_inr']} a week of margin even after the units we may lose.")
        else:
            why.append("A rise would lose more margin in units than it earns, so hold.")
    else:
        why.append(f"Within {gap_x:.0f}% of the lowest competitor ({gap:+.1f}%): in line with the market, hold.")
    return out


def vendor_contact(ops: Ops, vendor_id: str) -> str | None:
    """Counterparty id of the person to call at a vendor (what create_task needs)."""
    cp = next((c for c in ops.find("counterparties", order_by="id") if c.get("org_id") == vendor_id and c["kind"] in ("brand", "vendor")), None)
    return cp["id"] if cp else None


def vendor_task_goal(g: dict[str, Any], vendor_name: str) -> str:
    f = g["vendor_funding"]
    return (f"Ask {vendor_name} to fund a price match on {g['name']}: the lowest competitor ({g['lowest_competitor']['name']}) sells it at Rs {f['match_price_inr']:.0f}, "
            f"our price is Rs {g['our_price_inr']:.0f}. Matching leaves {g['match']['new_margin_pct']}% margin, below our {g['margin_floor_pct']:.0f}% floor. "
            f"Ask for support of about Rs {f['per_unit_inr']:.1f} a unit for {f['weeks']} weeks (about Rs {f['weekly_inr']} a week at the expected volume). "
            "Do not agree any price change yourself; note what they offer and say the category manager will confirm.")  # fmt: skip


def gaps(min_gap_pct: float | None = None, vendor_id: str = "", ops: Ops | None = None) -> dict[str, Any]:
    """Price-gap report for every watched SKU, most important first. min_gap_pct overrides the playbook alert threshold for filtering."""
    ops = ops or get_store()
    rows = {r["sku_id"]: r for r in replenishment.assess_all(ops)}
    names = {v["id"]: v["name"] for v in ops.find("vendors")}
    out = []
    for w in ops.find("price_watch", order_by="id"):
        sku = ops.get("supply_skus", w["id"])
        if not sku or (vendor_id and sku["vendor_id"] != vendor_id):
            continue
        r = rows.get(sku["id"], {})
        g = analyze(sku, w, (r.get("avg_daily_units") or 0) * 7, bool(r.get("stocks_out_before_delivery")), r.get("stockout_in_days"))
        g["vendor"] = names.get(sku["vendor_id"], sku["vendor_id"])
        if g["action"] == "ask_vendor_funding":
            cp = vendor_contact(ops, sku["vendor_id"])
            g["vendor_ask"] = {"agent": "anchor", "counterparty_id": cp, "task_goal": vendor_task_goal(g, g["vendor"])} if cp else None
        out.append(g)
    thr = cfg()["gap_alert_pct"] if min_gap_pct is None or min_gap_pct < 0 else min_gap_pct
    flagged = [g for g in out if abs(g["gap_pct"]) > thr]
    flagged.sort(key=lambda g: (not g["urgent"], g["action"] == "hold", -abs(g["gap_pct"]) * g["weekly_revenue_inr"]))
    return {"threshold_pct": thr, "gaps": flagged, "in_line": [g["sku_id"] for g in out if g not in flagged], "watched_skus": len(out),
            "margin_floor_pct": margin_floor(), "note": DISCLAIMER}  # fmt: skip


def evaluate_change(sku: dict, new_price: float, weekly_units: float) -> dict[str, Any]:
    """Margin impact of moving our price to new_price, and the floor check."""
    sc = scenario(float(sku["price_inr"]), float(new_price), float(sku["cost_inr"]), weekly_units, float(sku["elasticity"]))
    chk = rules.check_margin(sc["new_margin_pct"])
    return {"scenario": sc, "floor_check": chk, "elasticity_guess": sku["elasticity"], "note": DISCLAIMER}

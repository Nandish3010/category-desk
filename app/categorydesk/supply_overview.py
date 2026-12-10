"""Command-center items for replenishment and pricing (Round 4): urgent ones for "Decide now", the rest for "Keep an eye on".

Built by overview.py (its _action / _open_call helpers are passed in so there is no import cycle). Every figure comes from
replenishment.py and pricing.py; a pack without supply data returns nothing.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from . import pricing, replenishment
from .growth.calc import inr

MAX_STOCKOUT_ACTIONS = 3
MAX_PRICE_ACTIONS = 2
ACTION_LABEL = {"match": "match the price", "promo": "run a short promo", "ask_vendor_funding": "ask the vendor to fund a match",
                "raise": "raise the price", "hold": "hold"}  # fmt: skip


def _manager(ctx: Any) -> dict | None:
    return ctx.cps.get("MGR-01") or next((c for c in ctx.cps.values() if c.get("kind") == "manager"), None)


def _stockout_why(r: dict) -> str:
    left = f"{r['stockout_in_days']:.0f} days" if r["stockout_in_days"] is not None else "more than 60 days"
    bits = [f"{r['on_hand_units']} on hand, {r['inbound_units']} on order, runs out in about {left}"]
    if r["stocks_out_before_delivery"]:
        bits.append(f"vendor lead time is {r['lead_time_days']} days")
    if r["draft_po"]:
        bits.append(f"draft {r['draft_po']} is waiting to be submitted")
    elif r["suggested_units"]:
        bits.append(f"suggested order {r['suggested_cartons']} cartons ({inr(r['suggested_order_value_inr'])})")
    return "; ".join(bits)


def actions(ctx: Any, action: Callable, open_call: Callable) -> list[dict]:
    """Critical stock-outs and urgent price gaps."""
    mgr = _manager(ctx)
    out = []
    crit = [r for r in replenishment.assess_all() if r["severity"] == "critical"][:MAX_STOCKOUT_ACTIONS]
    for r in crit:
        out.append(action(ctx, f"stockout:{r['sku_id']}", "stockout", "high", "compass",
                          f"{r['name']} runs out on {r['stockout_date']}", _stockout_why(r),
                          [open_call(mgr, "compass", "Ask Compass to order")], mgr, "replenishment.po_value_limit_inr",
                          f"Order about {r['suggested_cartons']} cartons now; the vendor needs {r['lead_time_days']} days, so also ask for a fast dispatch.",
                          None, r["stockout_date"]))  # fmt: skip
    for g in [g for g in pricing.gaps()["gaps"] if g["urgent"]][:MAX_PRICE_ACTIONS]:
        out.append(action(ctx, f"price_gap:{g['sku_id']}", "price_gap", "medium", "compass",
                          f"{g['name']}: {g['gap_pct']:.0f}% costlier than {g['lowest_competitor']['name']}", " ".join(g["reasoning"][:2]),
                          [open_call(mgr, "compass", "Ask Compass")], mgr, "negotiation.margin_floor_pct",
                          f"Suggested: {ACTION_LABEL.get(g['action'], g['action'])}.", None, None))  # fmt: skip
    return out


def focus(ctx: Any, open_call: Callable) -> list[dict]:
    """Stock-out risks not already in Decide now, and price gaps with a suggested action."""
    mgr = _manager(ctx)
    btn = open_call(mgr, "compass", "Ask Compass") or {"label": "Open in Growth", "op": "open_view", "view": "growth"}
    items = []
    rows = [r for r in replenishment.assess_all() if r["severity"] != "ok"]
    in_decide_now = {r["sku_id"] for r in [r for r in rows if r["severity"] == "critical"][:MAX_STOCKOUT_ACTIONS]}
    for r in rows:
        if r["sku_id"] in in_decide_now:
            continue
        items.append({"kind": "stockout", "title": f"{r['name']}: {'reorder now' if r['severity'] in ('high', 'critical') else 'getting low'}",
                      "why": [_stockout_why(r)], "score": None, "agent": "compass", "button": btn,
                      "_sev": 45 if r["severity"] in ("high", "critical") else 25})  # fmt: skip
    gaps = pricing.gaps()["gaps"]
    urgent_now = {g["sku_id"] for g in [g for g in gaps if g["urgent"]][:MAX_PRICE_ACTIONS]}
    for g in gaps:
        if g["sku_id"] in urgent_now or g["action"] == "hold":
            continue
        items.append({"kind": "pricegap", "title": f"{g['name']}: {g['gap_pct']:+.1f}% vs {g['lowest_competitor']['name']}",
                      "why": [f"suggested: {ACTION_LABEL.get(g['action'], g['action'])}", g["reasoning"][-1]], "score": None, "agent": "compass",
                      "button": btn, "_sev": 30 if g["position"] == "costlier" else 15})  # fmt: skip
    return items

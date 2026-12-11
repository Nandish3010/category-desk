"""Replenishment maths (Round 4). Pure Python: the model only explains these numbers and acts through tools.

Method, in plain words (also returned to the model as `method`):
- Weekday pattern: each weekday's average over the last 8 weeks divided by the overall average (so Saturday can be 1.2).
- Level: a weighted moving average (newest day weighs 14, oldest 1) of the last 14 weekday-adjusted days, moved forward to today.
- Trend: average of the last 14 adjusted days minus the 14 before, per day. It is carried forward for at most 14 days, then held flat.
- Forecast for a date = (level + trend x days ahead) x that weekday's factor.
- Days of cover: stock on hand plus purchase orders that are on their way, run down day by day against the forecast.
- Reorder point = forecast demand over the vendor lead time + safety stock (safety_days of demand, playbook).
- Suggested order = forecast demand over lead time + order cycle + safety stock, minus stock on hand and on order, rounded UP to the
  case pack. Nothing is suggested while the position is still above the reorder point. The vendor MOQ is met on the whole PO.
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta
from typing import Any

from . import clock, rules
from .store import Ops, get_store

METHOD = ("Forecast = weekday pattern x (weighted moving average of the last 14 days + trend, carried at most 14 days). "
          "Reorder point = demand over the vendor lead time + safety days. Suggested order tops the position up to lead time + order cycle + "
          "safety, rounded up to the case pack; the vendor MOQ is met on the whole PO.")
SEVERITY_RANK = {"critical": 0, "high": 1, "watch": 2, "ok": 3}
LEVEL_DAYS = 14
TREND_CARRY_DAYS = 14
PO_OPEN_STATUSES = ("raised", "dispatched", "rescheduled")  # on its way (draft and received/grn_done are not)


def today() -> date:
    """Local calendar date (the one the demo data is seeded with), moved by the test clock offset."""
    off = round((clock.now() - datetime.now(UTC)).total_seconds() / 86400)
    return date.today() + timedelta(days=off)


def cfg() -> dict[str, Any]:
    return rules.playbook()["replenishment"]


# ---------------- pure maths ----------------


def weekday_factors(units: list[float], end: date, weeks: int = 8) -> list[float]:
    """Factor per weekday (Monday=0) from the last `weeks` weeks of `units` (the last value is for `end`)."""
    recent = list(units[-weeks * 7:])
    n = len(recent)
    sums, counts = [0.0] * 7, [0] * 7
    for i, v in enumerate(recent):
        wd = (end - timedelta(days=n - 1 - i)).weekday()
        sums[wd] += v
        counts[wd] += 1
    overall = sum(recent) / n if n else 0.0
    if not overall or min(counts) < 4:
        return [1.0] * 7
    f = [(sums[d] / counts[d]) / overall for d in range(7)]
    mean_f = sum(f) / 7
    return [x / mean_f for x in f]


def fit(units: list[float], end: date) -> dict[str, Any]:
    """Level (units/day, weekday-adjusted, as of `end`), trend per day and weekday factors."""
    f = weekday_factors(units, end)
    n = len(units)
    adj = [u / (f[(end - timedelta(days=n - 1 - i)).weekday()] or 1.0) for i, u in enumerate(units)]
    last = adj[-LEVEL_DAYS:]
    w = list(range(1, len(last) + 1))
    wma = sum(a * b for a, b in zip(last, w, strict=True)) / sum(w)
    age = (len(last) - 1) / 3  # average age in days of what the weights look at
    prior = adj[-2 * LEVEL_DAYS:-LEVEL_DAYS]
    slope = 0.0
    if len(prior) == LEVEL_DAYS:
        slope = (sum(last) / len(last) - sum(prior) / len(prior)) / LEVEL_DAYS
    level = max(0.0, wma + slope * age)
    return {"level": level, "trend_per_day": slope, "factors": f, "end": end}


def forecast_days(model: dict[str, Any], start: date, days: int) -> list[float]:
    """Forecast units for each of `days` dates from `start` (dates after model['end'])."""
    out = []
    for i in range(days):
        d = start + timedelta(days=i)
        ahead = (d - model["end"]).days
        base = max(0.0, model["level"] + model["trend_per_day"] * min(max(ahead, 0), TREND_CARRY_DAYS))
        out.append(base * model["factors"][d.weekday()])
    return out


def simulate_cover(on_hand: float, daily: list[float], inbound: list[tuple[int, float]]) -> tuple[float | None, float]:
    """Run stock down against the daily forecast. inbound = [(day offset from today, units)], delivered at the start of that day.

    Returns (days until stock-out or None if it lasts the whole horizon, units left at the end of the horizon)."""
    arrivals: dict[int, float] = {}
    for off, u in inbound:
        arrivals[max(0, off)] = arrivals.get(max(0, off), 0.0) + u
    stock = float(on_hand)
    for d, need in enumerate(daily):
        stock += arrivals.get(d, 0.0)
        if need > stock:
            return round(d + (stock / need if need else 0.0), 1), 0.0
        stock -= need
    return None, stock


def round_up(units: float, case_pack: int) -> int:
    cp = max(1, int(case_pack))
    return int(math.ceil(max(0.0, units) / cp - 1e-9)) * cp


def suggest_units(position: float, demand_lead: float, demand_cycle: float, safety: float, case_pack: int) -> dict[str, Any]:
    """(s, S) policy: order only when the position is at or below the reorder point; order up to lead + cycle + safety.
    The vendor MOQ is a minimum for the whole PO, so it is applied when the PO is built (build_lines), not per SKU."""
    rop = demand_lead + safety
    if position > rop:
        return {"reorder_point": rop, "units": 0, "raw_need": 0.0}
    need = demand_lead + demand_cycle + safety - position
    return {"reorder_point": rop, "units": round_up(need, case_pack), "raw_need": need}


def severity_of(stockout_in: float | None, lead: int, reorder_needed: bool) -> str:
    if stockout_in is not None and stockout_in < lead:
        return "critical"  # an order placed today lands after the shelf is empty
    if reorder_needed and stockout_in is not None and stockout_in <= lead + 7:
        return "high"
    return "watch" if reorder_needed else "ok"


# ---------------- store access ----------------


def _vendor_facts(ops: Ops, vendor_id: str) -> dict[str, Any]:
    row = ops.get("supply_vendors", vendor_id) or {}
    terms = ops.get("terms", vendor_id) or {}
    c = cfg()
    return {"lead_time_days": int(row.get("lead_time_days") or 7), "cycle_days": int(row.get("cycle_days") or c["default_cycle_days"]),
            "moq_units": int(terms.get("moq_units") or row.get("moq_units") or 0)}  # fmt: skip


def _po_lines(ops: Ops, po: dict, po_sku: dict[str, str], skus: dict[str, dict]) -> list[tuple[str, int]]:
    """(sku id, units) per line of a purchase order: its supply_pos row, else the demo PO's SKU x case pack."""
    sp = ops.get("supply_pos", po["id"])
    if sp:
        return [(ln["sku_id"], int(ln["units"])) for ln in (sp.get("lines") or [])]
    sku_id = po_sku.get(po["id"])
    if sku_id and sku_id in skus:
        cartons = po["qty_dispatched"] if po["status"] in ("dispatched", "rescheduled") and po.get("qty_dispatched") else po["qty_ordered"]
        return [(sku_id, int(cartons) * int(skus[sku_id]["case_pack"]))]
    return []


def _eta_offset(po: dict, vendor: dict, now: date) -> int:
    eta = (po.get("eta") or "")[:10]
    try:
        return (date.fromisoformat(eta) - now).days
    except ValueError:
        return vendor["lead_time_days"]


def inbound_and_received(ops: Ops, pack_po_sku: dict[str, str], skus: dict[str, dict], now: date) -> tuple[dict, dict]:
    """({sku: [{po_id, units, day_offset}]} for POs on their way, {sku: units received since the stock snapshot})."""
    inbound: dict[str, list[dict]] = {}
    received: dict[str, int] = {}
    for po in ops.find("purchase_orders", order_by="id"):
        lines = _po_lines(ops, po, pack_po_sku, skus)
        if not lines:
            continue
        vend = _vendor_facts(ops, po["vendor_id"])
        if po["status"] in PO_OPEN_STATUSES:
            for sku_id, units in lines:
                inbound.setdefault(sku_id, []).append({"po_id": po["id"], "units": units, "day_offset": _eta_offset(po, vend, now),
                                                        "eta": (po.get("eta") or "")[:10], "status": po["status"]})  # fmt: skip
        elif po["status"] == "grn_done" and po["qty_ordered"]:
            share = (po.get("qty_received") or 0) / po["qty_ordered"]
            for sku_id, units in lines:
                received[sku_id] = received.get(sku_id, 0) + int(round(units * share))
    return inbound, received


def assess_sku(sku: dict, vendor: dict, vendor_name: str, inbound: list[dict], received_units: int, now: date,
               draft_po: str | None = None) -> dict[str, Any]:  # fmt: skip
    """Everything the manager needs about one SKU's stock: cover, stock-out date, reorder point, suggested order, risk."""
    c = cfg()
    units = [float(u) for u in (sku.get("daily_units") or [])]
    end = date.fromisoformat(sku["history_end"])
    model = fit(units, end)
    horizon = int(c["horizon_days"])
    daily = forecast_days(model, now, horizon)
    lead, cycle = vendor["lead_time_days"], vendor["cycle_days"]
    on_hand = int(sku["on_hand"]) + received_units
    inbound_units = sum(i["units"] for i in inbound)
    stockout_in, _ = simulate_cover(on_hand, daily, [(i["day_offset"], i["units"]) for i in inbound])
    cover_on_hand, _ = simulate_cover(on_hand, daily, [])
    avg_daily = sum(daily[:7]) / 7
    demand_lead = sum(daily[:lead])
    demand_cycle = sum(daily[lead:lead + cycle])
    safety = avg_daily * c["safety_days"]
    position = on_hand + inbound_units
    sug = suggest_units(position, demand_lead, demand_cycle, safety, sku["case_pack"])
    reorder_needed = position <= sug["reorder_point"]
    sev = severity_of(stockout_in, lead, reorder_needed)
    shortfall_days = max(0.0, lead - stockout_in) if stockout_in is not None else 0.0
    at_risk_inr = int(round(shortfall_days * avg_daily * sku["price_inr"]))
    cp = int(sku["case_pack"])
    trend_pct_wk = round(100 * model["trend_per_day"] * 7 / model["level"], 1) if model["level"] else 0.0
    out = {
        "sku_id": sku["id"], "name": sku["name"], "vendor_id": sku["vendor_id"], "vendor": vendor_name, "subcategory": sku["subcategory"],
        "on_hand_units": on_hand, "inbound_units": inbound_units, "inbound": inbound, "position_units": position,
        "forecast_units_next_7_days": int(round(sum(daily[:7]))), "avg_daily_units": round(avg_daily, 1),
        "trend_pct_per_week": trend_pct_wk,
        "days_of_cover_on_hand": cover_on_hand, "days_of_cover": stockout_in,  # None = lasts beyond the horizon
        "stockout_in_days": stockout_in,
        "stockout_date": (now + timedelta(days=int(stockout_in))).isoformat() if stockout_in is not None else None,
        "lead_time_days": lead, "order_cycle_days": cycle, "safety_stock_units": int(round(safety)),
        "reorder_point_units": int(round(sug["reorder_point"])), "reorder_needed": reorder_needed,
        "case_pack": cp, "vendor_moq_units": vendor["moq_units"],
        "suggested_units": sug["units"], "suggested_cartons": sug["units"] // cp,
        "cost_inr": sku["cost_inr"], "suggested_order_value_inr": int(round(sug["units"] * sku["cost_inr"])),
        "severity": sev, "stocks_out_before_delivery": sev == "critical", "days_out_of_stock_even_if_ordered_today": round(shortfall_days, 1),
        "sales_at_risk_inr": at_risk_inr, "draft_po": draft_po, "price_inr": sku["price_inr"],
    }  # fmt: skip
    out["why"] = _why(out)
    return out


def _why(r: dict) -> str:
    cover = "does not run out within 60 days" if r["stockout_in_days"] is None else f"runs out in about {r['stockout_in_days']:.0f} days ({r['stockout_date']})"
    inb = f", with {r['inbound_units']} units already on order" if r["inbound_units"] else ""
    parts = [f"{r['on_hand_units']} units on hand{inb}; selling about {r['avg_daily_units']:.0f} a day"
             + (f" and {'growing' if r['trend_pct_per_week'] > 0 else 'falling'} {abs(r['trend_pct_per_week']):.0f}% a week" if abs(r["trend_pct_per_week"]) >= 3 else "")
             + f"; {cover}"]  # fmt: skip
    if r["stocks_out_before_delivery"]:
        gap = max(1, round(r["days_out_of_stock_even_if_ordered_today"]))
        parts.append(f"the vendor needs {r['lead_time_days']} days, so even an order today leaves about {gap} day{'s' if gap != 1 else ''} empty")
    elif r["reorder_needed"]:
        parts.append(f"below the reorder point of {r['reorder_point_units']} units (lead time {r['lead_time_days']} days)")
    return "; ".join(parts) + "."


def load_world(ops: Ops | None = None, now: date | None = None) -> dict[str, Any]:
    """All replenishment rows in one read: skus, vendor facts, inbound, received. Empty skus = the pack has no supply data."""
    from .packs import get_pack

    ops = ops or get_store()
    now = now or today()
    skus = {s["id"]: s for s in ops.find("supply_skus", order_by="id")}
    names = {v["id"]: v["name"] for v in ops.find("vendors")}
    inbound, received = inbound_and_received(ops, get_pack().supply.get("po_sku", {}), skus, now)
    drafts: dict[str, str] = {}
    for sp in ops.find("supply_pos", {"status": "draft"}):
        for ln in sp.get("lines") or []:
            drafts.setdefault(ln["sku_id"], sp["id"])
    return {"skus": skus, "names": names, "inbound": inbound, "received": received, "drafts": drafts, "now": now}


def assess_all(ops: Ops | None = None, now: date | None = None) -> list[dict[str, Any]]:
    """Every SKU assessed and ranked: severity first, then sales at risk, then the sooner stock-out."""
    ops = ops or get_store()
    w = load_world(ops, now)
    out = []
    for sku in w["skus"].values():
        vendor = _vendor_facts(ops, sku["vendor_id"])
        out.append(assess_sku(sku, vendor, w["names"].get(sku["vendor_id"], sku["vendor_id"]), w["inbound"].get(sku["id"], []),
                              w["received"].get(sku["id"], 0), w["now"], w["drafts"].get(sku["id"])))  # fmt: skip
    out.sort(key=lambda r: (SEVERITY_RANK[r["severity"]], -r["sales_at_risk_inr"], r["stockout_in_days"] if r["stockout_in_days"] is not None else 1e9, r["sku_id"]))
    return out


def risks(within_days: int = 7, vendor_id: str = "", ops: Ops | None = None) -> dict[str, Any]:
    """Ranked stock-out risk list: SKUs that run out within `within_days` (even counting stock on order) plus those at the reorder point."""
    rows = assess_all(ops)
    if vendor_id:
        rows = [r for r in rows if r["vendor_id"] == vendor_id]
    this_window = [r for r in rows if r["stockout_in_days"] is not None and r["stockout_in_days"] <= within_days]
    window_ids = {r["sku_id"] for r in this_window}
    reorder_soon = [r for r in rows if r["reorder_needed"] and r["sku_id"] not in window_ids]
    return {"within_days": within_days, "stocks_out_in_window": this_window, "reorder_soon": reorder_soon,
            "counts": {"critical": sum(r["severity"] == "critical" for r in rows), "high": sum(r["severity"] == "high" for r in rows),
                       "watch": sum(r["severity"] == "watch" for r in rows), "skus": len(rows)},
            "method": METHOD}  # fmt: skip


# ---------------- purchase order drafting ----------------


def build_lines(sku_rows: list[dict[str, Any]], vendor: dict[str, Any], qty_units: int | None = None) -> dict[str, Any]:
    """Lines for one draft PO from assessed SKUs of ONE vendor. qty_units applies to a single SKU (rounded up to its case pack).
    With no quantity each SKU takes its suggested order (SKUs with nothing suggested are left out); the MOQ is met on the PO total."""
    lines = []
    for r in sku_rows:
        if qty_units is not None:
            units = round_up(qty_units, r["case_pack"])
        else:
            units = r["suggested_units"]
        if units <= 0:
            continue
        lines.append({"sku_id": r["sku_id"], "name": r["name"], "units": units, "case_pack": r["case_pack"], "cartons": units // r["case_pack"],
                      "suggested_units": r["suggested_units"], "unit_cost_inr": r["cost_inr"],
                      "line_value_inr": int(round(units * r["cost_inr"]))})  # fmt: skip
    moq_note = ""
    total = sum(ln["units"] for ln in lines)
    if lines and vendor["moq_units"] and total < vendor["moq_units"]:
        top = max(lines, key=lambda ln: ln["units"])
        add = round_up(vendor["moq_units"] - total, top["case_pack"])
        top["units"] += add
        top["cartons"] = top["units"] // top["case_pack"]
        top["line_value_inr"] = int(round(top["units"] * top["unit_cost_inr"]))
        top["suggested_units"] = top["units"]  # the vendor's minimum is the baseline the forecast tolerance is judged against
        total = sum(ln["units"] for ln in lines)
        moq_note = f"raised to the vendor minimum order of {vendor['moq_units']} units"
    return {"lines": lines, "total_units": total, "value_inr": sum(ln["line_value_inr"] for ln in lines),
            "cartons": sum(ln["cartons"] for ln in lines), "moq_note": moq_note}  # fmt: skip


def off_forecast(lines: list[dict[str, Any]], tolerance_pct: float | None = None) -> list[dict[str, Any]]:
    """Lines whose quantity is more than the tolerance away from the suggested quantity (suggested 0 = anything is off-forecast)."""
    tol = cfg()["forecast_tolerance_pct"] if tolerance_pct is None else tolerance_pct
    out = []
    for ln in lines:
        sug = ln.get("suggested_units") or 0
        dev = None if not sug else round((ln["units"] - sug) / sug * 100, 1)
        if dev is None or abs(dev) > tol:
            out.append({"sku_id": ln["sku_id"], "name": ln["name"], "units": ln["units"], "suggested_units": sug, "deviation_pct": dev})
    return out


def _rs(n: float) -> str:
    from .growth.calc import inr_full

    return inr_full(n)


def po_checks(po_row: dict[str, Any]) -> dict[str, Any]:
    """Playbook checks for submitting a supply PO: value limit and forecast tolerance. First failing check names the rule."""
    c = cfg()
    limit = c["po_value_limit_inr"]
    value = po_row["value_inr"]
    value_ok = value <= limit
    off = off_forecast(po_row["lines"])
    vc = rules._res(value_ok, "replenishment.po_value_limit_inr", limit, value,
                    f"This order is worth {_rs(value)}, within the {_rs(limit)} we can place without approval." if value_ok
                    else f"This order is worth {_rs(value)}, above the {_rs(limit)} we can place without approval.")  # fmt: skip
    tol = c["forecast_tolerance_pct"]
    fc = rules._res(not off, "replenishment.forecast_tolerance_pct", tol, len(off),
                    "Every line is within the forecast tolerance." if not off
                    else f"{len(off)} line(s) are more than {tol}% away from the forecast quantity.")  # fmt: skip
    return {"ok": value_ok and not off, "value": vc, "forecast": fc, "off_forecast_lines": off,
            "failing": next((x for x in (vc, fc) if not x["ok"]), None)}

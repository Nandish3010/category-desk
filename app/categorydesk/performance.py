"""Vendor scorecard computed from line-level PO history (fill rate, OTIF, on-time, delays, shorts, trend, worst SKUs).

Nothing here is stored: every figure is derived from `po_history` rows (and the open POs in `purchase_orders`) on each call.
Targets come from the playbook (`performance:`); spoken in plain words only ("our target is 95 percent"), never as rule ids.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from . import rules
from .store import Ops, get_store

DONE = {"received", "grn_done", "closed", "draft"}  # draft: a replenishment PO not yet sent is not an open delivery


def targets() -> dict[str, float]:
    pb = rules.playbook()
    perf = pb.get("performance") or {}
    return {"fill_rate_pct": float(perf.get("fill_rate_target_pct", 95)), "otif_pct": float(perf.get("otif_target_pct", 90)),
            "on_time_pct": float(perf.get("on_time_target_pct", 90)), "in_full_pct": float((pb.get("inward") or {}).get("in_full_pct", 98)),
            "window_days": int(perf.get("window_days", 90)), "recent_days": int(perf.get("recent_days", 28))}


def _pos(rows: list[dict]) -> list[dict]:
    """Group PO lines into POs with their own totals and flags (on time = received on or before promised)."""
    by: dict[str, dict] = {}
    for r in rows:
        po = by.setdefault(r["po_id"], {"po_id": r["po_id"], "promised": r["promised_date"], "received": r["received_date"], "grn": r["grn_date"],
                                        "ordered": 0, "got": 0, "lines": [], "reason": ""})  # fmt: skip
        o, g = int(r["ordered_qty"]), int(r["received_qty"])
        po["ordered"] += o
        po["got"] += g
        po["lines"].append({"sku": r["sku"], "ordered": o, "received": g})
        if r.get("short_reason"):
            po["reason"] = r["short_reason"]
    t = targets()
    for po in by.values():
        po["fill_pct"] = 100 * po["got"] / po["ordered"] if po["ordered"] else 100.0
        po["delay_days"] = max(0, (date.fromisoformat(po["received"]) - date.fromisoformat(po["promised"])).days)
        po["grn_delay_days"] = max(0, (date.fromisoformat(po["grn"]) - date.fromisoformat(po["received"])).days)
        po["on_time"] = po["delay_days"] == 0
        po["in_full"] = po["fill_pct"] >= t["in_full_pct"]
        po["short"] = po["got"] < po["ordered"]
    return sorted(by.values(), key=lambda p: p["promised"])


def _stats(pos: list[dict]) -> dict[str, Any]:
    if not pos:
        return {"pos": 0, "fill_rate_pct": None, "otif_pct": None, "on_time_pct": None, "avg_delay_days": None, "short_shipments": 0}
    ordered, got = sum(p["ordered"] for p in pos), sum(p["got"] for p in pos)
    late = [p["delay_days"] for p in pos if p["delay_days"] > 0]
    return {"pos": len(pos), "fill_rate_pct": round(100 * got / ordered, 1) if ordered else None,
            "otif_pct": round(100 * sum(1 for p in pos if p["on_time"] and p["in_full"]) / len(pos), 1),
            "on_time_pct": round(100 * sum(1 for p in pos if p["on_time"]) / len(pos), 1),
            "avg_delay_days": round(sum(late) / len(late), 1) if late else 0.0, "short_shipments": sum(1 for p in pos if p["short"]),
            "units_short": ordered - got}  # fmt: skip


def vendor_scorecard(vendor_id: str, ops: Ops | None = None, today: date | None = None) -> dict[str, Any]:
    ops = ops or get_store()
    today = today or date.today()
    t = targets()
    vendor = ops.get("vendors", vendor_id)
    if not vendor:
        return {"ok": False, "error": f"No vendor {vendor_id}"}
    cutoff = (today - timedelta(days=t["window_days"])).isoformat()
    rows = [r for r in ops.find("po_history", {"vendor_id": vendor_id}) if cutoff <= r["promised_date"] <= today.isoformat()]
    pos = _pos(rows)
    if not pos:
        return {"ok": True, "vendor_id": vendor_id, "vendor": vendor["name"], "has_history": False,
                "summary": f"No delivery history for {vendor['name']} in the last {t['window_days']} days."}  # fmt: skip
    recent_cut = (today - timedelta(days=t["recent_days"])).isoformat()
    recent = [p for p in pos if p["promised"] >= recent_cut]
    prior = [p for p in pos if p["promised"] < recent_cut]
    overall, last4, before = _stats(pos), _stats(recent), _stats(prior)
    trend = {}
    for k in ("otif_pct", "fill_rate_pct", "on_time_pct"):
        if last4[k] is not None and before[k] is not None:
            trend[k.replace("_pct", "_change_pts")] = round(last4[k] - before[k], 1)
    chg = trend.get("otif_change_pts")
    direction = "no comparison" if chg is None else ("worse" if chg <= -5 else "better" if chg >= 5 else "steady")
    # worst SKUs by fill rate (at least two lines, some shortfall)
    sk: dict[str, list[int]] = {}
    for p in pos:
        for ln in p["lines"]:
            a = sk.setdefault(ln["sku"], [0, 0, 0])
            a[0] += ln["ordered"]
            a[1] += ln["received"]
            a[2] += 1 if ln["received"] < ln["ordered"] else 0
    worst = sorted(({"sku": k, "fill_pct": round(100 * v[1] / v[0], 1), "units_short": v[0] - v[1], "short_lines": v[2]} for k, v in sk.items() if v[0] > v[1]),
                   key=lambda x: (x["fill_pct"], -x["units_short"]))[:3]  # fmt: skip
    grn = [p["grn_delay_days"] for p in pos]
    below_o = (overall["otif_pct"] or 0) < t["otif_pct"]
    below_f = (overall["fill_rate_pct"] or 0) < t["fill_rate_pct"]
    chronic = bool(below_o and below_f and (before["otif_pct"] is not None and before["otif_pct"] < t["otif_pct"])
                   and (last4["otif_pct"] is not None and last4["otif_pct"] < t["otif_pct"]))  # fmt: skip
    open_pos = []
    for po in ops.find("purchase_orders", {"vendor_id": vendor_id}):
        if po["status"] in DONE:
            continue
        why = []
        if int(po["qty_dispatched"] or 0) < int(po["qty_ordered"] or 0):
            why.append("dispatched less than ordered")
        if (last4["otif_pct"] is not None and last4["otif_pct"] < t["otif_pct"]) and not why:
            why.append("recent deliveries from this vendor were often late or short")
        if why:
            open_pos.append({"po_id": po["id"], "items": po["items"], "ordered": int(po["qty_ordered"]), "why": "; ".join(why)})
    worst_po = sorted((p for p in pos if p["short"] or not p["on_time"]), key=lambda p: p["promised"], reverse=True)[:4]
    recent_issues = [{"po_id": p["po_id"], "promised": p["promised"], "ordered": p["ordered"], "received": p["got"], "days_late": p["delay_days"],
                      "reason": p["reason"]} for p in worst_po]  # fmt: skip
    say = []
    if last4["otif_pct"] is not None:
        say.append(f"in the last four weeks {last4['otif_pct']:.0f} percent of orders came on time and in full (our target is {t['otif_pct']:.0f})")
    if overall["fill_rate_pct"] is not None:
        say.append(f"over {t['window_days']} days they sent {overall['fill_rate_pct']:.0f} percent of what we ordered (our target is {t['fill_rate_pct']:.0f})")
    if worst:
        say.append(f"most of the shortfall is on {worst[0]['sku']}")
    return {"ok": True, "vendor_id": vendor_id, "vendor": vendor["name"], "has_history": True, "window_days": t["window_days"], "overall": overall,
            "last_4_weeks": last4, "before_that": before, "trend": {**trend, "direction": direction}, "avg_grn_delay_days": round(sum(grn) / len(grn), 1),
            "worst_skus": worst, "recent_issues": recent_issues, "open_pos_at_risk": open_pos, "chronic": chronic,
            "targets": {"fill_rate_pct": t["fill_rate_pct"], "otif_pct": t["otif_pct"]},
            "meets_targets": {"fill_rate": not below_f, "otif": not below_o},
            "say_in_plain_words": say}  # fmt: skip


def context_text(vendor_id: str, ops: Ops | None = None) -> str:
    """Compact performance block for the prompt of a vendor-facing or vendor-review call."""
    sc = vendor_scorecard(vendor_id, ops)
    if not sc.get("ok") or not sc.get("has_history"):
        return ""
    o, l4, b = sc["overall"], sc["last_4_weeks"], sc["before_that"]
    lines = [f"Delivery performance of {sc['vendor']} (computed from their last {sc['window_days']} days of orders; quote these in plain words, say 'on time and in full', never an abbreviation):",
             (f"- Last 4 weeks: {l4['pos']} orders, {l4['otif_pct']}% on time and in full, fill {l4['fill_rate_pct']}%, {l4['short_shipments']} short, average delay when late {l4['avg_delay_days']} days."
              if l4["pos"] and l4["otif_pct"] is not None else "- Last 4 weeks: no orders in this window."),
             f"- Before that: {b['pos']} orders, {b['otif_pct']}% on time and in full, fill {b['fill_rate_pct']}%." if b["pos"] else "- No earlier orders to compare.",
             f"- {sc['window_days']} days: fill rate {o['fill_rate_pct']}%, on time and in full {o['otif_pct']}%, on time {o['on_time_pct']}%. Our targets: fill {sc['targets']['fill_rate_pct']:.0f}%, on time and in full {sc['targets']['otif_pct']:.0f}%. Trend: {sc['trend']['direction']}."]  # fmt: skip
    if sc["worst_skus"]:
        lines.append("- Weakest items: " + "; ".join(f"{w['sku']} ({w['fill_pct']}% filled, {w['units_short']} units short)" for w in sc["worst_skus"]) + ".")
    if sc["recent_issues"]:
        lines.append("- Recent problem orders: " + "; ".join(f"{i['promised']}: {i['received']} of {i['ordered']} units" + (f", {i['days_late']} days late" if i["days_late"] else "") + (f" ({i['reason']})" if i["reason"] else "") for i in sc["recent_issues"]) + ".")
    if sc["chronic"]:
        lines.append("- This has been below target for months (chronic).")
    return "\n".join(lines)

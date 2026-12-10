"""Read-only REST endpoints for the console's Growth tab (/api/growth/*). Everything is computed from the Store in Python."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ..store import get_store
from . import calc, service

router = APIRouter(prefix="/api/growth", tags=["growth"])


@router.get("/plan")
def plan() -> dict[str, Any]:
    """The current growth plan (the last one Compass built, else the default for treats) with marketability scores."""
    d = service.load()
    p = service.current_plan()
    scored = calc.marketability_all(d)
    for row in p.get("push_list", []):
        m = scored.get(row["sku_id"])
        if m:
            row["drivers"] = [{"driver": x["driver"], "score": x["score"], "points": x["points"]} for x in m["drivers"]]
            row["grade"] = m["grade"]
    return p


@router.get("/roi")
def roi() -> dict[str, Any]:
    """Asset ROI per brand: matrix of incremental ROAS plus the full table, and category benchmarks."""
    d = service.load()
    rows = calc.roi_rows(d)
    bench = calc.category_benchmarks(d)
    scored = calc.marketability_all(d)
    brands = [{"id": b["id"], "name": b["name"], "marketability": calc.marketability_brand(d, b, scored)["score"],
               **{k: v for k, v in calc.agg_roi([r for r in d.history if r["brand_id"] == b["id"]],
                                                calc.avg_margin_pct(d, b["id"])).items()
                  if k in ("spend_inr", "roas", "incremental_roas", "cac_inr")}} for b in d.brands]  # fmt: skip
    brands.sort(key=lambda b: -(b["incremental_roas"] or 0))
    return {"rows": rows, "assets": [{"id": a["id"], "name": a["name"]} for a in d.assets], "brands": brands,
            "benchmarks": {k: {"roas": v["roas"], "incremental_roas": v["incremental_roas"]} for k, v in bench.items()}}


@router.get("/adsales")
def adsales() -> dict[str, Any]:
    d = service.load()
    month = service.calc_month(d)
    inv = calc.inventory_summary(d, month)
    names = {b["id"]: b["name"] for b in d.brands}
    sold_by_brand: dict[str, int] = {}
    for s in d.slots:
        if s["status"] == "sold" and s["month"] == month:
            sold_by_brand[names.get(s["brand_id"], s["brand_id"])] = sold_by_brand.get(names.get(s["brand_id"], s["brand_id"]), 0) + (s["sold_price_inr"] or 0)
    booked_via_compass = sum((s["sold_price_inr"] or 0) for s in d.slots if s["package_id"])
    pipeline = []
    picks = {p["brand_id"]: p for p in calc.pick_brands(d)}
    for b in d.brands:
        pk = [p for p in d.packages if p["brand_id"] == b["id"] and not p["id"].endswith("-T")]
        latest = pk[-1] if pk else None
        price = calc.price_package(latest["items"], 0) if latest else None
        pipeline.append({"brand": b["name"], "pitch_score": picks[b["id"]]["pitch_score"], "stage": picks[b["id"]]["pipeline_stage"],
                         "suggested_budget_inr": picks[b["id"]]["suggested_budget_inr"], "why": picks[b["id"]]["reasons"][:2],
                         "package_id": latest["id"] if latest else None,
                         "package_status": latest["status"] if latest else None,
                         "package_list_inr": price["list_total_inr"] if price else None,
                         "package_net_inr": (latest["quote"] or {}).get("net_total_inr") if latest else None,
                         "contact": b.get("mkt_counterparty_id")})  # fmt: skip
    pipeline.sort(key=lambda r: -r["pitch_score"])
    return {"month": month, "inventory": inv, "sold_by_brand": sold_by_brand, "booked_via_compass_inr": booked_via_compass,
            "pipeline": pipeline, "total_sold_inr": inv["booked_revenue_inr"], "unsold_value_inr": inv["unsold_value_inr"]}  # fmt: skip


@router.get("/campaigns")
def campaigns() -> dict[str, Any]:
    d = service.load()
    st = get_store()
    segs = []
    for s in d.segments:
        dd = s["data"]
        segs.append({"id": s["id"], "name": s["name"], "size": s["size"], "criteria": dd["criteria"], "language": dd["preferred_language"],
                     "pets": dd["pet_mix"], "avg_order_inr": dd["avg_order_inr"], "reach": dd["channel_reach"],
                     "best_channel": calc.best_channel(d, s)})  # fmt: skip
    rows = []
    for c in st.find("g_campaigns", order_by="created_ts"):
        seg, sku = d.segment_by_id.get(c["segment_id"]), d.sku_by_id.get(c["sku_id"])
        if not seg or not sku:
            continue
        res = calc.simulate_results(c["id"], c["forecast"], c["channel"], seg) if c["status"] == "launched" else None
        rows.append({"id": c["id"], "segment": seg["name"], "product": sku["name"], "channel": c["channel"], "status": c["status"],
                     "copy": c["copy"], "offer_pct": c["offer"]["pct"], "forecast": c["forecast"], "results": res,
                     "launched_ts": c["launched_ts"]})  # fmt: skip
    # a ready-made suggestion (not saved): the best segment for the push SKU, copy for every channel
    sug = None
    focus = d.settings.get("focus_subcategory", "treats")
    cands = calc.push_candidates(d, focus, limit=1)["candidates"]
    if cands:
        sku = d.sku_by_id[cands[0]["sku_id"]]
        found = calc.find_segments(d, [sku], focus)
        if found:
            seg = d.segment_by_id[found[0]["segment_id"]]
            offer = calc.draft_offer(sku, seg, d.margin_floor_pct, None)
            brand = d.brand_by_id[sku["brand_id"]]
            sug = {"segment": seg["name"], "segment_id": seg["id"], "size": seg["size"], "product": sku["name"], "sku_id": sku["id"],
                   "offer": offer, "previews": [], "language": seg["data"]["preferred_language"]}  # fmt: skip
            for ch in calc.CHANNEL_LIMITS:
                copy = calc.template_copy(seg, sku, brand, ch, offer["pct"], offer["price_after_inr"])
                fc = calc.forecast_campaign(d, seg, sku, ch, offer)
                sug["previews"].append({"channel": ch, "copy": copy, "forecast": {k: fc[k] for k in ("reachable", "expected_conversion_pct", "expected_orders", "expected_revenue_inr")}})  # fmt: skip
    return {"segments": segs, "campaigns": rows, "suggestion": sug}

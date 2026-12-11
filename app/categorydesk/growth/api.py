"""Read-only REST endpoints for the console's Growth tab (/api/growth/*). Everything is computed from the Store in Python."""

from __future__ import annotations

import html
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from .. import clock, gate, readcache, redact
from ..store import get_store
from . import calc, cross, service

router = APIRouter(prefix="/api/growth", tags=["growth"])
adsales_router = APIRouter(prefix="/api/adsales", tags=["adsales"])


def _confirm_page(title: str, r: dict[str, Any], body_extra: str = "", status: int = 200) -> HTMLResponse:
    detail = ""
    if r.get("placements"):
        detail = "<ul>" + "".join(f"<li>{html.escape(x)}</li>" for x in r["placements"]) + f"</ul><p>Price: {html.escape(str(r.get('net_total_text') or ''))}</p>"
    page = (f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Booking confirmation</title>"
            f"<body style='font-family:system-ui,sans-serif;max-width:32rem;margin:3rem auto;padding:0 1rem'>"
            f"<h1>{html.escape(title)}</h1>"
            f"<p>{html.escape(str(r.get('brand') or ''))} {html.escape(str(r.get('package_id') or ''))}</p>"
            f"<p>{html.escape(str(r['message']))}</p>{detail}{body_extra}<p style='color:#666'>Category Desk: prototype, synthetic data.</p></body>")
    return HTMLResponse(page, status_code=status)


@adsales_router.get("/confirm/{token}", response_class=HTMLResponse)
def confirm_page(token: str) -> HTMLResponse:
    """What the link in the deal-summary email opens. READ-ONLY (mail scanners and link previews fetch links): the booking is
    confirmed by the button, which POSTs to the same URL."""
    r = service.peek_booking(token)
    if r["status"] == "pending":
        form = (f"<form method=post action='/api/adsales/confirm/{html.escape(token, quote=True)}'>"
                "<button type=submit style='font-size:1.1rem;padding:.6rem 1.2rem'>Confirm booking</button></form>")
        hold = f"<p style='color:#666'>Held for you until {html.escape(calc.ist(r['hold_until']))}.</p>" if r.get("hold_until") else ""
        return _confirm_page("Confirm your booking", r, hold + form)
    if r["status"] == "booked":
        return _confirm_page("Booking confirmed", r)
    return _confirm_page("Could not confirm", r, status=404 if r["status"] == "unknown" else 410)


@adsales_router.post("/confirm/{token}", response_class=HTMLResponse)
def confirm_post(token: str) -> HTMLResponse:
    """The brand's second confirmation: the button turns the held slots into a booking."""
    r = service.confirm_booking(token)
    ok = bool(r.get("ok"))
    return _confirm_page("Booking confirmed" if ok else "Could not confirm", r, status=200 if ok else 404 if r.get("status") == "unknown" else 410)


@readcache.cached("growth.plan")
def _plan() -> dict[str, Any]:
    """The current growth plan (the last one Compass built, else the default for treats) with marketability scores."""
    d = service.load(expire=False)
    p = service.current_plan(expire=False)
    scored = calc.marketability_all(d)
    for row in p.get("push_list", []):
        m = scored.get(row["sku_id"])
        if m:
            row["drivers"] = [{"driver": x["driver"], "score": x["score"], "points": x["points"]} for x in m["drivers"]]
            row["grade"] = m["grade"]
    return p


@readcache.cached("growth.roi")
def _roi() -> dict[str, Any]:
    """Asset ROI per brand: matrix of incremental ROAS plus the full table, and category benchmarks."""
    d = service.load(expire=False)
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


@readcache.cached("growth.adsales")
def _adsales() -> dict[str, Any]:
    d = service.load(expire=False)
    month = service.calc_month(d)
    inv = calc.inventory_summary(d, month)
    names = {b["id"]: b["name"] for b in d.brands}
    sold_by_brand: dict[str, int] = {}
    for s in d.slots:
        if s["status"] == "sold" and s["month"] == month:
            sold_by_brand[names.get(s["brand_id"], s["brand_id"])] = sold_by_brand.get(names.get(s["brand_id"], s["brand_id"]), 0) + (s["sold_price_inr"] or 0)
    booked_via_compass = sum((s["sold_price_inr"] or 0) for s in d.slots if s["package_id"] and s["status"] == "sold")
    held_value = sum((s["sold_price_inr"] or 0) for s in d.slots if s["package_id"] and s["status"] == "held")
    pipeline = []
    picks = {p["brand_id"]: p for p in calc.pick_brands(d)}
    for b in d.brands:
        pk = [p for p in d.packages if p["brand_id"] == b["id"] and not p["id"].endswith("-T")]
        latest = pk[-1] if pk else None
        price = (latest["expected"] or {}).get("price") if latest else None
        pricing = calc.classify_brand(d, b)
        hold = ((latest or {}).get("quote") or {}).get("hold") or {}
        pipeline.append({"brand": b["name"], "pitch_score": picks[b["id"]]["pitch_score"], "stage": picks[b["id"]]["pipeline_stage"],
                         "suggested_budget_inr": picks[b["id"]]["suggested_budget_inr"], "why": picks[b["id"]]["reasons"][:2],
                         "package_id": latest["id"] if latest else None,
                         "package_status": latest["status"] if latest else None,
                         "package_list_inr": price["open_total_inr"] if price else None,
                         "brand_type": pricing["type"], "type_reasons": pricing["reasons"],
                         "price_points_pct": {"open": pricing["open_pct"], "target": pricing["target_pct"], "walk_away": pricing["walk_away_pct"]},
                         "hold_expires_ts": hold.get("hold_expires_ts"),
                         "package_net_inr": (latest["quote"] or {}).get("net_total_inr") if latest else None,
                         "contact": b.get("mkt_counterparty_id")})  # fmt: skip
    pipeline.sort(key=lambda r: -r["pitch_score"])
    outbox = [{k: m[k] for k in ("id", "kind", "package_id", "to_name", "subject", "body", "status", "call_ended_ts", "created_ts", "confirmed_ts")}
              | {"confirm_path": (m.get("data") or {}).get("confirm_path"),
                 "minutes_after_call_end": round((clock.parse(m["created_ts"]) - clock.parse(m["call_ended_ts"])).total_seconds() / 60, 1)}
              for m in get_store().find("g_outbox", order_by="created_ts", desc=True)]  # fmt: skip
    return {"month": month, "inventory": inv, "sold_by_brand": sold_by_brand, "booked_via_compass_inr": booked_via_compass,
            "held_value_inr": held_value, "outbox": outbox,
            "pipeline": pipeline, "total_sold_inr": inv["booked_revenue_inr"], "unsold_value_inr": inv["unsold_value_inr"]}  # fmt: skip


@readcache.cached("growth.campaigns")
def _campaigns() -> dict[str, Any]:
    d = service.load(expire=False)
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


# ---------------- cross-category growth ----------------


@router.get("/cross")
@readcache.cached("growth.cross")
def cross_panel() -> dict[str, Any]:
    """Category network: every subcategory, the ranked links between them (confidence, lift, gap, opportunity) and the matrix cells."""
    return cross.panel()


@router.get("/cross/{a}/{b}")
def cross_link(a: str, b: str) -> dict[str, Any]:
    """One link with every play that fits it (bundle slot, campaign, joint deal) and the recommended one."""
    r = cross.link_detail(a, b)
    if r is None:
        raise HTTPException(status_code=404, detail="No such link")
    return r


class PlayBody(BaseModel):
    kind: str = ""


@router.post("/cross/{a}/{b}/play", dependencies=[Depends(gate.require_passcode)])
def cross_play(a: str, b: str, body: PlayBody) -> dict[str, Any]:
    """Propose a play: it is filed as an approval for the category manager; nothing is created until they approve it."""
    r = cross.propose_play(a, b, body.kind)
    if not r.get("ok"):
        raise HTTPException(status_code=400, detail=r.get("error", "Could not propose that play"))
    return r


# ---------------- public views: policy numbers are redacted without the passcode (the cached result above is never changed) ----------------


@router.get("/plan")
def plan(full: bool = Depends(redact.full_access)) -> dict[str, Any]:
    """The current growth plan (the last one Compass built, else the default for treats) with marketability scores."""
    return redact.view(_plan(), full)


@router.get("/roi")
def roi(full: bool = Depends(redact.full_access)) -> dict[str, Any]:
    """Asset ROI per brand: matrix of incremental ROAS plus the full table, and category benchmarks."""
    return redact.view(_roi(), full)


@router.get("/adsales")
def adsales(full: bool = Depends(redact.full_access)) -> dict[str, Any]:
    return redact.view(_adsales(), full)


@router.get("/campaigns")
def campaigns(full: bool = Depends(redact.full_access)) -> dict[str, Any]:
    return redact.view(_campaigns(), full)

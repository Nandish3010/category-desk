"""Store-facing layer for the Compass growth tools and the console API.

Loads the g_* tables into a calc.Data snapshot, calls the pure functions in calc.py, persists drafts (plans, packages,
campaigns) and performs the confirmed writes (bookings, launches) inside Store transactions so they work unchanged on
SQLite and Firestore. Joins and aggregation happen in Python; the Store only sees single-field equality filters.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from .. import bus, db, rules
from ..store import Txn, get_store
from ..tools.common import announce, approval_result, approval_row, create_approval, refuse, register_applier
from . import calc
from .calc import Data

DEFAULT_SUBCATEGORY = "treats"


# ---------------- loading ----------------


def load(today: date | None = None) -> Data:
    st = get_store()
    gaps = []
    for b in st.find("market_benchmarks"):
        latest = st.one("category_metrics", {"subcategory": b["subcategory"]}, order_by="week", desc=True)
        if latest and b["market_share_pct"] - latest["share_pct"] >= 5:
            gaps.append({"subcategory": b["subcategory"], "market_share_pct": b["market_share_pct"],
                         "our_share_pct": latest["share_pct"], "gap_pts": round(b["market_share_pct"] - latest["share_pct"], 1)})  # fmt: skip
    meta = st.get("g_meta", "settings") or {"data": {}}
    return Data(
        skus=st.find("g_skus", order_by="id"), brands=st.find("g_brands", order_by="id"), assets=st.find("g_assets"),
        slots=st.find("g_slots", order_by="id"), history=st.find("g_history", order_by="id"),
        segments=st.find("g_segments", order_by="id"), responses=st.find("g_response", order_by="id"),
        terms={t["vendor_id"]: t for t in st.find("terms")}, gaps=gaps, packages=st.find("g_packages", order_by="id"),
        settings=meta["data"], margin_floor_pct=float(rules.playbook()["negotiation"]["margin_floor_pct"]),
        today=today or date.today(),
    )  # fmt: skip


def _brand_or_err(d: Data, text: str) -> tuple[dict | None, dict | None]:
    b = calc.resolve_brand(d, text)
    if b:
        return b, None
    return None, {"ok": False, "error": f"Unknown brand '{text}'. Brands: {', '.join(x['name'] for x in d.brands)}"}


def resolve_segment(d: Data, text: str) -> dict | None:
    t = calc._norm(text)
    if not t:
        return None
    for s in d.segments:
        if t in (calc._norm(s["id"]), calc._norm(s["name"])):
            return s
    hits = [s for s in d.segments if t in calc._norm(s["id"]) or t in calc._norm(s["name"])]
    if len(hits) == 1:
        return hits[0]
    words = [w for w in str(text).lower().replace("_", " ").split() if len(w) > 3]
    scored = sorted(((sum(w in (s["name"] + " " + s["id"]).lower().replace("_", " ") for w in words), s) for s in d.segments),
                    key=lambda x: -x[0])  # fmt: skip
    return scored[0][1] if scored and scored[0][0] > 0 and (len(scored) < 2 or scored[0][0] > scored[1][0]) else None


# ---------------- ROI / marketability / push ----------------


def asset_roi(brand: str = "", asset: str = "") -> dict[str, Any]:
    d = load()
    b = a = None
    if brand:
        b, err = _brand_or_err(d, brand)
        if err:
            return err
    if asset:
        a = calc.resolve_asset(d, asset)
        if not a:
            return {"ok": False, "error": f"Unknown asset '{asset}'. Assets: {', '.join(x['id'] for x in d.assets)}"}
    rows = calc.roi_rows(d, b, a)
    sel = [r for r in d.history if (not b or r["brand_id"] == b["id"]) and (not a or r["asset_id"] == a["id"])]
    total = calc.agg_roi(sel, calc.avg_margin_pct(d, b["id"] if b else None))
    out: dict[str, Any] = {"ok": True, "brand": b["name"] if b else "all brands", "asset": a["name"] if a else "all assets",
                           "rows": rows[:12], "total": total, "period": "last six months",
                           "definitions": "ROAS = revenue / spend. Incremental ROAS = revenue that would not have happened without the "
                                          "campaign / spend. CAC = spend / new customers. Payback = days of campaign run to earn back "
                                          "the spend from incremental gross margin."}  # fmt: skip
    if not rows:
        out["note"] = "No campaign history for that combination."
    if b and not a:
        out["category_benchmark_incremental_roas"] = {x["asset"]: calc.category_benchmarks(d)[x["asset_id"]]["incremental_roas"] for x in rows[:6]}
    if a and not b:
        out["category_benchmark"] = calc.category_benchmarks(d)[a["id"]]
    return out


def best_assets_for(brand: str) -> dict[str, Any]:
    d = load()
    b, err = _brand_or_err(d, brand)
    if err:
        return err
    ranked = calc.best_assets(d, b)
    return {"ok": True, "brand": b["name"], "ranked_assets": ranked[:6], "avoid": [r for r in ranked if r["basis"] == "own history"
            and (r["incremental_roas"] or 0) < 1.0 and r["spend_inr"] >= 60_000]}  # fmt: skip


def push_candidates(subcategory: str) -> dict[str, Any]:
    d = load()
    sub = calc._norm(subcategory) or DEFAULT_SUBCATEGORY
    subs = {s["subcategory"] for s in d.skus}
    match = next((s for s in subs if calc._norm(s) == sub or sub in calc._norm(s)), None)
    if not match:
        return {"ok": False, "error": f"Unknown subcategory '{subcategory}'. Known: {', '.join(sorted(subs))}"}
    out = calc.push_candidates(d, match, limit=5)
    out["ok"] = True
    out["subcategory_trend"] = {k: v for k, v in calc.subcategory_trend(d, match).items() if k != "weekly_sales_inr"}
    return out


def marketability(target: str) -> dict[str, Any]:
    d = load()
    s = calc.resolve_sku(d, target)
    scored = calc.marketability_all(d)
    if s:
        return {"ok": True, "kind": "sku", **scored[s["id"]], "sales_trend": calc.sku_trend(s)}
    b = calc.resolve_brand(d, target)
    if b:
        m = calc.marketability_brand(d, b, scored)
        m["sku_scores"] = sorted(({"id": x["id"], "name": x["name"], "score": x["score"]} for x in scored.values()
                                  if x["brand_id"] == b["id"]), key=lambda r: -r["score"])  # fmt: skip
        return {"ok": True, "kind": "brand", **m}
    return {"ok": False, "error": f"No SKU or brand matches '{target}'."}


# ---------------- growth plan ----------------


def growth_plan(subcategory: str, budget_inr: int, horizon_weeks: int = 4) -> dict[str, Any]:
    d = load()
    subs = {s["subcategory"] for s in d.skus}
    sub = next((s for s in subs if calc._norm(s) == calc._norm(subcategory)), None) or next(
        (s for s in subs if calc._norm(subcategory) in calc._norm(s)), None)  # fmt: skip
    if not sub:
        return {"ok": False, "error": f"Unknown subcategory '{subcategory}'. Known: {', '.join(sorted(subs))}"}
    if budget_inr <= 0:
        return {"ok": False, "error": "budget_inr must be positive"}
    horizon_weeks = max(1, min(12, int(horizon_weeks or 4)))
    plan = calc.growth_plan(d, sub, int(budget_inr), horizon_weeks)
    if plan.get("ok"):
        pid = f"PLAN-{sub}"
        get_store().put("g_plans", {"id": pid, "subcategory": sub, "budget_inr": int(budget_inr), "horizon_weeks": horizon_weeks,
                                    "plan": plan, "ts": db.now()})  # fmt: skip
        plan["plan_id"] = pid
    return plan


def current_plan() -> dict[str, Any]:
    """Latest saved plan, else the default (treats, the month's budget, 4 weeks) computed on the fly."""
    st = get_store()
    rows = st.find("g_plans", order_by="ts", desc=True, limit=1)
    if rows:
        return {**rows[0]["plan"], "saved_ts": rows[0]["ts"], "default": False}
    d = load()
    budget = int(d.settings.get("month_budget_inr", 500_000))
    return {**calc.growth_plan(d, DEFAULT_SUBCATEGORY, budget, 4), "default": True}


# ---------------- ad sales ----------------


def asset_inventory(month: str = "") -> dict[str, Any]:
    d = load()
    month = month or calc_month(d)
    if not any(s["month"] == month for s in d.slots):
        return {"ok": False, "error": f"No inventory loaded for {month}. Available: {', '.join(sorted({s['month'] for s in d.slots}))}"}
    out = calc.inventory_summary(d, month)
    out["ok"] = True
    return out


def calc_month(d: Data) -> str:
    return d.today.strftime("%Y-%m")


def brand_ad_history(brand: str) -> dict[str, Any]:
    d = load()
    b, err = _brand_or_err(d, brand)
    if err:
        return err
    rows = calc.roi_rows(d, b)
    total = calc.agg_roi([r for r in d.history if r["brand_id"] == b["id"]], calc.avg_margin_pct(d, b["id"]))
    unspent = max(0, (b["coop_budget_inr"] or 0) - (b["coop_spent_inr"] or 0))
    return {"ok": True, "brand": b["name"], "period": "last six months", "by_asset": rows, "total": total,
            "best": rows[0] if rows else None,
            "worst": min(rows, key=lambda r: r["incremental_roas"] or 0) if rows else None,
            "unspent_coop_budget_inr": unspent, "upcoming_moment": b.get("moment") or None,
            "marketing_contact_id": b.get("mkt_counterparty_id")}  # fmt: skip


def pick_brands_to_pitch() -> dict[str, Any]:
    d = load()
    rows = calc.pick_brands(d)
    inv = calc.inventory_summary(d, calc_month(d))
    return {"ok": True, "brands": rows[:5], "unsold_slots": inv["unsold"], "unsold_value_inr": inv["unsold_value_inr"],
            "unsold_value_text": inv["unsold_value_text"]}  # fmt: skip


def _best_segment_for_brand(d: Data, brand: dict) -> dict | None:
    skus = [s for s in d.skus if s["brand_id"] == brand["id"]]
    segs = calc.find_segments(d, skus, d.settings.get("focus_subcategory"))
    return d.segment_by_id.get(segs[0]["segment_id"]) if segs else None


def build_asset_package(brand: str, budget_inr: int, smaller_test: bool = False) -> dict[str, Any]:
    d = load()
    b, err = _brand_or_err(d, brand)
    if err:
        return err
    if budget_inr <= 0:
        return {"ok": False, "error": "budget_inr must be positive"}
    pkg = calc.build_package(d, b, int(budget_inr), smaller_test, _best_segment_for_brand(d, b))
    if not pkg["items"]:
        return {"ok": False, "error": f"Nothing unsold fits a budget of {calc.inr_full(budget_inr)} for {b['name']}."}
    st = get_store()
    existing = st.get("g_packages", pkg["package_id"])
    if existing and existing["status"] == "booked":
        return {"ok": False, "error": f"Package {pkg['package_id']} is already booked."}
    row = {"id": pkg["package_id"], "brand_id": b["id"], "budget_inr": pkg["budget_inr"], "items": pkg["items"],
           "expected": {**pkg["expected"], "price": pkg["price"], "objection_handling": pkg["objection_handling"]},
           "quote": None, "status": "draft", "created_ts": db.now(), "booked_ts": None}  # fmt: skip
    st.put("g_packages", row)
    if pkg["objection_handling"].get("smaller_test_offer"):
        t = calc.build_package(d, b, int(budget_inr), True, _best_segment_for_brand(d, b))
        if t["items"] and not st.get("g_packages", t["package_id"]):
            st.put("g_packages", {"id": t["package_id"], "brand_id": b["id"], "budget_inr": t["budget_inr"], "items": t["items"],
                                  "expected": {**t["expected"], "price": t["price"], "objection_handling": {}}, "quote": None,
                                  "status": "draft", "created_ts": db.now(), "booked_ts": None})  # fmt: skip
    out = {"ok": True, **pkg}
    out["items"] = [{k: v for k, v in i.items() if k != "floor_inr"} for i in pkg["items"]]  # floors stay private to Python
    out["price"] = {"list_total_inr": pkg["price"]["list_total_inr"]}
    out["list_price_text"] = calc.inr(pkg["price"]["list_total_inr"])
    out["next"] = "Call quote_package with this package id (and the brand's requested discount, if any); book only after a spoken yes."
    return out


def _pkg_or_err(pkg_id: str) -> tuple[dict | None, dict | None]:
    p = get_store().get("g_packages", pkg_id)
    if p:
        return p, None
    return None, {"ok": False, "error": f"No package {pkg_id}. Build one with build_asset_package first."}


def _brand_name(brand_id: str) -> str:
    b = get_store().get("g_brands", brand_id)
    return b["name"] if b else brand_id


def _withdraw_pending_approval(pkg: dict) -> None:
    """A fresh in-floor quote supersedes an earlier below-floor request that is still waiting for the manager."""
    aid = (pkg.get("quote") or {}).get("approval_id")
    st = get_store()
    ap = st.get("approvals", aid) if aid else None
    if ap and ap["status"] == "pending":
        st.update("approvals", aid, {"status": "rejected", "note": "Withdrawn: the brand accepted a price within the floor."})
        announce({"type": "approval", "approval": approval_row(st.get("approvals", aid))})
        bus.publish({"type": "state_changed"})


def quote_package(ctx, package: str, discount_pct: float = 0.0) -> dict[str, Any]:
    p, err = _pkg_or_err(package)
    if err:
        return err
    if p["status"] == "booked":
        return {"ok": False, "error": f"Package {package} is already booked."}
    discount_pct = max(0.0, float(discount_pct or 0))
    price = calc.price_package(p["items"], discount_pct)
    check = calc.check_floor(price)
    st = get_store()
    brand = _brand_name(p["brand_id"])
    mx = price["max_discount_pct"]
    base = {"package_id": package, "brand": brand, "list_total_inr": price["list_total_inr"], "list_total_text": calc.inr(price["list_total_inr"]),
            "max_discount_without_approval_pct": mx, "suggested_counter_discount_pct": round(mx * 0.5, 1),
            "negotiation_hint": "Do not open at the maximum: counter at the suggested percent, trade for a bigger package or a firm "
                                "booking today, and move toward the maximum only as a last step. Never reveal the floor price."}  # fmt: skip
    if check["ok"]:
        quote = {**price, "approved_below_floor": False, "quoted_ts": db.now(),
                 "approval_id": (p.get("quote") or {}).get("approval_id")}  # a held request stays until the package is booked
        st.update("g_packages", package, {"quote": quote, "status": "quoted"})
        return {"ok": True, **base, "discount_pct": discount_pct, "net_total_inr": price["net_total_inr"],
                "net_total_text": calc.inr(price["net_total_inr"]), "status": "quoted",
                "message": "Quote is at or above the rate-card floor. Read it back and get a yes before book_assets.",
                "_title": f"quote_package {brand} {calc.inr_full(price['net_total_inr'])}"}  # fmt: skip
    summary = (f"Ad package {package} for {brand}: {discount_pct:g}% discount gives {calc.inr_full(price['net_total_inr'])}, "
               f"below the floor of {calc.inr_full(price['floor_total_inr'])}")  # fmt: skip
    row = create_approval(ctx, "asset_discount", "compass", {"args": {"package": package, "discount_pct": discount_pct}, "brand": brand,
                                                             "package": package}, check, summary)  # fmt: skip
    st.update("g_packages", package, {"quote": {**price, "approval_id": row["id"], "approved_below_floor": False}, "status": "pending_approval"})
    public = {**check, "message": f"A {discount_pct:g}% discount is below our rate-card floor; the most we can give without approval is {mx:g}%."}
    r = approval_result(row, public)
    r.update({**base, "requested_discount_pct": discount_pct, "requested_net_total_inr": price["net_total_inr"],
              "_title": f"quote_package {brand} {discount_pct:g}% off → approval needed"})  # fmt: skip
    return r


def _apply_asset_discount(t: Txn, args: dict) -> tuple[dict, str]:
    pid = args["package"]
    p = t.get("g_packages", pid)
    snap = t.snapshot("g_packages", pid)
    price = calc.price_package(p["items"], float(args["discount_pct"]))
    t.update("g_packages", pid, {"quote": {**price, "approved_below_floor": True, "quoted_ts": db.now()}, "status": "quoted"})
    return {"restore": [snap]}, f"Approved below-floor quote for {pid}: {calc.inr_full(price['net_total_inr'])}"


register_applier("asset_discount")(_apply_asset_discount)


def book_assets(ctx, package: str, confirmed: bool = False) -> dict[str, Any]:
    if not confirmed:
        return refuse()
    p, err = _pkg_or_err(package)
    if err:
        return err
    if p["status"] == "booked":
        return {"ok": False, "error": f"Package {package} is already booked."}
    if p["status"] == "pending_approval":
        return {"ok": False, "error": "This quote is waiting for the category manager's approval (rate-card floor price). Cannot book yet."}
    if not p.get("quote") or p["status"] != "quoted":
        price = calc.price_package(p["items"], 0.0)
        get_store().update("g_packages", package, {"quote": {**price, "approved_below_floor": False, "quoted_ts": db.now()}, "status": "quoted"})
        p = get_store().get("g_packages", package)

    def run(t: Txn) -> dict[str, Any]:
        pk = t.get("g_packages", package)
        slots = [t.get("g_slots", i["slot_id"]) for i in pk["items"]]
        for i, s in zip(pk["items"], slots, strict=True):
            if s is None or s["status"] != "unsold":
                return {"ok": False, "error": f"Slot {i['label']} is no longer available. Build a fresh package."}
        net = int(pk["quote"]["net_total_inr"])
        lst = sum(s["rate_inr"] for s in slots)
        prices, run_sum = [], 0
        for k, s in enumerate(slots):
            pr = int(round(s["rate_inr"] * net / lst)) if k < len(slots) - 1 else net - run_sum
            prices.append(pr)
            run_sum += pr
        undo = {"restore": [{"table": "g_slots", "key": {"id": s["id"]}, "values": s} for s in slots]
                + [{"table": "g_packages", "key": {"id": package}, "values": pk}]}  # fmt: skip
        for s, pr in zip(slots, prices, strict=True):
            t.update("g_slots", s["id"], {"status": "sold", "brand_id": pk["brand_id"], "sold_price_inr": pr, "package_id": package})
        t.update("g_packages", package, {"status": "booked", "booked_ts": db.now()})
        return {"ok": True, "net": net, "undo": undo, "n": len(slots), "brand_id": pk["brand_id"], "items": pk["items"]}

    res = get_store().transaction(run)
    if not res["ok"]:
        return res
    _withdraw_pending_approval(p)  # booked inside the floor: any earlier below-floor request is moot
    brand = _brand_name(res["brand_id"])
    return {"ok": True, "package_id": package, "brand": brand, "slots_booked": res["n"], "booked_revenue_inr": res["net"],
            "booked_revenue_text": calc.inr(res["net"]), "placements": [i["label"] for i in res["items"]],
            "next": "Send the brand a proposal summary by email; slots are now marked sold.",
            "_undo": res["undo"], "_title": f"book_assets {brand}: {res['n']} slots, {calc.inr_full(res['net'])}"}  # fmt: skip


# ---------------- customer campaigns ----------------


def find_customer_segments(target: str) -> dict[str, Any]:
    d = load()
    s = calc.resolve_sku(d, target)
    if s:
        skus, what = [s], s["name"]
    else:
        b = calc.resolve_brand(d, target)
        if b:
            skus, what = [x for x in d.skus if x["brand_id"] == b["id"]], b["name"]
        else:
            subs = {x["subcategory"] for x in d.skus}
            sub = next((x for x in subs if calc._norm(x) == calc._norm(target)), None)
            if not sub:
                return {"ok": False, "error": f"No product, brand or subcategory matches '{target}'."}
            skus, what = [x for x in d.skus if x["subcategory"] == sub], sub
    segs = calc.find_segments(d, skus, d.settings.get("focus_subcategory"))
    return {"ok": True, "target": what, "segments": segs[:5],
            "note": "Sizes are customers in our synthetic base. Use segment_profile for detail, draft_campaign to write a message."}


def segment_profile(segment: str) -> dict[str, Any]:
    d = load()
    seg = resolve_segment(d, segment)
    if not seg:
        return {"ok": False, "error": f"Unknown segment '{segment}'. Known: {', '.join(s['id'] for s in d.segments)}"}
    dd = seg["data"]
    rates = [{"channel": r["channel"], "past_conversion_pct": r["conv_rate_pct"], "past_messages": r["sent"]}
             for r in d.responses if r["segment_id"] == seg["id"]]  # fmt: skip
    return {"ok": True, "segment_id": seg["id"], "name": seg["name"], "size": seg["size"], "criteria": dd["criteria"],
            "pets": dd["pet_mix"], "life_stages": dd["stage_mix"], "breed_sizes": dd["breed_size_mix"],
            "language_mix": dd["language_mix"], "preferred_language": dd["preferred_language"],
            "price_sensitivity": dd["price_sensitivity_mix"], "avg_order_inr": dd["avg_order_inr"],
            "avg_repurchase_gap_days": dd["avg_repurchase_gap_days"], "favourite_flavours": dd["top_flavours"],
            "reachable_by_channel": dd["channel_reach"], "avg_engagement_by_channel": dd["channel_engagement"],
            "past_campaign_response": rates, "best_channel": calc.best_channel(d, seg)}  # fmt: skip


def recommend_products_for(segment: str) -> dict[str, Any]:
    d = load()
    seg = resolve_segment(d, segment)
    if not seg:
        return {"ok": False, "error": f"Unknown segment '{segment}'. Known: {', '.join(s['id'] for s in d.segments)}"}
    return {"ok": True, "segment_id": seg["id"], "segment": seg["name"], "products": calc.recommend_products(d, seg)}


def _campaign_id(seg_id: str, sku_id: str, channel: str) -> str:
    import hashlib

    return "CMP-" + hashlib.sha1(f"{seg_id}|{sku_id}|{channel}".encode()).hexdigest()[:6].upper()


def draft_campaign(segment: str, product: str, channel: str, offer_pct: float = -1.0, message: str = "") -> dict[str, Any]:
    d = load()
    seg = resolve_segment(d, segment)
    if not seg:
        return {"ok": False, "error": f"Unknown segment '{segment}'. Known: {', '.join(s['id'] for s in d.segments)}"}
    sku = calc.resolve_sku(d, product)
    if not sku:
        return {"ok": False, "error": f"Unknown product '{product}'. Use a SKU id such as PAW-T1."}
    channel = calc._norm(channel).replace("inapp", "in_app")
    channel = {"inapp": "in_app", "app": "in_app", "wa": "whatsapp", "sms": "push"}.get(channel, channel)
    if channel not in calc.CHANNEL_LIMITS:
        return {"ok": False, "error": f"channel must be one of {', '.join(calc.CHANNEL_LIMITS)}"}
    if calc.sku_fit(seg, sku) < 0.5:
        return {"ok": False, "error": f"{sku['name']} does not fit segment '{seg['name']}'. Try recommend_products_for."}
    if sku["stock_cover_days"] < calc.BLOCK_COVER_DAYS:
        return {"ok": False, "error": f"{sku['name']} has only {sku['stock_cover_days']:.0f} days of stock; restock before a campaign."}
    brand = d.brand_by_id[sku["brand_id"]]
    offer = calc.draft_offer(sku, seg, d.margin_floor_pct, offer_pct if offer_pct is not None else -1.0)
    if message.strip():
        copy = {"language": seg["data"]["preferred_language"], "body": message.strip()}
        bad = calc.validate_copy(copy, channel, calc.allowed_copy_numbers(sku, offer["pct"], offer["price_after_inr"]))
        if bad:
            return {"ok": False, "error": bad, "allowed_offer_pct": offer["pct"], "price_after_offer_inr": offer["price_after_inr"]}
        copy["source"] = "written by Compass, checked by Python"
    else:
        copy = {**calc.template_copy(seg, sku, brand, channel, offer["pct"], offer["price_after_inr"]), "source": "template"}
    forecast = calc.forecast_campaign(d, seg, sku, channel, offer)
    cid = _campaign_id(seg["id"], sku["id"], channel)
    st = get_store()
    existing = st.get("g_campaigns", cid)
    if existing and existing["status"] == "launched":
        return {"ok": False, "error": f"Campaign {cid} for this segment, product and channel is already launched."}
    st.put("g_campaigns", {"id": cid, "segment_id": seg["id"], "sku_id": sku["id"], "channel": channel, "copy": copy, "offer": offer,
                           "forecast": forecast, "status": "draft", "created_ts": db.now(), "launched_ts": None, "results": None})  # fmt: skip
    out = {"ok": True, "campaign_id": cid, "segment": seg["name"], "audience_size": seg["size"], "product": sku["name"], "channel": channel,
           "language": copy["language"], "copy": copy, "offer": offer,
           "expected": {k: forecast[k] for k in ("reachable", "expected_conversion_pct", "expected_orders", "expected_revenue_inr")}}  # fmt: skip
    if offer["capped"]:
        out["note"] = f"Requested offer was above the margin rule; capped at {offer['max_allowed_pct']:g}% (margin floor {d.margin_floor_pct:g}%)."
    return out


def _camp_or_err(cid: str) -> tuple[dict | None, dict | None]:
    c = get_store().get("g_campaigns", cid)
    if c:
        return c, None
    return None, {"ok": False, "error": f"No campaign {cid}. Draft one with draft_campaign first."}


def forecast_campaign(campaign: str) -> dict[str, Any]:
    c, err = _camp_or_err(campaign)
    if err:
        return err
    d = load()
    seg, sku = d.segment_by_id[c["segment_id"]], d.sku_by_id[c["sku_id"]]
    fc = calc.forecast_campaign(d, seg, sku, c["channel"], c["offer"])
    if c["status"] != "launched":
        get_store().update("g_campaigns", campaign, {"forecast": fc})
    return {"ok": True, "campaign_id": campaign, "segment": seg["name"], "product": sku["name"], "channel": c["channel"], "status": c["status"],
            "offer_pct": c["offer"]["pct"], **fc}  # fmt: skip


def launch_campaign(campaign: str, confirmed: bool = False) -> dict[str, Any]:
    if not confirmed:
        return refuse()
    c, err = _camp_or_err(campaign)
    if err:
        return err
    if c["status"] == "launched":
        return {"ok": False, "error": f"Campaign {campaign} is already launched."}

    def run(t: Txn) -> dict[str, Any]:
        row = t.get("g_campaigns", campaign)
        if row["status"] == "launched":
            return {"ok": False, "error": f"Campaign {campaign} is already launched."}
        undo = {"restore": [{"table": "g_campaigns", "key": {"id": campaign}, "values": row}]}
        t.update("g_campaigns", campaign, {"status": "launched", "launched_ts": db.now()})
        return {"ok": True, "undo": undo, "row": row}

    res = get_store().transaction(run)
    if not res["ok"]:
        return res
    d = load()
    seg, sku = d.segment_by_id[c["segment_id"]], d.sku_by_id[c["sku_id"]]
    fc = c["forecast"]
    return {"ok": True, "campaign_id": campaign, "status": "launched", "simulated_send": True, "channel": c["channel"], "segment": seg["name"],
            "product": sku["name"], "messages_sent": fc["reachable"], "expected_orders": fc["expected_orders"],
            "expected_revenue_inr": fc["expected_revenue_inr"], "next": "Ask for campaign_results after a few days.",
            "_undo": res["undo"], "_title": f"launch_campaign {c['channel']} to {seg['name']} ({fc['reachable']} messages, simulated)"}  # fmt: skip


def campaign_results(campaign: str) -> dict[str, Any]:
    c, err = _camp_or_err(campaign)
    if err:
        return err
    if c["status"] != "launched":
        return {"ok": False, "error": f"Campaign {campaign} has not been launched yet; there are no results."}
    d = load()
    seg, sku = d.segment_by_id[c["segment_id"]], d.sku_by_id[c["sku_id"]]
    res = calc.simulate_results(campaign, c["forecast"], c["channel"], seg)
    fc = c["forecast"]
    return {"ok": True, "campaign_id": campaign, "segment": seg["name"], "product": sku["name"], "channel": c["channel"],
            "forecast": {"orders": fc["expected_orders"], "revenue_inr": fc["expected_revenue_inr"]}, "actual": res,
            "note": "Results are simulated for the prototype (deterministic)."}  # fmt: skip

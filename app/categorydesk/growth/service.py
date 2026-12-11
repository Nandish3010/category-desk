"""Store-facing layer for the Compass growth tools and the console API.

Loads the g_* tables into a calc.Data snapshot, calls the pure functions in calc.py, persists drafts (plans, packages,
campaigns) and performs the confirmed writes (bookings, launches) inside Store transactions so they work unchanged on
SQLite and Firestore. Joins and aggregation happen in Python; the Store only sees single-field equality filters.
"""

from __future__ import annotations

import os
import secrets
from datetime import date, timedelta
from typing import Any

from .. import bus, clock, db, rules
from ..packs import get_pack
from ..store import Txn, get_store
from ..tools.common import (
    announce,
    approval_result,
    approval_row,
    create_approval,
    log_event,
    refuse,
    register_applier,
)
from . import NOT_LOADED_MESSAGE, GrowthDataNotLoaded, calc
from .calc import Data

DEFAULT_SUBCATEGORY = "treats"


# ---------------- loading ----------------


def load(today: date | None = None, expire: bool = True) -> Data:
    """expire=False for the read-only console GETs: expiring holds writes, so it runs from tools and a periodic background task instead."""
    if not get_pack().growth_loaded:
        raise GrowthDataNotLoaded(NOT_LOADED_MESSAGE)
    st = get_store()
    if expire:
        expire_holds()  # a hold nobody confirmed in 48 h is released before anything reads the slots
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


def current_plan(expire: bool = True) -> dict[str, Any]:
    """Latest saved plan, else the default (treats, the month's budget, 4 weeks) computed on the fly."""
    st = get_store()
    rows = st.find("g_plans", order_by="ts", desc=True, limit=1)
    if rows:
        return {**rows[0]["plan"], "saved_ts": rows[0]["ts"], "default": False}
    d = load(expire=expire)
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


def _package_rows(d: Data, b: dict, budget_inr: int, smaller_test: bool = False,
                  only_assets: tuple[str, ...] | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:  # fmt: skip
    """The package and the g_packages rows to store for it (the package, then its smaller test when one is offered). Writes nothing."""
    seg = _best_segment_for_brand(d, b)
    pkg = calc.build_package(d, b, int(budget_inr), smaller_test, seg, only_assets)
    if not pkg["items"]:
        return pkg, []
    rows = [{"id": pkg["package_id"], "brand_id": b["id"], "budget_inr": pkg["budget_inr"], "items": pkg["items"],
             "expected": {**pkg["expected"], "price": pkg["price"], "pricing": pkg["pricing"], "objection_handling": pkg["objection_handling"]},
             "quote": None, "status": "draft", "created_ts": db.now(), "booked_ts": None}]  # fmt: skip
    if pkg["objection_handling"].get("smaller_test_offer"):
        t = calc.build_package(d, b, int(budget_inr), True, seg, only_assets)
        if t["items"]:
            rows.append({"id": t["package_id"], "brand_id": b["id"], "budget_inr": t["budget_inr"], "items": t["items"],
                         "expected": {**t["expected"], "price": t["price"], "pricing": t["pricing"], "objection_handling": {}}, "quote": None,
                         "status": "draft", "created_ts": db.now(), "booked_ts": None})  # fmt: skip
    return pkg, rows


def build_asset_package(brand: str, budget_inr: int | None = None, smaller_test: bool = False, placement: str = "") -> dict[str, Any]:
    """budget_inr is what the brand said it can spend; the package is fitted INSIDE it (measured at the opening price the brand would pay).
    Omitted or 0 means the brand has not named one: the suggested budget is used and the result says so.
    placement (optional) limits the package to one asset, for example "bundle" for the combo / bundle placement at checkout."""
    d = load()
    b, err = _brand_or_err(d, brand)
    if err:
        return err
    only = None
    if (placement or "").strip():
        a = calc.resolve_asset(d, placement)
        if not a:
            return {"ok": False, "error": f"Unknown placement '{placement}'. Assets: {', '.join(x['id'] for x in d.assets)}"}
        only = (a["id"],)
    stated = bool(budget_inr)
    if budget_inr is not None and budget_inr < 0:
        return {"ok": False, "error": "budget_inr must be positive"}
    if not stated:
        pick = next((p for p in calc.pick_brands(d) if p["brand_id"] == b["id"]), None)
        budget_inr = int((pick or {}).get("suggested_budget_inr") or 0)
        if budget_inr <= 0:
            return {"ok": False, "error": "Ask the brand what budget they have in mind, then build the package within it."}
    pkg, rows = _package_rows(d, b, int(budget_inr), smaller_test, only)
    if not pkg["items"]:
        return {"ok": False, "error": f"Nothing unsold fits a budget of {calc.inr_full(budget_inr)} for {b['name']}."}
    st = get_store()
    existing = st.get("g_packages", pkg["package_id"])
    if existing and existing["status"] == "booked":
        return {"ok": False, "error": f"Package {pkg['package_id']} is already booked."}
    st.put("g_packages", rows[0])
    for t_row in rows[1:]:
        if not st.get("g_packages", t_row["id"]):
            st.put("g_packages", t_row)
    pr = pkg["pricing"]
    out = {"ok": True, **{k: v for k, v in pkg.items() if k not in ("price", "pricing")}}
    out["items"] = [{k: v for k, v in i.items() if k not in ("floor_inr", "rate_inr")} for i in pkg["items"]]  # floors and rate card stay private to Python
    # the model sees the type, the opening price and the aim-to-close price; never the walk-away or the rate card
    out["brand_type"] = {"type": pr["type"], "reasons": pr["reasons"], "pitch_style": pr["pitch_style"],
                         "contact_role": calc.contact_role(st.get("counterparties", b.get("mkt_counterparty_id") or ""))}  # fmt: skip
    out["price"] = {"opening_price_inr": pkg["price"]["open_total_inr"], "target_price_inr": pkg["price"]["target_total_inr"]}
    out["opening_price_text"] = calc.inr(pkg["price"]["open_total_inr"])
    over = pkg["price"]["open_total_inr"] > int(budget_inr)
    out["budget_check"] = {"budget_inr": int(budget_inr), "budget_text": calc.inr(int(budget_inr)), "budget_was_stated_by_brand": stated,
                           "within_budget": not over,
                           "message": ("The package is above the brand's budget: say so, do not book it; offer the smaller test or fewer placements."
                                       if over else "Within the brand's budget." if stated
                                       else "The brand did not name a budget: this uses our suggested one. Ask what they have in mind before quoting.")}
    out["target_price_text"] = calc.inr(pkg["price"]["target_total_inr"])
    out["next"] = ("Pitch at the opening price. Call quote_package with this package id (and the brand's requested discount off the opening "
                   "price, if any). After a spoken yes call book_assets: it HOLDS the slots for 48 hours; the deal is booked when the "
                   "brand confirms by email.")  # fmt: skip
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


def _points(pkg: dict) -> tuple[int, int, int]:
    """Open / target / walk-away percents of the rate card, fixed when the package was built (from the brand's type then)."""
    pr = (pkg.get("expected") or {}).get("pricing") or {"open_pct": 120, "target_pct": 100, "walk_away_pct": 100}
    return pr["open_pct"], pr["target_pct"], pr["walk_away_pct"]


def quote_package(ctx, package: str, discount_pct: float = 0.0) -> dict[str, Any]:
    p, err = _pkg_or_err(package)
    if err:
        return err
    if p["status"] in ("booked", "verbal_yes"):
        return {"ok": False, "error": f"Package {package} is already {'booked' if p['status'] == 'booked' else 'held awaiting the brand confirmation'}."}
    if p["status"] == "expired":
        return {"ok": False, "error": f"The hold on package {package} expired. Build a fresh package."}
    discount_pct = max(0.0, float(discount_pct or 0))
    price = calc.price_package(p["items"], discount_pct, _points(p))
    check = calc.check_floor(price)
    st = get_store()
    brand = _brand_name(p["brand_id"])
    base = {"package_id": package, "brand": brand, "opening_price_inr": price["open_total_inr"], "opening_price_text": calc.inr(price["open_total_inr"]),
            "target_price_inr": price["target_total_inr"], "target_price_text": calc.inr(price["target_total_inr"]),
            "suggested_counter_discount_pct": price["suggested_counter_discount_pct"],
            "negotiation_hint": "Hold the opening price first. Trade value before price (a bonus push notification, extra days, a bundle placement), "
                                "concede toward the target price only for a bigger package or a firm yes today. Never reveal how low you can go."}  # fmt: skip
    if check["ok"]:
        quote = {**price, "approved_below_floor": False, "quoted_ts": db.now(),
                 "approval_id": (p.get("quote") or {}).get("approval_id")}  # a held request stays until the package is held or booked
        st.update("g_packages", package, {"quote": quote, "status": "quoted"})
        return {"ok": True, **base, "discount_pct": discount_pct, "net_total_inr": price["net_total_inr"],
                "net_total_text": calc.inr(price["net_total_inr"]), "status": "quoted",
                "at_or_above_target": price["net_total_inr"] >= price["target_total_inr"],
                "message": "Quote is within what we can offer. Read it back and get a yes before book_assets.",
                "_title": f"quote_package {brand} {calc.inr_full(price['net_total_inr'])}"}  # fmt: skip
    summary = (f"Ad package {package} for {brand}: {discount_pct:g}% off the opening price gives {calc.inr_full(price['net_total_inr'])}, "
               f"below the walk-away price of {calc.inr_full(price['floor_total_inr'])}")  # fmt: skip
    row = create_approval(ctx, "asset_discount", "compass", {"args": {"package": package, "discount_pct": discount_pct}, "brand": brand,
                                                             "package": package}, check, summary)  # fmt: skip
    st.update("g_packages", package, {"quote": {**price, "approval_id": row["id"], "approved_below_floor": False}, "status": "pending_approval"})
    public = {**check, "message": f"A {discount_pct:g}% discount is below the lowest price we can offer without sign-off."}
    r = approval_result(row, public)
    r.update({**base, "requested_discount_pct": discount_pct, "requested_net_total_inr": price["net_total_inr"],
              "_title": f"quote_package {brand} {discount_pct:g}% off → approval needed"})  # fmt: skip
    return r


def _apply_asset_discount(t: Txn, args: dict) -> tuple[dict, str]:
    pid = args["package"]
    p = t.get("g_packages", pid)
    snap = t.snapshot("g_packages", pid)
    price = calc.price_package(p["items"], float(args["discount_pct"]), _points(p))
    t.update("g_packages", pid, {"quote": {**price, "approved_below_floor": True, "quoted_ts": db.now()}, "status": "quoted"})
    return {"restore": [snap]}, f"Approved below-floor quote for {pid}: {calc.inr_full(price['net_total_inr'])}"


register_applier("asset_discount")(_apply_asset_discount)


HOLD_HOURS = 48
MAX_EMAIL_DELAY_MIN = 5  # the deal-summary email must be in the outbox this soon after the call ends


def book_assets(ctx, package: str, confirmed: bool = False) -> dict[str, Any]:
    """First confirmation: after the spoken yes the slots are HELD (verbal_yes, 48 h). They become booked only when the brand confirms the email."""
    if not confirmed:
        return refuse()
    p, err = _pkg_or_err(package)
    if err:
        return err
    if p["status"] == "booked":
        return {"ok": False, "error": f"Package {package} is already booked."}
    if p["status"] == "verbal_yes":
        return {"ok": False, "error": f"Package {package} is already held for the brand; it is booked when they confirm the email."}
    if p["status"] == "expired":
        return {"ok": False, "error": f"The hold on package {package} expired. Build a fresh package."}
    if p["status"] == "pending_approval":
        return {"ok": False, "error": "This quote is waiting for the category manager's approval (rate-card floor price). Cannot book yet."}
    if not p.get("quote") or p["status"] != "quoted":
        price = calc.price_package(p["items"], 0.0, _points(p))
        get_store().update("g_packages", package, {"quote": {**price, "approved_below_floor": False, "quoted_ts": db.now()}, "status": "quoted"})
        p = get_store().get("g_packages", package)
    held_ts = clock.now()
    hold = {"held_ts": held_ts.isoformat(timespec="seconds"), "hold_expires_ts": (held_ts + timedelta(hours=HOLD_HOURS)).isoformat(timespec="seconds"),
            "call_id": getattr(ctx, "call_id", None), "token": secrets.token_urlsafe(16)}  # fmt: skip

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
            t.update("g_slots", s["id"], {"status": "held", "brand_id": pk["brand_id"], "sold_price_inr": pr, "package_id": package})
        t.update("g_packages", package, {"status": "verbal_yes", "quote": {**pk["quote"], "hold": hold}})
        return {"ok": True, "net": net, "undo": undo, "n": len(slots), "brand_id": pk["brand_id"], "items": pk["items"]}

    res = get_store().transaction(run)
    if not res["ok"]:
        return res
    _withdraw_pending_approval(p)  # held inside the limit: any earlier below-limit request is moot
    brand = _brand_name(res["brand_id"])
    return {"ok": True, "package_id": package, "brand": brand, "status": "held", "slots_held": res["n"], "held_revenue_inr": res["net"],
            "held_revenue_text": calc.inr(res["net"]), "placements": [i["label"] for i in res["items"]], "hold_hours": HOLD_HOURS,
            "hold_expires": hold["hold_expires_ts"], "hold_expires_text": calc.ist(hold["hold_expires_ts"]),
            "message": f"The slots are HELD for {HOLD_HOURS} hours, not booked yet. Tell the brand: a deal-summary email with a confirm link follows right "
                       f"after this call (within {MAX_EMAIL_DELAY_MIN} minutes), and the booking is final when they confirm it; without confirmation the "
                       f"hold is released after {HOLD_HOURS} hours. Do not say it is booked.",
            "_undo": res["undo"], "_title": f"book_assets {brand}: {res['n']} slots held, {calc.inr_full(res['net'])}"}  # fmt: skip


def _confirm_path(token: str) -> str:
    return f"/api/adsales/confirm/{token}"


def finalize_call_deals(call_id: str) -> list[dict]:
    """Second step, run when a call ends: a deal-summary email for every package this call put on hold, written to the outbox."""
    st = get_store()
    out = []
    ended = clock.now_iso()
    for pk in st.find("g_packages", {"status": "verbal_yes"}):
        hold = (pk.get("quote") or {}).get("hold") or {}
        if hold.get("call_id") != call_id or st.find("g_outbox", {"package_id": pk["id"]}):
            continue
        brand = st.get("g_brands", pk["brand_id"]) or {}
        cp = st.get("counterparties", brand.get("mkt_counterparty_id") or "") or {}
        net = int(pk["quote"]["net_total_inr"])
        lines = [f"- {i['label']}: reach {i['reach']:,}" for i in pk["items"]]
        base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
        link = base + _confirm_path(hold["token"])
        subject = f"Deal summary: {brand.get('name', pk['brand_id'])} ad package {pk['id']}: please confirm within {HOLD_HOURS} hours"
        body = "\n".join([
            f"Hello {cp.get('name', 'team')},", "",
            "Thank you for the call. This is the package we agreed, held for you:", "", *lines, "",
            f"Dates: {min(i['start_date'] for i in pk['items'])} to {max(i['end_date'] for i in pk['items'])}",
            f"Price: {calc.inr_full(net)}",
            f"Terms: slots are held until {calc.ist(hold['hold_expires_ts'])} ({HOLD_HOURS} hours). The booking is final when you confirm; "
            "if we do not hear from you the hold is released.", "",
            f"Confirm the booking: {link}", "", "Compass, category team",
        ])  # fmt: skip
        row = {"id": db.new_id("MAIL"), "kind": "deal_summary", "package_id": pk["id"], "brand_id": pk["brand_id"],
               "to_name": cp.get("name") or brand.get("name"), "to_counterparty_id": cp.get("id"), "subject": subject, "body": body,
               "token": hold["token"], "status": "sent", "call_id": call_id, "call_ended_ts": ended, "created_ts": clock.now_iso(),
               "confirmed_ts": None, "data": {"net_total_inr": net, "hold_expires_ts": hold["hold_expires_ts"], "confirm_path": _confirm_path(hold["token"]),
                                              "placements": [i["label"] for i in pk["items"]]}}  # fmt: skip
        st.put("g_outbox", row)
        log_event(call_id, "compass", "email", f"Deal-summary email to {row['to_name']}: {pk['id']} {calc.inr_full(net)} (held, awaiting confirmation)",
                         {"outbox_id": row["id"], "package": pk["id"], "confirm_path": _confirm_path(hold["token"])})  # fmt: skip
        out.append(row)
    if out:
        bus.publish({"type": "state_changed"})
    return out


def peek_booking(token: str) -> dict[str, Any]:
    """Read-only look at a confirmation link (what GET shows): status unknown | booked | expired | pending. Never changes anything."""
    st = get_store()
    rows = st.find("g_outbox", {"token": token})
    if not rows:
        return {"status": "unknown", "message": "This confirmation link is not valid."}
    pk = st.get("g_packages", rows[0]["package_id"])
    brand = _brand_name(pk["brand_id"])
    if pk["status"] == "booked":
        return {"status": "booked", "brand": brand, "package_id": pk["id"], "message": "Already confirmed. Thank you."}
    hold = (pk.get("quote") or {}).get("hold") or {}
    if pk["status"] != "verbal_yes" or (hold.get("hold_expires_ts") and clock.parse(hold["hold_expires_ts"]) <= clock.now()):
        return {"status": "expired", "brand": brand, "package_id": pk["id"],
                "message": "The hold on these slots has expired, so they were released. Our team will follow up with you."}
    placements = [i["label"] for i in pk["items"]]
    net = int((pk.get("quote") or {}).get("net_total_inr") or 0)
    return {"status": "pending", "brand": brand, "package_id": pk["id"], "placements": placements, "net_total_text": calc.inr(net),
            "hold_until": hold.get("hold_expires_ts"), "message": "Please confirm this booking."}


def confirm_booking(token: str) -> dict[str, Any]:
    """Second confirmation: the brand opens the link in the email. Held -> booked (slots sold)."""
    expire_holds()
    st = get_store()
    rows = st.find("g_outbox", {"token": token})
    if not rows:
        return {"ok": False, "status": "unknown", "message": "This confirmation link is not valid."}
    mail = rows[0]
    pk = st.get("g_packages", mail["package_id"])
    if pk["status"] == "booked":
        return {"ok": True, "status": "already_booked", "package_id": pk["id"], "brand": _brand_name(pk["brand_id"]), "message": "Already confirmed. Thank you."}
    if pk["status"] != "verbal_yes":
        return {"ok": False, "status": pk["status"], "package_id": pk["id"], "brand": _brand_name(pk["brand_id"]),
                "message": "The hold on these slots has expired, so they were released. Our team will follow up with you."}

    def run(t: Txn) -> dict[str, Any]:
        p2 = t.get("g_packages", pk["id"])
        for i in p2["items"]:
            t.update("g_slots", i["slot_id"], {"status": "sold"})
        t.update("g_packages", pk["id"], {"status": "booked", "booked_ts": clock.now_iso()})
        t.update("g_outbox", mail["id"], {"status": "confirmed", "confirmed_ts": clock.now_iso()})
        return {"ok": True}

    get_store().transaction(run)
    net = int(pk["quote"]["net_total_inr"])
    log_event(None, "compass", "booking", f"{_brand_name(pk['brand_id'])} confirmed {pk['id']} by email: booked, {calc.inr_full(net)}",
                     {"package": pk["id"], "outbox_id": mail["id"]})  # fmt: skip
    bus.publish({"type": "state_changed"})
    return {"ok": True, "status": "booked", "package_id": pk["id"], "brand": _brand_name(pk["brand_id"]), "net_total_inr": net,
            "net_total_text": calc.inr(net), "placements": [i["label"] for i in pk["items"]], "message": "Booked. Thank you for confirming."}


def expire_holds() -> list[str]:
    """Release holds the brand did not confirm within 48 h and create a follow-up task for each."""
    st = get_store()
    held = st.find("g_packages", {"status": "verbal_yes"})
    if not held:
        return []
    now = clock.now()
    done = []
    for pk in held:
        hold = (pk.get("quote") or {}).get("hold") or {}
        if not hold.get("hold_expires_ts") or clock.parse(hold["hold_expires_ts"]) > now:
            continue

        def run(t: Txn, pk=pk) -> None:
            slots = [t.get("g_slots", i["slot_id"]) for i in pk["items"]]  # Firestore: all reads before any write
            for s in slots:
                if s and s["status"] == "held" and s["package_id"] == pk["id"]:
                    t.update("g_slots", s["id"], {"status": "unsold", "brand_id": None, "sold_price_inr": None, "package_id": None})
            t.update("g_packages", pk["id"], {"status": "expired"})

        st.transaction(run)
        for m in st.find("g_outbox", {"package_id": pk["id"]}):
            st.update("g_outbox", m["id"], {"status": "expired"})
        brand = st.get("g_brands", pk["brand_id"]) or {}
        tid = db.new_id("TSK")
        st.put("tasks", {"id": tid, "agent": "compass", "counterparty_id": brand.get("mkt_counterparty_id"),
                         "goal": f"Follow up with {brand.get('name', pk['brand_id'])}: they said yes to package {pk['id']} on the call but did not confirm the "
                                 f"email within {HOLD_HOURS} hours, so the slots were released. Re-offer the slots or ask what is holding them back.",
                         "status": "open", "created_by": "system", "ts": db.now()})  # fmt: skip
        log_event(hold.get("call_id"), "compass", "hold", f"Hold expired: {pk['id']} for {brand.get('name', pk['brand_id'])} released; follow-up task {tid}",
                         {"package": pk["id"], "task_id": tid})  # fmt: skip
        done.append(pk["id"])
    if done:
        bus.publish({"type": "state_changed"})
    return done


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


def _prepare_campaign(d: Data, seg: dict, sku: dict, channel: str, offer_pct: float = -1.0, message: str = "") -> dict[str, Any]:
    """Validate and build a campaign row for a segment, product and channel without storing it: {"ok": True, "row", "offer", "copy", "forecast"} or an error."""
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
    row = {"id": cid, "segment_id": seg["id"], "sku_id": sku["id"], "channel": channel, "copy": copy, "offer": offer,
           "forecast": forecast, "status": "draft", "created_ts": db.now(), "launched_ts": None, "results": None}  # fmt: skip
    return {"ok": True, "row": row, "offer": offer, "copy": copy, "forecast": forecast, "channel": channel}


def draft_campaign(segment: str, product: str, channel: str, offer_pct: float = -1.0, message: str = "") -> dict[str, Any]:
    d = load()
    seg = resolve_segment(d, segment)
    if not seg:
        return {"ok": False, "error": f"Unknown segment '{segment}'. Known: {', '.join(s['id'] for s in d.segments)}"}
    sku = calc.resolve_sku(d, product)
    if not sku:
        return {"ok": False, "error": f"Unknown product '{product}'. Use a SKU id such as PAW-T1."}
    prep = _prepare_campaign(d, seg, sku, channel, offer_pct, message)
    if not prep["ok"]:
        return prep
    row, offer, copy, forecast, channel = prep["row"], prep["offer"], prep["copy"], prep["forecast"], prep["channel"]
    cid = row["id"]
    st = get_store()
    existing = st.get("g_campaigns", cid)
    if existing and existing["status"] == "launched":
        return {"ok": False, "error": f"Campaign {cid} for this segment, product and channel is already launched."}
    st.put("g_campaigns", row)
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

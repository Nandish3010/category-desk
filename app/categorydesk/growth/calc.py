"""Growth maths: ROI, marketability, push scoring, budget split, ad packages, segments, forecasts.

Everything here is pure Python over plain dicts (no store, no network, no model), so it is easy to test.
`Data` is a snapshot of the g_* tables that growth/service.py loads from the Store.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

# ---------------- constants ----------------

MARKETABILITY_WEIGHTS = {"demand": 0.22, "margin": 0.18, "stock": 0.15, "repeat": 0.15, "rating": 0.10,
                         "content": 0.10, "price": 0.10}  # fmt: skip
MIN_USEFUL_IROAS = 1.5  # an asset below this incremental ROAS is not worth buying for the brand
BLOCK_COVER_DAYS = 10  # below this cover a SKU is not pushed until it is restocked
CATEGORY_FOCUS_HAIRCUT = 0.8  # asset history is blended across categories; only this share lands in the pushed subcategory
SAT_PACE_MULT = 3.0  # per placement, marginal iROAS falls by 1/e each time spend rises by this many multiples of the brand's usual pace
BENCH_PACE_HAIRCUT = 0.5  # a brand that never ran an asset is assumed to absorb half the average brand's pace
STEP_INR = 1000  # budget is placed in steps of this size, always on the placement with the best marginal return
DEFAULT_MARGIN_PCT = 32.0
CHANNEL_LIMITS = {"whatsapp": 350, "push": 110, "email": 600, "in_app": 120}
MAX_OFFER_PCT = 15.0


# ---------------- formatting ----------------


from ..clock import ist  # noqa: E402,F401  (user-facing IST time, shared with the emails)


def inr_full(n: float) -> str:
    """Indian digit grouping: 1234567 -> ₹12,34,567."""
    n = int(round(n))
    sign = "-" if n < 0 else ""
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        s = head + "," + tail
    return f"{sign}₹{s}"


def inr(n: float) -> str:
    """Spoken-friendly rupees: ₹5 lakh, ₹1.5 lakh, ₹2.4 crore, ₹45,000."""
    v = abs(n)
    sign = "-" if n < 0 else ""
    if v >= 10_000_000:
        return f"{sign}₹{_trim(v / 10_000_000)} crore"
    if v >= 100_000:
        return f"{sign}₹{_trim(v / 100_000)} lakh"
    return inr_full(n)


def _trim(x: float) -> str:
    return f"{x:.2f}".rstrip("0").rstrip(".")


def clamp(x: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, x))


# ---------------- data snapshot ----------------


@dataclass
class Data:
    skus: list[dict] = field(default_factory=list)
    brands: list[dict] = field(default_factory=list)
    assets: list[dict] = field(default_factory=list)
    slots: list[dict] = field(default_factory=list)
    history: list[dict] = field(default_factory=list)
    segments: list[dict] = field(default_factory=list)
    responses: list[dict] = field(default_factory=list)
    terms: dict[str, dict] = field(default_factory=dict)  # vendor_id -> terms row
    gaps: list[dict] = field(default_factory=list)  # market benchmark gaps from category_metrics
    packages: list[dict] = field(default_factory=list)
    settings: dict[str, Any] = field(default_factory=dict)
    margin_floor_pct: float = 25.0
    today: date = field(default_factory=date.today)

    def __post_init__(self) -> None:
        self.reindex()

    def reindex(self) -> None:
        self.sku_by_id = {s["id"]: s for s in self.skus}
        self.brand_by_id = {b["id"]: b for b in self.brands}
        self.asset_by_id = {a["id"]: a for a in self.assets}
        self.segment_by_id = {s["id"]: s for s in self.segments}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(s).lower())


def resolve_brand(d: Data, text: str) -> dict | None:
    t = _norm(text)
    if not t:
        return None
    for b in d.brands:
        keys = [b["id"], b["name"], b.get("vendor_id"), b.get("counterparty_id"), b.get("mkt_counterparty_id")]
        if t in {_norm(k) for k in keys if k}:
            return b
    for b in d.brands:
        if t in _norm(b["name"]) or _norm(b["name"]) in t:
            return b
    return None


def resolve_sku(d: Data, text: str) -> dict | None:
    t = _norm(text)
    if not t:
        return None
    for s in d.skus:
        if _norm(s["id"]) == t or _norm(s["name"]) == t:
            return s
    hits = [s for s in d.skus if t in _norm(s["name"])]
    return hits[0] if len(hits) == 1 else None


_ASSET_ALIASES = {"search": "sponsored_search", "sponsored": "sponsored_search", "whatsapp": "whatsapp_broadcast",
                  "push": "push_notification", "popup": "app_popup", "influencer": "influencer_post",
                  "sampling": "free_sampling", "sample": "free_sampling", "combo": "combo_placement",
                  "bundle": "combo_placement", "homepage": "homepage_banner", "home": "homepage_banner",
                  "categorybanner": "category_banner", "categorypage": "category_banner"}  # fmt: skip


def resolve_asset(d: Data, text: str) -> dict | None:
    t = _norm(text)
    if not t:
        return None
    for a in d.assets:
        if t in (_norm(a["id"]), _norm(a["name"])):
            return a
    for k, v in _ASSET_ALIASES.items():
        if k in t:
            return d.asset_by_id.get(v)
    hits = [a for a in d.assets if t in _norm(a["id"]) or t in _norm(a["name"])]
    return hits[0] if len(hits) == 1 else None


# ---------------- sales trend ----------------


def sku_trend(s: dict) -> dict[str, Any]:
    ws = s["weekly_sales"]
    last4, prior4 = sum(ws[-4:]), sum(ws[-8:-4])
    return {"last4_inr": last4, "prior4_inr": prior4, "mom_pct": round((last4 / prior4 - 1) * 100, 1) if prior4 else 0.0}


def subcategory_trend(d: Data, sub: str) -> dict[str, Any]:
    rows = [s for s in d.skus if s["subcategory"] == sub]
    if not rows:
        return {}
    n = len(rows[0]["weekly_sales"])
    weekly = [sum(s["weekly_sales"][i] for s in rows) for i in range(n)]
    last4, prior4 = sum(weekly[-4:]), sum(weekly[-8:-4])
    return {
        "subcategory": sub, "weekly_sales_inr": weekly, "last4_inr": last4, "prior4_inr": prior4,
        "mom_pct": round((last4 / prior4 - 1) * 100, 1) if prior4 else 0.0,
        "run_rate_inr": round(sum(weekly[-2:]) / 2), "prior_avg_weekly_inr": round(prior4 / 4),
    }


def brand_sales(d: Data, brand_id: str, sub: str | None = None) -> dict[str, Any]:
    rows = [s for s in d.skus if s["brand_id"] == brand_id and (sub is None or s["subcategory"] == sub)]
    last4 = sum(sum(s["weekly_sales"][-4:]) for s in rows)
    prior4 = sum(sum(s["weekly_sales"][-8:-4]) for s in rows)
    return {"last4_inr": last4, "prior4_inr": prior4, "mom_pct": round((last4 / prior4 - 1) * 100, 1) if prior4 else 0.0}


# ---------------- ROI ----------------


def avg_margin_pct(d: Data, brand_id: str | None = None) -> float:
    rows = [s for s in d.skus if brand_id is None or s["brand_id"] == brand_id]
    w = [sum(s["weekly_sales"][-4:]) for s in rows]
    if not rows or not sum(w):
        return DEFAULT_MARGIN_PCT
    return sum(s["margin_pct"] * x for s, x in zip(rows, w, strict=True)) / sum(w)


def agg_roi(rows: list[dict], margin_pct: float = DEFAULT_MARGIN_PCT) -> dict[str, Any]:
    """Aggregate history rows by summing first, then dividing (never average ratios).

    ROAS = revenue / spend. Incremental ROAS = incremental revenue / spend (incremental = vs what would have sold
    anyway). CAC = spend / new customers. Payback days = run days x spend / incremental gross margin earned.
    """
    spend = sum(r["spend_inr"] for r in rows)
    rev = sum(r["revenue_inr"] for r in rows)
    inc = sum(r["incremental_revenue_inr"] for r in rows)
    orders = sum(r["orders"] for r in rows)
    newc = sum(r["new_customers"] for r in rows)
    days = sum(r["days"] * r["spend_inr"] for r in rows) / spend if spend else 0
    inc_margin = inc * margin_pct / 100
    return {
        "spend_inr": spend, "impressions": sum(r["impressions"] for r in rows), "clicks": sum(r["clicks"] for r in rows),
        "orders": orders, "new_customers": newc, "revenue_inr": rev, "incremental_revenue_inr": inc,
        "roas": round(rev / spend, 2) if spend else None, "incremental_roas": round(inc / spend, 2) if spend else None,
        "cac_inr": round(spend / newc) if newc else None,
        "payback_days": round(days * spend / inc_margin, 1) if inc_margin > 0 else None,
        "incremental_share_pct": round(inc / rev * 100, 1) if rev else None,
        "aov_inr": round(rev / orders) if orders else None,
    }  # fmt: skip


def roi_rows(d: Data, brand: dict | None = None, asset: dict | None = None) -> list[dict[str, Any]]:
    out = []
    for r in d.history:
        if brand and r["brand_id"] != brand["id"]:
            continue
        if asset and r["asset_id"] != asset["id"]:
            continue
        b = d.brand_by_id[r["brand_id"]]
        out.append({"brand": b["name"], "brand_id": b["id"], "asset": d.asset_by_id[r["asset_id"]]["name"],
                    "asset_id": r["asset_id"], "campaigns": r["campaigns"], "last_run": r["last_run"],
                    **agg_roi([r], avg_margin_pct(d, b["id"]))})  # fmt: skip
    out.sort(key=lambda x: -(x["incremental_roas"] or 0))
    return out


def category_benchmarks(d: Data) -> dict[str, dict[str, Any]]:
    out = {}
    for a in d.assets:
        rows = [r for r in d.history if r["asset_id"] == a["id"]]
        out[a["id"]] = agg_roi(rows, avg_margin_pct(d)) if rows else {"roas": None, "incremental_roas": None, "spend_inr": 0}
    return out


def unsold_slots(d: Data, asset_id: str | None = None) -> list[dict]:
    return [s for s in d.slots if s["status"] == "unsold" and (asset_id is None or s["asset_id"] == asset_id)]


def best_assets(d: Data, brand: dict) -> list[dict[str, Any]]:
    """Every asset ranked by the brand's own incremental ROAS; the category benchmark (x0.85) where it has no history."""
    bench = category_benchmarks(d)
    margin = avg_margin_pct(d, brand["id"])
    out = []
    for a in d.assets:
        rows = [r for r in d.history if r["brand_id"] == brand["id"] and r["asset_id"] == a["id"]]
        free = unsold_slots(d, a["id"])
        if rows:
            m = agg_roi(rows, margin)
            basis, iroas, roas = "own history", m["incremental_roas"], m["roas"]
            confidence = "high" if m["spend_inr"] >= 60_000 else "low (small spend)"
            extra = {"spend_inr": m["spend_inr"], "cac_inr": m["cac_inr"], "payback_days": m["payback_days"]}
        else:
            b = bench[a["id"]]
            iroas = round((b["incremental_roas"] or 0) * 0.85, 2)
            roas = round((b["roas"] or 0) * 0.85, 2)
            basis, confidence, extra = "category benchmark x0.85 (brand has not run it)", "low (no brand history)", {}
        out.append({"asset": a["name"], "asset_id": a["id"], "incremental_roas": iroas, "roas": roas, "basis": basis,
                    "confidence": confidence, "unsold_slots": len(free),
                    "cheapest_unsold_rate_inr": min((s["rate_inr"] for s in free), default=None), **extra})  # fmt: skip
    out.sort(key=lambda x: -(x["incremental_roas"] or 0))
    return out


# ---------------- marketability ----------------


def _stock_score(cover: float) -> float:
    if cover < 7:
        return 0.0
    if cover < 14:
        return (cover - 7) / 7 * 60
    if cover < 21:
        return 60 + (cover - 14) / 7 * 40
    if cover <= 60:
        return 100.0
    if cover <= 90:
        return 100 - (cover - 60) / 30 * 30
    return 70.0


def _rank_pct(value: float, peers: list[float]) -> float:
    if len(peers) <= 1:
        return 50.0
    below = sum(1 for p in peers if p < value) + 0.5 * sum(1 for p in peers if p == value) - 0.5
    return clamp(below / (len(peers) - 1) * 100)


def marketability_sku(s: dict, peers: list[dict]) -> dict[str, Any]:
    """Score 0-100 from seven drivers; every driver is returned with its value, 0-100 score, weight and points."""
    peer_demand = [p["search_demand"] for p in peers]
    demand_rank = _rank_pct(s["search_demand"], peer_demand)
    trend_score = clamp(50 + s["search_trend_pct"] * 2.5)
    conf = min(1.0, s["reviews"] / 300)
    rating_score = clamp((s["rating"] - 3.5) / (4.8 - 3.5) * 100) * conf + 50 * (1 - conf)
    scores = {
        "demand": 0.6 * demand_rank + 0.4 * trend_score,
        "margin": clamp((s["margin_pct"] - 20) / 25 * 100),
        "stock": _stock_score(s["stock_cover_days"]),
        "repeat": clamp((s["repeat_pct"] - 10) / 35 * 100),
        "rating": rating_score,
        "content": float(s["content_score"]),
        "price": clamp((120 - s["price_index"]) / 30 * 100),
    }
    notes = {
        "demand": f"{s['search_demand']:,} searches/week, {s['search_trend_pct']:+.0f}% over 4 weeks "
                  f"(rank {demand_rank:.0f}/100 in {s['subcategory']})",
        "margin": f"margin {s['margin_pct']:.0f}%",
        "stock": f"{s['stock_cover_days']:.0f} days of stock cover" + (f"; {s['inbound_note']}" if s.get("inbound_note") else ""),
        "repeat": f"repeat rate {s['repeat_pct']:.0f}%",
        "rating": f"rating {s['rating']:.1f} from {s['reviews']:,} reviews",
        "content": f"content quality {s['content_score']}/100",
        "price": f"price index {s['price_index']:.0f} (100 = competitor average)",
    }
    drivers = []
    for k, w in MARKETABILITY_WEIGHTS.items():
        drivers.append({"driver": k, "score": round(scores[k], 1), "weight": w, "points": round(scores[k] * w, 1),
                        "detail": notes[k]})  # fmt: skip
    total = round(sum(x["points"] for x in drivers), 1)
    flags = []
    if s["stock_cover_days"] < BLOCK_COVER_DAYS:
        flags.append(f"only {s['stock_cover_days']:.0f} days of stock: restock before pushing")
    elif s["stock_cover_days"] < 21:
        flags.append(f"thin stock cover ({s['stock_cover_days']:.0f} days)")
    if s["price_index"] >= 108:
        flags.append(f"priced {s['price_index'] - 100:.0f}% above competitors")
    if s["returns_pct"] >= 2.5:
        flags.append(f"returns {s['returns_pct']}% are high")
    if s["content_score"] < 60:
        flags.append("weak product content; fix listing before heavy spend")
    return {"id": s["id"], "name": s["name"], "brand_id": s["brand_id"], "subcategory": s["subcategory"],
            "score": total, "grade": "A" if total >= 75 else "B" if total >= 62 else "C" if total >= 48 else "D",
            "drivers": drivers, "flags": flags}  # fmt: skip


def marketability_all(d: Data) -> dict[str, dict]:
    by_sub: dict[str, list[dict]] = {}
    for s in d.skus:
        by_sub.setdefault(s["subcategory"], []).append(s)
    return {s["id"]: marketability_sku(s, by_sub[s["subcategory"]]) for s in d.skus}


def marketability_brand(d: Data, brand: dict, scored: dict[str, dict] | None = None) -> dict[str, Any]:
    scored = scored or marketability_all(d)
    rows = [s for s in d.skus if s["brand_id"] == brand["id"]]
    w = [max(1, sum(s["weekly_sales"][-4:])) for s in rows]
    tot = sum(w)
    drivers = []
    for k, wt in MARKETABILITY_WEIGHTS.items():
        sc = sum(scored[s["id"]]["drivers"][list(MARKETABILITY_WEIGHTS).index(k)]["score"] * x for s, x in zip(rows, w, strict=True)) / tot
        drivers.append({"driver": k, "score": round(sc, 1), "weight": wt, "points": round(sc * wt, 1)})
    score = round(sum(x["points"] for x in drivers), 1)
    ranked = sorted(rows, key=lambda s: -scored[s["id"]]["score"])
    return {"brand_id": brand["id"], "name": brand["name"], "score": score,
            "grade": "A" if score >= 75 else "B" if score >= 62 else "C" if score >= 48 else "D",
            "drivers": drivers, "skus": len(rows), "sales_last4_inr": sum(sum(s["weekly_sales"][-4:]) for s in rows),
            "sales_mom_pct": brand_sales(d, brand["id"])["mom_pct"],
            "best_sku": {"id": ranked[0]["id"], "name": ranked[0]["name"], "score": scored[ranked[0]["id"]]["score"]},
            "weakest_sku": {"id": ranked[-1]["id"], "name": ranked[-1]["name"], "score": scored[ranked[-1]["id"]]["score"]}}  # fmt: skip


# ---------------- push candidates ----------------


def push_candidates(d: Data, sub: str, limit: int = 5) -> dict[str, Any]:
    scored = marketability_all(d)
    rows = [s for s in d.skus if s["subcategory"] == sub]
    out, blocked = [], []
    for s in rows:
        m = scored[s["id"]]
        tr = sku_trend(s)
        # headroom: demand is growing faster than sales, so exposure (not interest) is the constraint
        gap = clamp(50 + (s["search_trend_pct"] - tr["mom_pct"]) * 2.0)
        gap_fit = 100.0 if (s["grain_free"] and sub in ("treats", "dry_food")) else 0.0
        push = round(0.65 * m["score"] + 0.20 * gap + 0.15 * gap_fit, 1)
        reasons = []
        top = sorted(m["drivers"], key=lambda x: -x["points"])[:3]
        reasons += [x["detail"] for x in top if x["score"] >= 60]
        if gap_fit:
            reasons.append("grain-free: fills our assortment gap (share well below market)")
        if s["search_trend_pct"] > tr["mom_pct"] + 10:
            reasons.append(f"search {s['search_trend_pct']:+.0f}% but sales {tr['mom_pct']:+.0f}%: demand is not converting yet")
        row = {"sku_id": s["id"], "name": s["name"], "brand": d.brand_by_id[s["brand_id"]]["name"],
               "brand_id": s["brand_id"], "push_score": push, "marketability": m["score"], "grade": m["grade"],
               "sales_mom_pct": tr["mom_pct"], "last4_sales_inr": tr["last4_inr"], "reasons": reasons[:4],
               "risks": m["flags"]}  # fmt: skip
        if s["stock_cover_days"] < BLOCK_COVER_DAYS:
            blocked.append({**row, "blocked": f"stock cover {s['stock_cover_days']:.0f} days (< {BLOCK_COVER_DAYS}); restock first"})
        else:
            out.append(row)
    out.sort(key=lambda r: -r["push_score"])
    return {"subcategory": sub, "candidates": out[:limit], "blocked": blocked, "scored": len(rows)}


# ---------------- budget split ----------------


def split_budget(budget: int, weights: list[float], caps: list[float]) -> tuple[list[int], int]:
    """Split `budget` across items in proportion to `weights`, never above `caps` (water-filling).

    Returns (allocations, unallocated). sum(allocations) + unallocated == budget, always (integer rupees; rounded to
    the nearest 1,000 when the budget itself is a multiple of 1,000).
    """
    n = len(weights)
    unit = 1000 if budget % 1000 == 0 else 1
    units = budget // unit
    capu = [int(c // unit) for c in caps]
    alloc = [0.0] * n
    remaining = float(units)
    active = [i for i in range(n) if weights[i] > 0 and capu[i] > 0]
    while active and remaining > 1e-9:
        tw = sum(weights[i] for i in active)
        over = []
        for i in active:
            share = remaining * weights[i] / tw
            if alloc[i] + share > capu[i] + 1e-9:
                over.append(i)
        if not over:
            for i in active:
                alloc[i] += remaining * weights[i] / tw
            remaining = 0.0
            break
        for i in over:
            remaining -= capu[i] - alloc[i]
            alloc[i] = float(capu[i])
            active.remove(i)
    # largest-remainder rounding to whole units
    base = [int(a) for a in alloc]
    leftover = int(round(sum(alloc))) - sum(base)
    order = sorted(range(n), key=lambda i: -(alloc[i] - base[i]))
    for i in order:
        if leftover <= 0:
            break
        if base[i] < capu[i]:
            base[i] += 1
            leftover -= 1
    out = [b * unit for b in base]
    return out, budget - sum(out)


# ---------------- growth plan ----------------


def vendor_asks(d: Data, brand_ids: list[str], picks: list[dict], horizon_weeks: int) -> list[dict[str, Any]]:
    asks = []
    target = 5.0
    for bid in brand_ids:
        b = d.brand_by_id[bid]
        cp = b.get("counterparty_id")
        t = d.terms.get(b.get("vendor_id") or "")
        names = [p["name"] for p in picks if p["brand_id"] == bid]
        if t is not None and (t.get("promo_funding_pct") or 0) < target:
            asks.append({"brand": b["name"], "agent": "anchor", "counterparty_id": cp, "type": "promo_funding",
                         "ask": f"Ask {b['name']} for {target:g}% promo funding on {', '.join(names)} for the {horizon_weeks}-week push "
                                f"(currently {t.get('promo_funding_pct') or 0:g}%).",
                         "task_goal": f"Negotiate {target:g}% promo funding with {b['name']} for the next {horizon_weeks} weeks to support "
                                      f"the push on {', '.join(names)}."})  # fmt: skip
        unspent = (b.get("coop_budget_inr") or 0) - (b.get("coop_spent_inr") or 0)
        if unspent > 0 and cp:
            asks.append({"brand": b["name"], "agent": "anchor", "counterparty_id": cp, "type": "co_marketing",
                         "ask": f"{b['name']} has {inr(unspent)} of unspent co-marketing budget; ask them to co-fund the push.",
                         "task_goal": f"Ask {b['name']} to co-fund the push on {', '.join(names)} from their unspent co-marketing "
                                      f"budget ({inr(unspent)})."})  # fmt: skip
        for p in picks:
            s = d.sku_by_id[p["sku_id"]]
            if p["brand_id"] == bid and s["stock_cover_days"] < horizon_weeks * 7 and cp:
                asks.append({"brand": b["name"], "agent": "harbor", "counterparty_id": cp, "type": "stock",
                             "ask": f"{s['name']} has {s['stock_cover_days']:.0f} days of cover; confirm the inbound PO lands before the push.",
                             "task_goal": f"Confirm the inbound delivery for {s['name']} lands on time; cover is only "
                                          f"{s['stock_cover_days']:.0f} days and a push is planned."})  # fmt: skip
    return asks


def growth_plan(d: Data, sub: str, budget: int, horizon_weeks: int = 4, n_skus: int = 3) -> dict[str, Any]:
    tr = subcategory_trend(d, sub)
    if not tr:
        return {"ok": False, "error": f"No SKUs in subcategory {sub}"}
    cands = push_candidates(d, sub, limit=12)
    picks: list[dict] = []
    per_brand: dict[str, int] = {}
    for c in cands["candidates"]:
        if per_brand.get(c["brand_id"], 0) >= 2:
            continue
        picks.append(c)
        per_brand[c["brand_id"]] = per_brand.get(c["brand_id"], 0) + 1
        if len(picks) == n_skus:
            break
    # Candidate brand x asset placements. Spend on each follows a diminishing-returns curve fitted to history:
    # incremental revenue(s) = iROAS * S * (1 - exp(-s / S)), where S is how much the brand can absorb on that asset
    # (its own run-rate per 4 weeks, scaled to the horizon, times SAT_PACE_MULT). A rupee is only placed while the
    # incremental gross margin it still earns (marginal iROAS x focus haircut x margin%) is above 1.
    bw: dict[str, float] = {}
    for p in picks:
        bw[p["brand_id"]] = bw.get(p["brand_id"], 0) + p["push_score"]
    pairs, excluded = [], []
    for bid in bw:
        brand = d.brand_by_id[bid]
        margin = avg_margin_pct(d, bid)
        for r in best_assets(d, brand):
            if r["unsold_slots"] <= 0:
                continue
            own = [h for h in d.history if h["brand_id"] == bid and h["asset_id"] == r["asset_id"]]
            if own:
                pace = sum(h["spend_inr"] * 28 / max(1, h["days"]) for h in own)
            else:
                paces = [sum(h["spend_inr"] * 28 / max(1, h["days"]) for h in d.history if h["brand_id"] == b2 and h["asset_id"] == r["asset_id"])
                         for b2 in {h["brand_id"] for h in d.history if h["asset_id"] == r["asset_id"]}]  # fmt: skip
                pace = (sum(paces) / len(paces) if paces else 0) * BENCH_PACE_HAIRCUT
            sat = max(1.0, pace * horizon_weeks / 4 * SAT_PACE_MULT)
            m0 = (r["incremental_roas"] or 0) * CATEGORY_FOCUS_HAIRCUT * margin / 100  # gross margin per rupee on the first rupee
            if r["basis"] == "own history" and (r["incremental_roas"] or 0) < 1.0 and r["spend_inr"] >= 60_000:
                excluded.append(f"{brand['name']} on {r['asset']}: only {r['incremental_roas']}x incremental ROAS ({r['roas']}x raw)")
            elif m0 <= 1.0 and (r["incremental_roas"] or 0) >= MIN_USEFUL_IROAS:
                excluded.append(f"{brand['name']} on {r['asset']}: {r['incremental_roas']}x incremental ROAS at {margin:.0f}% margin "
                                "does not pay back the spend")  # fmt: skip
            pairs.append({"brand_id": bid, "brand": brand["name"], "asset_id": r["asset_id"], "asset": r["asset"],
                          "incremental_roas": r["incremental_roas"], "basis": r["basis"], "margin": margin, "m0": m0, "sat": sat,
                          "skus": [p["name"] for p in picks if p["brand_id"] == bid], "spent": 0})  # fmt: skip
    # greedy placement: each step goes to the placement whose next rupee earns the most gross margin, and only if > 1
    room = {a["id"]: float(sum(s["rate_inr"] for s in unsold_slots(d, a["id"]))) for a in d.assets}  # unsold inventory, at rate card
    left = budget
    while left > 0:
        step = min(STEP_INR, left)
        best, best_m = None, 1.0
        for p in pairs:
            if room[p["asset_id"]] < step:
                continue
            m = p["m0"] * math.exp(-(p["spent"] + step / 2) / p["sat"])
            if m > best_m:
                best, best_m = p, m
        if best is None:
            break
        best["spent"] += step
        room[best["asset_id"]] -= step
        left -= step
    unalloc = left
    capacity_reached = any(room[p["asset_id"]] < STEP_INR for p in pairs if p["spent"] > 0)
    split, tot_inc, tot_gm = [], 0.0, 0.0
    for p in pairs:
        a = p["spent"]
        if a <= 0:
            continue
        inc = p["incremental_roas"] * CATEGORY_FOCUS_HAIRCUT * p["sat"] * (1 - math.exp(-a / p["sat"]))
        gm = inc * p["margin"] / 100
        tot_inc += inc
        tot_gm += gm
        split.append({"brand": p["brand"], "asset": p["asset"], "asset_id": p["asset_id"], "budget_inr": a,
                      "share_pct": round(a / budget * 100, 1), "incremental_roas": p["incremental_roas"], "basis": p["basis"],
                      "skus": p["skus"], "expected_incremental_revenue_inr": int(round(inc)),
                      "expected_gross_margin_inr": int(round(gm)),
                      "net_margin_after_spend_inr": int(round(gm - a))})  # fmt: skip
    split.sort(key=lambda x: -x["budget_inr"])
    gap_weekly = max(0, tr["prior_avg_weekly_inr"] - tr["run_rate_inr"])
    needed = gap_weekly * horizon_weeks
    risks = []
    for p in picks:
        s = d.sku_by_id[p["sku_id"]]
        if s["stock_cover_days"] < horizon_weeks * 7:
            risks.append(f"{s['name']}: {s['stock_cover_days']:.0f} days of stock cover is shorter than the {horizon_weeks}-week push"
                         + (f" ({s['inbound_note']})" if s.get("inbound_note") else "") + ".")  # fmt: skip
    if any(sp["basis"].startswith("category benchmark") for sp in split):
        risks.append("Some brand-asset pairs have no history for that brand; their ROAS is a discounted category benchmark.")
    if split and split[0]["budget_inr"] / budget > 0.6:
        risks.append(f"{split[0]['share_pct']}% of the budget sits on one placement ({split[0]['asset']}); watch saturation.")
    risks.extend(excluded[:2])
    for b in cands["blocked"][:2]:
        risks.append(f"{b['name']} is excluded from the push: {b['blocked']}.")
    gaps = [g for g in d.gaps if sub in g["subcategory"]]
    levers = [
        {"lever": "Push high-marketability SKUs on the best incremental-ROAS assets",
         "detail": f"{len(picks)} SKUs across {len(bw)} brands; budget placed on {len(split)} placements."},
    ]
    if gaps:
        g = gaps[0]
        levers.append({"lever": "Close the assortment gap",
                       "detail": f"{g['subcategory'].replace('_', ' ')}: our share {g['our_share_pct']}% vs market {g['market_share_pct']}%; "
                                 "list more grain-free SKUs and give the ones we have the top placements."})  # fmt: skip
    levers.append({"lever": "Vendor co-funding", "detail": "Ask pushed brands for promo funding and co-marketing money; this is upside on top of the plan, which already pays back without it."})
    asks = vendor_asks(d, list(bw), picks, horizon_weeks)
    exp_inc = int(round(tot_inc))
    spent = budget - unalloc
    cofund = 0
    for bid in bw:
        b = d.brand_by_id[bid]
        unspent = max(0, (b["coop_budget_inr"] or 0) - (b["coop_spent_inr"] or 0))
        cofund += int(min(unspent, 0.5 * sum(x["budget_inr"] for x in split if x["brand"] == b["name"])))
    net = int(round(tot_gm - spent))
    why = ("past this point extra spend earns less margin than it costs, or the best slots are already taken" if capacity_reached
           else "past this point extra spend earns less margin than it costs")
    if spent <= 0:
        advice = (f"I would not spend any of the {inr(budget)} on paid placements for this push: no placement earns back more gross margin "
                  "than it costs. Fix stock and assortment first, and ask vendors to fund the push.")  # fmt: skip
    elif unalloc:
        advice = (f"I'd put {inr(spent)} of the {inr(budget)} to work; the rest doesn't pay back ({why}). "
                  f"That earns about {inr(tot_gm)} of incremental gross margin, {inr(net)} after the spend.")  # fmt: skip
    else:
        advice = (f"The whole {inr(budget)} pays back: about {inr(tot_gm)} of incremental gross margin, {inr(net)} after the spend. "
                  "Beyond this the placements would saturate.")  # fmt: skip
    return {
        "ok": True, "subcategory": sub, "budget_inr": budget, "budget_text": inr(budget), "horizon_weeks": horizon_weeks,
        "recommended_spend_inr": spent, "recommended_spend_text": inr(spent), "held_back_inr": unalloc,
        "held_back_text": inr(unalloc), "advice": advice,
        "situation": {**{k: tr[k] for k in ("last4_inr", "prior4_inr", "mom_pct", "run_rate_inr", "prior_avg_weekly_inr")},
                      "market_gaps": gaps},  # fmt: skip
        "target": {"weekly_inr": tr["prior_avg_weekly_inr"], "text": f"Get {sub} back to {inr(tr['prior_avg_weekly_inr'])} a week "
                   f"(from a {inr(tr['run_rate_inr'])} run rate)", "incremental_revenue_needed_inr": needed},  # fmt: skip
        "levers": levers,
        "push_list": [{k: p[k] for k in ("sku_id", "name", "brand", "push_score", "marketability", "sales_mom_pct", "reasons", "risks")}
                      for p in picks],  # fmt: skip
        "budget_split": split, "unallocated_inr": unalloc,
        "expected": {"incremental_revenue_inr": exp_inc, "incremental_revenue_text": inr(exp_inc),
                     "incremental_gross_margin_inr": int(round(tot_gm)), "incremental_gross_margin_text": inr(tot_gm),
                     "spend_inr": spent,
                     "net_incremental_margin_after_spend_inr": net, "net_incremental_margin_after_spend_text": inr(net),
                     "blended_incremental_roas": round(tot_inc / spent, 2) if spent else None,
                     "covers_target_pct": round(exp_inc / needed * 100) if needed else None},  # fmt: skip
        "vendor_cofunding": {"upside_inr": cofund, "upside_text": inr(cofund),
                             "net_margin_if_vendors_cofund_inr": net + cofund,
                             "note": "Separate from the plan: only if the vendor asks below succeed. The plan pays back without it."},  # fmt: skip
        "assumptions": [f"History is blended across categories, so only {int(CATEGORY_FOCUS_HAIRCUT * 100)}% of incremental revenue is "
                        f"counted in {sub}.",
                        "Each placement has diminishing returns: marginal incremental ROAS falls by 1/e for every "
                        f"{SAT_PACE_MULT:g}x of the brand's usual spend pace on that asset (half the average pace for assets the brand has not run).",
                        "A rupee is placed only while the incremental gross margin it still earns (incremental ROAS x margin %) is above 1.",
                        "Budget buys unsold inventory at rate-card price.",
                        "Net incremental margin = gross margin on incremental revenue minus the spend. Vendor co-funding is shown separately."],  # fmt: skip
        "risks": risks, "vendor_asks": asks,
    }


# ---------------- ad sales ----------------


def inventory_summary(d: Data, month: str | None = None) -> dict[str, Any]:
    rows = []
    for a in d.assets:
        sl = [s for s in d.slots if s["asset_id"] == a["id"] and (not month or s["month"] == month)]
        sold = [s for s in sl if s["status"] == "sold"]
        free = [s for s in sl if s["status"] == "unsold"]
        held = [s for s in sl if s["status"] == "held"]
        rows.append({
            "asset": a["name"], "asset_id": a["id"], "slots": len(sl), "sold": len(sold), "unsold": len(free), "held": len(held),
            "rate_card_inr": a["rate_inr"], "floor_inr": a["floor_inr"], "reach_per_slot": a["reach"], "reach_unit": a["reach_unit"],
            "sold_revenue_inr": sum(s["sold_price_inr"] or 0 for s in sold),
            "unsold_value_inr": sum(s["rate_inr"] for s in free),
            "unsold_slots": [{"slot_id": s["id"], "label": s["label"], "dates": f"{s['start_date']} to {s['end_date']}"} for s in free[:6]],
        })  # fmt: skip
    tot_slots = sum(r["slots"] for r in rows)
    return {
        "month": month, "assets": rows, "total_slots": tot_slots, "sold": sum(r["sold"] for r in rows),
        "unsold": sum(r["unsold"] for r in rows), "held": sum(r["held"] for r in rows), "booked_revenue_inr": sum(r["sold_revenue_inr"] for r in rows),
        "unsold_value_inr": sum(r["unsold_value_inr"] for r in rows),
        "unsold_value_text": inr(sum(r["unsold_value_inr"] for r in rows)),
    }  # fmt: skip


def pick_brands(d: Data) -> list[dict[str, Any]]:
    scored = marketability_all(d)
    cat_total = sum(sum(s["weekly_sales"][-4:]) for s in d.skus)
    out = []
    for b in d.brands:
        m = marketability_brand(d, b, scored)
        rows = [s for s in d.skus if s["brand_id"] == b["id"]]
        w = [sum(s["weekly_sales"][-4:]) for s in rows]
        trend = sum(s["search_trend_pct"] * x for s, x in zip(rows, w, strict=True)) / (sum(w) or 1)
        share = sum(w) / cat_total * 100 if cat_total else 0
        headroom = clamp(60 - share + trend * 2.5)
        hist = [r for r in d.history if r["brand_id"] == b["id"]]
        agg = agg_roi(hist, avg_margin_pct(d, b["id"])) if hist else None
        per_asset = sorted((agg_roi([r])["incremental_roas"] or 0 for r in hist if r["spend_inr"] >= 50_000), reverse=True)
        top2 = per_asset[:2]
        roi_score = clamp((sum(top2) / len(top2)) / 5 * 100) if top2 else 40.0  # proven winners matter, not the blended average
        unspent = max(0, (b["coop_budget_inr"] or 0) - (b["coop_spent_inr"] or 0))
        budget_score = clamp(unspent / 250_000 * 100)
        moment_score = 100.0 if b.get("moment") else 20.0
        total = round(0.30 * m["score"] + 0.20 * headroom + 0.25 * roi_score + 0.15 * budget_score + 0.10 * moment_score, 1)
        reasons = []
        reasons.append(f"marketability {m['score']} (grade {m['grade']})")
        if agg:
            reasons.append(f"best placements return {', '.join(f'{x}x' for x in top2)} incremental ROAS "
                           f"({inr(agg['spend_inr'])} spent over six months)")
        reasons.append(f"{inr(unspent)} unspent co-marketing budget")
        if b.get("moment"):
            reasons.append(b["moment"])
        reasons.append(f"headroom {headroom:.0f}/100 (brand is {share:.1f}% of tracked sales, search {trend:+.0f}%)")
        pk = [p for p in d.packages if p["brand_id"] == b["id"]]
        stage = "booked" if any(p["status"] == "booked" for p in pk) else "held" if any(p["status"] == "verbal_yes" for p in pk) else "quoted" if any(
            p["status"] in ("quoted", "pending_approval") for p in pk) else "package built" if pk else "not pitched"
        out.append({"brand": b["name"], "brand_id": b["id"], "pitch_score": total, "reasons": reasons,
                    "marketing_contact_id": b.get("mkt_counterparty_id"), "pipeline_stage": stage,
                    "suggested_budget_inr": int(min(200_000, round(unspent * 0.5 / 5000) * 5000)) if unspent else 0,
                    "marketability": m["score"], "unspent_coop_inr": unspent})  # fmt: skip
    out.sort(key=lambda r: -r["pitch_score"])
    return out


# ---------------- brand type and ad-sales price points ----------------

# type -> (open, aim to close, walk-away) as a percent of the rate card. Below the walk-away needs the manager.
BRAND_TYPES: dict[str, tuple[int, int, int]] = {"premium": (130, 120, 100), "standard": (120, 100, 100), "strategic": (100, 100, 80)}
PITCH_STYLES = {
    "premium": "Scarcity and their own ROI: the best placements are nearly gone and they have proven returns. Open high, hold the price, "
               "and concede only value (extra days, a bonus push, a bundle), not rupees, until the aim-to-close price.",
    "standard": "Value and reach: what our audience gives them for the money, with their incremental numbers. Be firm on price; offer a smaller "
                "test or a bundle rather than a discount.",
    "strategic": "Partnership: they bring growth and new customers to the platform. Flexible and warm; propose a joint plan, trade package "
                 "size and exclusivity for price, and concede value first.",
}  # fmt: skip
PREMIUM_MIN_MARKETABILITY, PREMIUM_MIN_TOP_IROAS = 68.0, 5.0
STRATEGIC_MIN_NEW_CUSTOMER_SHARE, STRATEGIC_MIN_GROWTH_PCT = 0.35, 4.0


def classify_brand(d: Data, brand: dict) -> dict[str, Any]:
    """premium / standard / strategic from the brand's own data, with the reasons and the three price points.

    Strategic (brings growth to the platform) wins when two of: new-customer share of its ad orders >= 35%, brand sales
    growth >= 4% month on month, an exclusive or launch-partner moment. Premium: high marketability, proven top
    placements (avg of best two incremental ROAS >= 5x) and a moment or a scarce best slot. Everything else is standard.
    """
    m = marketability_brand(d, brand, marketability_all(d))
    hist = [r for r in d.history if r["brand_id"] == brand["id"]]
    top2 = sorted((agg_roi([r])["incremental_roas"] or 0 for r in hist if r["spend_inr"] >= 50_000), reverse=True)[:2]
    top_iroas = sum(top2) / len(top2) if top2 else 0.0
    orders = sum(r["orders"] for r in hist)
    nc_share = sum(r["new_customers"] for r in hist) / orders if orders else 0.0
    growth = brand_sales(d, brand["id"])["mom_pct"]
    moment = (brand.get("moment") or "").strip()
    exclusive = "exclusive" in moment.lower()
    ranked = best_assets(d, brand)
    best_free = next((r for r in ranked if r["basis"] == "own history"), None)
    scarce = bool(best_free and 0 < best_free["unsold_slots"] <= 2)
    strategic_hits = [t for t, ok in (
        (f"{nc_share * 100:.0f}% of its ad orders are new customers", nc_share >= STRATEGIC_MIN_NEW_CUSTOMER_SHARE),
        (f"sales growing {growth:+.1f}% month on month", growth >= STRATEGIC_MIN_GROWTH_PCT),
        (f"exclusive or launch partner: {moment}", exclusive),
    ) if ok]  # fmt: skip
    if len(strategic_hits) >= 2:
        btype = "strategic"
        reasons = [*strategic_hits, f"marketability {m['score']}"]
    elif m["score"] >= PREMIUM_MIN_MARKETABILITY and top_iroas >= PREMIUM_MIN_TOP_IROAS and (moment or scarce):
        btype = "premium"
        reasons = [f"marketability {m['score']} (grade {m['grade']})", f"best two placements return {top_iroas:.1f}x incremental ROAS on average"]
        if scarce and best_free:
            reasons.append(f"{best_free['asset']} is their best placement and only {best_free['unsold_slots']} slot(s) are unsold")
        if moment:
            reasons.append(f"moment: {moment}")
    else:
        btype = "standard"
        reasons = [f"no premium or strategic signal: marketability {m['score']}, best placements {top_iroas:.1f}x incremental ROAS",
                   f"sales {growth:+.1f}% month on month, {nc_share * 100:.0f}% new-customer share of ad orders",
                   "gains more from the platform's reach than it adds to the platform's growth"]  # fmt: skip
    o, t, w = BRAND_TYPES[btype]
    return {"type": btype, "reasons": reasons, "open_pct": o, "target_pct": t, "walk_away_pct": w, "pitch_style": PITCH_STYLES[btype]}


def contact_role(counterparty: dict | None) -> str:
    n = ((counterparty or {}).get("name") or "").lower()
    if any(k in n for k in ("founder", "ceo", "owner")):
        return "founder"
    if "agency" in n:
        return "agency"
    if "head" in n or "director" in n:
        return "marketing head"
    return "marketing manager"


def price_package(items: list[dict], discount_pct: float = 0.0, points: tuple[int, int, int] = BRAND_TYPES["standard"]) -> dict[str, Any]:
    """Price a package from the rate card and a brand type's (open, target, walk-away) percentages.

    `discount_pct` is off the OPENING price (what the brand was first quoted). `floor_total_inr` is the walk-away: a net below
    it needs the category manager's approval. Never put floor_total_inr or the rate-card total in front of the model.
    """
    op, tp, wp = points
    list_total = sum(i["rate_inr"] for i in items)
    open_total = int(round(list_total * op / 100))
    target_total = int(round(list_total * tp / 100))
    floor_total = int(round(list_total * wp / 100))
    net = int(round(open_total * (1 - discount_pct / 100)))
    max_disc = round((1 - floor_total / open_total) * 100, 1) if open_total else 0.0
    return {"list_total_inr": list_total, "open_total_inr": open_total, "target_total_inr": target_total, "floor_total_inr": floor_total,
            "discount_pct": discount_pct, "net_total_inr": net, "within_floor": net >= floor_total, "max_discount_pct": max_disc,
            "suggested_counter_discount_pct": round((1 - target_total / open_total) * 100, 1) if open_total else 0.0}  # fmt: skip


def check_floor(price: dict[str, Any]) -> dict[str, Any]:
    """Playbook-style check for the walk-away price (rule id adsales.rate_card_floor). The message is for the manager's screen only."""
    ok = price["within_floor"]
    msg = (f"Net price {inr_full(price['net_total_inr'])} is at or above the walk-away price of {inr_full(price['floor_total_inr'])}."
           if ok else f"Net price {inr_full(price['net_total_inr'])} is below the walk-away price of {inr_full(price['floor_total_inr'])} "
                      f"(a {price['discount_pct']:g}% discount off the opening price; the most we can give alone is {price['max_discount_pct']:g}%).")  # fmt: skip
    return {"ok": ok, "rule": "adsales.rate_card_floor", "label": "rate-card floor price", "limit": price["floor_total_inr"],
            "value": price["net_total_inr"], "message": msg}  # fmt: skip


def build_package(d: Data, brand: dict, budget: int, smaller_test: bool = False,
                  segment: dict | None = None, only_assets: tuple[str, ...] | None = None) -> dict[str, Any]:  # fmt: skip
    """Greedy package from the brand's best incremental-ROAS assets and the earliest unsold slots that fit the budget.

    only_assets limits the package to those asset ids (for example the combo / bundle placement for a cross-category pitch)."""
    if smaller_test:
        budget = min(budget, max(30_000, int(round(budget * 0.3 / 5000) * 5000)))
    ranked = [r for r in best_assets(d, brand) if r["unsold_slots"] > 0 and (r["incremental_roas"] or 0) >= MIN_USEFUL_IROAS
              and (not only_assets or r["asset_id"] in only_assets)]  # fmt: skip
    chosen = ranked[:1] if smaller_test else ranked[:3]
    today = d.today.isoformat()
    items: list[dict] = []
    pricing = classify_brand(d, brand)
    # the budget is what the brand PAYS (the opening price), not the rate-card total. The smaller test is a fraction of the stated budget
    # sized on the rate card (it is far below the budget anyway), so it keeps the rate-card measure.
    factor = 1.0 if smaller_test else pricing["open_pct"] / 100
    remaining = budget
    max_per_asset = 2 if len(chosen) > 1 else 3
    for r in chosen:
        free = sorted((s for s in unsold_slots(d, r["asset_id"]) if s["start_date"] >= today), key=lambda s: s["start_date"])
        n = 0
        for s in free:
            if n >= (1 if smaller_test else max_per_asset) or s["rate_inr"] * factor > remaining:
                continue
            items.append({"slot_id": s["id"], "asset_id": s["asset_id"], "asset": d.asset_by_id[s["asset_id"]]["name"],
                          "label": s["label"], "start_date": s["start_date"], "end_date": s["end_date"], "reach": s["reach"],
                          "rate_inr": s["rate_inr"], "floor_inr": s["floor_inr"], "incremental_roas": r["incremental_roas"],
                          "basis": r["basis"], "target_segment": None})  # fmt: skip
            remaining -= s["rate_inr"] * factor
            n += 1
    # use leftover budget on the best asset
    for r in chosen[:1]:
        used = {i["slot_id"] for i in items}
        for s in sorted(unsold_slots(d, r["asset_id"]), key=lambda s: s["start_date"]):
            if s["id"] not in used and s["rate_inr"] * factor <= remaining and s["start_date"] >= today and not smaller_test \
                    and sum(1 for i in items if i["asset_id"] == r["asset_id"]) < 3:
                items.append({"slot_id": s["id"], "asset_id": s["asset_id"], "asset": d.asset_by_id[s["asset_id"]]["name"],
                              "label": s["label"], "start_date": s["start_date"], "end_date": s["end_date"], "reach": s["reach"],
                              "rate_inr": s["rate_inr"], "floor_inr": s["floor_inr"], "incremental_roas": r["incremental_roas"],
                              "basis": r["basis"], "target_segment": None})  # fmt: skip
                remaining -= s["rate_inr"] * factor
    if segment:
        for i in items:
            if i["asset_id"] in ("whatsapp_broadcast", "push_notification", "email"):
                i["target_segment"] = {"id": segment["id"], "name": segment["name"], "size": segment["size"]}
    price = price_package(items, 0.0, (pricing["open_pct"], pricing["target_pct"], pricing["walk_away_pct"]))
    hist_by_asset = {r["asset_id"]: agg_roi([r]) for r in d.history if r["brand_id"] == brand["id"]}
    exp_inc = exp_rev = 0.0
    n_by_asset: dict[str, int] = {}
    for i in items:
        n = n_by_asset.get(i["asset_id"], 0)
        n_by_asset[i["asset_id"]] = n + 1
        sat = 1 - 0.10 * n
        h = hist_by_asset.get(i["asset_id"])
        roas = h["roas"] if h else (category_benchmarks(d)[i["asset_id"]]["roas"] or 0) * 0.85
        exp_inc += i["rate_inr"] * i["incremental_roas"] * sat
        exp_rev += i["rate_inr"] * roas * sat
    aov = agg_roi([r for r in d.history if r["brand_id"] == brand["id"]]).get("aov_inr") or 500
    expected = {"reach_total": sum(i["reach"] for i in items), "reach_note": "impressions, messages and samples across slots; not unique customers", "orders": int(round(exp_rev / aov)),
                "revenue_inr": int(round(exp_rev)), "incremental_revenue_inr": int(round(exp_inc)),
                "roas": round(exp_rev / price["open_total_inr"], 2) if items else None,
                "incremental_roas": round(exp_inc / price["open_total_inr"], 2) if items else None}  # fmt: skip
    # objection handling: where the brand's money did and did not work
    ranked_all = best_assets(d, brand)
    own = [r for r in ranked_all if r["basis"] == "own history"]
    weak = [r for r in own if (r["incremental_roas"] or 0) < 1.0 and r["spend_inr"] >= 60_000]
    objection = {
        "if_they_say_roi_was_low": (
            f"Raw ROAS flatters placements that mostly capture sales that would have happened anyway. On {weak[0]['asset']} you got "
            f"{weak[0]['roas']}x raw but only {weak[0]['incremental_roas']}x incremental. This package avoids it and uses placements that "
            f"returned {', '.join(str(i['incremental_roas']) + 'x on ' + i['asset'] for i in {x['asset_id']: x for x in items}.values())} incremental."
            if weak and items else "Quote the brand's own incremental ROAS on each placement in the package, not raw ROAS."),
        "smaller_test_offer": None,
    }
    if not smaller_test and items:
        t = build_package(d, brand, budget, smaller_test=True, segment=segment, only_assets=only_assets)
        objection["smaller_test_offer"] = {"package_id": t["package_id"], "budget_inr": t["price"]["list_total_inr"],
                                           "items": [i["label"] for i in t["items"]],
                                           "success_threshold": "incremental ROAS of at least 2x; otherwise no follow-on commitment"}  # fmt: skip
    tag = "-" + "".join(a[0] for a in only_assets).upper() if only_assets else ""  # e.g. -C for the combo / bundle placement
    pid = f"PKG-{brand['id']}-{budget}{tag}-{'T' if smaller_test else 'F'}"
    return {"package_id": pid, "brand_id": brand["id"], "brand": brand["name"], "budget_inr": budget, "items": items,
            "price": price, "pricing": pricing, "expected": expected, "unspent_budget_inr": max(0, int(remaining)), "objection_handling": objection,
            "smaller_test": smaller_test}  # fmt: skip


# ---------------- customer segments ----------------

# id -> (name, description, criteria, focus)
SEGMENT_SPECS: dict[str, dict[str, Any]] = {
    "dog_chicken_treat_no_grainfree": {
        "name": "Dog parents: chicken-treat repeat buyers, no grain-free yet",
        "criteria": "dog owners who bought chicken treats 25-35 days ago and never bought a grain-free product",
        "focus": {"pet_type": "dog", "subcategories": ["treats"], "needs_grain_free": True},
    },
    "lapsed_treat_buyers": {
        "name": "Lapsed treat buyers",
        "criteria": "bought treats 70-150 days ago, nothing in treats since",
        "focus": {"pet_type": None, "subcategories": ["treats"], "needs_grain_free": False},
    },
    "puppy_parents_starter": {
        "name": "Puppy parents who never bought treats",
        "criteria": "dog owners with a puppy and no treats purchase",
        "focus": {"pet_type": "dog", "subcategories": ["treats", "dry_food"], "needs_grain_free": False},
    },
    "cat_litter_replenish_due": {
        "name": "Cat parents due a litter refill",
        "criteria": "cat owners whose last litter purchase was 26-45 days ago",
        "focus": {"pet_type": "cat", "subcategories": ["litter"], "needs_grain_free": False},
    },
    "price_sensitive_dry_food": {
        "name": "Price-sensitive dry-food buyers",
        "criteria": "high price sensitivity and a dry-food purchase in the last 120 days",
        "focus": {"pet_type": None, "subcategories": ["dry_food"], "needs_grain_free": False},
    },
    "senior_dog_premium": {
        "name": "Senior-dog parents, low price sensitivity",
        "criteria": "senior dogs, low price sensitivity, dry-food buyers",
        "focus": {"pet_type": "dog", "subcategories": ["dry_food"], "needs_grain_free": False},
    },
}  # fmt: skip


def _days_ago(p: dict, as_of: date) -> int:
    return (as_of - date.fromisoformat(p["date"])).days


def in_segment(seg_id: str, c: dict, sku_by_id: dict[str, dict], as_of: date) -> bool:
    P = [(p, sku_by_id[p["sku"]]) for p in c["purchases"] if p["sku"] in sku_by_id]
    ago = lambda p: _days_ago(p, as_of)  # noqa: E731
    if seg_id == "dog_chicken_treat_no_grainfree":
        return (c["pet_type"] == "dog" and any(s["subcategory"] == "treats" and s["flavour"] == "chicken" and 25 <= ago(p) <= 35 for p, s in P)
                and not any(s["grain_free"] for _, s in P))  # fmt: skip
    if seg_id == "lapsed_treat_buyers":
        t = [ago(p) for p, s in P if s["subcategory"] == "treats"]
        return bool(t) and min(t) >= 60 and any(70 <= x <= 150 for x in t)
    if seg_id == "puppy_parents_starter":
        return c["pet_type"] == "dog" and c["life_stage"] == "puppy" and not any(s["subcategory"] == "treats" for _, s in P)
    if seg_id == "cat_litter_replenish_due":
        t = [ago(p) for p, s in P if s["subcategory"] == "litter"]
        return c["pet_type"] == "cat" and bool(t) and 26 <= min(t) <= 45
    if seg_id == "price_sensitive_dry_food":
        return c["price_sensitivity"] == "high" and any(s["subcategory"] == "dry_food" and ago(p) <= 120 for p, s in P)
    if seg_id == "senior_dog_premium":
        return (c["pet_type"] == "dog" and c["life_stage"] == "senior" and c["price_sensitivity"] == "low"
                and any(s["subcategory"] == "dry_food" for _, s in P))  # fmt: skip
    return False


def _mix(vals: list[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for v in vals:
        out[v] = out.get(v, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def segment_row(sid: str, name: str, criteria: str, focus: dict[str, Any], members: list[dict], sku_by_id: dict[str, dict]) -> dict[str, Any]:
    """A g_segments row (id, name, size, data) for the given member customers."""
    gaps, orders = [], []
    flav: list[str] = []
    for c in members:
        ps = sorted(c["purchases"], key=lambda p: p["date"])
        orders += [p["inr"] for p in ps]
        gaps += [(date.fromisoformat(b["date"]) - date.fromisoformat(a["date"])).days for a, b in zip(ps, ps[1:], strict=False)]
        flav += [sku_by_id[p["sku"]]["flavour"] for p in ps if p["sku"] in sku_by_id and sku_by_id[p["sku"]]["flavour"]]
    reach = {ch: sum(1 for c in members if c["channels"].get(ch, 0) > 0) for ch in CHANNELS}
    open_ = {ch: round(sum(c["channels"][ch] for c in members if c["channels"].get(ch, 0) > 0) / max(1, reach[ch]), 1) for ch in CHANNELS}
    lang = _mix([c["language"] for c in members])
    return {
        "id": sid, "name": name, "size": len(members),
        "data": {
            "criteria": criteria, "focus": focus, "pet_mix": _mix([c["pet_type"] for c in members]),
            "stage_mix": _mix([c["life_stage"] for c in members]), "breed_size_mix": _mix([c["breed_size"] for c in members]),
            "language_mix": lang, "preferred_language": next(iter(lang), "english"),
            "price_sensitivity_mix": _mix([c["price_sensitivity"] for c in members]),
            "avg_order_inr": round(sum(orders) / len(orders)) if orders else 0,
            "avg_repurchase_gap_days": round(sum(gaps) / len(gaps)) if gaps else None,
            "top_flavours": list(_mix(flav))[:3], "channel_reach": reach, "channel_engagement": open_,
            "sample_customer_ids": [c["id"] for c in members[:5]],
        },
    }  # fmt: skip


def compute_segments(customers: list[dict], skus: list[dict], as_of: date | None = None) -> list[dict[str, Any]]:
    as_of = as_of or date.today()
    sku_by_id = {s["id"]: s for s in skus}
    return [segment_row(sid, spec["name"], spec["criteria"], spec["focus"],
                        [c for c in customers if in_segment(sid, c, sku_by_id, as_of)], sku_by_id)
            for sid, spec in SEGMENT_SPECS.items()]  # fmt: skip


CHANNELS = ["whatsapp", "push", "email", "in_app"]


def sku_fit(seg: dict, s: dict) -> float:
    """0-1: how well a SKU suits a segment (pet, subcategory, grain-free need, favourite flavour)."""
    f = seg["data"]["focus"]
    if f.get("pet_type") and s["pet_type"] != f["pet_type"]:
        return 0.0
    if f.get("needs_grain_free") and not s["grain_free"]:
        return 0.0
    fit = 1.0 if s["subcategory"] in f["subcategories"] else 0.0
    if fit and s["flavour"] and s["flavour"] in seg["data"].get("top_flavours", []):
        fit = min(1.0, fit + 0.1)
    return fit


def recommend_products(d: Data, seg: dict, limit: int = 3) -> list[dict[str, Any]]:
    scored = marketability_all(d)
    out = []
    for s in d.skus:
        fit = sku_fit(seg, s)
        if fit <= 0 or s["stock_cover_days"] < BLOCK_COVER_DAYS:
            continue
        room = max_offer_pct(s["margin_pct"], d.margin_floor_pct)
        score = round(100 * (0.5 * scored[s["id"]]["score"] / 100 + 0.3 * fit + 0.2 * clamp(room / MAX_OFFER_PCT * 100) / 100), 1)
        why = [f"fits segment ({'grain-free ' if s['grain_free'] else ''}{s['subcategory'].replace('_', ' ')} for {s['pet_type']}s)",
               f"marketability {scored[s['id']]['score']}", f"margin {s['margin_pct']:.0f}% leaves room for up to {room:g}% off"]
        if s["stock_cover_days"] < 21:
            why.append(f"stock cover only {s['stock_cover_days']:.0f} days")
        out.append({"sku_id": s["id"], "name": s["name"], "brand": d.brand_by_id[s["brand_id"]]["name"], "price_inr": s["price_inr"],
                    "score": score, "max_offer_pct": room, "reasons": why})  # fmt: skip
    out.sort(key=lambda r: -r["score"])
    return out[:limit]


def best_channel(d: Data, seg: dict, offer_pct: float | None = None) -> dict[str, Any]:
    best = None
    for ch in CHANNELS:
        reach = seg["data"]["channel_reach"].get(ch, 0)
        rate = response_rate(d, seg["id"], ch)
        orders = reach * (rate["conv_rate_pct"] / 100)
        if best is None or orders > best["expected_orders"]:
            best = {"channel": ch, "reachable": reach, "conv_rate_pct": rate["conv_rate_pct"], "expected_orders": round(orders, 1)}
    return best or {}


def find_segments(d: Data, skus: list[dict], focus_sub: str | None = None) -> list[dict[str, Any]]:
    """Segments that fit the given SKUs, ranked by conversion x sqrt(reachable) (right customers, enough of them);
    segments whose best SKU is in the focus subcategory get a 1.5x boost."""
    scored = marketability_all(d)
    out = []
    for seg in d.segments:
        fits = [(sku_fit(seg, s), s) for s in skus]
        fits = [(f, s) for f, s in fits if f >= 0.5]
        if not fits or not seg["size"]:
            continue
        f, s = max(fits, key=lambda x: (x[0], scored[x[1]["id"]]["score"]))
        bc = best_channel(d, seg)
        rank = f * bc.get("conv_rate_pct", 0) * (bc.get("reachable", 0) ** 0.5) * (1.5 if focus_sub and s["subcategory"] == focus_sub else 1.0)
        out.append({"segment_id": seg["id"], "name": seg["name"], "size": seg["size"], "best_sku": {"id": s["id"], "name": s["name"]},
                    "fit": round(f, 2), "best_channel": bc, "preferred_language": seg["data"]["preferred_language"],
                    "criteria": seg["data"]["criteria"], "_rank": rank})  # fmt: skip
    out.sort(key=lambda r: -r["_rank"])
    for r in out:
        r.pop("_rank")
    return out


# ---------------- campaigns ----------------


def max_offer_pct(margin_pct: float, floor_pct: float) -> float:
    """Largest discount that keeps the SKU's margin at or above the playbook floor (capped at MAX_OFFER_PCT).

    Margin after a discount d on price: 1 - (1 - m) / (1 - d) >= floor.
    """
    if margin_pct <= floor_pct:
        return 0.0
    d = 1 - (1 - margin_pct / 100) / (1 - floor_pct / 100)
    return round(min(MAX_OFFER_PCT, int(d * 1000) / 10), 1)


def margin_after_offer(margin_pct: float, offer_pct: float) -> float:
    return round((1 - (1 - margin_pct / 100) / (1 - offer_pct / 100)) * 100, 1)


def recommended_offer(seg: dict, room: float) -> float:
    sens = (next(iter(seg["data"]["price_sensitivity_mix"]), "medium"))
    cap = {"high": 12.0, "medium": 8.0, "low": 5.0}.get(sens, 8.0)
    pct = min(cap, room)
    return float(int(pct)) if pct >= 3 else 0.0


def response_rate(d: Data, seg_id: str, channel: str) -> dict[str, Any]:
    for r in d.responses:
        if r["segment_id"] == seg_id and r["channel"] == channel:
            return r
    rows = [r for r in d.responses if r["channel"] == channel]
    if rows:
        return {"segment_id": seg_id, "channel": channel, "sent": sum(r["sent"] for r in rows),
                "conv_rate_pct": round(sum(r["conv_rate_pct"] for r in rows) / len(rows), 2), "avg_offer_pct": 10.0}  # fmt: skip
    return {"segment_id": seg_id, "channel": channel, "sent": 0, "conv_rate_pct": 2.0, "avg_offer_pct": 10.0}


_HOOKS = {
    "dog_chicken_treat_no_grainfree": ("It is about time for your dog's next treat pack.", "Aapke dog ke treats ka time ho gaya hai."),
    "lapsed_treat_buyers": ("We have missed you.", "Aapki yaad aayi."),
    "puppy_parents_starter": ("New puppy?", "Naya puppy?"),
    "cat_litter_replenish_due": ("Your cat's litter is probably running low.", "Aapki billi ka litter khatam hone wala hoga."),
    "price_sensitive_dry_food": ("A better deal on your regular food.", "Aapke regular food par better deal."),
    "senior_dog_premium": ("Gentle nutrition for your senior dog.", "Senior dog ke liye soft nutrition."),
}


def template_copy(seg: dict, sku: dict, brand: dict, channel: str, offer_pct: float, price_after: int) -> dict[str, str]:
    lang = seg["data"]["preferred_language"]
    hook_en, hook_hi = _HOOKS.get(seg["id"], ("Something your pet will love.", "Aapke pet ke liye kuch khaas."))
    gf = " Grain-free," if sku["grain_free"] else ""
    off_en = f" {offer_pct:g}% off, now {inr_full(price_after)}." if offer_pct else f" {inr_full(sku['price_inr'])}."
    off_hi = f" {offer_pct:g}% off, ab sirf {inr_full(price_after)}." if offer_pct else f" Sirf {inr_full(sku['price_inr'])}."
    name = sku["name"]
    if lang == "hinglish":
        body = f"{hook_hi} Try karo {name}.{gf.replace('Grain-free,', ' Grain-free,')}{off_hi} Aaj hi order karein."
        subj = f"{name}: {offer_pct:g}% off" if offer_pct else name
        title = f"{name} par {offer_pct:g}% off" if offer_pct else name
    else:
        body = f"{hook_en} Try {name}.{gf}{off_en} Order today."
        subj = f"{name}: {offer_pct:g}% off" if offer_pct else name
        title = f"{offer_pct:g}% off {name}" if offer_pct else name
    body = body.replace("..", ".").replace("  ", " ")
    if channel == "whatsapp":
        return {"language": lang, "body": f"Hi! {body}"}
    short = (f"{off_hi.strip()} Order today." if lang == "hinglish" else f"{off_en.strip()} Order today.")
    if channel == "push":
        return {"language": lang, "title": title[:40], "body": f"{hook_hi if lang == 'hinglish' else hook_en} {short}"[:110]}
    if channel == "email":
        return {"language": lang, "subject": subj, "body": f"{body}\n\nFrom {brand['name']} via our pet store."}
    return {"language": lang, "title": title[:40], "body": short[:120]}


def copy_text(copy: dict) -> str:
    return " ".join(str(copy.get(k, "")) for k in ("title", "subject", "body"))


def validate_copy(copy: dict, channel: str, allowed_numbers: set[str]) -> str | None:
    """Return an error string if model-written copy is too long or quotes a number Python did not produce."""
    text = copy_text(copy)
    limit = CHANNEL_LIMITS[channel]
    if len(copy.get("body", "")) > limit:
        return f"{channel} message body must be at most {limit} characters (got {len(copy.get('body', ''))})."
    for tok in re.findall(r"\d[\d,]*(?:\.\d+)?", text):
        n = tok.replace(",", "").rstrip(".")
        if n not in allowed_numbers:
            return (f"The copy contains the number {tok}, which did not come from the tools. Only use these numbers: "
                    f"{', '.join(sorted(allowed_numbers))}.")  # fmt: skip
    return None


def allowed_copy_numbers(sku: dict, offer_pct: float, price_after: int) -> set[str]:
    nums = {str(int(sku["price_inr"])), str(price_after)}
    nums |= {n for n in re.findall(r"\d+(?:\.\d+)?", sku["name"])}
    if offer_pct:
        nums |= {f"{offer_pct:g}", str(int(offer_pct))}
    return nums


def draft_offer(sku: dict, seg: dict, floor_pct: float, requested: float | None) -> dict[str, Any]:
    room = max_offer_pct(sku["margin_pct"], floor_pct)
    rec = recommended_offer(seg, room)
    pct = rec if requested is None or requested < 0 else float(requested)
    capped = pct > room
    pct = min(pct, room)
    price_after = int(round(sku["price_inr"] * (1 - pct / 100)))
    return {"pct": pct, "price_inr": sku["price_inr"], "price_after_inr": price_after, "max_allowed_pct": room,
            "capped": capped, "margin_after_pct": margin_after_offer(sku["margin_pct"], pct) if pct else sku["margin_pct"],
            "within_margin_rule": True, "margin_floor_pct": floor_pct}  # fmt: skip


def forecast_campaign(d: Data, seg: dict, sku: dict, channel: str, offer: dict) -> dict[str, Any]:
    rate = response_rate(d, seg["id"], channel)
    reach = seg["data"]["channel_reach"].get(channel, 0)
    factor = clamp(1 + 0.04 * (offer["pct"] - rate["avg_offer_pct"]), 0.7, 1.6) if rate["avg_offer_pct"] is not None else 1.0
    conv = rate["conv_rate_pct"] * factor
    orders = reach * conv / 100
    units = 1.2
    rev = orders * offer["price_after_inr"] * units
    margin_pct = offer["margin_after_pct"]
    return {
        "audience_size": seg["size"], "reachable": reach, "reach_pct": round(reach / seg["size"] * 100, 1) if seg["size"] else 0,
        "expected_conversion_pct": round(conv, 2), "expected_orders": int(round(orders)),
        "expected_revenue_inr": int(round(rev)), "expected_revenue_text": inr(rev),
        "expected_gross_margin_inr": int(round(rev * margin_pct / 100)),
        "range": {"orders_low": int(round(orders * 0.8)), "orders_high": int(round(orders * 1.2)),
                  "revenue_low_inr": int(round(rev * 0.8)), "revenue_high_inr": int(round(rev * 1.2))},
        "basis": f"{rate['sent']:,} past messages to this segment on {channel} converted at {rate['conv_rate_pct']}% "
                 f"(at ~{rate['avg_offer_pct']:g}% off); this offer is {offer['pct']:g}% off.",
        "units_per_order": units,
    }  # fmt: skip


def simulate_results(campaign_id: str, forecast: dict, channel: str, seg: dict) -> dict[str, Any]:
    """Deterministic 'actuals' for a launched campaign: forecast x a factor in [0.85, 1.15] derived from the id."""
    u = int(hashlib.sha256(campaign_id.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    factor = 0.85 + 0.30 * u
    orders = int(round(forecast["expected_orders"] * factor))
    per_order = forecast["expected_revenue_inr"] / forecast["expected_orders"] if forecast["expected_orders"] else 0
    rev = int(round(orders * per_order))
    gm_pct = forecast["expected_gross_margin_inr"] / forecast["expected_revenue_inr"] if forecast["expected_revenue_inr"] else 0
    engagement = seg["data"]["channel_engagement"].get(channel, 20.0)
    delivered = int(round(forecast["reachable"] * 0.97))
    return {
        "simulated": True, "delivered": delivered, "opened": int(round(delivered * engagement / 100)),
        "orders": orders, "revenue_inr": rev, "revenue_text": inr(rev), "gross_margin_inr": int(round(rev * gm_pct)),
        "vs_forecast_orders_pct": round((orders / forecast["expected_orders"] - 1) * 100, 1) if forecast["expected_orders"] else None,
        "vs_forecast_revenue_pct": round((rev / forecast["expected_revenue_inr"] - 1) * 100, 1) if forecast["expected_revenue_inr"] else None,
    }  # fmt: skip


def month_bounds(today: date) -> tuple[date, date]:
    start = today.replace(day=1)
    nxt = (start + timedelta(days=32)).replace(day=1)
    return start, nxt - timedelta(days=1)

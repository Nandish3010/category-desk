"""Synthetic sales history, stock and competitor prices for replenishment and pricing (Round 4).

Deterministic (seeded per SKU); nothing from a real company. The data itself lives in the category pack (`Pack.supply`); this module
turns it into rows: ~90 days of daily units per SKU (weekday pattern, noise, a few trending SKUs), vendor lead times, competitor
price history. A pack with no supply data seeds nothing and the tools say so.
"""

from __future__ import annotations

import random
from datetime import date, timedelta

from .packs import get_pack

HISTORY_DAYS = 90
WEEKS = 13
# Monday..Sunday weekly pattern (pet e-commerce: weekends sell more); normalised below
WEEKDAY_PATTERN = [0.94, 0.90, 0.95, 1.00, 1.08, 1.18, 1.00]


def daily_history(sku_id: str, base_daily: float, trend_per_day: float, days: int = HISTORY_DAYS) -> list[int]:
    """Units per day, oldest first. `base_daily` is today's level; a positive trend means demand was lower earlier."""
    rng = random.Random(f"supply:{sku_id}")
    mean_f = sum(WEEKDAY_PATTERN) / 7
    end = date.today() - timedelta(days=1)
    out = []
    for i in range(days):
        d = end - timedelta(days=days - 1 - i)
        level = base_daily * max(0.3, 1 + trend_per_day * (i - (days - 1)))
        noise = 1 + rng.gauss(0, 0.08)
        out.append(max(0, int(round(level * WEEKDAY_PATTERN[d.weekday()] / mean_f * noise))))
    return out


def competitor_history(sku_id: str, idx: int, now_price: float, drop_pct: float) -> list[float]:
    """Weekly competitor prices, oldest first, ending at now_price. drop_pct > 0: they cut their price over the last 3 weeks."""
    rng = random.Random(f"price:{sku_id}:{idx}")
    start = now_price / (1 - drop_pct / 100) if drop_pct else now_price
    out = []
    for w in range(WEEKS):
        if drop_pct and w >= WEEKS - 3:
            frac = (w - (WEEKS - 4)) / 3
            p = start + (now_price - start) * frac
        else:
            p = start * (1 + rng.uniform(-0.006, 0.006))
        out.append(round(p, 0))
    out[-1] = float(now_price)
    return out


def populate(st) -> None:
    sup = get_pack().supply
    if not sup:
        return
    end = (date.today() - timedelta(days=1)).isoformat()
    st.bulk_put("supply_vendors", [
        {"id": vid, "lead_time_days": lead, "cycle_days": cycle, "moq_units": moq} for vid, (lead, cycle, moq) in sup["vendors"].items()
    ])  # fmt: skip
    skus = []
    for sid, name, vendor, sub, price, margin, on_hand, case_pack, base, slope, elast in sup["skus"]:
        skus.append({"id": sid, "name": name, "vendor_id": vendor, "subcategory": sub, "price_inr": float(price),
                     "cost_inr": round(price * (1 - margin / 100), 2), "on_hand": on_hand, "case_pack": case_pack, "elasticity": elast,
                     "history_end": end, "daily_units": daily_history(sid, base, slope)})  # fmt: skip
    st.bulk_put("supply_skus", skus)
    ts = date.today().isoformat()
    rows = []
    for sid, (prices, drops) in sup["watch"].items():
        sku = next(s for s in skus if s["id"] == sid)
        comps = [{"name": sup["competitors"][i], "price": float(p), "history": competitor_history(sid, i, p, drops.get(i, 0))}
                 for i, p in enumerate(prices)]  # fmt: skip
        rows.append({"id": sid, "competitors": comps, "our_history": [sku["price_inr"]] * WEEKS, "updated_at": ts})
    st.bulk_put("price_watch", rows)

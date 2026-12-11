"""Synthetic growth data: Indian pet-care e-commerce, INR. Deterministic (fixed seeds); nothing from a real company.

Pure functions that return plain dicts shaped like the g_* tables (see store/growth_schema.py).
"""

from __future__ import annotations

import random
from datetime import date, timedelta
from typing import Any

MARGIN_MIN, MARGIN_MAX = 25.0, 40.0  # gross margin on pet e-commerce SKUs sits in this band
HISTORY_SPEND_SCALE = 3  # brand x asset history is a six-month total at realistic Indian pet e-commerce retail-media levels

WEEKS = [f"2026-W{n}" for n in range(37, 49)]  # 12 weeks, the last four match category_metrics (W45-W48)

# ---------------- brands ----------------

# id, name, vendor_id, counterparty_id, marketing counterparty, coop budget (INR, per quarter), coop spent, moment
BRANDS: list[tuple[str, str, str | None, str | None, str | None, int, int, str]] = [
    ("pawpure", "PawPure", "V-PAW", "PAWPURE", "PAWPURE-MKT", 400_000, 110_000,
     "Launching a grain-free chicken treats range; New Year gifting week"),
    ("munchkin", "Munchkin Naturals", "V-MUN", "BR-02", "BR-02-MKT", 300_000, 160_000,
     "Exclusive kitten starter range launch in January"),
    ("whiskerly", "Whiskerly Foods", "V-WHI", "V-WHI", None, 350_000, 240_000, "Year-end clearance on biscuits"),
    ("tailwag", "Tailwag Treats", None, None, None, 250_000, 90_000, "Grain-free duck treats relaunch"),
    ("cleanpaws", "CleanPaws Litter", None, None, None, 200_000, 150_000, ""),
    ("groomglow", "GroomGlow", None, None, None, 120_000, 100_000, ""),
]  # fmt: skip

# ---------------- SKUs ----------------
# id, brand, subcategory, name, pet, flavour, grain_free, price, margin%, rating, reviews, repeat%,
# weekly searches, search trend % (4 wk), stock cover days, price index (100 = competitor average),
# content score, returns %, sales weight, weekly sales slope, inbound note
_SKUS: list[tuple] = [
    # treats (14)
    ("PAW-T1", "pawpure", "treats", "PawPure Grain-Free Chicken Treats 200g", "dog", "chicken", 1, 349, 36, 4.5, 640, 31, 5200, 24, 14, 97, 86, 1.2, 0.060, 0.045, "PO-2041 (100 cartons) lands tomorrow"),
    ("PAW-T2", "pawpure", "treats", "PawPure Grain-Free Salmon Bites 150g", "dog", "salmon", 1, 399, 38, 4.4, 310, 26, 2900, 15, 28, 99, 78, 1.5, 0.035, 0.030, ""),
    ("PAW-T3", "pawpure", "treats", "PawPure Chicken Jerky Strips 100g", "dog", "chicken", 0, 249, 33, 4.3, 1100, 34, 4100, -2, 40, 102, 70, 1.8, 0.070, -0.010, ""),
    ("MUN-T1", "munchkin", "treats", "Munchkin Naturals Cat Crunchies Tuna 60g", "cat", "tuna", 0, 179, 35, 4.5, 820, 40, 3300, 9, 33, 98, 82, 1.0, 0.070, 0.005, ""),
    ("MUN-T2", "munchkin", "treats", "Munchkin Naturals Catnip Salmon Treats 50g", "cat", "salmon", 0, 199, 37, 4.2, 260, 22, 1500, 4, 52, 104, 65, 1.4, 0.030, 0.000, ""),
    ("MUN-T3", "munchkin", "treats", "Munchkin Naturals Kitten Treat Paste 3pk", "cat", "chicken", 0, 299, 34, 4.6, 410, 38, 1800, 11, 26, 97, 80, 0.8, 0.035, 0.020, ""),
    ("WHI-T1", "whiskerly", "treats", "Whiskerly Chicken Biscuits 500g", "dog", "chicken", 0, 299, 27, 4.1, 1900, 28, 4800, -6, 35, 112, 60, 2.2, 0.120, -0.025, ""),
    ("WHI-T2", "whiskerly", "treats", "Whiskerly Puppy Training Treats 200g", "dog", "chicken", 0, 229, 29, 4.3, 940, 30, 3600, 3, 30, 105, 68, 1.6, 0.080, -0.010, ""),
    ("WHI-T3", "whiskerly", "treats", "Whiskerly Dental Chews 7pk", "dog", "mixed", 0, 449, 31, 4.0, 700, 25, 2700, -3, 8, 108, 62, 3.1, 0.060, -0.030, ""),
    ("WHI-T4", "whiskerly", "treats", "Whiskerly Cat Treat Mix 200g", "cat", "mixed", 0, 189, 28, 4.2, 520, 27, 1600, 2, 48, 103, 63, 1.7, 0.030, 0.000, ""),
    ("TWG-T1", "tailwag", "treats", "Tailwag Chicken Biscuit Jar 400g", "dog", "chicken", 0, 279, 30, 4.2, 2300, 36, 5600, -9, 44, 110, 58, 1.9, 0.130, -0.040, ""),
    ("TWG-T2", "tailwag", "treats", "Tailwag Peanut Butter Bites 250g", "dog", "peanut", 0, 259, 32, 4.4, 1200, 33, 3900, 1, 38, 101, 72, 1.1, 0.090, -0.015, ""),
    ("TWG-T3", "tailwag", "treats", "Tailwag Grain-Free Duck Treats 150g", "dog", "duck", 1, 429, 39, 4.1, 90, 15, 1200, 12, 60, 100, 55, 1.3, 0.010, 0.020, ""),
    ("TWG-T4", "tailwag", "treats", "Tailwag Beef Sticks 100g", "dog", "beef", 0, 199, 26, 4.0, 1500, 29, 3000, -8, 41, 111, 55, 2.4, 0.080, -0.030, ""),
    # dry food (12)
    ("PAW-D1", "pawpure", "dry_food", "PawPure Adult Dog Food Chicken 3kg", "dog", "chicken", 0, 1099, 29, 4.3, 980, 41, 9800, 3, 36, 101, 72, 1.4, 0.085, 0.002, ""),
    ("PAW-D2", "pawpure", "dry_food", "PawPure Puppy Starter 1.5kg", "dog", "chicken", 0, 649, 31, 4.4, 410, 37, 4200, 6, 29, 99, 76, 1.2, 0.040, 0.010, ""),
    ("MUN-D1", "munchkin", "dry_food", "Munchkin Naturals Adult Cat Food Tuna 1.2kg", "cat", "tuna", 0, 749, 33, 4.5, 1250, 46, 7400, 7, 31, 98, 84, 0.9, 0.080, 0.008, ""),
    ("MUN-D2", "munchkin", "dry_food", "Munchkin Naturals Kitten Food 1kg", "cat", "chicken", 0, 689, 32, 4.6, 520, 44, 3900, 14, 22, 97, 85, 0.7, 0.040, 0.020, ""),
    ("WHI-D1", "whiskerly", "dry_food", "Whiskerly Adult Dog Food Lamb 3kg", "dog", "lamb", 0, 999, 24, 4.0, 2100, 39, 8900, -1, 45, 108, 62, 2.0, 0.130, -0.004, ""),
    ("WHI-D2", "whiskerly", "dry_food", "Whiskerly Dog Food Chicken 10kg", "dog", "chicken", 0, 2699, 22, 4.1, 1400, 43, 6100, 1, 38, 106, 64, 1.7, 0.150, 0.000, ""),
    ("WHI-D3", "whiskerly", "dry_food", "Whiskerly Cat Food Ocean Fish 1.5kg", "cat", "fish", 0, 799, 26, 4.2, 860, 40, 4700, 2, 34, 104, 66, 1.6, 0.070, 0.002, ""),
    ("TWG-D1", "tailwag", "dry_food", "Tailwag Senior Dog Food 3kg", "dog", "chicken", 0, 1149, 30, 4.4, 360, 35, 2600, 9, 27, 99, 74, 1.1, 0.030, 0.015, ""),
    ("TWG-D2", "tailwag", "dry_food", "Tailwag Large Breed Dog Food 8kg", "dog", "chicken", 0, 2299, 27, 4.2, 540, 38, 3300, 4, 40, 103, 69, 1.5, 0.060, 0.004, ""),
    ("MUN-D3", "munchkin", "dry_food", "Munchkin Naturals Indoor Cat Food 2kg", "cat", "chicken", 0, 1199, 34, 4.5, 690, 45, 4100, 5, 42, 100, 80, 0.8, 0.060, 0.006, ""),
    ("PAW-D3", "pawpure", "dry_food", "PawPure Grain-Free Dog Food Salmon 2kg", "dog", "salmon", 1, 1499, 35, 4.4, 190, 33, 2300, 17, 33, 100, 77, 1.1, 0.025, 0.025, ""),
    ("WHI-D4", "whiskerly", "dry_food", "Whiskerly Small Breed Dog Food 1kg", "dog", "chicken", 0, 449, 25, 4.1, 770, 36, 3500, 0, 47, 107, 61, 1.9, 0.045, 0.000, ""),
    # litter (7)
    ("MUN-L1", "munchkin", "litter", "Munchkin Naturals Tofu Cat Litter 5kg", "cat", "", 0, 549, 36, 4.6, 1500, 52, 6200, 8, 30, 98, 83, 0.9, 0.220, 0.010, ""),
    ("MUN-L2", "munchkin", "litter", "Munchkin Naturals Clumping Litter 10kg", "cat", "", 0, 899, 31, 4.4, 980, 48, 4800, 3, 37, 101, 75, 1.2, 0.170, 0.002, ""),
    ("CLP-L1", "cleanpaws", "litter", "CleanPaws Clay Litter 10kg", "cat", "", 0, 599, 24, 4.0, 2400, 55, 7100, -2, 52, 106, 59, 2.3, 0.250, -0.010, ""),
    ("CLP-L2", "cleanpaws", "litter", "CleanPaws Lavender Litter 5kg", "cat", "", 0, 419, 28, 4.2, 870, 44, 3100, 1, 33, 103, 66, 1.6, 0.090, 0.000, ""),
    ("CLP-L3", "cleanpaws", "litter", "CleanPaws Charcoal Litter 5kg", "cat", "", 0, 479, 30, 4.3, 430, 42, 2200, 6, 25, 100, 71, 1.3, 0.050, 0.012, ""),
    ("WHI-L1", "whiskerly", "litter", "Whiskerly Crystal Litter 3.8L", "cat", "", 0, 699, 27, 4.1, 540, 40, 2600, 0, 44, 109, 61, 1.8, 0.070, -0.004, ""),
    ("TWG-L1", "tailwag", "litter", "Tailwag Pine Pellet Litter 4kg", "cat", "", 0, 449, 29, 4.2, 210, 36, 1400, 5, 39, 102, 64, 1.5, 0.040, 0.004, ""),
    # grooming (7)
    ("GRG-G1", "groomglow", "grooming", "GroomGlow Oatmeal Dog Shampoo 500ml", "dog", "", 0, 399, 41, 4.4, 760, 29, 3800, 7, 34, 99, 79, 1.0, 0.190, 0.006, ""),
    ("GRG-G2", "groomglow", "grooming", "GroomGlow Tick & Flea Spray 200ml", "dog", "", 0, 349, 43, 4.2, 1100, 38, 5200, 5, 28, 101, 73, 2.0, 0.200, 0.004, ""),
    ("GRG-G3", "groomglow", "grooming", "GroomGlow Cat Wipes 80ct", "cat", "", 0, 299, 40, 4.5, 330, 31, 1700, 10, 36, 98, 81, 0.9, 0.080, 0.015, ""),
    ("CLP-G1", "cleanpaws", "grooming", "CleanPaws Pet Brush Deshedder", "dog", "", 0, 549, 38, 4.0, 590, 14, 2100, -1, 55, 105, 63, 2.8, 0.100, -0.008, ""),
    ("PAW-G1", "pawpure", "grooming", "PawPure Herbal Dog Shampoo 300ml", "dog", "", 0, 329, 39, 4.3, 240, 27, 1500, 8, 41, 100, 74, 1.0, 0.060, 0.012, ""),
    ("MUN-G1", "munchkin", "grooming", "Munchkin Naturals Cat Shampoo 250ml", "cat", "", 0, 349, 40, 4.4, 180, 25, 1100, 6, 38, 99, 72, 0.8, 0.050, 0.008, ""),
    ("WHI-G1", "whiskerly", "grooming", "Whiskerly Nail Clipper Set", "dog", "", 0, 249, 44, 3.9, 410, 11, 1300, -4, 60, 112, 52, 3.4, 0.070, -0.020, ""),
    # tick & flea (5): a cross-category link target for food, grooming and litter buyers
    ("GRG-F1", "groomglow", "tick_flea", "GroomGlow Tick & Flea Spot-On Dog 3 doses", "dog", "", 0, 649, 42, 4.4, 520, 36, 2600, 8, 30, 99, 75, 1.1, 0.050, 0.006, ""),
    ("PAW-F1", "pawpure", "tick_flea", "PawPure Herbal Tick Repellent Spray 150ml", "dog", "", 0, 379, 39, 4.2, 210, 28, 1300, 6, 36, 101, 70, 1.2, 0.025, 0.004, ""),
    ("WHI-F1", "whiskerly", "tick_flea", "Whiskerly Flea Comb & Tick Remover Kit", "dog", "", 0, 199, 41, 4.0, 330, 14, 900, 0, 45, 106, 58, 2.0, 0.020, 0.000, ""),
    ("GRG-F2", "groomglow", "tick_flea", "GroomGlow Flea Collar for Cats 8 months", "cat", "", 0, 449, 40, 4.3, 280, 33, 1500, 9, 32, 98, 72, 1.0, 0.030, 0.008, ""),
    ("MUN-F1", "munchkin", "tick_flea", "Munchkin Naturals Cat Flea Drops 3 doses", "cat", "", 0, 549, 41, 4.5, 190, 35, 1100, 11, 28, 97, 78, 0.8, 0.020, 0.010, ""),
    # accessories: toys (6)
    ("TWG-A1", "tailwag", "accessories", "Tailwag Rope Tug Toy", "dog", "", 0, 249, 46, 4.2, 640, 21, 2100, 2, 40, 103, 66, 1.4, 0.035, 0.000, ""),
    ("CLP-A1", "cleanpaws", "accessories", "CleanPaws Rubber Chew Bone Toy", "dog", "", 0, 299, 44, 4.1, 430, 19, 1700, 1, 48, 105, 62, 1.7, 0.030, 0.002, ""),
    ("WHI-A1", "whiskerly", "accessories", "Whiskerly Squeaky Ball Set 3pc", "dog", "", 0, 179, 45, 4.0, 380, 17, 1400, -2, 52, 108, 58, 2.2, 0.025, -0.004, ""),
    ("MUN-A1", "munchkin", "accessories", "Munchkin Naturals Feather Wand Cat Toy", "cat", "", 0, 199, 47, 4.5, 360, 24, 1500, 6, 35, 98, 76, 0.9, 0.025, 0.006, ""),
    ("MUN-A2", "munchkin", "accessories", "Munchkin Naturals Catnip Kicker Toy", "cat", "", 0, 229, 46, 4.4, 240, 22, 1100, 4, 38, 99, 72, 1.0, 0.020, 0.004, ""),
    ("CLP-A2", "cleanpaws", "accessories", "CleanPaws Cat Scratching Pad", "cat", "", 0, 399, 43, 4.2, 310, 18, 1300, 3, 44, 104, 64, 1.5, 0.025, 0.002, ""),
]  # fmt: skip

# weekly sales totals per subcategory (INR); treats' last four weeks equal category_metrics (W45-W48)
WEEKLY_TOTALS = {
    "treats": [1_500_000, 1_550_000, 1_490_000, 1_530_000, 1_525_000, 1_505_000, 1_545_000, 1_515_000,
               1_450_000, 1_380_000, 1_300_000, 1_215_000],
    "dry_food": [3_960_000, 4_010_000, 4_050_000, 4_080_000, 4_110_000, 4_140_000, 4_170_000, 4_190_000,
                 4_200_000, 4_260_000, 4_310_000, 4_380_000],
    "litter": [880_000, 884_000, 888_000, 893_000, 891_000, 896_000, 899_000, 902_000, 900_000, 905_000,
               910_000, 915_000],
    "grooming": [440_000, 445_000, 438_000, 450_000, 452_000, 449_000, 455_000, 458_000, 460_000, 463_000,
                 466_000, 470_000],
    "tick_flea": [300_000, 304_000, 308_000, 311_000, 315_000, 318_000, 322_000, 325_000, 329_000, 333_000,
                  337_000, 341_000],
    "accessories": [250_000, 252_000, 251_000, 254_000, 256_000, 255_000, 258_000, 260_000, 259_000, 262_000,
                    264_000, 266_000],
}  # fmt: skip


def skus() -> list[dict[str, Any]]:
    rng = random.Random(4101)
    rows = []
    for t in _SKUS:
        (sid, brand, sub, name, pet, flav, gf, price, margin, rating, reviews, repeat, demand, trend, cover,
         pidx, content, returns, _w, _slope, inbound) = t  # fmt: skip
        rows.append({
            "id": sid, "brand_id": brand, "subcategory": sub, "name": name, "pet_type": pet, "flavour": flav,
            "grain_free": gf, "price_inr": price, "margin_pct": float(min(MARGIN_MAX, max(MARGIN_MIN, margin))), "rating": rating, "reviews": reviews,
            "repeat_pct": float(repeat), "search_demand": demand, "search_trend_pct": float(trend),
            "stock_cover_days": float(cover), "price_index": float(pidx), "content_score": content,
            "returns_pct": returns, "inbound_note": inbound, "weekly_sales": [],
        })  # fmt: skip
    # weekly sales: each SKU's weight drifts with its slope; every week is rescaled to the subcategory total
    by_sub: dict[str, list[tuple[dict, float, float]]] = {}
    for r, t in zip(rows, _SKUS, strict=True):
        by_sub.setdefault(r["subcategory"], []).append((r, t[-3], t[-2]))
    for sub, items in by_sub.items():
        totals = WEEKLY_TOTALS[sub]
        for wi, total in enumerate(totals):
            raw = []
            for _r, w, slope in items:
                noise = 1 + rng.uniform(-0.03, 0.03)
                raw.append(max(0.0005, w * (1 + slope * (wi - 11)) * noise))
            scale = total / sum(raw)
            vals = [int(round(x * scale)) for x in raw]
            vals[0] += total - sum(vals)  # exact weekly totals
            for (r, _w, _s), v in zip(items, vals, strict=True):
                r["weekly_sales"].append(v)
    return rows


# ---------------- platform assets and this month's inventory ----------------

# id, name, kind, rate card per slot, floor per slot, reach per slot, reach unit, slots per month,
# raw ROAS (revenue / spend), incrementality (share of revenue that would not have happened anyway), AOV, new-customer share
_ASSETS: list[tuple] = [
    ("homepage_banner", "Homepage banner", "on_site", 120_000, 90_000, 600_000, "impressions", 4, 2.6, 0.35, 520, 0.42),
    ("category_banner", "Category-page banner", "on_site", 45_000, 34_000, 180_000, "impressions", 10, 4.0, 0.50, 540, 0.40),
    ("sponsored_search", "Sponsored search listing", "on_site", 30_000, 22_000, 250_000, "impressions", 12, 6.0, 0.70, 480, 0.38),
    ("push_notification", "Push notification", "messaging", 15_000, 11_000, 300_000, "devices", 10, 6.5, 0.70, 450, 0.25),
    ("whatsapp_broadcast", "WhatsApp broadcast", "messaging", 40_000, 30_000, 120_000, "opted-in customers", 8, 7.0, 0.80, 560, 0.30),
    ("email", "Email campaign", "messaging", 12_000, 9_000, 200_000, "subscribers", 8, 7.5, 0.70, 500, 0.28),
    ("app_popup", "App pop-up", "on_site", 60_000, 45_000, 350_000, "sessions", 4, 3.5, 0.45, 470, 0.35),
    ("influencer_post", "Influencer post", "offsite", 80_000, 60_000, 150_000, "views", 4, 4.2, 0.70, 600, 0.55),
    ("free_sampling", "Free sampling in orders", "physical", 50_000, 38_000, 1_000, "samples", 4, 2.8, 0.85, 540, 0.60),
    ("combo_placement", "Combo / bundle placement", "on_site", 25_000, 19_000, 90_000, "impressions", 8, 5.5, 0.68, 640, 0.33),
]  # fmt: skip

ASSET_PARAMS = {a[0]: {"roas": a[8], "incr": a[9], "aov": a[10], "new_share": a[11]} for a in _ASSETS}


def assets() -> list[dict[str, Any]]:
    return [{"id": a[0], "name": a[1], "kind": a[2], "rate_inr": a[3], "floor_inr": a[4], "reach": a[5],
             "reach_unit": a[6], "slots_per_month": a[7]} for a in _ASSETS]  # fmt: skip


def month_key(today: date | None = None) -> str:
    return (today or date.today()).strftime("%Y-%m")


def _month_days(month: str) -> list[date]:
    y, m = int(month[:4]), int(month[5:7])
    d = date(y, m, 1)
    out = []
    while d.month == m:
        out.append(d)
        d += timedelta(days=1)
    return out


def slots(today: date | None = None) -> list[dict[str, Any]]:
    """This month's inventory. Roughly 40% pre-sold to other brands (deterministic), the rest unsold."""
    month = month_key(today)
    days = _month_days(month)
    n_days = len(days)
    rng = random.Random(77)
    presold_brands = ["whiskerly", "munchkin", "tailwag", "cleanpaws", "groomglow", "whiskerly"]
    out = []
    for a in assets():
        n = a["slots_per_month"]
        for i in range(n):
            start = days[min(n_days - 1, int(i * n_days / n))]
            end = days[min(n_days - 1, max(int(i * n_days / n), int((i + 1) * n_days / n) - 1))]
            sold = rng.random() < 0.38
            if a["id"] == "whatsapp_broadcast" and i < 2:
                sold = True  # scarce, so the package has to be built around what is left
            brand = rng.choice(presold_brands) if sold else None
            price = int(round(a["rate_inr"] * rng.choice([1.0, 1.0, 0.95, 0.9]) / 500) * 500) if sold else None
            out.append({
                "id": f"SLT-{a['id'][:6].upper()}-{month[2:4]}{month[5:7]}-{i + 1}", "asset_id": a["id"], "month": month,
                "label": f"{a['name']} #{i + 1} ({start:%d %b}-{end:%d %b})", "start_date": start.isoformat(),
                "end_date": end.isoformat(), "reach": a["reach"], "rate_inr": a["rate_inr"], "floor_inr": a["floor_inr"],
                "status": "sold" if sold else "unsold", "brand_id": brand, "sold_price_inr": price, "package_id": None,
            })  # fmt: skip
    return out


# ---------------- brand x asset campaign history ----------------

# (brand, asset) -> (raw ROAS multiplier, incrementality override, spend INR). Anything not listed is a pseudo-random
# subset per brand, using the asset's own parameters. Special cases carry the demo story.
_HISTORY_SPECS: dict[tuple[str, str], tuple[float, float | None, int]] = {
    ("pawpure", "homepage_banner"): (0.77, 0.20, 200_000),   # raw ROAS ~2.0 but only 0.4x incremental: "ROI was low last time"
    ("pawpure", "sponsored_search"): (1.13, 0.72, 90_000),    # ~6.8x raw, ~4.9x incremental
    ("pawpure", "whatsapp_broadcast"): (0.95, 0.82, 80_000),  # ~6.7x raw, ~5.5x incremental: the best asset
    ("pawpure", "combo_placement"): (1.10, 0.75, 50_000),
    ("pawpure", "category_banner"): (0.95, 0.45, 60_000),
    ("munchkin", "whatsapp_broadcast"): (1.10, None, 70_000),
    ("munchkin", "email"): (1.15, None, 40_000),
    ("munchkin", "sponsored_search"): (1.0, None, 80_000),
    ("munchkin", "push_notification"): (1.05, None, 45_000),
    ("munchkin", "free_sampling"): (1.2, None, 60_000),
    ("whiskerly", "homepage_banner"): (0.9, None, 240_000),
    ("whiskerly", "category_banner"): (1.0, None, 130_000),
    ("whiskerly", "sponsored_search"): (0.85, None, 110_000),
    ("whiskerly", "push_notification"): (0.9, None, 60_000),
    ("whiskerly", "email"): (0.95, None, 30_000),
    ("tailwag", "sponsored_search"): (0.95, None, 100_000),
    ("tailwag", "category_banner"): (1.0, None, 70_000),
    ("tailwag", "influencer_post"): (1.1, None, 90_000),
    ("tailwag", "app_popup"): (0.9, None, 80_000),
    ("cleanpaws", "sponsored_search"): (0.9, None, 120_000),
    ("cleanpaws", "email"): (0.9, None, 30_000),
    ("cleanpaws", "push_notification"): (0.85, None, 50_000),
    ("cleanpaws", "homepage_banner"): (0.8, None, 150_000),
    ("groomglow", "influencer_post"): (1.15, None, 80_000),
    ("groomglow", "sponsored_search"): (1.1, None, 60_000),
    ("groomglow", "combo_placement"): (1.0, None, 40_000),
    ("groomglow", "email"): (1.0, None, 20_000),
}  # fmt: skip


_ASSET_BY_ID = {a[0]: a for a in _ASSETS}
_CTR = {  # click-through on impressions
    "homepage_banner": 0.009, "category_banner": 0.016, "sponsored_search": 0.034, "push_notification": 0.025,
    "whatsapp_broadcast": 0.09, "email": 0.018, "app_popup": 0.035, "influencer_post": 0.012,
    "free_sampling": 0.22, "combo_placement": 0.028,
}  # fmt: skip


def history(today: date | None = None) -> list[dict[str, Any]]:
    """One row per (brand, asset) over the last six months; ROAS and incrementality come from the asset's own
    parameters, times the brand's multiplier and a little noise."""
    rng = random.Random(909)
    today = today or date.today()
    rows = []
    for (brand, asset), (mult, incr_override, spend0) in _HISTORY_SPECS.items():
        spend = spend0 * HISTORY_SPEND_SCALE
        p = ASSET_PARAMS[asset]
        noise = 1 + rng.uniform(-0.04, 0.04)
        roas = p["roas"] * mult * noise
        incr = incr_override if incr_override is not None else min(0.95, p["incr"] * (1 + rng.uniform(-0.1, 0.1)))
        revenue = int(round(spend * roas))
        orders = max(1, int(round(revenue / (p["aov"] * (1 + rng.uniform(-0.05, 0.05))))))
        a = _ASSET_BY_ID[asset]
        impressions = int(round(spend / (a[3] / a[5]) * (1 + rng.uniform(-0.06, 0.06))))
        clicks = int(round(impressions * _CTR[asset]))
        rows.append({
            "id": f"H-{brand}-{asset}", "brand_id": brand, "asset_id": asset, "campaigns": rng.randint(2, 6),
            "spend_inr": spend, "impressions": impressions, "clicks": clicks, "orders": orders,
            "new_customers": int(round(orders * p["new_share"] * (1 + rng.uniform(-0.1, 0.1)))),
            "revenue_inr": revenue, "incremental_revenue_inr": int(round(revenue * incr)),
            "days": rng.randint(35, 120), "last_run": (today - timedelta(days=rng.randint(12, 90))).isoformat(),
        })  # fmt: skip
    return rows


# ---------------- customers, segments, response rates ----------------

CHANNELS = ["whatsapp", "push", "email", "in_app"]
CITIES = ["Bengaluru", "Mumbai", "Delhi NCR", "Hyderabad", "Pune", "Chennai", "Kolkata", "Ahmedabad"]


def _pick(rng: random.Random, pairs: list[tuple[Any, float]]) -> Any:
    r = rng.random() * sum(w for _, w in pairs)
    for v, w in pairs:
        r -= w
        if r <= 0:
            return v
    return pairs[-1][0]


# ---------------- cross-category baskets ----------------
# Planted, obviously synthetic buying habits so baskets span subcategories. Each rule: a customer who bought `a` buys
# `b` a few days later with probability p (pets: who it applies to; gap = days after the A purchase, inclusive range).
# The analysis in growth/crosscat.py never reads this table: it measures affinity from the order history alone.
CROSS_RULES: list[tuple[str, str, tuple[str, ...], float, tuple[int, int]]] = [
    ("dry_food", "treats", ("dog", "cat"), 0.36, (1, 12)),        # the demo link: food buyers add treats within two weeks
    ("treats", "dry_food", ("dog", "cat"), 0.10, (2, 20)),
    ("dry_food", "tick_flea", ("dog", "cat"), 0.15, (5, 28)),
    ("grooming", "tick_flea", ("dog", "cat"), 0.24, (0, 10)),
    ("tick_flea", "grooming", ("dog", "cat"), 0.17, (0, 14)),
    ("litter", "dry_food", ("cat",), 0.22, (0, 9)),
    ("dry_food", "litter", ("cat",), 0.26, (0, 9)),
    ("litter", "treats", ("cat",), 0.15, (2, 16)),
    ("treats", "accessories", ("dog", "cat"), 0.20, (3, 18)),
    ("accessories", "treats", ("dog", "cat"), 0.27, (0, 10)),
    ("dry_food", "accessories", ("dog", "cat"), 0.07, (5, 30)),
    ("litter", "accessories", ("cat",), 0.10, (4, 25)),
]  # fmt: skip
BACKGROUND_BUY = {"tick_flea": 0.11, "accessories": 0.11}  # independent purchases, so the new subcategories have a baseline


def _add_cross_baskets(rng: random.Random, pet: str, purchases: list[dict], pools: dict[str, list[dict]], sub_of: dict[str, str],
                       today: date) -> None:  # fmt: skip
    """Append cross-category purchases to one customer's history (own RNG: the original purchases are untouched)."""
    by_sub: dict[str, list[dict]] = {}
    for p in purchases:
        by_sub.setdefault(sub_of[p["sku"]], []).append(p)
    added: list[tuple[str, dict, int, date]] = []

    def pick(sub: str) -> dict | None:
        pool = [s for s in pools.get(sub, []) if not s["grain_free"]]
        return rng.choice(pool) if pool else None

    for a, b, pets, prob, (g_lo, g_hi) in CROSS_RULES:
        if pet not in pets or a not in by_sub or rng.random() >= prob:
            continue
        src = rng.choice(by_sub[a])
        when = date.fromisoformat(src["date"]) + timedelta(days=rng.randint(g_lo, g_hi))
        sku = pick(b)
        if sku is None or when > today:
            continue  # a recent A purchase has not had time to convert yet: that is the opportunity
        added.append((b, sku, rng.choice([1, 1, 1, 2]), when))
    for sub, prob in BACKGROUND_BUY.items():
        sku = pick(sub)
        if sku is not None and rng.random() < prob:
            added.append((sub, sku, 1, today - timedelta(days=rng.randint(3, 170))))
    for _sub, sku, qty, when in added:
        purchases.append({"date": when.isoformat(), "sku": sku["id"], "qty": qty, "inr": sku["price_inr"] * qty})


def customers(sku_rows: list[dict[str, Any]], today: date | None = None, n: int = 2000) -> list[dict[str, Any]]:
    """~2,000 synthetic customers with pet profile, dated purchase history and channel engagement (0-100 = open/click
    propensity; 0 = not reachable on that channel)."""
    rng = random.Random(20261210)
    xrng = random.Random(20261211)  # cross-category baskets draw from their own stream, so the planted cohorts above are unchanged
    today = today or date.today()
    sub_of = {s["id"]: s["subcategory"] for s in sku_rows}
    by_pet: dict[str, dict[str, list[dict]]] = {"dog": {}, "cat": {}}
    for s in sku_rows:
        by_pet[s["pet_type"]].setdefault(s["subcategory"], []).append(s)
    chicken_treats = [s for s in by_pet["dog"]["treats"] if s["flavour"] == "chicken" and not s["grain_free"]]
    out = []
    for i in range(1, n + 1):
        pet = _pick(rng, [("dog", 0.64), ("cat", 0.36)])
        stage = _pick(rng, [("puppy" if pet == "dog" else "kitten", 0.18), ("adult", 0.62), ("senior", 0.20)])
        size = _pick(rng, [("small", 0.35), ("medium", 0.40), ("large", 0.25)]) if pet == "dog" else "n/a"
        lang = _pick(rng, [("english", 0.52), ("hinglish", 0.48)])
        sens = _pick(rng, [("low", 0.25), ("medium", 0.45), ("high", 0.30)])
        channels = {c: (0 if rng.random() < off else int(rng.uniform(lo, hi))) for c, off, lo, hi in
                    [("whatsapp", 0.22, 25, 95), ("push", 0.30, 8, 60), ("email", 0.28, 5, 45), ("in_app", 0.15, 12, 70)]}  # fmt: skip
        purchases: list[dict[str, Any]] = []

        def buy(sku: dict, days_ago: int, qty: int = 1, purchases: list = purchases) -> None:
            purchases.append({"date": (today - timedelta(days=days_ago)).isoformat(), "sku": sku["id"], "qty": qty,
                              "inr": sku["price_inr"] * qty})  # fmt: skip

        # planted cohorts so the demo segments have realistic sizes
        cohort = rng.random()
        if pet == "dog" and cohort < 0.17:  # chicken-treat buyers 25-35 days ago, no grain-free yet
            buy(rng.choice(chicken_treats), rng.randint(25, 35), rng.choice([1, 1, 2]))
        elif pet == "dog" and cohort < 0.27:  # lapsed treat buyers
            buy(rng.choice(by_pet["dog"]["treats"]), rng.randint(70, 150))
        elif pet == "dog" and cohort < 0.33:  # already tried grain-free
            buy(rng.choice([s for s in by_pet["dog"]["treats"] if s["grain_free"]]), rng.randint(5, 60))
        elif pet == "cat" and cohort < 0.30:  # litter replenishment due
            buy(rng.choice(by_pet["cat"]["litter"]), rng.randint(26, 44))
        for _ in range(rng.choice([1, 2, 2, 3, 4])):
            sub = _pick(rng, [("dry_food", 0.42), ("treats", 0.28), ("litter" if pet == "cat" else "grooming", 0.18),
                              ("grooming", 0.12)])  # fmt: skip
            pool = by_pet[pet].get(sub) or by_pet[pet]["treats"]
            sku = rng.choice(pool)
            if sku["grain_free"] and rng.random() < 0.8:
                sku = rng.choice([s for s in pool if not s["grain_free"]] or pool)  # grain-free stays rare
            buy(sku, rng.randint(3, 170), rng.choice([1, 1, 1, 2]))
        _add_cross_baskets(xrng, pet, purchases, by_pet[pet], sub_of, today)
        purchases.sort(key=lambda p: p["date"])
        out.append({
            "id": f"C-{i:04d}", "pet_type": pet, "life_stage": stage, "breed_size": size, "language": lang,
            "price_sensitivity": sens, "city": rng.choice(CITIES), "last_purchase_date": purchases[-1]["date"],
            "orders_count": len(purchases), "channels": channels, "purchases": purchases,
        })  # fmt: skip
    return out


def response_rates(segment_ids: list[str]) -> list[dict[str, Any]]:
    """Past campaign response by segment x channel (conversions / customers messaged)."""
    rng = random.Random(555)
    base = {"whatsapp": 7.2, "push": 2.4, "email": 1.8, "in_app": 3.6}
    seg_mult = {"dog_chicken_treat_no_grainfree": 1.35, "cat_litter_replenish_due": 1.5, "lapsed_treat_buyers": 0.6,
                "puppy_parents_starter": 1.15, "price_sensitive_dry_food": 1.2, "senior_dog_premium": 0.95}  # fmt: skip
    rows = []
    for sid in segment_ids:
        for ch in CHANNELS:
            sent = rng.randint(900, 6000)
            rate = base[ch] * seg_mult.get(sid, 1.0) * (1 + rng.uniform(-0.08, 0.08))
            rows.append({"id": f"{sid}|{ch}", "segment_id": sid, "channel": ch, "sent": sent,
                         "conversions": int(round(sent * rate / 100)), "conv_rate_pct": round(rate, 2),
                         "avg_offer_pct": float(rng.choice([8, 10, 10, 12]))})  # fmt: skip
    return rows


def meta() -> list[dict[str, Any]]:
    return [
        {"id": "settings", "data": {"month_budget_inr": 500_000, "focus_subcategory": "treats", "weeks": WEEKS, "currency": "INR"}},
    ]

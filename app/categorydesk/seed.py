"""Synthetic demo data (SPEC section 4). reset() drops everything and re-seeds."""

from __future__ import annotations

from datetime import date, timedelta

from . import db
from .store import get_store


def _slot_rows(day: str) -> list[dict]:
    plan = {
        "09:00": "RESERVED", "09:30": "RESERVED", "10:00": "PO-2041", "10:30": "PO-2038",
        "11:00": "PO-2039", "11:30": None, "12:00": "PO-2040", "12:30": "RESERVED",
        "13:00": "RESERVED", "13:30": "RESERVED", "14:00": None, "14:30": "RESERVED",
    }  # fmt: skip
    rows = []
    for start, po in plan.items():
        h, m = int(start[:2]), int(start[3:])
        end_m = (h * 60 + m + 30)
        rows.append({"id": f"SL-{start.replace(':', '')}", "date": day, "start": start,
                     "end": f"{end_m // 60:02d}:{end_m % 60:02d}", "po_id": po})
    return rows


def _rows(cols: list[str], tuples: list[tuple]) -> list[dict]:
    return [dict(zip(cols, t, strict=True)) for t in tuples]


def reset() -> None:
    st = get_store()
    st.clear()
    _populate(st)


def ensure_seeded() -> None:
    if not get_store().find("counterparties", limit=1):
        reset()


def _populate(st) -> None:
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    ts = db.now()

    st.bulk_put("counterparties", _rows(
        ["id", "name", "kind", "phone", "language", "org_id"],
        [
            ("MGR-01", "Priya (Category Manager)", "manager", "+91 98000 00001", "hinglish", "ORG-US"),
            ("PAWPURE", "PawPure (Karan Mehta)", "brand", "+91 98000 10001", "hinglish", "V-PAW"),
            ("BR-02", "Munchkin Naturals (Isha Rao)", "brand", "+91 98000 10002", "english", "V-MUN"),
            ("V-WHI", "Whiskerly Foods (Sunil Gupta)", "vendor", "+91 98000 10003", "hinglish", "V-WHI"),
            ("DRV-07", "Ramesh (driver)", "driver", "+91 98000 20007", "hindi", "V-PAW"),
            ("WH-01", "Suresh (warehouse lead)", "warehouse", "+91 98000 30001", "hinglish", "WH-BLR"),
        ],
    ))  # fmt: skip
    st.bulk_put("vendors", _rows(
        ["id", "name", "category"],
        [("V-PAW", "PawPure", "pet_food"), ("V-WHI", "Whiskerly Foods", "pet_food"), ("V-MUN", "Munchkin Naturals", "pet_food")],
    ))  # fmt: skip
    st.bulk_put("purchase_orders", _rows(
        ["id", "vendor_id", "items", "qty_ordered", "qty_dispatched", "qty_received", "status", "slot_id",
         "vehicle_no", "driver_id", "eta"],
        [
            ("PO-2041", "V-PAW", "Grain-free chicken treats 200g", 100, 100, 0, "raised", "SL-1000", "KA-01-AB-4821", "DRV-07", f"{tomorrow}T10:00"),
            ("PO-2038", "V-WHI", "Dry dog food 3kg", 60, 60, 0, "dispatched", "SL-1030", "KA-05-CD-1177", None, f"{tomorrow}T10:30"),
            ("PO-2039", "V-WHI", "Wet cat food pouches", 200, 200, 0, "dispatched", "SL-1100", "KA-03-EF-9032", None, f"{tomorrow}T11:00"),
            ("PO-2040", "V-MUN", "Cat litter 5kg", 80, 80, 0, "dispatched", "SL-1200", "KA-02-GH-5510", None, f"{tomorrow}T12:00"),
        ],
    ))  # fmt: skip
    st.bulk_put("dock_slots", _slot_rows(tomorrow))
    st.bulk_put("terms", _rows(
        ["vendor_id", "margin_pct", "credit_days", "moq_units", "promo_funding_pct", "status", "updated_at"],
        [
            ("V-PAW", 22, 45, 400, 0, "offer", ts),
            ("V-WHI", 27, 30, 300, 5, "agreed", ts),
            ("V-MUN", 26, 30, 250, 3, "agreed", ts),
        ],
    ))  # fmt: skip
    st.put("offers", {"id": "OFR-SEED01", "vendor_id": "V-PAW", "call_id": None, "margin_pct": 22, "credit_days": 45,
                      "moq_units": 400, "promo_funding_pct": 0, "by": "vendor", "ts": ts})  # fmt: skip
    st.bulk_put("brand_applications", _rows(
        ["id", "brand", "category", "docs", "status"],
        [
            ("APP-PAW", "PawPure", "pet_food", {"fssai_licence": "missing", "gst_certificate": "received", "trademark_or_noc": "received", "product_lab_report": "received"}, "new"),
            ("APP-MUN", "Munchkin Naturals", "pet_food", {"fssai_licence": "received", "gst_certificate": "received", "trademark_or_noc": "received", "product_lab_report": "received"}, "new"),
            ("APP-ZOO", "Zoomies Accessories", "pet_accessories", {"gst_certificate": "received", "trademark_or_noc": "missing"}, "new"),
        ],
    ))  # fmt: skip

    weeks = ["2026-W45", "2026-W46", "2026-W47", "2026-W48"]
    metrics = {
        "treats": ([1_450_000, 1_380_000, 1_300_000, 1_215_000], [-2.0, -5.0, -8.5, -12.0], [31.0, 30.2, 29.0, 27.5]),
        "dry_food": ([4_200_000, 4_260_000, 4_310_000, 4_380_000], [1.0, 1.4, 1.2, 1.6], [45.0, 45.5, 46.0, 46.5]),
        "wet_food": ([1_900_000, 1_920_000, 1_950_000, 1_980_000], [0.5, 1.1, 1.6, 1.5], [17.0, 17.3, 17.4, 17.6]),
        "litter": ([900_000, 905_000, 910_000, 915_000], [0.2, 0.6, 0.5, 0.6], [7.0, 7.0, 7.1, 7.0]),
        "grain_free_treats": ([110_000, 108_000, 104_000, 99_000], [-1.0, -2.0, -3.7, -4.8], [2.5, 2.4, 2.3, 2.2]),
    }  # fmt: skip
    st.bulk_put("category_metrics", [
        {"subcategory": sub, "week": w, "sales_inr": sales[i], "growth_pct": growth[i], "share_pct": share[i]}
        for sub, (sales, growth, share) in metrics.items() for i, w in enumerate(weeks)
    ])  # fmt: skip
    st.bulk_put("market_benchmarks", _rows(
        ["subcategory", "market_share_pct", "note"],
        [
            ("grain_free_treats", 12.0, "Fast-growing segment in the market; we are under-indexed with few listed SKUs."),
            ("treats", 27.0, "Broad treats share is in line with the market."),
        ],
    ))  # fmt: skip

    st.put("memories", {
        "id": "MEM-SEED01", "counterparty_id": "DRV-07", "call_id": "CALL-SEED01",
        "ts": (date.today() - timedelta(days=14)).isoformat() + "T09:00:00+00:00",
        "entry": {
            "summary": "Ramesh confirmed arrival for the last PO but the call dropped twice on the highway.",
            "commitments": [],
            "terms": {},
            "open_issues": [],
            "preferences": ["prefers Hindi", "usually calls back from the highway"],
            "tone": "friendly, brisk",
        },
    })  # fmt: skip
    from . import rel_seed

    rel_seed.populate(st)

    from .growth.seed import seed_growth

    seed_growth(st)

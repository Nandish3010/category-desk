"""Synthetic demo data (SPEC section 4). reset() drops everything and re-seeds."""

from __future__ import annotations

import threading
from datetime import date, timedelta

from . import db
from .packs import get_pack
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


RESET_LOCK = threading.RLock()  # held while a reset clears and re-seeds; readers that find the supply data missing wait on it


def reset() -> None:
    """Drop everything and re-seed. Does not return until every dataset (supply included) is readable again."""
    st = get_store()
    with RESET_LOCK:
        st.clear()
        _populate(st)
        pk = get_pack()
        if pk.supply and not st.find("supply_skus", limit=1):  # a write that did not land: seed the supply data again before returning
            from . import supply_seed

            supply_seed.populate(st)


def ensure_seeded() -> None:
    if not get_store().find("counterparties", limit=1):
        reset()


def _populate(st) -> None:
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    ts = db.now()

    pk = get_pack()
    d = pk.demo
    st.bulk_put("counterparties", _rows(["id", "name", "kind", "phone", "language", "org_id"], d["counterparties"]))
    st.bulk_put("vendors", _rows(["id", "name", "category"], d["vendors"]))
    st.bulk_put("purchase_orders", [
        {"id": i, "vendor_id": v, "items": items, "qty_ordered": q, "qty_dispatched": q, "qty_received": 0, "status": status,
         "slot_id": slot, "vehicle_no": veh, "driver_id": drv, "eta": f"{tomorrow}T{eta}"}
        for i, v, items, q, status, slot, veh, drv, eta in d["purchase_orders"]
    ])  # fmt: skip
    st.bulk_put("dock_slots", _slot_rows(tomorrow))
    ids = pk.ids
    st.bulk_put("terms", _rows(
        ["vendor_id", "margin_pct", "credit_days", "moq_units", "promo_funding_pct", "status", "updated_at"],
        [
            (ids["new_vendor"], 22, 45, 400, 0, "offer", ts),
            (ids["strong_cp"], 27, 30, 300, 5, "agreed", ts),
            (ids["risk_vendor"], 26, 30, 250, 3, "agreed", ts),
        ],
    ))  # fmt: skip
    st.put("offers", {"id": "OFR-SEED01", "vendor_id": ids["new_vendor"], "call_id": None, "margin_pct": 22, "credit_days": 45,
                      "moq_units": 400, "promo_funding_pct": 0, "by": "vendor", "ts": ts})  # fmt: skip
    st.bulk_put("brand_applications", [
        {"id": i, "brand": brand, "category": cat, "docs": docs, "status": "new"} for i, brand, cat, docs in d["applications"]
    ])

    weeks = ["2026-W45", "2026-W46", "2026-W47", "2026-W48"]
    metrics = d["metrics"]
    st.bulk_put("category_metrics", [
        {"subcategory": sub, "week": w, "sales_inr": sales[i], "growth_pct": growth[i], "share_pct": share[i]}
        for sub, (sales, growth, share) in metrics.items() for i, w in enumerate(weeks)
    ])  # fmt: skip
    st.bulk_put("market_benchmarks", _rows(["subcategory", "market_share_pct", "note"], d["benchmarks"]))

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
    from . import perf_seed

    perf_seed.populate(st)

    from .growth.seed import seed_growth

    seed_growth(st)

    from . import supply_seed

    supply_seed.populate(st)  # replenishment + competitor prices (Round 4)

    from . import activity_seed

    activity_seed.populate(st)

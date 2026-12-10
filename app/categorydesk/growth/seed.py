"""Seed the g_* tables (called once from seed.py)."""

from __future__ import annotations

from datetime import date

from ..packs import get_pack
from . import calc, data


def seed_growth(st, today: date | None = None) -> None:
    if not get_pack().growth_loaded:
        return  # this category pack has no growth dataset; the growth tools say so
    today = today or date.today()
    st.bulk_put("counterparties", [
        {"id": "PAWPURE-MKT", "name": "PawPure marketing manager (Aditi Nair)", "kind": "brand_marketing",
         "phone": "+91 98000 10011", "language": "english", "org_id": "V-PAW"},
        {"id": "BR-02-MKT", "name": "Munchkin Naturals marketing head (Rohan Iyer)", "kind": "brand_marketing",
         "phone": "+91 98000 10012", "language": "english", "org_id": "V-MUN"},
    ])  # fmt: skip
    st.bulk_put("g_meta", data.meta())
    st.bulk_put("g_brands", [
        dict(zip(["id", "name", "vendor_id", "counterparty_id", "mkt_counterparty_id", "coop_budget_inr", "coop_spent_inr", "moment"],
                 b, strict=True)) for b in data.BRANDS
    ])  # fmt: skip
    skus = data.skus()
    st.bulk_put("g_skus", skus)
    st.bulk_put("g_assets", data.assets())
    st.bulk_put("g_slots", data.slots(today))
    st.bulk_put("g_history", data.history(today))
    custs = data.customers(skus, today)
    st.bulk_put("g_customers", custs)
    segs = calc.compute_segments(custs, skus, today)
    st.bulk_put("g_segments", segs)
    st.bulk_put("g_response", data.response_rates([s["id"] for s in segs]))

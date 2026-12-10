"""Replenishment and pricing tables (Round 4). Merged into COLUMNS by store/base.py, same pattern as growth_schema.

All ids are single string primary keys, so every table works unchanged on SQLite and Firestore.
JSON columns hold lists and maps (never nested arrays).
"""

from __future__ import annotations

COLUMNS_S: dict[str, list[str]] = {
    # one row per SKU: price, cost, stock, case pack, ~90 days of daily units sold (oldest first, ending yesterday)
    "supply_skus": ["id", "name", "vendor_id", "subcategory", "price_inr", "cost_inr", "on_hand", "case_pack", "elasticity",
                    "history_end", "daily_units"],  # fmt: skip
    # per vendor replenishment facts (MOQ itself lives in the negotiated terms table; moq_units here is only the fallback)
    "supply_vendors": ["id", "lead_time_days", "cycle_days", "moq_units"],
    # competitor prices and our price history per SKU (weekly points, oldest first, last point = now)
    "price_watch": ["id", "competitors", "our_history", "updated_at"],
    # replenishment detail of a purchase order (the purchase_orders row stays the shared PO record); lines = SKU lines in units
    "supply_pos": ["id", "vendor_id", "lines", "total_units", "value_inr", "suggested_units", "status", "vendor_qty_cartons",
                   "vendor_dispatch_date", "approval_id", "created_ts", "note"],  # fmt: skip
}

JSON_S: dict[str, set[str]] = {
    "supply_skus": {"daily_units"},
    "price_watch": {"competitors", "our_history"},
    "supply_pos": {"lines"},
}

TYPES_S: dict[str, str] = {
    **dict.fromkeys(["on_hand", "case_pack", "lead_time_days", "cycle_days", "moq_units", "total_units", "value_inr",
                     "suggested_units", "vendor_qty_cartons"], "INTEGER"),
    **dict.fromkeys(["price_inr", "cost_inr", "elasticity"], "REAL"),
}  # fmt: skip

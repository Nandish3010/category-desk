"""Growth tables (Compass: plans, ad sales, customer campaigns). Merged into COLUMNS by store/base.py.

All ids are single string primary keys, so every table works unchanged on SQLite and Firestore.
JSON columns hold lists and maps (never nested arrays).
"""

from __future__ import annotations

COLUMNS_G: dict[str, list[str]] = {
    "g_meta": ["id", "data"],
    "g_brands": ["id", "name", "vendor_id", "counterparty_id", "mkt_counterparty_id", "coop_budget_inr",
                 "coop_spent_inr", "moment"],  # fmt: skip
    "g_skus": ["id", "brand_id", "subcategory", "name", "pet_type", "flavour", "grain_free", "price_inr",
               "margin_pct", "rating", "reviews", "repeat_pct", "search_demand", "search_trend_pct",
               "stock_cover_days", "price_index", "content_score", "returns_pct", "inbound_note",
               "weekly_sales"],  # fmt: skip
    "g_assets": ["id", "name", "kind", "rate_inr", "floor_inr", "reach", "reach_unit", "slots_per_month"],
    "g_slots": ["id", "asset_id", "month", "label", "start_date", "end_date", "reach", "rate_inr", "floor_inr",
                "status", "brand_id", "sold_price_inr", "package_id"],  # fmt: skip
    "g_history": ["id", "brand_id", "asset_id", "campaigns", "spend_inr", "impressions", "clicks", "orders",
                  "new_customers", "revenue_inr", "incremental_revenue_inr", "days", "last_run"],  # fmt: skip
    "g_customers": ["id", "pet_type", "life_stage", "breed_size", "language", "price_sensitivity", "city",
                    "last_purchase_date", "orders_count", "channels", "purchases"],  # fmt: skip
    "g_segments": ["id", "name", "size", "data"],
    "g_response": ["id", "segment_id", "channel", "sent", "conversions", "conv_rate_pct", "avg_offer_pct"],
    "g_packages": ["id", "brand_id", "budget_inr", "items", "expected", "quote", "status", "created_ts",
                   "booked_ts"],  # fmt: skip
    "g_campaigns": ["id", "segment_id", "sku_id", "channel", "copy", "offer", "forecast", "status", "created_ts",
                    "launched_ts", "results"],  # fmt: skip
    "g_plans": ["id", "subcategory", "budget_inr", "horizon_weeks", "plan", "ts"],
    # deal-summary emails to brands (prototype outbox): the confirm link turns a held package into a booked one
    "g_outbox": ["id", "kind", "package_id", "brand_id", "to_name", "to_counterparty_id", "subject", "body", "token", "status",
                 "call_id", "call_ended_ts", "created_ts", "confirmed_ts", "data"],  # fmt: skip
}

JSON_G: dict[str, set[str]] = {
    "g_meta": {"data"},
    "g_skus": {"weekly_sales"},
    "g_customers": {"channels", "purchases"},
    "g_segments": {"data"},
    "g_packages": {"items", "expected", "quote"},
    "g_campaigns": {"copy", "offer", "forecast", "results"},
    "g_plans": {"plan"},
    "g_outbox": {"data"},
}

# SQLite column affinities (columns not listed here are TEXT)
TYPES_G: dict[str, str] = {
    **dict.fromkeys(
        ["coop_budget_inr", "coop_spent_inr", "grain_free", "price_inr", "reviews", "search_demand",
         "content_score", "rate_inr", "floor_inr", "reach", "slots_per_month", "sold_price_inr", "campaigns",
         "spend_inr", "impressions", "clicks", "orders", "new_customers", "revenue_inr",
         "incremental_revenue_inr", "days", "orders_count", "size", "sent", "conversions", "budget_inr",
         "horizon_weeks"],
        "INTEGER",
    ),
    **dict.fromkeys(
        ["rating", "repeat_pct", "search_trend_pct", "stock_cover_days", "price_index", "returns_pct", "conv_rate_pct",
         "avg_offer_pct"],
        "REAL",
    ),
}  # fmt: skip

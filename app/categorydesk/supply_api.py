"""GET /api/supply: the compact replenishment and price-gap panel in the Growth tab (read-only, computed in Python)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from . import pricing, readcache, redact, replenishment
from .store import get_store

router = APIRouter(prefix="/api/supply", tags=["supply"])


@readcache.cached("supply")
def _supply() -> dict[str, Any]:
    if not get_store().find("supply_skus", limit=1):
        return {"loaded": False, "message": "Replenishment and price data is not loaded for this category pack."}
    rows = replenishment.assess_all()
    risks = [{k: r[k] for k in ("sku_id", "name", "vendor", "severity", "on_hand_units", "inbound_units", "avg_daily_units", "trend_pct_per_week",
                               "stockout_in_days", "stockout_date", "lead_time_days", "reorder_point_units", "suggested_cartons", "suggested_units",
                               "suggested_order_value_inr", "draft_po", "why")} for r in rows if r["severity"] != "ok"]  # fmt: skip
    g = pricing.gaps()
    gaps = [{"sku_id": x["sku_id"], "name": x["name"], "vendor": x["vendor"], "our_price_inr": x["our_price_inr"], "our_margin_pct": x["our_margin_pct"],
             "lowest_competitor": x["lowest_competitor"], "gap_pct": x["gap_pct"], "action": x["action"], "suggested_price_inr": x["suggested_price_inr"],
             "urgent": x["urgent"], "reasoning": x["reasoning"],
             "weekly_margin_change_inr": (x.get("match") or {}).get("weekly_margin_change_inr")} for x in g["gaps"]]  # fmt: skip
    return {"loaded": True, "risks": risks, "gaps": gaps, "threshold_pct": g["threshold_pct"], "margin_floor_pct": g["margin_floor_pct"],
            "method": replenishment.METHOD, "note": pricing.DISCLAIMER}  # fmt: skip


@router.get("")
def supply(full: bool = Depends(redact.full_access)) -> dict[str, Any]:
    return redact.view(_supply(), full)  # no passcode: no margin floor

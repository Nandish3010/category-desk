"""Vendor performance read tool (Harbor, Compass and Anchor)."""

from __future__ import annotations

from typing import Any

from .. import performance
from ..session import CallContext
from ..store import get_store
from .common import tool


@tool()
def get_vendor_scorecard(ctx: CallContext, vendor: str) -> dict[str, Any]:
    """A vendor's delivery performance over the last 90 days, computed from the order history: fill rate, on time and in full, delays, shortfalls, the last four weeks against before, the weakest items and orders still open that are at risk, with our targets.

    Args:
        vendor: Vendor id (V-PAW) or the company name.
    """
    st = get_store()
    v = st.get("vendors", vendor.strip()) or next((x for x in st.find("vendors") if x["name"].lower() in vendor.lower() or vendor.lower() in x["name"].lower()), None)
    if not v:
        cp = st.get("counterparties", vendor.strip())
        v = st.get("vendors", (cp or {}).get("org_id") or "")
    if not v:
        return {"ok": False, "error": f"No vendor {vendor}"}
    out = performance.vendor_scorecard(v["id"])
    out["_title"] = f"get_vendor_scorecard {v['name']}"
    return out

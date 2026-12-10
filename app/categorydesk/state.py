"""GET /api/state: assembled from the Store (joins done here so it works on any backend)."""

from __future__ import annotations

from typing import Any

from . import config
from .store import get_store
from .tools import common


def build_state() -> dict[str, Any]:
    st = get_store()
    vendors = {v["id"]: v for v in st.find("vendors")}
    slots = st.find("dock_slots", order_by=["date", "start"])
    slot_by_id = {s["id"]: s for s in slots}
    pos = []
    for p in st.find("purchase_orders", order_by="id"):
        s = slot_by_id.get(p["slot_id"]) if p["slot_id"] else None
        pos.append({**p, "vendor_name": vendors.get(p["vendor_id"], {}).get("name"),
                    "slot_start": s["start"] if s else None, "slot_end": s["end"] if s else None,
                    "slot_date": s["date"] if s else None})  # fmt: skip
    terms = [{**t, "vendor_name": vendors.get(t["vendor_id"], {}).get("name")} for t in st.find("terms")]
    apps = st.find("brand_applications", order_by="id")
    events = [common.event_row(r) for r in reversed(st.find("events", order_by="id", desc=True, limit=100))]
    mems = st.find("memories", order_by="ts", desc=True, limit=50)[::-1]
    return {
        "pos": pos,
        "slots": slots,
        "terms": terms,
        "offers": st.find("offers", order_by="ts"),
        "applications": apps,
        "tasks": st.find("tasks", order_by="ts"),
        "approvals": [common.approval_row(r) for r in st.find("approvals", order_by="ts")],
        "events": events,
        "memories": mems,
        "mode": config.get_settings().mode,
    }

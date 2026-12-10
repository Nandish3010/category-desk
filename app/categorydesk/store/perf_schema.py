"""Vendor performance history: one row per PO line (ordered vs received, promised vs actual dates). Merged into COLUMNS by store/base.py.

Fill rate, OTIF and trends are computed from these rows by categorydesk/performance.py; no metric is stored.
"""

from __future__ import annotations

COLUMNS_P: dict[str, list[str]] = {
    "po_history": ["id", "po_id", "vendor_id", "sku", "ordered_qty", "received_qty", "order_date", "promised_date", "received_date",
                   "grn_date", "short_reason"],  # fmt: skip
}

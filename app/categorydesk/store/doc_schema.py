"""Document-photo evidence (Gemini reads a compliance document or delivery challan during a call). Merged into COLUMNS by store/base.py.

One row per upload. The raw image is NEVER stored: only the fields Gemini extracted (the licence number is kept as its last 4 digits),
the Python check result and a one-line summary. `status`: verified | failed | unreadable | needs_review, then `recorded` once the
agent's write (mark_doc_received / flag_short_shipment) went through after a read-back and a spoken yes.
"""

from __future__ import annotations

COLUMNS_D: dict[str, list[str]] = {
    "doc_evidence": ["id", "call_id", "counterparty_id", "kind", "ref_id", "doc", "status", "extracted", "checks", "summary", "ts"],
}
JSON_D: dict[str, set[str]] = {"doc_evidence": {"extracted", "checks"}}

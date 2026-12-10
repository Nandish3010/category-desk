"""Deterministic PO history per vendor (about 90 days, line level), consistent with the relationship health seed:
V-WHI reliable, V-PAW a newer brand that slipped in the last four weeks (1 kg packs short), V-MUN chronically weak.

Each PO: (days ago promised, [(sku index, ordered, received)], days late, GRN delay days, short reason).
"""

from __future__ import annotations

from datetime import date, timedelta

from .packs import get_pack

SKUS = {
    "V-WHI": ["Wet cat food pouches 85g", "Dry dog food 3kg", "Tuna cat food can 160g"],
    "V-PAW": ["Grain-free chicken treats 200g", "Grain-free chicken treats 1 kg", "Salmon biscuits 500g"],
    "V-MUN": ["Cat litter 5kg", "Cat litter 10kg", "Cat scratch post"],
}
SHORT = "short at dispatch"

HIST: dict[str, list] = {
    "V-WHI": [
        (88, [(0, 200, 200), (1, 60, 60)], 0, 0, ""), (81, [(0, 200, 200), (2, 80, 80)], 0, 1, ""),
        (74, [(0, 220, 220), (1, 60, 60)], 0, 0, ""), (67, [(0, 200, 196), (2, 80, 80)], 0, 1, SHORT),
        (60, [(0, 200, 200), (1, 70, 70)], 0, 0, ""), (53, [(0, 240, 240), (2, 80, 80)], 2, 1, "late dispatch"),
        (46, [(0, 200, 200), (1, 60, 60)], 0, 0, ""), (39, [(0, 220, 220), (2, 90, 90)], 0, 1, ""),
        (32, [(0, 220, 220), (1, 70, 66)], 0, 0, SHORT), (25, [(0, 240, 240), (2, 90, 90)], 0, 0, ""),
        (18, [(0, 240, 240), (1, 70, 70)], 0, 1, ""), (11, [(0, 260, 260), (2, 90, 90)], 0, 0, ""),
        (6, [(0, 240, 240), (1, 80, 80)], 0, 1, ""), (2, [(0, 260, 260), (2, 100, 100)], 0, 0, ""),
    ],
    "V-PAW": [
        (84, [(0, 80, 80), (2, 40, 40)], 0, 0, ""), (74, [(0, 100, 100), (1, 40, 40)], 0, 1, ""),
        (64, [(0, 100, 100), (1, 40, 40)], 0, 0, ""), (54, [(0, 120, 120), (2, 40, 38)], 1, 1, "late dispatch"),
        (45, [(0, 100, 100), (1, 50, 50)], 0, 0, ""), (36, [(0, 100, 100), (1, 50, 50)], 0, 0, ""),
        (27, [(0, 100, 100), (1, 60, 60)], 0, 1, ""), (24, [(0, 80, 80), (1, 60, 48)], 0, 1, "1 kg packs short at dispatch"),
        (20, [(0, 100, 100), (1, 60, 60)], 0, 0, ""), (16, [(0, 100, 100), (1, 60, 42)], 2, 1, "1 kg packs short, late"),
        (12, [(0, 100, 100), (2, 40, 40)], 0, 0, ""), (8, [(0, 100, 100), (1, 60, 60)], 0, 1, ""),
        (3, [(0, 100, 100), (1, 60, 60)], 0, 0, ""),
    ],
    "V-MUN": [
        (87, [(0, 80, 74), (1, 40, 40)], 1, 1, "damaged cartons"), (79, [(0, 80, 80), (2, 30, 30)], 0, 1, ""),
        (71, [(0, 90, 72), (1, 40, 30)], 2, 2, "short, raw material delay"), (63, [(0, 80, 70), (1, 40, 40)], 0, 1, SHORT),
        (55, [(0, 90, 90), (1, 40, 40)], 0, 0, ""), (47, [(0, 80, 60), (2, 30, 30)], 3, 2, "late dispatch"),
        (40, [(0, 80, 72), (1, 40, 36)], 1, 2, "damaged cartons"), (33, [(0, 90, 90), (1, 40, 40)], 0, 1, ""),
        (26, [(0, 80, 64), (1, 40, 32)], 2, 2, "short, late"), (19, [(0, 80, 68), (2, 30, 30)], 1, 3, "damaged cartons"),
        (12, [(0, 90, 72), (1, 40, 40)], 3, 2, "late dispatch, short"), (5, [(0, 80, 80), (1, 40, 30)], 0, 2, "1 pallet damaged"),
    ],
}  # fmt: skip


def _skus(vendor_id: str, ops) -> list[str]:
    if vendor_id in SKUS:
        return SKUS[vendor_id]
    names = [po[2] for po in get_pack().demo["purchase_orders"] if po[1] == vendor_id] or ["Standard SKU"]
    return (names * 3)[:3]


def populate(st) -> None:
    today = date.today()
    rows = []
    for vendor_id, pos in HIST.items():
        if not st.get("vendors", vendor_id):
            continue
        skus = _skus(vendor_id, st)
        for n, (ago, lines, late, grn, reason) in enumerate(pos, start=1):
            promised = today - timedelta(days=ago)
            received = promised + timedelta(days=late)
            po_id = f"PO-{vendor_id[2:]}-{n:02d}"
            for k, (si, ordered, got) in enumerate(lines):
                rows.append({"id": f"{po_id}-L{k + 1}", "po_id": po_id, "vendor_id": vendor_id, "sku": skus[si], "ordered_qty": ordered,
                             "received_qty": got, "order_date": (promised - timedelta(days=5)).isoformat(), "promised_date": promised.isoformat(),
                             "received_date": received.isoformat(), "grn_date": (received + timedelta(days=grn)).isoformat(),
                             "short_reason": reason if got < ordered or late else ""})  # fmt: skip
    st.bulk_put("po_history", rows)

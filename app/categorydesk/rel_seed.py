"""Synthetic relationship history (SPEC section 10): profiles, delivery / payment / sentiment history, promises,
insights and concessions for the demo counterparties. Scores differ and are explainable from these rows.
"""

from __future__ import annotations

from datetime import date, timedelta

from . import db
from .packs import get_pack


def _d(days_ago: int) -> str:
    return (date.today() - timedelta(days=days_ago)).isoformat()


def _ts(days_ago: int) -> str:
    return _d(days_ago) + "T09:00:00+00:00"


def _hist(cp: str, deliveries=(), payments=(), sentiments=(), span: int = 120) -> list[dict]:
    """Spread rows evenly over `span` days ending a week ago."""
    rows = []
    for kind, items in (("delivery", deliveries), ("payment", payments), ("sentiment", sentiments)):
        n = len(items)
        for i, data in enumerate(items):
            ago = 7 + int(span * (n - 1 - i) / max(1, n - 1)) if n > 1 else 10
            rows.append({"id": f"REL-{cp}-{kind[:3]}{i:02d}", "counterparty_id": cp, "ts": _ts(ago), "kind": kind, "data": data})
    return rows


def _dl(qty, on_time=None, fill=None, grn=None) -> dict:
    d: dict = {"qty": qty}
    if on_time is not None:
        d["on_time"] = on_time
    if fill is not None:
        d["fill_pct"] = fill
    if grn is not None:
        d["grn_delay_days"] = grn
    return d


def populate(st) -> None:
    ts = db.now()
    pk = get_pack()
    T, ids = pk.rel_text, pk.ids
    NEW, STRONG, RISK, DRV, WH = ids["new_cp"], ids["strong_cp"], ids["risk_cp"], ids["driver_cp"], ids["warehouse_cp"]
    NEW_V, RISK_V = ids["new_vendor"], ids["risk_vendor"]
    profiles = [
        (NEW, "Karan ji", "hinglish", "Weekdays after 11 am; avoid Monday mornings",
         [T["new_notes_1"], T["new_notes_2"], T["new_notes_3"]]),
        (STRONG, "Sunil ji", "hinglish", "Evenings after 5 pm", [T["strong_notes_1"], T["strong_notes_2"], T["strong_notes_3"]]),
        (RISK, "Isha (Ms Rao)", "english", "Tuesday to Thursday mornings; prefers an email recap after calls",
         [T["risk_notes_1"], T["risk_notes_2"]]),
        (DRV, "Ramesh bhaiya", "hindi", "7 to 9 am before he gets on the highway",
         ["Drives the Hosur to Bangalore route", "Calls back from the highway; keep sentences short"]),
        (WH, "Suresh ji", "hinglish", "After 11 am; mornings are busy with inward",
         ["Needs the quantity and slot in one short message", "Runs a tight dock; hates surprises"]),
    ]
    st.bulk_put("relationships", [
        {"id": i, "address_as": a, "language": lang, "best_time": bt, "notes": notes, "updated_at": ts}
        for i, a, lang, bt, notes in profiles
    ])  # fmt: skip

    ev: list[dict] = []
    # V-WHI: reliable and growing -> strong
    ev += _hist(STRONG,
                [_dl(60, True, 98, 0), _dl(60, True, 97, 0.5), _dl(70, True, 99, 0), _dl(70, True, 96, 0.5), _dl(80, False, 97, 0.5),
                 _dl(90, True, 98, 0), _dl(100, True, 99, 0.5), _dl(110, True, 98, 0)],
                [{"disputed": False}] * 6,
                [{"score": s} for s in (0.45, 0.5, 0.55, 0.6, 0.7, 0.75)])  # fmt: skip
    # PAWPURE: new brand, decent but unproven -> steady
    ev += _hist(NEW,
                [_dl(40, True, 98, 0.5), _dl(50, False, 92, 1.5), _dl(80, True, 95, 1.0)],
                [{"disputed": False}] * 3,
                [{"score": s} for s in (0.2, 0.3, 0.25)])  # fmt: skip
    # BR-02: slipping -> at risk
    ev += _hist(RISK,
                [_dl(90, True, 92, 1.5), _dl(80, True, 89, 2.0), _dl(70, False, 85, 2.5), _dl(70, True, 88, 2.0),
                 _dl(60, False, 84, 3.0), _dl(60, True, 90, 2.0)],
                [{"disputed": False}, {"disputed": True}, {"disputed": False}, {"disputed": True}],
                [{"score": s} for s in (0.3, 0.2, 0.0, -0.1, -0.2, -0.3)])  # fmt: skip
    # DRV-07: driver, mixed punctuality
    ev += _hist(DRV,
                [_dl(60, t, 100) for t in (True, False, True, True, False, True, True, False, True, True)],
                (), [{"score": s} for s in (0.4, 0.4, 0.35, 0.4)])  # fmt: skip
    # WH-01: warehouse lead, GRN timeliness
    ev += _hist(WH, [{"grn_delay_days": g} for g in (0.5, 1, 0.5, 2, 1, 0.5)], (), [{"score": s} for s in (0.5, 0.5, 0.55)])
    ev += [
        {"id": f"REL-{STRONG}-con1", "counterparty_id": STRONG, "ts": _ts(40), "kind": "concession",
         "data": {"direction": "received", "what": "5% promo funding for the festive month", "date": _d(40)}},
        {"id": f"REL-{STRONG}-con2", "counterparty_id": STRONG, "ts": _ts(40), "kind": "concession",
         "data": {"direction": "given", "what": "homepage banner for Diwali week", "date": _d(40)}},
        {"id": f"REL-{RISK}-con1", "counterparty_id": RISK, "ts": _ts(55), "kind": "concession",
         "data": {"direction": "given", "what": "5 extra credit days, one time", "date": _d(55)}},
    ]  # fmt: skip
    st.bulk_put("rel_events", ev)

    def pr(i, cp, direction, text, status, due_off, ago):
        return {"id": i, "counterparty_id": cp, "direction": direction, "text": text, "status": status,
                "due": (date.today() + timedelta(days=due_off)).isoformat() if due_off is not None else None,
                "call_id": None, "ts": _ts(ago)}  # fmt: skip

    st.bulk_put("promises", [
        pr("PRM-SEED01", NEW, "theirs", T["p_new_artwork"], "open", 5, 6),
        pr("PRM-SEED02", NEW, "ours", T["p_new_trend"], "open", 3, 6),
        pr("PRM-SEED03", NEW, "theirs", "Product samples for the photoshoot", "kept", -20, 30),
        pr("PRM-SEED04", NEW, "theirs", "Revised GST invoice", "broken", -10, 25),
        pr("PRM-SEED05", NEW, "ours", "Confirm the dock slot for the trial PO", "kept", -15, 25),
        pr("PRM-SEED06", STRONG, "theirs", T["p_strong_dispatch"], "kept", -12, 20),
        pr("PRM-SEED07", STRONG, "ours", "Pay the October invoices within 21 days", "kept", -8, 30),
        pr("PRM-SEED08", STRONG, "theirs", T["p_strong_plan"], "open", 4, 8),
        pr("PRM-SEED09", STRONG, "theirs", "Send the new rate card", "kept", -30, 45),
        pr("PRM-SEED10", STRONG, "ours", "Feature the Diwali bundle on the homepage", "kept", -35, 50),
        pr("PRM-SEED11", STRONG, "theirs", "Hold stock for the festive month", "kept", -30, 45),
        pr("PRM-SEED12", RISK, "theirs", T["p_risk_replace"], "broken", -20, 40),
        pr("PRM-SEED13", RISK, "theirs", "Send the corrected invoice", "broken", -9, 20),
        pr("PRM-SEED14", RISK, "ours", "Review the payment dispute and revert", "open", -3, 12),
        pr("PRM-SEED15", RISK, "theirs", "Share the Q1 launch calendar", "kept", -45, 70),
        pr("PRM-SEED16", RISK, "ours", "Send the packaging complaint photos", "kept", -40, 60),
        pr("PRM-SEED17", DRV, "theirs", "Call back from the highway with the ETA", "kept", -14, 15),
        pr("PRM-SEED18", DRV, "theirs", "Reach the dock by 10 for the last PO", "broken", -14, 16),
        pr("PRM-SEED19", DRV, "theirs", "Send the vehicle number", "kept", -30, 40),
        pr("PRM-SEED20", DRV, "ours", "Keep a slot free after 11", "kept", -30, 40),
        pr("PRM-SEED21", WH, "ours", "Share the next-day PO list by 6 pm", "kept", -5, 10),
        pr("PRM-SEED22", WH, "theirs", "Complete GRN within a day", "broken", -9, 14),
        pr("PRM-SEED23", WH, "theirs", "Send the damage report", "kept", -20, 30),
        pr("PRM-SEED24", WH, "theirs", "Clear the dock for PO-2041", "kept", -2, 8),
        pr("PRM-SEED25", WH, "ours", "Add a second inward person on Saturdays", "kept", -25, 40),
    ])  # fmt: skip

    def sig(i, v, scope, tag, text):
        return {"id": i, "vendor_id": v, "scope": scope, "tag": tag, "text": text}

    st.bulk_put("vendor_signals", [
        sig("SIG-PAW-1", NEW_V, "own", "own", T["sig_new_own1"]),
        sig("SIG-PAW-2", NEW_V, "category", "own", T["sig_new_cat"]),
        sig("SIG-PAW-3", NEW_V, "own", "own", T["sig_new_own2"]),
        # unsafe on purpose: these must never be shared (rule no_competitor_data)
        sig("SIG-PAW-X1", NEW_V, "competitor", "competition", T["sig_new_x1"]),
        sig("SIG-PAW-X2", NEW_V, "own", "own", T["sig_new_x2"]),
        sig("SIG-WHI-1", STRONG, "own", "own", T["sig_strong_own"]),
        sig("SIG-WHI-2", STRONG, "category", "own", T["sig_strong_cat"]),
        sig("SIG-WHI-X1", STRONG, "competitor", "competition", T["sig_strong_x"]),
        sig("SIG-MUN-1", RISK_V, "own", "own", T["sig_risk_own"]),
        sig("SIG-MUN-2", RISK_V, "category", "own", T["sig_risk_cat"]),
    ])  # fmt: skip

    st.bulk_put("offers", [
        {"id": "OFR-SEED-WHI", "vendor_id": STRONG, "call_id": None, "margin_pct": 26, "credit_days": 35, "moq_units": 350,
         "promo_funding_pct": 3, "by": "vendor", "ts": _ts(40)},
        {"id": "OFR-SEED-MUN", "vendor_id": RISK_V, "call_id": None, "margin_pct": 24, "credit_days": 40, "moq_units": 300,
         "promo_funding_pct": 0, "by": "vendor", "ts": _ts(35)},
    ])  # fmt: skip

    def ins(i, v, direction, tag, text, key, ago):
        return {"id": i, "vendor_id": v, "direction": direction, "tag": tag, "text": text, "key": key, "call_id": None, "ts": _ts(ago)}

    st.bulk_put("insights", [
        ins("INS-SEED01", STRONG, "shared", "own", T["sig_strong_cat"], "SIG-WHI-2", 20),
        ins("INS-SEED02", STRONG, "received", "festive", T["ins_strong_festive"], "", 18),
        ins("INS-SEED03", STRONG, "received", "launch", T["ins_strong_launch"], "", 18),
        ins("INS-SEED04", RISK_V, "received", "supply_risk", T["ins_risk_supply"], "", 30),
    ])  # fmt: skip

    st.bulk_put("disputes", [
        {"id": "DSP-2207", "vendor_id": RISK_V, "invoice_no": "INV-MUN-4471", "invoice_date": _d(48), "invoice_amount_inr": 184500,
         "disputed_amount_inr": 18200,
         "reason": "We short-paid 18,200 rupees against the invoice for 14 cartons of cat litter that arrived damaged in the last batch; "
                   "they say the damage happened in our warehouse and want the full amount.",
         "status": "under review with our finance and the category manager", "owner": "Priya, our category manager",
         "opened_on": _d(26), "last_update": f"Damage photos from our dock were sent to them on {_d(12)}; they sent their delivery challan on {_d(9)}.",
         "next_step": "Compare their challan with our GRN and decide on a credit note or a full payment",
         "next_step_date": (date.today() + timedelta(days=3)).isoformat()},
        {"id": "DSP-2188", "vendor_id": RISK_V, "invoice_no": "INV-MUN-4302", "invoice_date": _d(95), "invoice_amount_inr": 96000,
         "disputed_amount_inr": 6000, "reason": "Rate difference of 6,000 rupees on a litter order", "status": "resolved",
         "owner": "Priya, our category manager", "opened_on": _d(80), "last_update": f"Settled with a credit note on {_d(60)}",
         "next_step": "", "next_step_date": None},
    ])

    def mem(i, cp, ago, summary, tone, issues=(), prefs=()):
        return {"id": i, "counterparty_id": cp, "call_id": f"CALL-{i[4:]}", "ts": _ts(ago),
                "entry": {"summary": summary, "commitments": [], "terms": {}, "open_issues": list(issues),
                          "preferences": list(prefs), "tone": tone}}  # fmt: skip

    st.bulk_put("memories", [
        mem("MEM-SEED11", STRONG, 11, T["mem_strong_anchor"], "warm, cooperative"),
        mem("MEM-SEED12", STRONG, 5, T["mem_strong_harbor"], "friendly", (), ["prefers evening calls"]),
        mem("MEM-SEED13", RISK, 13, T["mem_risk_anchor"], "tense, guarded", ["damaged carton complaint"]),
        mem("MEM-SEED14", RISK, 8, "Harbor call: Isha asked for an email recap; payment dispute still open.", "cool, businesslike", ["payment dispute open"], ["email recap after calls"]),
        mem("MEM-SEED15", WH, 3, "Harbor call: Suresh asked for quantity and slot in one message.", "brisk, friendly"),
    ])  # fmt: skip

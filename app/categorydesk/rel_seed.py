"""Synthetic relationship history (SPEC section 10): profiles, delivery / payment / sentiment history, promises,
insights and concessions for the demo counterparties. Scores differ and are explainable from these rows.
"""

from __future__ import annotations

from datetime import date, timedelta

from . import db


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
    profiles = [
        ("PAWPURE", "Karan ji", "hinglish", "Weekdays after 11 am; avoid Monday mornings",
         ["Founder-run brand, launching a grain-free chicken treats range", "Opening a second packing unit in Pune by January",
          "His daughter's school annual day is this Friday (he mentioned it)"]),  # fmt: skip
        ("V-WHI", "Sunil ji", "hinglish", "Evenings after 5 pm",
         ["Diwali stock went very well for them", "Setting up a new warehouse in Hosur", "Follows RCB; cricket is a good opener"]),
        ("BR-02", "Isha (Ms Rao)", "english", "Tuesday to Thursday mornings; prefers an email recap after calls",
         ["Cautious on margin talks, wants data first", "Had a packaging complaint on the last litter batch"]),
        ("DRV-07", "Ramesh bhaiya", "hindi", "7 to 9 am before he gets on the highway",
         ["Drives the Hosur to Bangalore route", "Calls back from the highway; keep sentences short"]),
        ("WH-01", "Suresh ji", "hinglish", "After 11 am; mornings are busy with inward",
         ["Needs the quantity and slot in one short message", "Runs a tight dock; hates surprises"]),
    ]
    st.bulk_put("relationships", [
        {"id": i, "address_as": a, "language": lang, "best_time": bt, "notes": notes, "updated_at": ts}
        for i, a, lang, bt, notes in profiles
    ])  # fmt: skip

    ev: list[dict] = []
    # V-WHI: reliable and growing -> strong
    ev += _hist("V-WHI",
                [_dl(60, True, 98, 0), _dl(60, True, 97, 0.5), _dl(70, True, 99, 0), _dl(70, True, 96, 0.5), _dl(80, False, 97, 0.5),
                 _dl(90, True, 98, 0), _dl(100, True, 99, 0.5), _dl(110, True, 98, 0)],
                [{"disputed": False}] * 6,
                [{"score": s} for s in (0.45, 0.5, 0.55, 0.6, 0.7, 0.75)])  # fmt: skip
    # PAWPURE: new brand, decent but unproven -> steady
    ev += _hist("PAWPURE",
                [_dl(40, True, 98, 0.5), _dl(50, False, 92, 1.5), _dl(80, True, 95, 1.0)],
                [{"disputed": False}] * 3,
                [{"score": s} for s in (0.2, 0.3, 0.25)])  # fmt: skip
    # BR-02: slipping -> at risk
    ev += _hist("BR-02",
                [_dl(90, True, 92, 1.5), _dl(80, True, 89, 2.0), _dl(70, False, 85, 2.5), _dl(70, True, 88, 2.0),
                 _dl(60, False, 84, 3.0), _dl(60, True, 90, 2.0)],
                [{"disputed": False}, {"disputed": True}, {"disputed": False}, {"disputed": True}],
                [{"score": s} for s in (0.3, 0.2, 0.0, -0.1, -0.2, -0.3)])  # fmt: skip
    # DRV-07: driver, mixed punctuality
    ev += _hist("DRV-07",
                [_dl(60, t, 100) for t in (True, False, True, True, False, True, True, False, True, True)],
                (), [{"score": s} for s in (0.4, 0.4, 0.35, 0.4)])  # fmt: skip
    # WH-01: warehouse lead, GRN timeliness
    ev += _hist("WH-01", [{"grn_delay_days": g} for g in (0.5, 1, 0.5, 2, 1, 0.5)], (), [{"score": s} for s in (0.5, 0.5, 0.55)])
    ev += [
        {"id": "REL-V-WHI-con1", "counterparty_id": "V-WHI", "ts": _ts(40), "kind": "concession",
         "data": {"direction": "received", "what": "5% promo funding for the festive month", "date": _d(40)}},
        {"id": "REL-V-WHI-con2", "counterparty_id": "V-WHI", "ts": _ts(40), "kind": "concession",
         "data": {"direction": "given", "what": "homepage banner for Diwali week", "date": _d(40)}},
        {"id": "REL-BR-02-con1", "counterparty_id": "BR-02", "ts": _ts(55), "kind": "concession",
         "data": {"direction": "given", "what": "5 extra credit days, one time", "date": _d(55)}},
    ]  # fmt: skip
    st.bulk_put("rel_events", ev)

    def pr(i, cp, direction, text, status, due_off, ago):
        return {"id": i, "counterparty_id": cp, "direction": direction, "text": text, "status": status,
                "due": (date.today() + timedelta(days=due_off)).isoformat() if due_off is not None else None,
                "call_id": None, "ts": _ts(ago)}  # fmt: skip

    st.bulk_put("promises", [
        pr("PRM-SEED01", "PAWPURE", "theirs", "Send artwork for the new 1 kg pack", "open", 5, 6),
        pr("PRM-SEED02", "PAWPURE", "ours", "Share the Bangalore grain-free treats search trend", "open", 3, 6),
        pr("PRM-SEED03", "PAWPURE", "theirs", "Product samples for the photoshoot", "kept", -20, 30),
        pr("PRM-SEED04", "PAWPURE", "theirs", "Revised GST invoice", "broken", -10, 25),
        pr("PRM-SEED05", "PAWPURE", "ours", "Confirm the dock slot for the trial PO", "kept", -15, 25),
        pr("PRM-SEED06", "V-WHI", "theirs", "Dispatch the pouches order by Thursday", "kept", -12, 20),
        pr("PRM-SEED07", "V-WHI", "ours", "Pay the October invoices within 21 days", "kept", -8, 30),
        pr("PRM-SEED08", "V-WHI", "theirs", "Share the Pongal pack plan", "open", 4, 8),
        pr("PRM-SEED09", "V-WHI", "theirs", "Send the new rate card", "kept", -30, 45),
        pr("PRM-SEED10", "V-WHI", "ours", "Feature the Diwali bundle on the homepage", "kept", -35, 50),
        pr("PRM-SEED11", "V-WHI", "theirs", "Hold stock for the festive month", "kept", -30, 45),
        pr("PRM-SEED12", "BR-02", "theirs", "Replace the damaged litter cartons", "broken", -20, 40),
        pr("PRM-SEED13", "BR-02", "theirs", "Send the corrected invoice", "broken", -9, 20),
        pr("PRM-SEED14", "BR-02", "ours", "Review the payment dispute and revert", "open", -3, 12),
        pr("PRM-SEED15", "BR-02", "theirs", "Share the Q1 launch calendar", "kept", -45, 70),
        pr("PRM-SEED16", "BR-02", "ours", "Send the packaging complaint photos", "kept", -40, 60),
        pr("PRM-SEED17", "DRV-07", "theirs", "Call back from the highway with the ETA", "kept", -14, 15),
        pr("PRM-SEED18", "DRV-07", "theirs", "Reach the dock by 10 for the last PO", "broken", -14, 16),
        pr("PRM-SEED19", "DRV-07", "theirs", "Send the vehicle number", "kept", -30, 40),
        pr("PRM-SEED20", "DRV-07", "ours", "Keep a slot free after 11", "kept", -30, 40),
        pr("PRM-SEED21", "WH-01", "ours", "Share the next-day PO list by 6 pm", "kept", -5, 10),
        pr("PRM-SEED22", "WH-01", "theirs", "Complete GRN within a day", "broken", -9, 14),
        pr("PRM-SEED23", "WH-01", "theirs", "Send the damage report", "kept", -20, 30),
        pr("PRM-SEED24", "WH-01", "theirs", "Clear the dock for PO-2041", "kept", -2, 8),
        pr("PRM-SEED25", "WH-01", "ours", "Add a second inward person on Saturdays", "kept", -25, 40),
    ])  # fmt: skip

    def sig(i, v, scope, tag, text):
        return {"id": i, "vendor_id": v, "scope": scope, "tag": tag, "text": text}

    st.bulk_put("vendor_signals", [
        sig("SIG-PAW-1", "V-PAW", "own", "own", "Search for your grain-free chicken treats 200g is up 30% this month."),
        sig("SIG-PAW-2", "V-PAW", "category", "own", "Grain-free treats search across the category is up 18% in Bangalore this month."),
        sig("SIG-PAW-3", "V-PAW", "own", "own", "Customers in reviews are praising your packaging."),
        # unsafe on purpose: these must never be shared (rule no_competitor_data)
        sig("SIG-PAW-X1", "V-PAW", "competitor", "competition", "Whiskerly Foods' dry dog food is priced 8% below the category average."),
        sig("SIG-PAW-X2", "V-PAW", "own", "own", "Your repeat rate is higher than Munchkin Naturals'."),
        sig("SIG-WHI-1", "V-WHI", "own", "own", "The repeat rate on your wet cat food pouches is 41% among buyers."),
        sig("SIG-WHI-2", "V-WHI", "category", "own", "Weekend orders for wet food rose 12% across the category this month."),
        sig("SIG-WHI-X1", "V-WHI", "competitor", "competition", "PawPure is offering 22% margin on its treats."),
        sig("SIG-MUN-1", "V-MUN", "own", "own", "Your cat litter 5 kg has a 4.6 star average rating across 310 reviews."),
        sig("SIG-MUN-2", "V-MUN", "category", "own", "Litter demand in Bangalore peaks on Mondays across the category."),
    ])  # fmt: skip

    st.bulk_put("offers", [
        {"id": "OFR-SEED-WHI", "vendor_id": "V-WHI", "call_id": None, "margin_pct": 26, "credit_days": 35, "moq_units": 350,
         "promo_funding_pct": 3, "by": "vendor", "ts": _ts(40)},
        {"id": "OFR-SEED-MUN", "vendor_id": "V-MUN", "call_id": None, "margin_pct": 24, "credit_days": 40, "moq_units": 300,
         "promo_funding_pct": 0, "by": "vendor", "ts": _ts(35)},
    ])  # fmt: skip

    def ins(i, v, direction, tag, text, key, ago):
        return {"id": i, "vendor_id": v, "direction": direction, "tag": tag, "text": text, "key": key, "call_id": None, "ts": _ts(ago)}

    st.bulk_put("insights", [
        ins("INS-SEED01", "V-WHI", "shared", "own", "Weekend orders for wet food rose 12% across the category this month.", "SIG-WHI-2", 20),
        ins("INS-SEED02", "V-WHI", "received", "festive", "Planning a Pongal gift pack in January and may need an earlier PO window.", "", 18),
        ins("INS-SEED03", "V-WHI", "received", "launch", "Launching a senior cat food range in February.", "", 18),
        ins("INS-SEED04", "V-MUN", "received", "supply_risk", "Tuna prices are up; they may ask for a price revision next quarter.", "", 30),
    ])  # fmt: skip

    def mem(i, cp, ago, summary, tone, issues=(), prefs=()):
        return {"id": i, "counterparty_id": cp, "call_id": f"CALL-{i[4:]}", "ts": _ts(ago),
                "entry": {"summary": summary, "commitments": [], "terms": {}, "open_issues": list(issues),
                          "preferences": list(prefs), "tone": tone}}  # fmt: skip

    st.bulk_put("memories", [
        mem("MEM-SEED11", "V-WHI", 11, "Anchor call with Whiskerly: Diwali stock sold through, vendor happy with the homepage slot.", "warm, cooperative"),
        mem("MEM-SEED12", "V-WHI", 5, "Harbor call: confirmed PO-2038 timing; Sunil mentioned the new Hosur warehouse.", "friendly", (), ["prefers evening calls"]),
        mem("MEM-SEED13", "BR-02", 13, "Anchor call with Munchkin: tense on credit terms; raised the damaged-carton complaint.", "tense, guarded", ["damaged litter cartons"]),
        mem("MEM-SEED14", "BR-02", 8, "Harbor call: Isha asked for an email recap; payment dispute still open.", "cool, businesslike", ["payment dispute open"], ["email recap after calls"]),
        mem("MEM-SEED15", "WH-01", 3, "Harbor call: Suresh asked for quantity and slot in one message.", "brisk, friendly"),
    ])  # fmt: skip

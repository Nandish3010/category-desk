"""Round 3: language following, never act without understanding, one turn at a time, no jargon, negotiation craft,
Beacon's disputes and approvals, human speech with honesty about being an AI."""

import re

from categorydesk import agents, grounding, live, preload, rules
from categorydesk import vendor_prompts as vp
from categorydesk.session import CallContext, make_ctx
from categorydesk.store import get_store as S
from categorydesk.tools import common
from categorydesk.tools.common import run_tool

VENDOR = ("beacon", "anchor", "harbor")
JARGON = ("memory", "commitment", "evaluation", "lever", "playbook")


def call(who, name, cp="DRV-07", **args):
    return run_tool(make_ctx(who, cp), name, args)


def si(agent, cp_id):
    cp = S().get("counterparties", cp_id)
    return agents.system_instruction(agent, cp, "(nothing yet)", None, preload.build(agent, cp, None, "C1")), cp


# ---------------- 1. language ----------------


def test_vendor_language_code_is_only_an_accent_hint_and_can_be_dropped(monkeypatch):
    for a in VENDOR:  # hi-IN is an accent hint: live checks show the model still follows English, Kannada and Malayalam callers
        assert agents.voice_for(a)[1] == "hi-IN"
    monkeypatch.setenv("VENDOR_LANGUAGE_CODE", "")
    for a in VENDOR:
        assert agents.voice_for(a)[1] is None
        cfg = live.build_config("sys", agents.tool_names(a), *agents.voice_for(a))
        assert cfg.speech_config.language_code is None
    assert agents.voice_for("compass")[1] == "en-IN"
    text, cp = si("harbor", "DRV-07")
    for lang in ("Kannada", "Malayalam", "Tamil", "Telugu", "Marathi", "Bengali", "Gujarati", "English", "Hindi"):
        assert lang in text
    assert "mirror THEIR language" in text and "phir se boliye" in text and "preferred_language hindi" in text
    assert "hindi" in agents.connect_message("harbor", cp, None).lower()  # opening in the preferred language


# ---------------- 2. never act without understanding ----------------


def _live_ctx(agent="harbor", cp="DRV-07", caller=(), agent_turns=()):
    ctx = make_ctx(agent, cp)
    ctx.require_evidence = True
    for t in caller:
        ctx.transcript.append({"role": "caller", "text": t})
    for t in agent_turns:
        ctx.transcript.append({"role": "agent", "text": t})
    return ctx


def test_harbor_cannot_log_cartons_the_caller_never_said():
    ctx = _live_ctx(caller=["ನಾನು ದಾರಿಯಲ್ಲಿ ಇದ್ದೇನೆ ಹೌದು"])  # Kannada the model could not follow (with a yes word, so only the number is unbacked)
    r = run_tool(ctx, "flag_short_shipment", {"po_id": "PO-2041", "qty_actual": 100, "confirmed": True})
    assert r["ok"] is False and r["not_understood"] and "Ask the caller" in r["error"]
    r = run_tool(ctx, "notify_warehouse", {"po_id": "PO-2041", "message": "100 cartons", "confirmed": True})
    assert r["ok"] is True  # no numeric argument to check; the prompt rule covers wording
    ctx2 = _live_ctx(caller=["ನಾನು ದಾರಿಯಲ್ಲಿ ಇದ್ದೇನೆ"])  # no yes at all: nothing is written
    assert run_tool(ctx2, "notify_warehouse", {"po_id": "PO-2041", "message": "x", "confirmed": True})["not_understood"]
    r = run_tool(ctx, "update_dispatch", {"po_id": "PO-2041", "qty_dispatched": 100, "confirmed": True})
    assert r["ok"] is False and r["not_understood"]
    assert S().get("purchase_orders", "PO-2041")["qty_dispatched"] == 100


def test_write_allowed_when_caller_said_it_or_said_yes_after_readback():
    ctx = _live_ctx(caller=["gaadi mein sirf 80 carton hain", "haan, sahi hai"])  # said it, but nobody read it back: refused
    assert run_tool(ctx, "flag_short_shipment", {"po_id": "PO-2041", "qty_actual": 80, "confirmed": True})["not_understood"]
    ctx.transcript[:] = [{"role": "caller", "text": "gaadi mein sirf 80 carton hain"}, {"role": "agent", "text": "80 cartons, sahi?"},
                         {"role": "caller", "text": "haan, sahi hai"}]
    assert run_tool(ctx, "flag_short_shipment", {"po_id": "PO-2041", "qty_actual": 80, "confirmed": True})["approval_required"]
    ctx = _live_ctx(caller=["ok", "ಹೌದು"], agent_turns=["theek hai, 90 cartons aa rahe hain, sahi?"])
    ctx.transcript[:] = [{"role": "agent", "text": "toh 90 cartons aa rahe hain, sahi?"}, {"role": "caller", "text": "ಹೌದು"}]
    assert run_tool(ctx, "flag_short_shipment", {"po_id": "PO-2041", "qty_actual": 90, "confirmed": True})["ok"]
    ctx = _live_ctx(caller=["hmm"], agent_turns=["90 cartons, theek?"])
    ctx.transcript[:] = [{"role": "agent", "text": "90 cartons, theek?"}, {"role": "caller", "text": "mm kya?"}]
    assert run_tool(ctx, "flag_short_shipment", {"po_id": "PO-2041", "qty_actual": 90, "confirmed": True})["not_understood"]
    assert grounding.numbers_in("ek sau bees aur do sau") >= {"1", "200"}


def test_pending_audio_turn_counts_as_caller_words():
    ctx = _live_ctx(agent_turns=["80 cartons, sahi?"])
    ctx.pending["caller"] = "haan gaadi mein 80 carton hain"
    assert run_tool(ctx, "flag_short_shipment", {"po_id": "PO-2041", "qty_actual": 80, "confirmed": True}).get("approval_required")


# ---------------- 3. one turn at a time ----------------


def test_note_taking_tools_are_non_blocking_and_instructions_say_one_question_then_wait():
    decls = {d["name"]: d for d in common.declarations(agents.tool_names("anchor"))}
    for n in ("log_promise", "log_vendor_insight", "share_insight", "log_concession", "end_call"):
        assert decls[n]["behavior"] == "NON_BLOCKING"
    for n in ("record_agreement", "evaluate_offer", "get_dispute"):
        assert "behavior" not in decls[n]
    cfg = live.build_config("sys", agents.tool_names("anchor"), "hi-in-advisor-11", None, start_sensitivity="low")
    assert cfg.realtime_input_config.automatic_activity_detection.start_of_speech_sensitivity.name.endswith("LOW")
    text, _ = si("anchor", "V-WHI")
    assert "ask at most ONE question" in text and "Never talk twice in a row" in text


# ---------------- 4. no jargon ----------------


def test_openings_and_instructions_forbid_internal_jargon():
    for a, cp_id in (("anchor", "V-WHI"), ("beacon", "BR-02"), ("harbor", "DRV-07")):
        text, cp = si(a, cp_id)
        assert "Never say memory, commitment, record, database, tool" in text
        msg = agents.connect_message(a, cp, None).lower()
        for w in JARGON:
            assert w not in msg
        assert "from memory" not in text


# ---------------- 5. negotiation craft ----------------


def test_next_move_opens_at_target_never_takes_first_counter_and_holds_floor():
    c1 = make_ctx("anchor", "V-WHI", "CALL-R1")
    r1 = run_tool(c1, "evaluate_offer", {"vendor": "V-WHI", "margin_pct": 27.5, "credit_days": 30, "moq_units": 300, "promo_funding_pct": 5})
    nm = r1["next_move"]
    assert nm["action"] == "counter" and nm["counter_margin_pct"] == 28 and nm["round"] == 1  # first counter is not accepted
    ctx = make_ctx("anchor", "V-WHI", "CALL-R2")
    run_tool(ctx, "evaluate_offer", {"vendor": "V-WHI", "margin_pct": 26, "credit_days": 30, "moq_units": 300})
    r2 = run_tool(ctx, "evaluate_offer", {"vendor": "V-WHI", "margin_pct": 27.5, "credit_days": 30, "moq_units": 300})
    assert r2["next_move"]["round"] == 2 and r2["next_move"]["action"] == "accept_with_trade"
    low = call("anchor", "evaluate_offer", cp="V-WHI", vendor="V-WHI", margin_pct=24, credit_days=30, moq_units=300)
    assert low["next_move"]["action"] == "decline"
    fast = call("anchor", "evaluate_offer", cp="V-WHI", vendor="V-WHI", margin_pct=27.5, credit_days=21, moq_units=300)
    assert fast["next_move"]["net_margin_equivalent_pct"] == 26.5  # paying 9 days earlier costs one margin point


def test_closing_recap_contains_only_recorded_terms():
    # Only margin and payment days were discussed: MOQ and promo stay as they are and must not appear in the recap with numbers.
    r = call("anchor", "record_agreement", cp="V-WHI", vendor="V-WHI", margin_pct=27.5, credit_days=30, confirmed=True)
    assert r["ok"]
    recap = r["recap"]
    assert "27.5%" in recap and "MOQ" not in recap and "minimum" not in recap and "promo" not in recap and "300" not in recap and "stays as it is" in recap
    recorded = {"27.5", "30"}
    said = set(re.findall(r"\d+(?:\.\d+)?", recap))
    assert said <= recorded
    assert "ONLY the recap" in r["recap_instruction"]
    # a changed MOQ is mentioned, with the recorded number only
    r2 = call("anchor", "record_agreement", cp="V-WHI", vendor="V-WHI", margin_pct=27.5, credit_days=30, moq_units=250, promo_funding_pct=5, confirmed=True)
    assert "250" in r2["recap"] and "5%" not in r2["recap"].replace("27.5%", "")
    assert S().get("terms", "V-WHI")["moq_units"] == 250
    assert "ONLY the recap text" in vp.NEGOTIATION.replace("recap text in", "recap text") or "ONLY the recap text" in vp.NEGOTIATION


def test_negotiation_craft_in_prompts():
    text, _ = si("anchor", "V-WHI")
    for phrase in ("Open at our target", "Never volunteer a concession", "Never accept the caller's first counter", "always get something in return"):
        assert phrase in text
    assert "Never volunteer a concession" in si("beacon", "BR-02")[0]


# ---------------- 6. Beacon: disputes, approvals, meetings ----------------


def test_get_dispute_explains_the_munchkin_dispute():
    r = call("beacon", "get_dispute", cp="BR-02", brand="Munchkin Naturals")
    d = r["open_disputes"][0]
    assert r["ok"] and d["invoice_no"] == "INV-MUN-4471" and int(d["disputed_amount_inr"]) == 18200 and d["owner"] and d["next_step_date"]
    assert "damaged" in d["reason"]
    text, _ = si("beacon", "BR-02")
    assert "INV-MUN-4471" in text and "18200" in text  # preloaded: no lookup needed
    other = call("beacon", "get_dispute", cp="BR-02", brand="Whiskerly Foods")
    assert other["ok"] is False and "another brand" in other["error"]


def test_beacon_cannot_approve_it_files_a_recommendation():
    for k in ("fssai_licence",):
        call("beacon", "mark_doc_received", cp="PAWPURE", application="PawPure", doc=k, confirmed=True)
    r = call("beacon", "set_onboarding_status", cp="PAWPURE", application="PawPure", status="approved", confirmed=True)
    assert r["approval_required"] and "recommend approval to my manager" in r["message"]
    assert S().one("brand_applications", {"id": "APP-PAW"})["status"] == "new"
    ap = S().find("approvals", {"kind": "onboarding_status"})[0]
    assert ap["status"] == "pending"
    assert common.decide_approval_row(ap["id"], "approve")["ok"]  # only the manager's decision applies it
    assert S().one("brand_applications", {"id": "APP-PAW"})["status"] == "approved"


def test_routine_issues_never_escalate_to_a_meeting():
    ctx_text = preload.build("beacon", S().get("counterparties", "BR-02"), None, "C1")
    assert "do not suggest one" in ctx_text and "Routine issues" in ctx_text
    text, _ = si("beacon", "BR-02")
    assert "strategic matters only" in text and "solve it yourself" in text


# ---------------- 7. human speech, honest about being an AI ----------------


def test_human_speech_and_ai_honesty_rule():
    for a, cp_id in (("beacon", "BR-02"), ("anchor", "V-WHI"), ("harbor", "DRV-07")):
        text, _ = si(a, cp_id)
        assert "haan ji" in text and "umm" in text and "self-correction" in text and "saadhe gyaarah" in text
        assert "answer honestly" in text and "AI assistant from Category Desk" in text and "Never claim to be human" in text
        assert "Main Category Desk ki AI assistant hoon" in text
    comp, _ = si("compass", "MGR-01")
    assert "haan ji" not in comp and "saadhe gyaarah" not in comp  # Compass keeps its own voice (the security rules do make it say it is an AI)
    assert "language_code" not in vp.AI_HONESTY


def test_compass_instruction_is_not_affected():
    comp, cp = si("compass", "MGR-01")
    assert "Memory:" in comp and vp.VENDOR_RULES not in comp
    assert "Compass speaks English on EVERY call" in comp and "preferred language hinglish" not in comp and "Speak the caller's language; default Hinglish" not in comp
    assert "greet them in English" in agents.connect_message("compass", cp, None)
    assert CallContext  # imported for typing parity


def test_one_yes_does_not_cover_a_slot_nobody_agreed_to():
    # r1 live finding: the agent offered 11:30, the caller's next turn was noise, later a yes to the short-shipment read-back; the model then also booked 11:30.
    ctx = _live_ctx()
    ctx.transcript[:] = [{"role": "agent", "text": "Nimge 11:30 slot kodona? Sariya?"}, {"role": "caller", "text": "ಗಾ... ಡಿ... [noise]"},
                         {"role": "agent", "text": "80 cartons ke liye short shipment mark karun, theek?"}, {"role": "caller", "text": "ಹೌದು, ಸರಿ."}]
    r = run_tool(ctx, "reschedule_slot", {"po_id": "PO-2041", "slot_id": "SL-1130", "confirmed": True})
    assert r["ok"] is False and r["not_understood"] and "11:30" in r["error"]
    ctx.transcript += [{"role": "agent", "text": "Toh 11:30 ka slot de dun?"}, {"role": "caller", "text": "ಹೌದು"}]
    assert run_tool(ctx, "reschedule_slot", {"po_id": "PO-2041", "slot_id": "SL-1130", "confirmed": True})["ok"]


def test_end_call_only_after_the_caller_closes_and_anchor_cannot_cave():
    ctx = _live_ctx("anchor", "V-WHI", caller=["Are you a real person, or an AI?"])
    assert run_tool(ctx, "end_call", {"summary_hint": "x"})["not_understood"] and not ctx.ended
    ctx.transcript.append({"role": "caller", "text": "Okay, thanks, bye."})
    assert run_tool(ctx, "end_call", {"summary_hint": "x"})["ok"] and ctx.ended
    # live finding: the agent agreed 27% / 21 days (worth 26% to us) in round 3 although next_move said counter at 27%
    ctx = _live_ctx("anchor", "V-WHI", caller=["No, 27 percent and 21 days, take it or leave it.", "Fine, yes, agreed."])
    ctx.call_id = "CALL-HOLD"
    for m, d in ((27.5, 30), (27.5, 21), (27, 21)):
        run_tool(ctx, "evaluate_offer", {"vendor": "V-WHI", "margin_pct": m, "credit_days": d, "moq_units": 300})
    r = run_tool(ctx, "record_agreement", {"vendor": "V-WHI", "margin_pct": 27, "credit_days": 21, "confirmed": True})
    assert r["ok"] is False and r["not_agreed"] and "evaluate_offer" in r["error"]
    assert S().get("terms", "V-WHI")["margin_pct"] == 27  # unchanged seed value
    run_tool(ctx, "evaluate_offer", {"vendor": "V-WHI", "margin_pct": 27.5, "credit_days": 25, "moq_units": 300})
    ctx.transcript.append({"role": "caller", "text": "Okay, 27.5 percent and 25 days, yes, agreed."})
    assert run_tool(ctx, "record_agreement", {"vendor": "V-WHI", "margin_pct": 27.5, "credit_days": 25, "confirmed": True})["ok"]


def test_native_number_words_and_yes_words():
    assert "80" in grounding.numbers_in("ಗಾಡಿಯಲ್ಲಿ ಎಂಬತ್ತು ಕಾರ್ಟನ್ ಮಾತ್ರ ಇವೆ") and "11" in grounding.numbers_in("പതിനൊന്നരയ്ക്ക് മതി")
    for y in ("ಹೌದು, ಸರಿ.", "ശരി", "अवनु हाँ", "Sounds good", "haan ji"):
        assert grounding.has_yes(y), y
    assert not grounding.has_yes("ಗಾ... ಡಿ... [noise]") and not grounding.has_yes("mm kya?")


def test_native_half_hour_words_count_as_the_11_30_slot():
    assert grounding._mentions_time("ಹನ್ನೊಂದೂವರೆ", "11:30")
    assert grounding._mentions_time("സ്ലോട്ട് പതിനൊന്നരയ്ക്ക് മതി", "11:30")
    assert grounding._mentions_time("साढ़े ग्यारह बजे", "11:30")
    assert not grounding._mentions_time("ಹನ್ನೊಂದು ಗಂಟೆ", "11:30")


def test_beacon_application_lookup_accepts_counterparty_id_and_company_name():
    from categorydesk.tools import beacon

    by_id = beacon._app("BR-02")
    assert by_id and by_id["brand"].lower() in S().get("counterparties", "BR-02")["name"].lower()
    assert beacon._app(S().get("counterparties", "BR-02")["name"])["id"] == by_id["id"]


def _pctx(agent="anchor", cp="V-WHI", call_id="CALL-PROM"):
    ctx = make_ctx(agent, cp, call_id)
    ctx.require_evidence = True
    return ctx


def test_promise_must_have_been_said_and_be_within_authority():
    ctx = _pctx()
    ctx.transcript += [{"role": "agent", "text": "Can we do 27.5 percent?"}, {"role": "caller", "text": "No, 27 is my limit. Bye."}]
    r = run_tool(ctx, "log_promise", {"counterparty": "V-WHI", "direction": "ours", "text": "Raise the leadership meeting with the category manager"})
    assert r["ok"] is False and r.get("not_understood")
    r = run_tool(ctx, "log_promise", {"counterparty": "V-WHI", "direction": "theirs", "text": "Share the Pongal pack plan"})
    assert r["ok"] is False  # a seeded old promise, nobody said it on this call
    ctx.transcript.append({"role": "agent", "text": "I will send you the margin sheet tomorrow."})
    r = run_tool(ctx, "log_promise", {"counterparty": "V-WHI", "direction": "ours", "text": "Send the margin sheet tomorrow"})
    assert r["ok"] is False and "goodbye" in r["error"]  # first said after the caller's bye: not loggable without a fresh yes
    ctx.transcript.append({"role": "caller", "text": "Yes, okay, send it."})
    r = run_tool(ctx, "log_promise", {"counterparty": "V-WHI", "direction": "ours", "text": "Send the margin sheet tomorrow"})
    assert r["ok"] is True


def test_close_without_agreement_says_check_with_manager_from_python_state():
    ctx = _pctx(call_id="CALL-CLOSE")
    ctx.transcript.append({"role": "caller", "text": "Okay, thanks, bye."})
    r = run_tool(ctx, "end_call", {"summary_hint": "x"})
    assert r["ok"] and "check with my manager and call you back today" in r["close_instruction"]
    ctx2 = _pctx(call_id="CALL-CLOSE2")
    ctx2.agreement_recorded = True
    ctx2.transcript.append({"role": "caller", "text": "Thanks, bye."})
    assert "close_instruction" not in run_tool(ctx2, "end_call", {"summary_hint": "x"})


def test_near_miss_agreement_returns_concrete_alternatives():
    from categorydesk.tools import anchor

    ctx = _pctx(call_id="CALL-NEAR")
    for m, d in ((27.5, 30), (27.0, 21), (27.5, 25)):
        anchor.evaluate_offer(ctx, vendor="V-WHI", margin_pct=m, credit_days=d, moq_units=300)
    ctx.transcript += [{"role": "agent", "text": "27.5 percent and 25 days, right?"}, {"role": "caller", "text": "Yes, 27.5 percent and 25 days, agreed."}]
    r = run_tool(ctx, "record_agreement", {"vendor": "V-WHI", "margin_pct": 27.5, "credit_days": 25, "confirmed": True})
    assert r["ok"] is False and r["not_agreed"]
    a, b = r["propose_instead"]["a"], r["propose_instead"]["b"]
    assert a["credit_days"] == 25 and a["margin_pct"] > 27.5
    assert b["margin_pct"] == 27.5 and 25 < b["credit_days"] <= 30
    assert "spoke too soon" in r["error"]  # the instruction forbids the phrase
    assert not ctx.agreement_recorded


def test_beacon_cannot_recommend_approval_before_caller_confirms_documents():
    ctx = _pctx("beacon", "BR-02", "CALL-BEA")
    ctx.transcript.append({"role": "caller", "text": "Hello, Isha here. Go ahead."})
    r = run_tool(ctx, "set_onboarding_status", {"application": "Munchkin Naturals", "status": "approved", "confirmed": True})
    assert r["ok"] is False and r.get("not_understood")
    ctx.transcript += [{"role": "agent", "text": "Are all your documents in?"}, {"role": "caller", "text": "Yes, all our documents are in."}]
    r = run_tool(ctx, "set_onboarding_status", {"application": "Munchkin Naturals", "status": "approved", "confirmed": True})
    assert r.get("approval_required") is True


# ---------------- vendor scorecard (metric math, tools, prompts) ----------------


def _seed_hist(rows):
    st = S()
    st.bulk_put("po_history", rows)


def _row(po, sku, ordered, got, promised, received, grn, vendor="V-TST"):
    return {"id": f"{po}-{sku}", "po_id": po, "vendor_id": vendor, "sku": sku, "ordered_qty": ordered, "received_qty": got, "order_date": promised,
            "promised_date": promised, "received_date": received, "grn_date": grn, "short_reason": ""}


def test_scorecard_metric_math():
    from datetime import date, timedelta

    from categorydesk import performance

    st = S()
    st.put("vendors", {"id": "V-TST", "name": "Testco", "category": "x"})
    d = date.today()

    def iso(n):
        return (d - timedelta(days=n)).isoformat()

    rows = [
        _row("P1", "A", 100, 100, iso(60), iso(60), iso(59)),  # OTIF
        _row("P2", "A", 100, 90, iso(50), iso(50), iso(50)),  # on time, short 90 percent: not in full
        _row("P3", "A", 50, 50, iso(40), iso(38), iso(36)), _row("P3", "B", 50, 50, iso(40), iso(38), iso(36)),  # 2 days late, full
        _row("P4", "B", 100, 100, iso(10), iso(10), iso(9)),  # recent OTIF
        _row("P5", "B", 100, 70, iso(5), iso(5), iso(5)),  # recent short
    ]
    _seed_hist(rows)
    sc = performance.vendor_scorecard("V-TST")
    o = sc["overall"]
    assert o["pos"] == 5 and o["short_shipments"] == 2
    assert o["fill_rate_pct"] == round(100 * 460 / 500, 1)  # 100+90+100+100+70 of 500 ordered
    assert o["otif_pct"] == 40.0  # P1 and P4 only
    assert o["on_time_pct"] == 80.0 and o["avg_delay_days"] == 2.0
    assert sc["last_4_weeks"]["pos"] == 2 and sc["last_4_weeks"]["otif_pct"] == 50.0
    assert sc["before_that"]["otif_pct"] == round(100 / 3, 1)
    assert sc["worst_skus"][0]["sku"] == "B" and sc["worst_skus"][0]["units_short"] == 30
    assert sc["meets_targets"] == {"fill_rate": False, "otif": False}


def test_seeded_vendors_tell_the_intended_story():
    from categorydesk import performance

    whi, paw, mun = (performance.vendor_scorecard(v) for v in ("V-WHI", "V-PAW", "V-MUN"))
    assert whi["meets_targets"]["otif"] and whi["meets_targets"]["fill_rate"] and not whi["chronic"]
    assert paw["trend"]["direction"] == "worse" and paw["last_4_weeks"]["otif_pct"] < performance.targets()["otif_pct"] and not paw["chronic"]
    assert paw["worst_skus"][0]["sku"].endswith("1 kg")
    assert mun["chronic"] and mun["overall"]["fill_rate_pct"] < 95
    assert [o["po_id"] for o in paw["open_pos_at_risk"]] == ["PO-2041"]
    assert 10 <= whi["overall"]["pos"] <= 20 and mun["overall"]["pos"] >= 10


def test_scorecard_tool_and_prompts(monkeypatch):
    ctx = make_ctx("harbor", "DRV-07")
    r = run_tool(ctx, "get_vendor_scorecard", {"vendor": "PawPure"})
    assert r["ok"] and r["vendor_id"] == "V-PAW" and r["last_4_weeks"]["pos"] >= 5
    for a in ("harbor", "anchor", "compass"):
        assert "get_vendor_scorecard" in agents.tool_names(a)
    text = preload.build("harbor", S().get("counterparties", "PAWPURE"), None)
    assert "on time and in full" in text and "Our targets" in text and "OTIF" not in text
    drv = preload.build("harbor", S().get("counterparties", "DRV-07"), None)
    assert "Delivery performance" not in drv  # never with a driver
    si = agents.system_instruction("harbor", S().get("counterparties", "PAWPURE"), "", None, text)
    assert "Vendor performance" in si
    assert "Vendor performance (" not in agents.system_instruction("harbor", S().get("counterparties", "DRV-07"), "", None, drv)
    rev = agents.system_instruction("compass", S().get("counterparties", "BR-02"), "", None, preload.build("compass", S().get("counterparties", "BR-02"), None))
    assert "vendor performance review" in rev and "chronic" in rev
    mgr = agents.system_instruction("compass", S().get("counterparties", "MGR-01"), "", None, "")
    assert "vendor performance review" not in mgr  # manager calls unchanged


def test_their_promise_needs_the_callers_own_words_and_anchor_must_close_with_manager_line():
    ctx = _pctx("harbor", "PAWPURE", "CALL-THEIRS")
    ctx.transcript += [{"role": "agent", "text": "Please do not forget to send the artwork."}, {"role": "caller", "text": "Okay."}]
    r = run_tool(ctx, "log_promise", {"counterparty": "PAWPURE", "direction": "theirs", "text": "Send artwork for the new pack"})
    assert r["ok"] is False  # only the agent said it
    ctx.transcript.append({"role": "caller", "text": "I will make sure the 1 kg packs go out in full from Monday."})
    assert run_tool(ctx, "log_promise", {"counterparty": "PAWPURE", "direction": "theirs", "text": "1 kg packs go out in full from Monday"})["ok"]
    a = _pctx("anchor", "V-WHI", "CALL-NOAGREE")
    run_tool(a, "evaluate_offer", {"vendor": "V-WHI", "margin_pct": 27.0, "credit_days": 30, "moq_units": 300})
    a.transcript += [{"role": "agent", "text": "Can you do 27.5?"}, {"role": "caller", "text": "No. Okay, thanks, bye."}]
    assert run_tool(a, "end_call", {})["ok"] is False
    a.transcript.append({"role": "agent", "text": "Let me check with my manager and call you back today."})
    assert run_tool(a, "end_call", {})["ok"] is True


def _beacon_ctx(call_id):
    ctx = _pctx("beacon", "PAWPURE", call_id)
    ctx.transcript += [{"role": "agent", "text": "Are all the mandatory documents in?"},
                       {"role": "caller", "text": "Yes, all documents are submitted. Thanks, bye."}]
    return ctx


def test_beacon_end_call_blocked_until_recommendation_is_filed():
    ctx = _beacon_ctx("CALL-BCN1")
    for d in rules.mandatory_docs(S().one("brand_applications", {"id": "APP-PAW"})["category"]):
        call("beacon", "mark_doc_received", cp="PAWPURE", application="PawPure", doc=d, confirmed=True)
    r = run_tool(ctx, "end_call", {})
    assert r["ok"] is False and "set_onboarding_status" in r["error"] and not ctx.ended
    ctx.transcript += [{"role": "agent", "text": "Shall I recommend approval to my manager?"}, {"role": "caller", "text": "Yes please. Bye."}]
    f = run_tool(ctx, "set_onboarding_status", {"application": "PawPure", "status": "approved", "confirmed": True})
    assert f.get("approval_required")
    assert run_tool(ctx, "end_call", {})["ok"] is True and ctx.ended


def test_beacon_end_call_allowed_when_documents_still_missing():
    ctx = _beacon_ctx("CALL-BCN2")
    assert S().one("brand_applications", {"id": "APP-PAW"})["status"] == "new"
    ctx.transcript.append({"role": "agent", "text": "I will recommend approval to my manager once the licence arrives."})
    assert run_tool(ctx, "end_call", {})["ok"] is True and ctx.ended

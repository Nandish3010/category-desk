"""Relationship building, insight exchange, leadership meetings, Harbor preload, short-shipment path, voices.
Every test runs on both store backends (see conftest)."""

import time

from fastapi.testclient import TestClient

from categorydesk import agents, live, preload, rules
from categorydesk import relationships as rel
from categorydesk.main import app
from categorydesk.session import make_ctx
from categorydesk.store import get_store as S
from categorydesk.tools import common
from categorydesk.tools.common import run_tool


def call(who, name, cp="DRV-07", **args):
    return run_tool(make_ctx(who, cp), name, args)


def drain_until(ws, kind):
    seen = []
    while True:
        m = ws.receive_json()
        seen.append(m)
        if m["type"] == kind and (kind != "transcript" or m["final"]):
            return seen


def say(ws, text):
    ws.send_json({"type": "text", "text": text})


# ---------------- health score ----------------


def test_health_scores_differ_and_are_explainable():
    scores = {c: rel.health(c) for c in ("V-WHI", "WH-01", "DRV-07", "PAWPURE", "BR-02")}
    s = {c: h["score"] for c, h in scores.items()}
    # DRV-07 and PAWPURE are both V-PAW: their delivery drivers are the same vendor scorecard numbers, so they sit close together
    assert s["V-WHI"] > s["WH-01"] >= s["DRV-07"] and s["DRV-07"] > s["BR-02"] and s["PAWPURE"] > s["BR-02"] and abs(s["PAWPURE"] - s["DRV-07"]) <= 5
    assert s["V-WHI"] >= 75 and s["BR-02"] < 50
    assert scores["V-WHI"]["band"] == "strong" and scores["BR-02"]["band"] == "at risk"
    for h in scores.values():
        assert abs(sum(d["weight"] for d in h["drivers"]) - 100) < 0.5
        assert abs(sum(d["points"] for d in h["drivers"]) - h["score"]) < 1.5  # drivers add up to the score
    keys = {d["key"] for d in scores["BR-02"]["drivers"]}
    assert keys == {"on_time_dispatch", "fill_rate", "grn_delay", "payment_disputes", "promises_kept", "sentiment_trend"}
    assert scores["BR-02"]["drivers"][0]["key"] in ("payment_disputes", "on_time_dispatch")  # weakest drivers first (both score 0)
    assert {d["key"] for d in scores["WH-01"]["drivers"]} == {"grn_delay", "promises_kept", "sentiment_trend"}  # no data, no driver


def test_health_moves_with_promises():
    before = rel.health("PAWPURE")
    r = call("beacon", "mark_promise", cp="PAWPURE", promise_id="PRM-SEED01", status="broken")
    assert r["ok"]
    after = rel.health("PAWPURE")
    kept = next(d for d in after["drivers"] if d["key"] == "promises_kept")
    assert after["score"] < before["score"] and kept["value"] == 50  # 2 kept of 4 judged
    assert not call("beacon", "mark_promise", promise_id="PRM-SEED01", status="maybe")["ok"]


def test_overdue_open_promise_counts_as_not_kept():
    h = rel.health("BR-02")
    kept = next(d for d in h["drivers"] if d["key"] == "promises_kept")
    assert kept["value"] == 40  # 2 kept of 5 judged; the open one is overdue so it counts against them


def test_call_sentiment_is_logged_and_feeds_the_score():
    from categorydesk import memory

    ctx = make_ctx("anchor", "BR-02", "CALL-T1")
    entry = {"summary": "x", "commitments": [], "terms": {}, "open_issues": [], "preferences": [], "tone": "tense, irritated"}
    memory._log_sentiment(ctx, "BR-02", entry)
    rows = S().find("rel_events", {"counterparty_id": "BR-02", "kind": "sentiment"}, order_by="ts")
    assert len(rows) == 7 and rows[-1]["data"]["score"] < 0


# ---------------- insights and the no_competitor_data rule ----------------


def test_rule_blocks_competitor_scope_and_names():
    assert rules.check_no_competitor_data("own", "your search is up")["ok"]
    assert rules.check_no_competitor_data("category", "category search is up")["ok"]
    bad = rules.check_no_competitor_data("competitor", "x")
    assert not bad["ok"] and bad["rule"] == "relationship.no_competitor_data"
    assert not rules.check_no_competitor_data("own", "ahead of Munchkin Naturals", ["Munchkin Naturals"])["ok"]


def test_pick_insight_never_returns_unsafe_signals():
    seen = []
    for _ in range(10):
        p = rel.pick_insight("V-PAW", exclude_keys=set(seen))
        if not p:
            break
        assert p["scope"] in ("own", "category")
        assert "Whiskerly" not in p["text"] and "Munchkin" not in p["text"]
        seen.append(p["key"])
    assert "SIG-PAW-X1" not in seen and "SIG-PAW-X2" not in seen
    assert {"SIG-PAW-1", "SIG-PAW-2", "SIG-PAW-3"} <= set(seen)
    # category averages need enough peers to stay anonymous
    assert rel.category_averages() is not None
    for cid in ("BR-02", "V-WHI"):
        for e in S().find("rel_events", {"counterparty_id": cid, "kind": "delivery"}):
            S().delete("rel_events", e["id"])
    assert rel.category_averages() is None


def test_share_insight_logs_and_does_not_repeat():
    ctx = make_ctx("anchor", "PAWPURE", "CALL-I1")
    texts = []
    for _ in range(4):
        r = run_tool(ctx, "share_insight", {"vendor": "V-PAW"})
        assert r["ok"]
        if r["insight"]:
            texts.append(r["insight"])
    assert len(texts) == len(set(texts)) == 4  # three safe signals plus one computed (fill rate vs category), then nothing new
    assert not any("Whiskerly" in t or "Munchkin" in t for t in texts)
    shared = S().find("insights", {"vendor_id": "V-PAW", "direction": "shared"})
    assert len(shared) == 4 and all(i["call_id"] == "CALL-I1" for i in shared)


def test_no_competitor_data_enforced_on_a_vendor_call():
    ctx = make_ctx("anchor", "PAWPURE", "CALL-X")  # talking to PawPure's contact
    for name, args in (("share_insight", {"vendor": "V-WHI"}), ("relationship_readiness", {"vendor": "V-MUN"}),
                       ("meeting_brief", {"vendor": "V-WHI"}), ("get_vendor_terms", {"vendor": "V-WHI"}),
                       ("get_trade_levers", {"vendor": "V-MUN", "margin_pct": 24})):  # fmt: skip
        r = run_tool(ctx, name, args)
        assert r["ok"] is False and ("another brand" in r["error"] or (name == "meeting_brief" and r.get("access_denied"))), name
    assert run_tool(ctx, "get_vendor_terms", {"vendor": "V-PAW"})["ok"]
    assert not S().find("insights", {"vendor_id": "V-WHI", "direction": "shared", "call_id": "CALL-X"})


def test_preload_picks_one_insight_and_asks_one_back():
    cp = S().get("counterparties", "PAWPURE")
    text = preload.build("beacon", cp, None, "CALL-P1")
    assert "Insight to share this call" in text and "grain-free" in text.lower()
    assert "ask them for one insight back" in text and "Whiskerly" not in text and "22% margin" not in text
    assert "share_insight" in text  # recorded as shared when the agent actually shares it, not at preload
    assert not S().find("insights", {"vendor_id": "V-PAW", "direction": "shared", "call_id": "CALL-P1"})
    ctx = make_ctx("beacon", "PAWPURE", "CALL-P1")
    assert run_tool(ctx, "share_insight", {"vendor": "V-PAW"})["ok"]
    again = preload.build("beacon", cp, None, "CALL-P2")
    marker = "at a natural moment): "
    assert text.split(marker)[1][:40] != again.split(marker)[1][:40]


def test_log_vendor_insight_and_ask_back_rotates():
    before = rel.ask_back_tag("V-WHI")
    assert before in rel.TAGS
    r = call("anchor", "log_vendor_insight", cp="V-WHI", vendor="V-WHI", tag=before, text="Raw cotton... no, tuna price is stable")
    assert r["ok"]
    assert rel.ask_back_tag("V-WHI") != before
    assert not call("anchor", "log_vendor_insight", vendor="V-WHI", tag="gossip", text="x")["ok"]
    assert any(i["tag"] == before for i in S().find("insights", {"vendor_id": "V-WHI", "direction": "received"}))


# ---------------- readiness, meeting, brief ----------------


def test_readiness_verdicts():
    assert rel.readiness("V-WHI")["verdict"] == "ready"
    assert rel.readiness("V-MUN")["verdict"] == "needs_attention"
    r = rel.readiness("V-PAW")
    assert r["verdict"] == "not_yet" and not r["propose_meeting"]
    assert call("anchor", "relationship_readiness", cp="V-WHI", vendor="V-WHI")["propose_meeting"] is True


def test_propose_meeting_needs_confirmation_and_is_undoable():
    args = {"vendor": "V-WHI", "purpose": "annual plan", "slot": "Tuesday 16 Dec, 4 pm"}
    r = call("anchor", "propose_leadership_meeting", cp="V-WHI", **args)
    assert r["ok"] is False and "read back and get a yes first" in r["error"]
    assert not S().find("meetings") and not [t for t in S().find("tasks") if "leadership meeting" in t["goal"]]
    r = call("anchor", "propose_leadership_meeting", cp="V-WHI", confirmed=True, **args)
    assert r["ok"] and S().get("meetings", r["meeting_id"])["status"] == "scheduled"
    assert any("leadership meeting with Whiskerly" in t["goal"] for t in S().find("tasks"))
    again = call("anchor", "propose_leadership_meeting", cp="V-WHI", confirmed=True, **args)
    assert again["ok"] is False and "already planned" in again["error"]
    assert rel.readiness("V-WHI")["propose_meeting"] is False
    ev = S().one("events", {"type": "write"}, order_by="id", desc=True)
    assert common.undo_event(ev["id"])["ok"] and not S().find("meetings")


def test_meeting_brief_numbers_and_text():
    facts = rel.brief_facts("V-WHI")
    assert len(facts["impress_numbers"]) == 3 and any("%" in n for n in facts["impress_numbers"])
    assert facts["health"]["score"] >= 75 and facts["insights_received"] and facts["their_asks"]
    assert "PawPure" not in str(facts) and "Munchkin" not in str(facts)  # nothing about other brands leaks into a brief
    r = call("compass", "meeting_brief", cp="MGR-01", vendor="V-WHI")
    assert r["ok"] and len(r["how_to_impress"]["three_numbers"]) == 3 and r["how_to_impress"]["pitfalls"]
    m = call("anchor", "propose_leadership_meeting", cp="V-WHI", vendor="V-WHI", purpose="plan", slot="Fri 5 pm", confirmed=True)
    out = rel.get_brief("V-WHI")
    assert out["meeting"]["id"] == m["meeting_id"] and out["brief"]["how_to_impress"]
    assert S().get("meetings", m["meeting_id"])["brief"]["headline"]  # cached on the meeting row


def test_win_win_levers_and_concession_log():
    r = call("anchor", "get_trade_levers", cp="DRV-07", vendor="V-PAW", margin_pct=24)
    assert r["ok"] and r["gap_pts"] == 4 and [p["lever"] for p in r["package"]][0] == "faster_payment"
    assert r["covers_pts"] == 3.5 and "burn the relationship" in r["guidance"]
    assert call("anchor", "get_trade_levers", vendor="V-PAW", margin_pct=29)["package"] == []
    c = call("anchor", "log_concession", vendor="V-PAW", direction="given", what="homepage slot for one week")
    assert c["ok"]
    assert S().get("rel_events", c["concession_id"])["data"]["what"].startswith("homepage")
    assert rel.profile("PAWPURE")["concessions"][-1]["direction"] == "given"
    assert not call("anchor", "log_concession", vendor="V-PAW", direction="stolen", what="x")["ok"]


def test_log_promise_both_ways():
    a = call("harbor", "log_promise", cp="DRV-07", counterparty="DRV-07", direction="theirs", text="Reach by 11:30", due="2026-12-12")
    b = call("harbor", "log_promise", counterparty="DRV-07", direction="ours", text="Keep the 11:30 slot")
    assert a["ok"] and b["ok"] and not call("harbor", "log_promise", counterparty="DRV-07", direction="mine", text="x")["ok"]
    p = rel.profile("DRV-07")
    assert [x["text"] for x in p["promises_open"]["theirs"]] == ["Reach by 11:30"]
    assert [x["text"] for x in p["promises_open"]["ours"]] == ["Keep the 11:30 slot"]
    assert "WE promised" in rel.summary_text("DRV-07")


# ---------------- Harbor: PO preload and short shipment ----------------


def test_harbor_preload_knows_the_drivers_po():
    cp = S().get("counterparties", "DRV-07")
    ctx_text = preload.build("harbor", cp, None, "CALL-H1")
    assert "PO PO-2041" in ctx_text and "Grain-free chicken treats 200g" in ctx_text and "100 cartons ordered" in ctx_text
    assert "10:00-10:30" in ctx_text and "11:30 (id SL-1130)" in ctx_text and "14:00 (id SL-1400)" in ctx_text
    assert "NEVER ask for the PO number" in ctx_text and "flag_short_shipment" in ctx_text
    assert "ke baad" in ctx_text and "never say it is not" in ctx_text
    si = agents.system_instruction("harbor", cp, "mem", None, ctx_text)
    assert "PO-2041" in si and "Hindi" in si or "Hinglish" in si
    assert "NEVER ask for the PO number" in si and "Relationship with Ramesh (driver)" in si
    msg = agents.connect_message("harbor", cp, None)
    assert "never ask for anything you already know" in msg


def test_harbor_preload_for_vendor_warehouse_and_task():
    vendor = S().get("counterparties", "PAWPURE")
    assert "PO PO-2041" in preload.build("harbor", vendor, None, "C1")
    wh = S().get("counterparties", "WH-01")
    assert "PO PO-20" in preload.build("harbor", wh, None, "C2")
    other = S().get("counterparties", "V-WHI")
    t = preload.build("harbor", other, {"goal": "Chase PO-2039 arrival"}, "C3")
    assert "PO PO-2039" in t and "Wet cat food pouches" in t
    S().update("purchase_orders", "PO-2041", {"status": "grn_done"})
    assert preload.active_po(S().get("counterparties", "DRV-07")) is None
    assert "No open purchase order" in preload.po_context(S().get("counterparties", "DRV-07"))


def test_short_shipment_must_use_flag_short_shipment():
    r = call("harbor", "update_dispatch", po_id="PO-2041", qty_dispatched=80, confirmed=True)
    assert r["ok"] is False and r["use_tool"] == "flag_short_shipment" and "short shipment" in r["error"]
    assert S().get("purchase_orders", "PO-2041")["qty_dispatched"] == 100 and not S().find("approvals")
    r = call("harbor", "flag_short_shipment", po_id="PO-2041", qty_actual=80, confirmed=True)
    assert r["approval_required"] and r["short_pct"] == 20
    assert len(S().find("approvals", {"kind": "short_shipment"})) == 1
    assert call("harbor", "update_dispatch", po_id="PO-2041", qty_dispatched=100, vehicle_no="KA-01-XX-1", confirmed=True)["ok"]
    decls = {d["name"]: d["description"] for d in common.declarations(["update_dispatch", "flag_short_shipment"])}
    assert "NEVER use this when the cartons on the truck are fewer than ordered" in decls["update_dispatch"]
    assert "fewer cartons than ordered" in decls["flag_short_shipment"]


# ---------------- voices, config, latency clock ----------------


def test_voices_distinct_and_passed_to_live_config():
    v = {a: agents.voice_for(a) for a in ("beacon", "anchor", "harbor", "compass")}
    assert len({v[a][0] for a in v}) == 4  # four different voices
    assert all(v[a][1] == "hi-IN" for a in ("beacon", "anchor", "harbor")) and v["compass"][1] == "en-IN"
    cfg = live.build_config("sys", agents.tool_names("harbor"), *v["harbor"])
    assert cfg.speech_config.language_code == "hi-IN"
    assert cfg.speech_config.voice_config.prebuilt_voice_config.voice_name == v["harbor"][0]
    assert cfg.realtime_input_config.automatic_activity_detection.silence_duration_ms == live.SILENCE_MS
    names = {d.name for d in cfg.tools[0].function_declarations}
    assert {"share_insight", "log_vendor_insight", "propose_leadership_meeting", "log_promise"} <= names
    assert "Indian procurement executive" in agents.system_instruction("anchor", {"name": "x"}, "", None)
    assert "neutral accent" in agents.system_instruction("compass", {"name": "x"}, "", None)
    assert "Indian procurement" not in agents.system_instruction("compass", {"name": "x"}, "", None)
    assert {"meeting_brief", "relationship_readiness"} <= set(agents.tool_names("compass"))


def test_latency_clock_ignores_noise():
    lat = live._Latency()
    lat.mic_frame()
    t0 = lat.t_first
    lat.activity_end(2.0)  # server VAD: speech ended at stream second 2.0 - SILENCE_MS
    assert abs(lat.end_wall - min(time.monotonic(), t0 + 2.0 - live.SILENCE_MS / 1000)) < 0.01
    assert lat.first_audio() is not None and lat.first_audio() is None  # one reading per turn
    lat.typed_turn()
    assert 0 <= lat.first_audio() < 100


# ---------------- end to end in mock mode ----------------


def test_mock_anchor_call_exercises_relationship_tools():
    with TestClient(app) as c, c.websocket_connect("/ws/call") as ws:
        ws.send_json({"type": "start", "agent": "anchor", "counterparty_id": "V-WHI"})
        ws.receive_json()
        first = drain_until(ws, "transcript")[-1]["text"]
        assert "Sunil ji" in first and "Ek baat share karun" in first  # warm open + preloaded insight
        say(ws, "hamare liye Pongal ka naya pack aa raha hai, festive plan hai")
        msgs = drain_until(ws, "transcript")
        assert any(m["type"] == "tool" and m["name"] == "log_vendor_insight" for m in msgs)
        say(ws, "mera offer 26% margin, 5% promo, 30 din credit")
        msgs = drain_until(ws, "transcript")
        assert any(m["type"] == "tool" and m["name"] == "get_trade_levers" for m in msgs)
        say(ws, "haan record karo")
        msgs = drain_until(ws, "transcript")
        msgs += drain_until(ws, "transcript")  # the terms reply, then the meeting offer
        names = [m["name"] for m in msgs if m["type"] == "tool"]
        assert "record_agreement" in names and "relationship_readiness" in names and "log_concession" in names
        assert "leadership" not in msgs[-1]["text"] and "meeting" in msgs[-1]["text"]
        say(ws, "Tuesday 4 baje")
        assert "pakki karun" in drain_until(ws, "transcript")[-1]["text"]
        say(ws, "haan")
        msgs = drain_until(ws, "transcript")
        assert any(m["type"] == "tool" and m["name"] == "propose_leadership_meeting" and m["result"]["ok"] for m in msgs)
        say(ws, "ok bye")
        msgs = drain_until(ws, "call_ended")
        assert "log_promise" in [m["name"] for m in msgs if m["type"] == "tool"]
        assert any("dohra dun" in m["text"] for m in msgs if m["type"] == "transcript")
    assert S().find("meetings", {"vendor_id": "V-WHI"})
    got = S().find("insights", {"vendor_id": "V-WHI", "direction": "received"})
    assert any(i["tag"] == "festive" for i in got) and len(S().find("promises", {"counterparty_id": "V-WHI", "call_id": None})) >= 3
    assert {e["data"]["direction"] for e in S().find("rel_events", {"counterparty_id": "V-WHI", "kind": "concession"})} == {"given", "received"}


def test_rest_relationship_card_and_brief():
    with TestClient(app) as c:
        cards = c.get("/api/relationships").json()
        assert {x["counterparty"]["id"] for x in cards} == {"PAWPURE", "BR-02", "V-WHI", "DRV-07", "WH-01"}
        br = next(x for x in cards if x["counterparty"]["id"] == "BR-02")
        assert br["health"]["score"] < 50 and br["promises_open"]["ours"] and len(br["interactions"]) == 2
        assert c.get("/api/relationships/NOPE").status_code == 404
        m = call("anchor", "propose_leadership_meeting", cp="V-WHI", vendor="V-WHI", purpose="plan", slot="Fri 5 pm", confirmed=True)
        card = c.get("/api/relationships/V-WHI").json()
        assert card["next_meeting"]["id"] == m["meeting_id"]
        b = c.get(f"/api/meetings/{m['meeting_id']}/brief").json()
        assert len(b["brief"]["how_to_impress"]["three_numbers"]) == 3 and b["facts"]["health"]["score"] >= 75
        assert c.get("/api/meetings/NOPE/brief").status_code == 404


# ---------------- leadership meetings both ways: manager asks Compass, presentation prep ----------------


def _next_week_start():
    from datetime import date, timedelta

    t = date.today()
    return t + timedelta(days=7 - t.weekday())


def test_suggest_slots_respect_contact_and_hint():
    from datetime import date

    r = call("compass", "suggest_meeting_slots", cp="MGR-01", vendor="V-WHI", when="next week")
    assert r["ok"] and r["readiness"] == "ready" and r["vendor_agent"] == "anchor" and len(r["slots"]) == 3
    days = [date.fromisoformat(s["date"]) for s in r["slots"]]
    assert all(_next_week_start() <= d and d.weekday() < 5 for d in days) and days == sorted(days)
    assert all(s["time"] == "17:00" and s["label"].endswith("5 pm") for s in r["slots"])  # "Evenings after 5 pm"
    p = call("compass", "suggest_meeting_slots", cp="MGR-01", vendor="PawPure", when="next week")
    assert p["readiness"] == "not_yet" and p["vendor_agent"] == "beacon"  # still being onboarded
    assert all(date.fromisoformat(s["date"]).weekday() != 0 for s in p["slots"])  # "avoid Monday mornings"
    assert not call("compass", "suggest_meeting_slots", cp="MGR-01", vendor="Nobody")["ok"]


def test_manager_requests_meeting_and_vendor_agent_gets_a_task():
    slots = "Tuesday 16 Dec, 5 pm; Wednesday 17 Dec, 5 pm"
    args = {"vendor": "V-WHI", "purpose": "annual plan", "slots": slots}
    r = call("compass", "request_leadership_meeting", cp="MGR-01", **args)
    assert r["ok"] is False and "read back and get a yes first" in r["error"]
    assert not S().find("meetings") and not [t for t in S().find("tasks") if "Agree a time" in t["goal"]]
    r = call("compass", "request_leadership_meeting", cp="MGR-01", confirmed=True, **args)
    assert r["ok"] and r["vendor_agent"] == "anchor" and r["alternatives"] == ["Wednesday 17 Dec, 5 pm"]
    m = S().get("meetings", r["meeting_id"])
    assert m["status"] == "proposed" and m["slot"] == "Tuesday 16 Dec, 5 pm"
    t = S().get("tasks", r["task_id"])
    assert t["agent"] == "anchor" and t["counterparty_id"] == "V-WHI" and t["status"] == "open"
    assert "Wednesday 17 Dec, 5 pm" in t["goal"] and "propose_leadership_meeting" in t["goal"]
    assert "Do not propose another" in rel.summary_text("V-WHI")  # the vendor agents will not propose a second meeting
    assert rel.readiness("V-WHI")["propose_meeting"] is False
    again = call("compass", "request_leadership_meeting", cp="MGR-01", confirmed=True, **args)
    assert again["ok"] is False and "already planned" in again["error"]
    assert call("compass", "request_leadership_meeting", cp="MGR-01", confirmed=True, vendor="PawPure", purpose="x", slots="Fri 5 pm")["vendor_agent"] == "beacon"
    ev = S().one("events", {"type": "write"}, order_by="id", desc=True)
    assert common.undo_event(ev["id"])["ok"]
    assert len(S().find("meetings")) == 1


def test_vendor_agent_agrees_the_time_for_a_requested_meeting():
    r = call("compass", "request_leadership_meeting", cp="MGR-01", vendor="V-WHI", purpose="annual plan", slots="Tuesday 16 Dec, 5 pm", confirmed=True)
    a = call("anchor", "propose_leadership_meeting", cp="V-WHI", vendor="V-WHI", purpose="annual plan", slot="Thursday 18 Dec, 6 pm", confirmed=True)
    assert a["ok"] and a["meeting_id"] == r["meeting_id"] and a["agreed_requested_meeting"]  # same meeting, not a second one
    m = S().get("meetings", r["meeting_id"])
    assert m["status"] == "scheduled" and m["slot"] == "Thursday 18 Dec, 6 pm" and len(S().find("meetings")) == 1
    assert any("Prepare for leadership meeting" in t["goal"] and "Thursday 18 Dec" in t["goal"] for t in S().find("tasks"))
    ev = S().one("events", {"type": "write"}, order_by="id", desc=True)
    assert common.undo_event(ev["id"])["ok"]
    m = S().get("meetings", r["meeting_id"])
    assert m["status"] == "proposed" and m["slot"] == "Tuesday 16 Dec, 5 pm"  # back to waiting for the vendor
    assert call("anchor", "propose_leadership_meeting", cp="V-WHI", vendor="V-WHI", purpose="p", slot="x", confirmed=False)["ok"] is False


def test_mock_calls_both_directions():
    """Manager -> Compass -> task -> Anchor -> vendor agrees -> meeting scheduled, all through mock calls."""
    with TestClient(app) as c:
        with c.websocket_connect("/ws/call") as ws:
            ws.send_json({"type": "start", "agent": "compass", "counterparty_id": "MGR-01"})
            ws.receive_json()
            drain_until(ws, "transcript")
            say(ws, "Please set up a meeting with Whiskerly Foods founder next week")
            msgs = drain_until(ws, "transcript")
            assert any(m["type"] == "tool" and m["name"] == "suggest_meeting_slots" for m in msgs)
            assert "ready for a step up" in msgs[-1]["text"] and "5 pm" in msgs[-1]["text"]
            say(ws, "the first one")
            assert "Shall I set it up" in drain_until(ws, "transcript")[-1]["text"]
            say(ws, "yes please")
            msgs = drain_until(ws, "transcript")
            req = next(m for m in msgs if m["type"] == "tool" and m["name"] == "request_leadership_meeting")
            assert req["result"]["ok"] and "Anchor will agree the time" in msgs[-1]["text"]
            say(ws, "bye")
            drain_until(ws, "call_ended")
        task = next(t for t in S().find("tasks") if t["agent"] == "anchor" and "Agree a time" in t["goal"])
        with c.websocket_connect("/ws/call") as ws:
            ws.send_json({"type": "start", "agent": "anchor", "counterparty_id": "V-WHI", "task_id": task["id"]})
            ws.receive_json()
            first = drain_until(ws, "transcript")[-1]["text"]
            assert "founder ya sales head" in first and "annual growth plan" in first
            say(ws, "Wednesday 6 baje better rahega")
            assert "pakki karun" in drain_until(ws, "transcript")[-1]["text"]
            say(ws, "haan")
            msgs = drain_until(ws, "transcript")
            assert any(m["type"] == "tool" and m["name"] == "propose_leadership_meeting" and m["result"]["ok"] for m in msgs)
            say(ws, "ok bye")
            drain_until(ws, "call_ended")
    ms = S().find("meetings", {"vendor_id": "V-WHI"})
    assert len(ms) == 1 and ms[0]["status"] == "scheduled" and "Wednesday 6" in ms[0]["slot"]
    assert S().get("tasks", task["id"])["status"] == "done"


def test_presentation_prep_numbers_come_from_python():
    facts = rel.brief_facts("V-WHI")
    outline = rel.deck_outline(facts)
    ids = [s["id"] for s in outline]
    assert ids[0] == "standing" and ids[-1] == "ask" and len(outline) >= 4
    assert f"Relationship health {facts['health']['score']}/100" in outline[0]["numbers"][0]
    brief = rel.write_brief(facts)  # offline: template
    p = brief["presentation"]
    assert [s["title"] for s in p["slides"]] == [s["title"] for s in outline]
    assert [s["numbers"] for s in p["slides"]] == [s["numbers"] for s in outline] and all(s["key_point"] for s in p["slides"])
    assert p["story"] and p["the_ask"] and len(p["likely_questions"]) >= 3
    assert all(q["question"] and q["answer"] for q in p["likely_questions"])
    assert "PawPure" not in str(p) and "Munchkin" not in str(p)
    # whatever numbers the model writes, the slide numbers stay Python's
    fake = {"story": "S", "the_ask": "A", "likely_questions": [{"question": "q", "answer": "a"}],
            "slides": [{"title": "x", "key_point": f"kp{i}", "numbers": ["999%"]} for i in range(len(outline))]}  # fmt: skip
    merged = rel._merge_presentation(fake, facts)
    assert [s["numbers"] for s in merged["slides"]] == [s["numbers"] for s in outline] and merged["slides"][0]["key_point"] == "kp0"
    assert merged["story"] == "S" and rel._merge_presentation(None, facts)["slides"]
    r = call("compass", "meeting_brief", cp="MGR-01", vendor="V-WHI")
    assert r["presentation"]["the_ask"] and r["presentation"]["slides"]
    # a brief cached before presentation prep existed is rebuilt, not served stale
    m = call("compass", "request_leadership_meeting", cp="MGR-01", vendor="V-WHI", purpose="plan", slots="Fri 5 pm", confirmed=True)
    S().update("meetings", m["meeting_id"], {"brief": {"headline": "old"}})
    assert rel.get_brief("V-WHI")["brief"]["presentation"]["slides"]
    assert "presentation" in S().get("meetings", m["meeting_id"])["brief"]


def test_compass_has_both_meeting_tools_and_rules():
    assert {"suggest_meeting_slots", "request_leadership_meeting", "meeting_brief"} <= set(agents.tool_names("compass"))
    assert "request_leadership_meeting" not in agents.tool_names("anchor")
    si = agents.system_instruction("compass", {"name": "x"}, "", None)
    assert "suggest_meeting_slots" in si and "Leadership meetings" in si
    assert "agree a leadership meeting time" in agents.system_instruction("beacon", {"name": "x"}, "", None)

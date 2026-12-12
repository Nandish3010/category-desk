"""Security / robustness fixes from the code review: gate, caps, ws handling, telephony bypass, brief route, grounding, tools."""

import json

import pytest
from fastapi.testclient import TestClient

from categorydesk import config, gate, grounding, main, preload, readcache, relationships, seed
from categorydesk.main import app
from categorydesk.session import make_ctx
from categorydesk.store import get_store as S
from categorydesk.tools import common
from categorydesk.tools.common import run_tool


def call(who, name, cp="MGR-01", **args):
    return run_tool(make_ctx(who, cp), name, args)


def start(ws, **extra):
    ws.send_text(json.dumps({"type": "start", "agent": "harbor", "counterparty_id": "DRV-07", **extra}))


def drain(ws):
    out = []
    while True:
        m = ws.receive_json()
        out.append(m)
        if m["type"] == "call_ended":
            return out


# ---------------- I8: grounding ----------------


def test_negation_cancels_a_yes_word():
    for no in ("that's not good", "not fine", "it's not right", "that doesn't sound good", "nahi theek hai", "ye sahi nahi", "mat kar, ok nahi", "it isn't ok"):
        assert not grounding.has_yes(no), no
    for yes in ("that's good", "yes that is not a problem, fine", "haan theek hai", "not now, but yes"):
        assert grounding.has_yes(yes), yes
    # a negator more than two words before the yes word no longer applies
    assert grounding.has_yes("I do not mind a lot but sounds good")


def test_ambiguous_hinglish_numbers_need_hindi_or_digit_context():
    assert "2" not in grounding.numbers_in("can you do it?") and "3" not in grounding.numbers_in("a teen boy")
    assert "10" not in grounding.numbers_in("what das that mean") and "4" not in grounding.numbers_in("char it")
    assert "2" in grounding.numbers_in("do cartons bhej denge, haan") and "10" in grounding.numbers_in("das peti aur")
    assert "2" in grounding.numbers_in("do sau") and "200" in grounding.numbers_in("do sau")
    assert {"5", "2"} <= grounding.numbers_in("I can do 5 maybe")  # a digit is a number context, so do=2 counts
    assert grounding.numbers_in("ek aur do") >= {"1", "2"}
    assert "5" in grounding.numbers_in("paanch")  # unambiguous words always count


# ---------------- I2 / I3: passcode gate ----------------


def test_alphanumeric_passcode_of_any_length(monkeypatch):
    for pc in ("a", "Ab12", "Correct-Horse-Battery-Staple-1234567890"):
        monkeypatch.setenv("DEMO_PASSCODE", pc)
        assert gate.check(pc) and gate.check(f"  {pc} ") and not gate.check(pc + "x") and not gate.check(None) and not gate.check("")


def test_auth_locks_out_after_repeated_failures(monkeypatch):
    monkeypatch.setenv("DEMO_PASSCODE", "Secret99")
    monkeypatch.setenv("AUTH_MAX_FAILURES", "5")
    with TestClient(app) as c:
        h = {"x-forwarded-for": "1.2.3.4, 10.0.0.1"}
        for _ in range(5):
            assert c.post("/api/auth", json={"passcode": "nope"}, headers=h).json()["ok"] is False
        r = c.post("/api/auth", json={"passcode": "Secret99"}, headers=h)  # even the right one is refused while locked
        assert r.status_code == 429 and "retry-after" in r.headers
        assert c.post("/api/reset", headers={**h, "x-demo-passcode": "Secret99"}).status_code == 429
        other = {"x-forwarded-for": "5.6.7.8"}  # another client is unaffected
        assert c.post("/api/auth", json={"passcode": "Secret99"}, headers=other).json()["ok"] is True
        # a spoofed second hop does not dodge it: the FIRST hop is the key
        assert c.post("/api/auth", json={"passcode": "Secret99"}, headers={"x-forwarded-for": "1.2.3.4, 9.9.9.9"}).status_code == 429


def test_global_ceiling_and_ws_start_share_the_counter(monkeypatch):
    monkeypatch.setenv("DEMO_PASSCODE", "Secret99")
    monkeypatch.setenv("AUTH_GLOBAL_MAX_FAILURES", "3")
    with TestClient(app) as c:
        for i in range(3):
            assert c.post("/api/auth", json={"passcode": "x"}, headers={"x-forwarded-for": f"9.9.9.{i}"}).json()["ok"] is False
        with c.websocket_connect("/ws/call", headers={"x-forwarded-for": "7.7.7.7"}) as ws:
            start(ws, passcode="Secret99")
            assert "too many" in ws.receive_json()["message"].lower()
    gate.reset_limits()
    monkeypatch.setenv("AUTH_MAX_FAILURES", "2")
    with TestClient(app) as c:
        for _ in range(2):
            with c.websocket_connect("/ws/call", headers={"x-forwarded-for": "3.3.3.3"}) as ws:
                start(ws, passcode="bad")
                assert "passcode" in ws.receive_json()["message"].lower()
        assert c.post("/api/auth", json={"passcode": "Secret99"}, headers={"x-forwarded-for": "3.3.3.3"}).status_code == 429


def test_cloud_run_without_a_passcode_fails_closed(monkeypatch):
    monkeypatch.setenv("K_SERVICE", "category-desk")
    monkeypatch.delenv("DEMO_PASSCODE", raising=False)
    assert gate.required() and not gate.check("") and not gate.check("anything")
    with TestClient(app) as c:
        assert c.post("/api/reset").status_code == 503
        assert c.post("/api/reset", headers={"x-demo-passcode": ""}).status_code == 503
        assert c.post("/api/auth", json={"passcode": ""}).json()["ok"] is False
        with c.websocket_connect("/ws/call") as ws:
            start(ws, passcode="")
            assert "no demo passcode" in ws.receive_json()["message"].lower()
    assert not S().find("calls")


# ---------------- I1: reservation, refund, concurrency ----------------


def test_reservation_is_atomic_refunded_and_limits_concurrency(monkeypatch):
    monkeypatch.setenv("MAX_CALL_MINUTES", "10")
    monkeypatch.setenv("MAX_CALL_MINUTES_PER_DAY", "25")
    monkeypatch.setenv("MAX_CONCURRENT_CALLS", "5")
    a, b = gate.reserve_call("CALL-A"), gate.reserve_call("CALL-B")
    c = gate.reserve_call("CALL-C")
    assert a["seconds"] == 600 and b["seconds"] == 600 and c["ok"] and c["seconds"] == 300  # only what is left of 25 minutes
    assert gate.reserve_call("CALL-D") == {"ok": False, "reason": "budget"}  # concurrent starts cannot oversubscribe the day
    gate.settle_call("CALL-A", a["day"], 600, 60)  # used one minute: nine are refunded
    assert gate.remaining_today_seconds() == pytest.approx(540)
    assert gate.reserve_call("CALL-E")["seconds"] == 540
    gate.settle_call("CALL-B", b["day"], 600, 9999)  # never refunds negative / more than reserved
    assert S().get("call_leases", "CALL-B") is None and S().get("call_leases", "CALL-A") is None


def test_concurrent_call_limit_and_stale_leases(monkeypatch):
    monkeypatch.setenv("MAX_CONCURRENT_CALLS", "2")
    assert gate.reserve_call("C1")["ok"] and gate.reserve_call("C2")["ok"]
    assert gate.reserve_call("C3") == {"ok": False, "reason": "busy"}
    S().put("call_leases", {"id": "C1", "until": "2000-01-01T00:00:00+00:00"})  # an instance died: its lease times out by itself
    assert gate.reserve_call("C4")["ok"] and S().get("call_leases", "C1") is None
    assert gate.max_concurrent_calls() == 2
    monkeypatch.delenv("MAX_CONCURRENT_CALLS")
    assert gate.max_concurrent_calls() == 3


def test_reservation_survives_reset_and_ws_call_refunds(monkeypatch):
    monkeypatch.setenv("MAX_CONCURRENT_CALLS", "1")
    gate.reserve_call("HELD")
    with TestClient(app) as c:
        with c.websocket_connect("/ws/call") as ws:  # the one slot is held by another call
            start(ws)
            assert "busy" in ws.receive_json()["message"]
        seed.reset()
        assert S().get("call_leases", "HELD")  # a demo reset cannot free it
        gate.settle_call("HELD", gate.today(), 600, 0)
        with c.websocket_connect("/ws/call") as ws:
            start(ws)
            assert ws.receive_json()["type"] == "call_started"
            ws.send_text(json.dumps({"type": "stop"}))
            drain(ws)
    assert S().find("call_leases") == []  # lease released
    assert gate.remaining_today_seconds() > gate.daily_cap_seconds() - 60  # only the seconds actually used are charged


# ---------------- I4 / I5: ws_call robustness ----------------


def test_ws_start_timeout_and_malformed_frames(monkeypatch):
    monkeypatch.setattr(main, "START_TIMEOUT_SECONDS", 0.3)
    with TestClient(app) as c:
        with c.websocket_connect("/ws/call") as ws:
            assert "no start" in ws.receive_json()["message"].lower()
        with c.websocket_connect("/ws/call") as ws:
            for junk in ("[1, 2]", "42", '"start"', "not json", "null"):
                ws.send_text(junk)  # non-object frames are ignored, then the wait times out; the handler never crashes
            assert "no start" in ws.receive_json()["message"].lower()
        with c.websocket_connect("/ws/call") as ws:
            ws.send_text(json.dumps({"type": "start", "agent": {"a": 1}, "counterparty_id": 5}))
            assert ws.receive_json()["type"] == "error"
        with c.websocket_connect("/ws/call") as ws:
            ws.send_text(json.dumps({"type": "start", "agent": {"a": 1}, "counterparty_id": 5}))
            assert "unknown agent" in ws.receive_json()["message"].lower()


def test_origin_check(monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://cd.example.com")
    with TestClient(app) as c:
        for path in ("/ws/call", "/ws/events"):
            with pytest.raises(Exception):  # noqa: B017  a foreign page cannot open the socket
                with c.websocket_connect(path, headers={"origin": "https://evil.example.org"}) as ws:
                    ws.receive_json()
        with c.websocket_connect("/ws/call", headers={"origin": "https://cd.example.com"}) as ws:  # same origin
            start(ws)
            assert ws.receive_json()["type"] == "call_started"
            ws.send_text(json.dumps({"type": "stop"}))
            drain(ws)
        with c.websocket_connect("/ws/call") as ws:  # no Origin (local scripts): allowed
            start(ws)
            assert ws.receive_json()["type"] == "call_started"
            ws.send_text(json.dumps({"type": "stop"}))
            drain(ws)
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://alt.run.app")
        with c.websocket_connect("/ws/events", headers={"origin": "https://alt.run.app"}):
            pass
    monkeypatch.delenv("PUBLIC_BASE_URL")
    with TestClient(app) as c, c.websocket_connect("/ws/events", headers={"origin": "http://localhost:8080"}):
        pass  # no PUBLIC_BASE_URL (local dev): any origin


def _open_task():
    t = {"id": "TSK-HARD1", "agent": "harbor", "counterparty_id": "DRV-07", "goal": "confirm PO-2041", "status": "open", "created_by": "manager", "ts": "2026-12-01T00:00:00+00:00"}
    S().put("tasks", t)
    return t


def test_failed_call_restores_the_task_and_hides_the_error_detail(monkeypatch):
    task = _open_task()

    def boom(*a, **k):
        raise RuntimeError("secret-internal-detail /srv/creds")

    monkeypatch.setattr(preload, "build", boom)
    with TestClient(app) as c, c.websocket_connect("/ws/call") as ws:
        ws.send_text(json.dumps({"type": "start", "agent": task["agent"], "counterparty_id": task["counterparty_id"], "task_id": task["id"]}))
        msgs = drain(ws)
    errs = [m["message"] for m in msgs if m["type"] == "error"]
    assert errs and all("secret-internal-detail" not in e and "creds" not in e for e in errs)
    assert S().get("tasks", task["id"])["status"] == "open"  # nothing happened on the call: back to its prior status
    assert S().find("call_leases") == []


def test_task_is_done_only_when_the_call_ran():
    task = _open_task()
    with TestClient(app) as c, c.websocket_connect("/ws/call") as ws:
        ws.send_text(json.dumps({"type": "start", "agent": task["agent"], "counterparty_id": task["counterparty_id"], "task_id": task["id"]}))
        assert ws.receive_json()["type"] == "call_started"
        ws.send_text(json.dumps({"type": "stop"}))  # hung up before anyone spoke
        drain(ws)
    assert S().get("tasks", task["id"])["status"] in ("open", "done")  # mock agent may speak its opening; either way it is consistent
    ended = S().find("calls", {"task_id": task["id"]})[0]
    assert (S().get("tasks", task["id"])["status"] == "done") == bool(ended["transcript"])


# ---------------- B2: brief route ----------------


def _meeting():
    m = call("anchor", "propose_leadership_meeting", vendor="V-WHI", purpose="plan", slot="Fri 5 pm", confirmed=True)
    return m["meeting_id"]


def test_brief_generation_needs_the_passcode_and_is_capped(monkeypatch):
    mid = _meeting()
    n = {"calls": 0}
    orig = relationships.write_brief

    def counting(facts):
        n["calls"] += 1
        return orig(facts)

    monkeypatch.setattr(relationships, "write_brief", counting)
    monkeypatch.setenv("DEMO_PASSCODE", "Secret99")
    monkeypatch.setenv("MAX_BRIEFS_PER_DAY", "2")
    with TestClient(app) as c:
        r = c.get(f"/api/meetings/{mid}/brief?refresh=true")  # no passcode: template brief, no model call, nothing stored
        assert r.status_code == 200 and r.json()["brief"]["source"] == "template" and n["calls"] == 0
        assert S().get("meetings", mid)["brief"] is None
        assert c.get(f"/api/meetings/{mid}/brief?refresh=true", headers={"x-demo-passcode": "wrong"}).status_code == 200 and n["calls"] == 0
        h = {"x-demo-passcode": "Secret99"}
        assert c.get(f"/api/meetings/{mid}/brief", headers=h).status_code == 200 and n["calls"] == 1  # first generation
        assert S().get("meetings", mid)["brief"]
        assert c.get(f"/api/meetings/{mid}/brief").status_code == 200 and n["calls"] == 1  # cached: anyone reads it, no model call
        assert c.get(f"/api/meetings/{mid}/brief?refresh=true").status_code == 200 and n["calls"] == 1  # refresh without passcode: cached
        assert c.get(f"/api/meetings/{mid}/brief?refresh=true", headers=h).status_code == 200 and n["calls"] == 2
        assert c.get(f"/api/meetings/{mid}/brief?refresh=true", headers=h).status_code == 200 and n["calls"] == 2  # daily cap of 2 reached
        assert c.get("/api/meetings/NOPE/brief").status_code == 404


def test_brief_route_does_not_block_the_event_loop():
    import inspect

    assert inspect.iscoroutinefunction(main.api_meeting_brief)  # sync work is pushed to a thread pool inside


# ---------------- I6 / M2 / M3 ----------------


def test_reschedule_rechecks_the_slot_inside_the_transaction():
    from categorydesk.tools import harbor

    S().update("dock_slots", "SL-1130", {"po_id": "PO-2038"})  # taken after the caller looked at get_free_slots
    with pytest.raises(harbor.SlotTaken):
        S().transaction(lambda t: harbor._apply_reschedule(t, {"po_id": "PO-2041", "slot_id": "SL-1130"}))
    assert S().get("dock_slots", "SL-1130")["po_id"] == "PO-2038" and S().get("purchase_orders", "PO-2041")["slot_id"] == "SL-1000"
    # the tool turns the race into an error, and nothing was written (old slot still ours)
    # the pre-check sees a free slot, the transaction then sees it taken
    S().update("dock_slots", "SL-1130", {"po_id": None})
    real_check = harbor.rules.check_slot_free

    def check_then_steal(slot):
        S().update("dock_slots", "SL-1130", {"po_id": "PO-2038"})
        return real_check({**slot, "po_id": None})

    harbor.rules.check_slot_free = check_then_steal
    try:
        r = call("harbor", "reschedule_slot", cp="DRV-07", po_id="PO-2041", slot_id="SL-1130", confirmed=True)
    finally:
        harbor.rules.check_slot_free = real_check
    assert r["ok"] is False and "no longer free" in r["error"] and S().get("purchase_orders", "PO-2041")["slot_id"] == "SL-1000"


def test_quantities_are_range_checked_before_writes():
    for qty in (-1, 101):
        for name, arg in (("record_grn", "qty_received"), ("flag_short_shipment", "qty_actual"), ("update_dispatch", "qty_dispatched")):
            r = call("harbor", name, cp="WH-01" if name == "record_grn" else "DRV-07", po_id="PO-2041", **{arg: qty}, confirmed=True)
            assert r["ok"] is False and "between 0 and 100" in r["error"], (name, qty)
    po = S().get("purchase_orders", "PO-2041")
    assert po["qty_received"] == 0 and po["status"] == "raised"
    for kw in ({"credit_days": 999, "margin_pct": 20}, {"credit_days": -1, "margin_pct": 20}, {"credit_days": 30, "margin_pct": 150}, {"credit_days": 30, "margin_pct": -5}):
        r = call("anchor", "record_agreement", cp="PAWPURE", vendor="V-PAW", confirmed=True, **kw)
        assert r["ok"] is False and "must be between 0 and" in r["error"]
    assert S().get("terms", "V-PAW")["status"] != "agreed"


def test_a_vendor_cannot_read_or_confirm_another_vendors_po():
    assert call("harbor", "get_po", cp="DRV-07", po_id="PO-2041")["ok"]  # DRV-07 belongs to V-PAW
    r = call("harbor", "get_po", cp="DRV-07", po_id="PO-2038")  # a V-WHI PO
    assert r["ok"] is False and "po" not in r
    assert call("harbor", "get_po", cp="WH-01", po_id="PO-2038")["ok"]  # the warehouse lead sees all
    po_id = call("compass", "draft_po", target="PAW-T2", confirmed=True)["po_id"]
    other = call("harbor", "confirm_po_with_vendor", cp="V-WHI", po_id=po_id, qty_cartons=34, dispatch_date="2099-01-01", confirmed=True)
    assert other["ok"] is False and "No replenishment purchase order" in other["error"]


# ---------------- M7: approval overrides ----------------


def test_approval_overrides_are_whitelisted_per_kind():
    r = call("harbor", "flag_short_shipment", cp="DRV-07", po_id="PO-2041", qty_actual=50, confirmed=True)
    assert r["approval_required"]
    with TestClient(app) as c:
        for bad in ({"po_id": "PO-2038"}, {"nonsense": 1}, {"qty_actual": "lots"}, {"qty_actual": -3}, {"qty_actual": True}):
            resp = c.post(f"/api/approvals/{r['approval_id']}", json={"decision": "approve", "overrides": bad})
            assert resp.status_code == 400, bad
        assert S().get("approvals", r["approval_id"])["status"] == "pending"
        ok = c.post(f"/api/approvals/{r['approval_id']}", json={"decision": "approve", "overrides": {"qty_actual": 90}})
        assert ok.status_code == 200
    assert S().get("purchase_orders", "PO-2041")["qty_dispatched"] == 90
    assert common.check_overrides("agreement", {"credit_days": 30}) is None


# ---------------- I7: performance text ----------------


def test_performance_context_text_handles_an_empty_four_week_window(monkeypatch):
    from categorydesk import performance

    sc = {"ok": True, "has_history": True, "vendor": "Acme", "window_days": 60,
          "overall": {"fill_rate_pct": 90.0, "otif_pct": 80.0, "on_time_pct": 85.0},
          "last_4_weeks": {"pos": 0, "otif_pct": None, "fill_rate_pct": None, "short_shipments": 0, "avg_delay_days": None},
          "before_that": {"pos": 3, "otif_pct": 70.0, "fill_rate_pct": 88.0}, "targets": {"fill_rate_pct": 95, "otif_pct": 90},
          "trend": {"direction": "no comparison"}, "worst_skus": [], "recent_issues": [], "chronic": False}
    monkeypatch.setattr(performance, "vendor_scorecard", lambda *a, **k: sc)
    text = performance.context_text("V-X")
    assert "None" not in text and "Last 4 weeks: no orders" in text and "60 days: fill rate" in text and "90 days" not in text


# ---------------- I9: backend selection ----------------


def test_vertex_only_on_cloud_run_or_explicit_project(monkeypatch):
    for k in ("GOOGLE_GENAI_USE_VERTEXAI", "K_SERVICE", "GOOGLE_CLOUD_PROJECT", "MODE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "")
    assert config.use_vertex() is False and config.get_settings().mode == "mock" and config.get_settings().project == ""
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    s = config.get_settings()
    assert s.vertex is False and s.mode == "live" and s.model_live == config.DEFAULT_MODEL_LIVE_API_KEY
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "my-proj")
    s = config.get_settings()
    assert s.vertex and s.project == "my-proj" and s.model_live == config.DEFAULT_MODEL_LIVE
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "0")
    assert config.use_vertex() is False
    monkeypatch.delenv("GOOGLE_GENAI_USE_VERTEXAI")
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT")
    monkeypatch.setenv("K_SERVICE", "category-desk")
    assert config.use_vertex() is True
    assert not hasattr(config, "DEFAULT_VERTEX_PROJECT")


# ---------------- I10: read cache + hold sweeper ----------------


def test_console_reads_are_cached_five_seconds_and_cleared_on_change(monkeypatch):
    from categorydesk import overview

    monkeypatch.setenv("READ_CACHE_TTL", "5")
    readcache.clear()
    n = {"v": 0}
    real = overview.build_overview

    def counting():
        n["v"] += 1
        return real()

    monkeypatch.setattr(overview, "build_overview", counting)
    with TestClient(app) as c:
        a, b = c.get("/api/overview").json(), c.get("/api/overview").json()
        assert n["v"] == 1 and a == b
        main.bus.publish({"type": "state_changed"})  # any change clears it
        c.get("/api/overview")
        assert n["v"] == 2
        for path in ("/api/growth/plan", "/api/growth/roi", "/api/growth/adsales", "/api/growth/campaigns", "/api/supply"):
            assert c.get(path).json() == c.get(path).json()
    monkeypatch.setenv("READ_CACHE_TTL", "0")
    c2 = TestClient(app)
    c2.get("/api/overview"), c2.get("/api/overview")
    assert n["v"] == 4  # disabled: every read recomputes


def test_growth_gets_do_not_expire_holds_and_a_background_task_does(monkeypatch):
    import asyncio

    calls = {"n": 0}
    monkeypatch.setattr(main.growth_service, "expire_holds", lambda: calls.__setitem__("n", calls["n"] + 1) or [])
    with TestClient(app) as c:
        for path in ("/api/growth/plan", "/api/growth/roi", "/api/growth/adsales", "/api/growth/campaigns"):
            assert c.get(path).status_code == 200
        assert calls["n"] == 0

    monkeypatch.setattr(main, "HOLD_SWEEP_SECONDS", 0.05)

    async def run():
        t = asyncio.create_task(main._expire_holds_forever())
        await asyncio.sleep(0.3)
        t.cancel()

    asyncio.run(run())
    assert calls["n"] >= 2


# ---------------- D1: supply data readiness ----------------


def test_has_data_waits_out_a_reseed_and_reset_finishes_supply(monkeypatch):
    from categorydesk import supply_seed
    from categorydesk.tools import supply

    assert S().find("supply_skus", limit=1)  # reset() returned with the supply data in place
    for t in ("supply_skus", "supply_pos"):
        for r in S().find(t):
            S().delete(t, r["id"])
    assert not S().find("supply_skus", limit=1)

    def reseed(_):  # another instance finishes its reset while we wait
        supply_seed.populate(S())

    monkeypatch.setattr(supply.time, "sleep", reseed)
    assert supply._has_data() is True
    assert call("compass", "get_stockout_risks")["ok"] is True


def test_has_data_is_false_at_once_for_a_pack_without_supply(monkeypatch):
    from categorydesk.tools import supply

    for t in ("supply_skus",):
        for r in S().find(t):
            S().delete(t, r["id"])
    slept = []
    monkeypatch.setattr(supply.time, "sleep", lambda s: slept.append(s))
    monkeypatch.setattr("categorydesk.packs.get_pack", lambda: type("P", (), {"supply": {}})())
    assert supply._has_data() is False and slept == []


# ---------------- D3 / D5: refusals and read-back ----------------


def test_refused_writes_tell_the_model_nothing_was_recorded():
    r = call("beacon", "set_onboarding_status", cp="PAWPURE", application="PawPure", status="approved")  # no confirmed=True
    assert r["ok"] is False and r["nothing_recorded"] and "Nothing was recorded" in r["error"] and "ask again" in r["error"]
    ctx = make_ctx("harbor", "DRV-07")
    ctx.require_evidence = True
    ctx.transcript = [{"role": "caller", "text": "pata nahi"}]
    r = run_tool(ctx, "flag_short_shipment", {"po_id": "PO-2041", "qty_actual": 80, "confirmed": True})
    assert r["not_understood"] and "Nothing was recorded" in r["error"] and "Do not say it was noted" in r["error"]


def test_duplicate_or_unraised_promise_is_refused_by_the_guard():
    from categorydesk.store import get_store

    get_store().put("promises", {"id": "PRM-DUP001", "counterparty_id": "PAWPURE", "direction": "ours", "text": "Review the payment dispute and revert",
                                 "due": None, "status": "open", "call_id": None, "ts": "2026-12-01T00:00:00+00:00"})
    ctx = make_ctx("beacon", "PAWPURE")
    ctx.require_evidence = True
    ctx.transcript = [{"role": "agent", "text": "I will review the payment dispute and revert to you"}, {"role": "caller", "text": "thanks, bye"}]
    r = run_tool(ctx, "log_promise", {"counterparty": "PAWPURE", "direction": "ours", "text": "Review the payment dispute and revert"})
    assert r["ok"] is False and "already on file" in r["error"] and "PRM-DUP001" in r["error"]
    r = run_tool(ctx, "log_promise", {"counterparty": "PAWPURE", "direction": "ours", "text": "Send the FSSAI certificate copies tomorrow"})
    assert r["ok"] is False and ("not said on this call" in r["error"] or "goodbye" in r["error"])
    ctx.transcript = [{"role": "agent", "text": "Please send the FSSAI certificate copies tomorrow"}, {"role": "caller", "text": "yes I will send the FSSAI certificate copies tomorrow"}]
    assert run_tool(ctx, "log_promise", {"counterparty": "PAWPURE", "direction": "theirs", "text": "Send the FSSAI certificate copies tomorrow"})["ok"]


def test_a_short_shipment_needs_a_read_back_not_just_the_callers_number():
    def attempt(turns):
        ctx = make_ctx("harbor", "DRV-07")
        ctx.require_evidence = True
        ctx.transcript = turns
        return run_tool(ctx, "flag_short_shipment", {"po_id": "PO-2041", "qty_actual": 80, "confirmed": True})

    r = attempt([{"role": "caller", "text": "haan 80 cartons hi aa rahe hain"}])  # first statement, no read-back
    assert r["ok"] is False and "reading it back" in r["error"]
    r = attempt([{"role": "agent", "text": "Kitne cartons aa rahe hain?"}, {"role": "caller", "text": "haan 80 cartons"}])
    assert r["ok"] is False and "reading it back" in r["error"]
    assert S().get("purchase_orders", "PO-2041")["qty_dispatched"] == 100
    r = attempt([{"role": "caller", "text": "80 cartons aa rahe hain"}, {"role": "agent", "text": "Theek hai, to 80 cartons, sahi?"}, {"role": "caller", "text": "haan ji"}])
    assert r.get("approval_required") or r["ok"]  # read back, then a yes: goes through (80 of 100 needs the manager)


# ---------------- D4: package inside the stated budget ----------------


def test_package_is_fitted_inside_the_stated_budget():
    from categorydesk.growth import service

    for budget in (150_000, 120_000):
        r = service.build_asset_package("PawPure", budget)
        assert r["ok"] and r["price"]["opening_price_inr"] <= budget, (budget, r["price"])
        assert r["budget_check"]["within_budget"] and r["budget_check"]["budget_was_stated_by_brand"]
    r = service.build_asset_package("PawPure")  # no budget named: says so
    assert r["ok"] and r["budget_check"]["budget_was_stated_by_brand"] is False and "did not name a budget" in r["budget_check"]["message"]
    r = call("compass", "build_asset_package", cp="PAWPURE-MKT", brand="PawPure", budget_inr=150000)
    assert r["ok"] and r["price"]["opening_price_inr"] <= 150000


# ---------------- D8: IST times, rupees ----------------


def test_user_facing_times_are_ist_and_rupees_plain():
    from categorydesk import clock
    from categorydesk.replenishment import po_checks

    assert clock.ist("2026-12-13T03:05:51+00:00") == "13 Dec, 8:35 AM IST"
    assert clock.ist("2026-12-13T12:30:00+00:00") == "13 Dec, 6:00 PM IST" and clock.ist("2026-12-13T18:30:00+00:00") == "14 Dec, 12:00 AM IST"
    assert clock.ist("2026-12-13T03:05:51") == "13 Dec, 8:35 AM IST" and clock.ist(None) == ""
    sp = {"value_inr": 200980, "lines": []}
    msg = po_checks(sp)["value"]["message"]
    assert "₹2,00,980" in msg and "limit 150000" not in msg and "rupees" not in msg


# ---------------- D12: health, 404, undone approval ----------------


def test_health_endpoint_unknown_approval_404_and_undo_marks_the_approval():
    with TestClient(app) as c:
        assert c.get("/api/health").json() == {"ok": True}
        assert c.post("/api/approvals/APR-NOPE", json={"decision": "approve"}).status_code == 404
        r = call("harbor", "flag_short_shipment", cp="DRV-07", po_id="PO-2041", qty_actual=50, confirmed=True)
        assert c.post(f"/api/approvals/{r['approval_id']}", json={"decision": "approve"}).status_code == 200
        assert S().get("approvals", r["approval_id"])["status"] == "approved"
        ev = S().one("events", {"type": "write"}, order_by="id", desc=True)
        assert c.post(f"/api/events/{ev['id']}/undo").status_code == 200
        assert S().get("approvals", r["approval_id"])["status"] == "undone"
        assert S().get("purchase_orders", "PO-2041")["qty_dispatched"] == 100


# ---------------- D13: one set of delivery numbers ----------------


def test_relationship_health_uses_the_vendor_scorecard_numbers():
    from categorydesk import performance

    for cp, vendor in (("BR-02", "V-MUN"), ("V-WHI", "V-WHI"), ("PAWPURE", "V-PAW")):
        sc = performance.vendor_scorecard(vendor)["overall"]
        d = {x["key"]: x for x in relationships.health(cp)["drivers"]}
        assert d["on_time_dispatch"]["value"] == round(sc["on_time_pct"])
        assert f"{sc['pos']} on time" in d["on_time_dispatch"]["display"] or f"/{sc['pos']} on time" in d["on_time_dispatch"]["display"]
        assert d["fill_rate"]["value"] == round(sc["fill_rate_pct"], 1)


# ---------------- M1: one reconnect with the session resumption handle ----------------


def _live_run(monkeypatch, first_error):
    from categorydesk import live

    calls = []

    async def fake_session(client, settings, cfg, ctx, ws, opening, tr, lat, stop, end_requested, resume_handle, last_audio, send, resumed=False):
        calls.append({"resumed": resumed, "handle": getattr(cfg.session_resumption, "handle", None)})
        if len(calls) == 1:
            resume_handle["h"] = "handle-123"
            raise first_error

    monkeypatch.setattr(live, "_run_session", fake_session)
    monkeypatch.setattr(live.config, "genai_client", lambda live=False: object())
    ctx = make_ctx("harbor", "DRV-07")
    return calls, live, ctx


def test_live_call_resumes_once_after_an_abnormal_close(monkeypatch):
    import asyncio

    calls, live, ctx = _live_run(monkeypatch, RuntimeError("received 1006 (connection closed abnormally) no close frame"))
    asyncio.run(live.run_call(None, ctx, "si", "hi"))
    assert [c["resumed"] for c in calls] == [False, True] and calls[1]["handle"] == "handle-123"


def test_live_call_does_not_retry_a_rejected_voice_or_without_a_handle(monkeypatch):
    import asyncio

    calls, live, ctx = _live_run(monkeypatch, RuntimeError("1007 invalid voice name"))
    with pytest.raises(live.VoiceRejected):
        asyncio.run(live.run_call(None, ctx, "si", "hi"))
    assert len(calls) == 1

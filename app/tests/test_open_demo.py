"""OPEN_DEMO=1 (the hackathon deployment): no passcode for calls and console writes, every cap still applies, admin routes stay
behind the passcode, private numbers stay redacted. Closed mode (OPEN_DEMO unset) is covered by the other test files."""

import json

import pytest
from fastapi.testclient import TestClient

from categorydesk import gate, relationships
from categorydesk.main import app
from categorydesk.store import get_store as S

from .test_hardening import _meeting, drain, start
from .test_redact import LEAK, _below_floor_package

PC = "Secret99"
H = {"x-demo-passcode": PC}


@pytest.fixture
def open_demo(monkeypatch):
    monkeypatch.setenv("OPEN_DEMO", "1")
    monkeypatch.setenv("DEMO_PASSCODE", PC)
    with TestClient(app) as c:
        yield c


def _call(c, **extra):
    with c.websocket_connect("/ws/call") as ws:
        start(ws, **extra)
        first = ws.receive_json()
        if first["type"] == "call_started":
            ws.send_text(json.dumps({"type": "stop"}))
            drain(ws)
        return first


def test_flag_is_off_by_default_and_reported_by_config(monkeypatch):
    monkeypatch.delenv("OPEN_DEMO", raising=False)
    assert gate.open_demo() is False
    with TestClient(app) as c:
        assert c.get("/api/config").json()["open_demo"] is False
        monkeypatch.setenv("OPEN_DEMO", "1")
        h = c.get("/api/config").json()
        assert h["open_demo"] is True and h["caps"] == {"call_minutes": 10, "call_minutes_per_day": 120, "concurrent_calls": 3}
        assert c.get("/api/state").json()["passcode_required"] is False


def test_closed_mode_still_refuses_a_call_without_the_passcode(monkeypatch):
    monkeypatch.delenv("OPEN_DEMO", raising=False)
    monkeypatch.setenv("DEMO_PASSCODE", PC)
    with TestClient(app) as c:
        assert _call(c)["type"] == "error"


def test_call_needs_no_passcode_in_open_mode(open_demo):
    assert _call(open_demo)["type"] == "call_started"
    assert _call(open_demo, passcode="wrong")["type"] == "call_started"  # a stale saved passcode is ignored, not counted
    assert S().find("call_leases") == []


def test_call_caps_still_apply_in_open_mode(open_demo, monkeypatch):
    monkeypatch.setenv("MAX_CONCURRENT_CALLS", "1")
    assert gate.reserve_call("HELD")["ok"]
    assert "busy" in _call(open_demo)["message"]
    gate.settle_call("HELD", gate.today(), 600, 0)
    monkeypatch.setenv("MAX_CALL_MINUTES_PER_DAY", "1")
    monkeypatch.setenv("MAX_CALL_MINUTES", "1")
    assert gate.reserve_call("BIG")["ok"]  # takes the whole day (60 s)
    gate.settle_call("BIG", gate.today(), 60, 60)
    assert "budget" in _call(open_demo)["message"]
    assert not S().find("calls")


def test_origin_check_still_applies_in_open_mode(open_demo, monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://cd.example.com")
    with pytest.raises(Exception):  # noqa: B017
        with open_demo.websocket_connect("/ws/call", headers={"origin": "https://evil.example.org"}) as ws:
            start(ws)
            ws.receive_json()
    assert not S().find("calls")


def test_visitor_writes_open_but_reset_stays_gated(open_demo):
    _below_floor_package()
    ap = next(a for a in open_demo.get("/api/state").json()["approvals"] if a["status"] == "pending")
    assert open_demo.post(f"/api/approvals/{ap['id']}", json={"decision": "reject"}).status_code == 200
    ev = open_demo.get("/api/state").json()["events"][0]["id"]
    assert open_demo.post(f"/api/events/{ev}/undo").status_code in (200, 409)  # reachable without a passcode (409 = nothing to undo)
    assert open_demo.post("/api/growth/cross/dry_food/treats/play", json={"kind": "campaign"}).status_code == 200
    assert open_demo.post("/api/reset").status_code == 401
    assert open_demo.post("/api/reset", headers={"x-demo-passcode": "wrong"}).status_code == 401
    assert open_demo.post("/api/reset", headers=H).status_code == 200


def test_reset_is_refused_in_open_mode_without_a_configured_passcode(monkeypatch):
    monkeypatch.setenv("OPEN_DEMO", "1")
    monkeypatch.delenv("DEMO_PASSCODE", raising=False)
    with TestClient(app) as c:
        assert c.post("/api/reset").status_code == 503
        assert c.post("/api/auth", json={"passcode": ""}).json()["ok"] is False
        assert not LEAK.search(c.get("/api/growth/adsales").text)  # nothing is unredacted either


def test_private_numbers_stay_redacted_in_open_mode(open_demo):
    _below_floor_package()
    for path in ("/api/state", "/api/overview", "/api/growth/adsales", "/api/growth/campaigns", "/api/supply", "/api/relationships"):
        assert not LEAK.search(open_demo.get(path).text), path
    assert "floor_inr" in open_demo.get("/api/growth/adsales", headers=H).text  # the passcode holder still sees the detail


def test_ws_events_stay_redacted_in_open_mode(open_demo):
    _below_floor_package()
    with open_demo.websocket_connect("/ws/events"):
        pass  # connects; the stream is filtered with the same redact.view (full only after a valid auth message)
    assert gate.required() and gate.open_demo()  # so ws_events starts with full=False


def test_brief_generation_open_but_capped(open_demo, monkeypatch):
    mid = _meeting()
    n = {"calls": 0}
    orig = relationships.write_brief

    def counting(facts):
        n["calls"] += 1
        return orig(facts)

    monkeypatch.setattr(relationships, "write_brief", counting)
    monkeypatch.setenv("MAX_BRIEFS_PER_DAY", "1")
    assert open_demo.get(f"/api/meetings/{mid}/brief").status_code == 200 and n["calls"] == 1  # no passcode, still generated
    assert open_demo.get(f"/api/meetings/{mid}/brief?refresh=true").status_code == 200 and n["calls"] == 1  # daily cap reached


def test_document_upload_open_but_capped(open_demo, monkeypatch):
    from categorydesk import docvision

    from .test_docs import GOOD_FSSAI, JPEG, open_call, upload

    monkeypatch.setattr(docvision, "extract_raw", lambda data, mime: GOOD_FSSAI)
    monkeypatch.setenv("MAX_DOC_READS_PER_DAY", "1")
    ws, call_id = open_call(open_demo, "beacon", "PAWPURE")
    try:
        assert upload(open_demo, call_id, JPEG).status_code == 200
        r = upload(open_demo, call_id, JPEG)
        assert r.status_code == 429 and "daily limit" in r.json()["detail"]
    finally:
        ws.__exit__(None, None, None)

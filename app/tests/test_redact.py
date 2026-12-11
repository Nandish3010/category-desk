"""Public dashboard: without the passcode no floor, walk-away or rate-card numbers; with it, full detail. Both stores (conftest)."""

import json
import re

import pytest
from fastapi.testclient import TestClient

from categorydesk import redact, seed
from categorydesk.main import app
from categorydesk.session import make_ctx
from categorydesk.tools.common import run_tool

PC = "Secret99"
H = {"x-demo-passcode": PC}
LEAK = re.compile(r"floor_inr|floor_total|rate_card_inr|walk_away|\"margin_floor_pct\"|floor of \d|\d\s*%\s*floor|floor \d+\s*%", re.I)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("DEMO_PASSCODE", PC)
    with TestClient(app) as c:
        yield c


def _below_floor_package():
    """A pending asset discount approval (carries the walk-away) and a pending below-floor agreement."""
    ctx = make_ctx("compass", "MGR-01")
    pk = run_tool(ctx, "build_asset_package", {"brand": "PawPure", "budget_inr": 155000})
    run_tool(make_ctx("compass", "PAWPURE-MKT"), "quote_package", {"package": pk["package_id"], "discount_pct": 40})
    actx = make_ctx("anchor", "V-WHI")
    run_tool(actx, "record_agreement", {"vendor": "Whiskerly", "margin_pct": 12, "credit_days": 30, "moq_units": 100, "confirmed": True})


def test_check_redaction_unit():
    chk = {"ok": False, "rule": "negotiation.margin_floor_pct", "limit": 25, "value": 12, "label": "margin floor 25%", "message": "12% is below the floor of 25%"}
    out = redact.public({"payload": {"check": chk}, "x": [{"floor_inr": 5, "keep": 1}]})
    c = out["payload"]["check"]
    assert c["limit"] is None and c["value"] is None and "25" not in json.dumps(c) and c["message"].startswith("Outside policy")
    assert out["x"] == [{"keep": 1}]
    assert redact.public({"ok": True, "rule": "inward.slot_capacity", "limit": 3, "value": 2})["message"] == "Within policy."


def test_state_and_overview_redacted_without_passcode(client):
    _below_floor_package()
    for path in ("/api/state", "/api/overview", "/api/growth/adsales", "/api/growth/campaigns", "/api/supply", "/api/relationships"):
        body = client.get(path).text
        assert not LEAK.search(body), path
        assert client.get(path, headers={"x-demo-passcode": "wrong"}).headers.get("x-passcode-invalid") == "1"
    st = client.get("/api/state").json()
    assert st["approvals"], "demo needs pending approvals"
    assert all(a["payload"].get("check", {}).get("limit") is None for a in st["approvals"])
    assert "Outside policy" in json.dumps(st["approvals"]) or "Within policy" in json.dumps(st["approvals"])


def test_full_detail_with_passcode(client):
    _below_floor_package()
    st = client.get("/api/state", headers=H).json()
    limits = [a["payload"]["check"].get("limit") for a in st["approvals"] if a["payload"].get("check")]
    assert any(x is not None for x in limits)
    ads = client.get("/api/growth/adsales", headers=H).text
    assert "rate_card_inr" in ads and "floor_inr" in ads
    assert "rate_card_inr" not in client.get("/api/growth/adsales").text


def test_cache_does_not_leak_between_callers(client):
    assert "floor_inr" in client.get("/api/growth/adsales", headers=H).text
    assert "floor_inr" not in client.get("/api/growth/adsales").text
    assert "floor_inr" in client.get("/api/growth/adsales", headers=H).text


def test_no_passcode_configured_means_full_detail_locally(monkeypatch):
    monkeypatch.delenv("DEMO_PASSCODE", raising=False)
    with TestClient(app) as c:
        assert "floor_inr" in c.get("/api/growth/adsales").text


def test_ws_events_redacted_until_auth(client):
    _below_floor_package()
    from categorydesk import bus

    ev = {"type": "approval", "row": {"payload": {"check": {"ok": False, "rule": "negotiation.margin_floor_pct", "limit": 25, "value": 12}, "floor_inr": 9}}}
    with client.websocket_connect("/ws/events") as ws:
        bus.publish(ev)
        got = ws.receive_json()
        assert LEAK.search(json.dumps(got)) is None and "floor_inr" not in json.dumps(got)
        ws.send_text(json.dumps({"type": "auth", "passcode": "nope"}))
        bus.publish(ev)
        assert "floor_inr" not in json.dumps(ws.receive_json())
        ws.send_text(json.dumps({"type": "auth", "passcode": PC}))
        bus.publish(ev)
        full = ws.receive_json()
        assert "floor_inr" in json.dumps(full)


def test_seeded_state_still_readable_by_judges(client):
    seed.reset()
    st = client.get("/api/state").json()
    assert "approvals" in st and "events" in st

"""Store behaviour that must hold on both backends, plus the demo gate and spend caps."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from categorydesk import bus, gate
from categorydesk.main import app
from categorydesk.store import get_store
from categorydesk.tools import common

HDR = {"X-Demo-Passcode": "123456"}


def test_transaction_rolls_back_on_error():
    st = get_store()

    def boom(t):
        t.update("dock_slots", "SL-1130", {"po_id": "PO-2041"})
        t.update("purchase_orders", "PO-2041", {"slot_id": "SL-1130"})
        raise RuntimeError("halfway")

    with pytest.raises(RuntimeError):
        st.transaction(boom)
    assert st.get("dock_slots", "SL-1130")["po_id"] is None
    assert st.get("purchase_orders", "PO-2041")["slot_id"] == "SL-1000"


def test_event_ids_increase_and_restart_after_reset():
    from categorydesk import seed

    a = common.log_event(None, "x", "tool", "a")["id"]
    b = common.log_event(None, "x", "tool", "b")["id"]
    assert b == a + 1
    seed.reset()
    assert common.log_event(None, "x", "tool", "c")["id"] == 1


def test_find_ordering_and_filters():
    st = get_store()
    assert [s["start"] for s in st.find("dock_slots", {"po_id": None}, order_by="start")] == ["11:30", "14:00"]
    ev = [common.log_event(None, "x", "tool", f"t{i}")["id"] for i in range(5)]
    assert [e["id"] for e in st.find("events", order_by="id", desc=True, limit=3)] == ev[::-1][:3]
    assert st.get("terms", {"vendor_id": "V-PAW"})["credit_days"] == 45
    assert st.get("category_metrics", {"subcategory": "treats", "week": "2026-W48"})["growth_pct"] == -12.0


def test_json_columns_are_objects():
    st = get_store()
    assert st.get("brand_applications", "APP-PAW")["docs"]["fssai_licence"] == "missing"
    assert st.find("memories", {"counterparty_id": "DRV-07"})[0]["entry"]["preferences"]


def test_remote_bus_delivers_each_event_once(fresh_db):
    if fresh_db != "firestore":
        pytest.skip("listener relay is Firestore-only")
    st = get_store()
    assert st.remote_bus

    async def go():
        q = bus.subscribe()
        stop = st.start_listeners(common.relay)
        common.log_event(None, "harbor", "tool", "hello")
        got = [await asyncio.wait_for(q.get(), 2) for _ in range(2)]
        await asyncio.sleep(0.05)
        extra = q.qsize()
        stop()
        bus.unsubscribe(q)
        return got, extra

    got, extra = asyncio.run(go())
    assert got[0]["type"] == "event" and got[0]["event"]["title"] == "hello"
    assert got[1]["type"] == "state_changed" and extra == 0


def test_passcode_gate_rest(monkeypatch):
    monkeypatch.setenv("DEMO_PASSCODE", "123456")
    with TestClient(app) as c:
        s = c.get("/api/state").json()
        assert s["passcode_required"] is True and s["pos"]
        assert c.post("/api/reset").status_code == 401
        assert c.post("/api/reset", headers={"X-Demo-Passcode": "000000"}).status_code == 401
        assert c.post("/api/reset", headers=HDR).status_code == 200
        assert c.post("/api/events/1/undo").status_code == 401
        assert c.post("/api/approvals/APR-X", json={"decision": "approve"}).status_code == 401
        assert c.post("/api/auth", json={"passcode": "123456"}).json()["ok"] is True
        assert c.post("/api/auth", json={"passcode": "nope"}).json()["ok"] is False


def _start(ws, **extra):
    ws.send_text(json.dumps({"type": "start", "agent": "harbor", "counterparty_id": "DRV-07", **extra}))


def test_passcode_gate_call(monkeypatch):
    monkeypatch.setenv("DEMO_PASSCODE", "123456")
    with TestClient(app) as c:
        with c.websocket_connect("/ws/call") as ws:
            _start(ws)
            assert "passcode" in ws.receive_json()["message"].lower()
        with c.websocket_connect("/ws/call") as ws:
            _start(ws, passcode="123456")
            assert ws.receive_json()["type"] == "call_started"
            ws.send_text(json.dumps({"type": "stop"}))
            while ws.receive_json()["type"] != "call_ended":
                pass


def test_call_time_limit_hangs_up(monkeypatch):
    monkeypatch.setenv("MAX_CALL_MINUTES", "0.02")  # 1.2 s
    with TestClient(app) as c, c.websocket_connect("/ws/call") as ws:
        _start(ws)
        msgs = []
        while not msgs or msgs[-1]["type"] != "call_ended":
            msgs.append(ws.receive_json())
    assert any(m["type"] == "error" and "time limit" in m["message"] for m in msgs)
    assert get_store().get("usage", gate.today())["call_seconds"] > 0


def test_daily_cap_refuses_new_calls(monkeypatch):
    monkeypatch.setenv("MAX_CALL_MINUTES_PER_DAY", "1")
    gate.record_call(61)
    assert gate.remaining_today_seconds() < 0
    with TestClient(app) as c, c.websocket_connect("/ws/call") as ws:
        _start(ws)
        assert "budget" in ws.receive_json()["message"].lower()
    c2 = TestClient(app)
    with c2:
        assert c2.post("/api/reset").status_code == 200
    assert get_store().get("usage", gate.today())["call_seconds"] >= 61  # reset must not clear the cap

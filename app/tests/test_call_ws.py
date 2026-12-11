
from fastapi.testclient import TestClient

from categorydesk.main import app
from categorydesk.store import get_store as S


def drain_until(ws, kind):
    seen = []
    while True:
        m = ws.receive_json()
        seen.append(m)
        if m["type"] == kind and (kind != "transcript" or m["final"]):
            return seen


def say(ws, text):
    ws.send_json({"type": "text", "text": text})


def test_rest_basics():
    with TestClient(app) as c:
        s = c.get("/api/state").json()
        assert s["mode"] == "mock" and len(s["pos"]) == 4 and s["memories"][0]["counterparty_id"] == "DRV-07"
        assert next(a for a in s["applications"] if a["brand"] == "PawPure")["docs"]["fssai_licence"] == "missing"
        ag = {a["id"]: a for a in c.get("/api/agents").json()}
        assert set(ag) == {"compass", "beacon", "anchor", "harbor"}
        assert "DRV-07" in [x["id"] for x in ag["harbor"]["counterparties"]]
        assert c.post("/api/approvals/NOPE", json={"decision": "approve"}).status_code == 404
        assert c.post("/api/events/9999/undo").status_code == 409
        assert c.post("/api/reset").json()["ok"]


def test_full_harbor_call():
    with TestClient(app) as c:
        with c.websocket_connect("/ws/events") as evws:
            with c.websocket_connect("/ws/call") as ws:
                ws.send_json({"type": "start", "agent": "harbor", "counterparty_id": "DRV-07", "task_id": None})
                started = ws.receive_json()
                assert started["type"] == "call_started" and started["mode"] == "mock"
                assert "prefers Hindi" in started["memory"]["preferences"]
                first = drain_until(ws, "transcript")
                assert any(m["type"] == "tool" and m["name"] == "get_po" for m in first)
                ws.send_bytes(b"\x00\x00" * 320)  # audio frames are accepted
                say(ws, "bhaiya traffic hai, 11 baje tak pahunchunga")
                msgs = drain_until(ws, "transcript")
                assert any(m["type"] == "tool" and m["name"] == "get_free_slots" for m in msgs)
                assert any(m["type"] == "latency" for m in msgs)
                assert "11:30" in msgs[-1]["text"] and msgs[-1]["final"] and msgs[-1]["role"] == "agent"
                say(ws, "haan kar do")
                msgs = drain_until(ws, "transcript")
                r = next(m for m in msgs if m["type"] == "tool" and m["name"] == "reschedule_slot")
                assert r["result"]["ok"]
                say(ws, "bhaiya 80 carton hain, 100 nahi")
                msgs = drain_until(ws, "transcript")
                flag = next(m for m in msgs if m["type"] == "tool" and m["name"] == "flag_short_shipment")
                assert flag["result"]["approval_required"]
                assert flag["result"]["label"] == "shortage limit 10%"
                assert "inward." not in msgs[-1]["text"] and "shortage limit 10%" in msgs[-1]["text"]
                say(ws, "ok bye")
                msgs = drain_until(ws, "call_ended")
                assert msgs[-1]["memory"]["summary"]
            # call over: PO moved, approval pending, memory written
            po = S().one("purchase_orders", {"id": "PO-2041"})
            assert po["slot_id"] == "SL-1130" and po["status"] == "rescheduled"
            aps = S().find("approvals")
            assert len(aps) == 1 and aps[0]["status"] == "pending" and aps[0]["rule"] == "inward.short_shipment_tolerance_pct"
            mems = S().find("memories", {"counterparty_id": "DRV-07"}, order_by="ts")
            assert len(mems) == 2
            entry = mems[-1]["entry"]
            assert "11:30" in entry["summary"] and "short" in entry["summary"].lower()
            assert any("awaiting manager approval" in i and "20" in i for i in entry["open_issues"])
            assert any("Manager decision pending" in c["text"] for c in entry["commitments"])
            assert "prefers Hindi" in entry["preferences"]
            # events broadcast
            got = []
            while True:
                m = evws.receive_json()
                got.append(m)
                if m["type"] == "state_changed" and any(g["type"] == "approval" for g in got) and any(
                    g["type"] == "event" and g["event"]["title"].startswith("Call ended") for g in got
                ):
                    break
            titles = [g["event"]["title"] for g in got if g["type"] == "event"]
            assert any(t.startswith("reschedule_slot PO-2041") and "11:30" in t for t in titles)
            assert any(t.startswith("get_po PO-2041") for t in titles)
            ap = next(g["approval"] for g in got if g["type"] == "approval")
            assert ap["payload"]["check"]["rule"] == "inward.short_shipment_tolerance_pct" and ap["payload"]["po_id"] == "PO-2041"
        # approve over REST applies the held write; undo restores
        aid = aps[0]["id"]
        r = c.post(f"/api/approvals/{aid}", json={"decision": "approve", "note": "ok"})
        assert r.status_code == 200
        assert S().one("purchase_orders", {"id": "PO-2041"})["qty_dispatched"] == 80
        ev = [e for e in c.get("/api/state").json()["events"] if e["type"] == "write" and "approval" in e["title"]][-1]
        assert c.post(f"/api/events/{ev['id']}/undo").status_code == 200
        assert S().one("purchase_orders", {"id": "PO-2041"})["qty_dispatched"] == 100


def test_client_stop_ends_call_cleanly():
    with TestClient(app) as c, c.websocket_connect("/ws/call") as ws:
        ws.send_json({"type": "start", "agent": "beacon", "counterparty_id": "PAWPURE"})
        assert ws.receive_json()["type"] == "call_started"
        say(ws, "haan Friday tak bhej dunga")
        drain_until(ws, "transcript")
        drain_until(ws, "transcript")
        ws.send_json({"type": "stop"})
        end = drain_until(ws, "call_ended")[-1]
        assert end["memory"]["commitments"][0]["text"] == "Send fssai_licence"
    assert S().one("brand_applications", {"id": "APP-PAW"})["status"] == "conditional"


def _assert_clean_close(ws):
    """After call_ended: a final `closing` message, then a normal close frame (1000), never an abrupt drop."""
    import pytest
    from starlette.websockets import WebSocketDisconnect

    m = ws.receive_json()
    assert m == {"type": "closing", "code": 1000, "reason": "call ended", "call_id": m["call_id"]}
    with pytest.raises(WebSocketDisconnect) as e:
        ws.receive_json()
    assert e.value.code == 1000


def test_server_closes_cleanly_after_end_call():
    with TestClient(app) as c, c.websocket_connect("/ws/call") as ws:
        ws.send_json({"type": "start", "agent": "compass", "counterparty_id": "MGR-01"})
        ws.receive_json()
        drain_until(ws, "transcript")
        say(ws, "bye")  # the agent decides to end the call (end_call tool): no client stop is sent
        seen = drain_until(ws, "call_ended")
        assert any(m["type"] == "tool" and m["name"] == "end_call" for m in seen)
        _assert_clean_close(ws)


def test_server_closes_cleanly_after_client_stop():
    with TestClient(app) as c, c.websocket_connect("/ws/call") as ws:
        ws.send_json({"type": "start", "agent": "harbor", "counterparty_id": "DRV-07"})
        ws.receive_json()
        drain_until(ws, "transcript")
        ws.send_json({"type": "stop"})
        drain_until(ws, "call_ended")
        _assert_clean_close(ws)


def test_unknown_agent_errors():
    with TestClient(app) as c, c.websocket_connect("/ws/call") as ws:
        ws.send_json({"type": "start", "agent": "nope", "counterparty_id": "X"})
        assert ws.receive_json()["type"] == "error"


def test_compass_anchor_paths():
    with TestClient(app) as c:
        with c.websocket_connect("/ws/call") as ws:
            ws.send_json({"type": "start", "agent": "compass", "counterparty_id": "MGR-01"})
            ws.receive_json()
            first = drain_until(ws, "transcript")[-1]
            assert "-12" in first["text"]
            say(ws, "PawPure ko onboard karo")
            drain_until(ws, "transcript")
            say(ws, "bye")
            drain_until(ws, "call_ended")
        assert S().one("tasks", {"agent": "beacon"})
        with c.websocket_connect("/ws/call") as ws:
            ws.send_json({"type": "start", "agent": "anchor", "counterparty_id": "PAWPURE"})
            ws.receive_json()
            drain_until(ws, "transcript")
            say(ws, "mera offer 26% margin, 5% promo, 45 din credit")
            drain_until(ws, "transcript")
            say(ws, "haan record karo")
            msgs = drain_until(ws, "transcript")
            assert any(m["type"] == "tool" and m["result"].get("approval_required") for m in msgs)
            ws.send_json({"type": "stop"})
            drain_until(ws, "call_ended")
        assert S().one("approvals", {"kind": "agreement"})

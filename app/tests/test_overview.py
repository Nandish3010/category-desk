"""Command center (/api/overview): every metric comes from store rows; runs on both store backends (conftest)."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from categorydesk import clock, db, overview, seed
from categorydesk.growth import service
from categorydesk.main import app
from categorydesk.session import make_ctx
from categorydesk.store import get_store as S
from categorydesk.tools import common
from categorydesk.tools.common import run_tool


@pytest.fixture(autouse=True)
def with_activity_seed(fresh_db, monkeypatch):
    """conftest turns the call-history seed off (DEMO_HISTORY=0) for other tests; turn it back on and re-seed."""
    monkeypatch.setenv("DEMO_HISTORY", "1")
    seed.reset()


KEYS = {"today", "generated_at", "headline", "actions", "agents", "focus", "sources"}
AGENT_KEYS = {"id", "name", "role", "status", "calls_today", "calls_total", "tasks_done", "tasks_open", "actions_done", "success_rate",
              "success_basis", "avg_latency_ms", "latency_calls", "value", "last_call", "focus", "default_counterparty_id"}  # fmt: skip


def get():
    return overview.build_overview()


def agent(o, aid):
    return next(a for a in o["agents"] if a["id"] == aid)


def ids(o, kind=None):
    return [a["id"] for a in o["actions"] if kind is None or a["kind"] == kind]


def test_endpoint_returns_contract_keys():
    with TestClient(app) as c:
        r = c.get("/api/overview")
    assert r.status_code == 200
    o = r.json()
    assert KEYS <= set(o) and o["today"] == clock.now().date().isoformat()
    assert {a["id"] for a in o["agents"]} == {"anchor", "beacon", "compass", "harbor"}
    assert all(AGENT_KEYS <= set(a) for a in o["agents"])
    assert set(o["headline"]) == {"actions", "calls_today", "calls_sample", "value_text", "at_risk"}
    assert o["headline"]["actions"] == len(o["actions"])
    assert "errors" not in o


def test_seed_has_history_and_no_tasks():
    o = get()
    assert all(agent(o, a)["calls_total"] >= 2 for a in ("anchor", "beacon", "harbor", "compass"))
    assert o["headline"]["calls_today"] == sum(a["calls_today"] for a in o["agents"])
    assert S().find("tasks") == []
    assert S().find("g_packages") == [] and S().find("g_outbox") == [] and S().find("g_campaigns") == []
    assert all(agent(o, a)["last_call"]["summary"] for a in ("anchor", "beacon", "harbor", "compass"))


def test_overdue_promise_appears_ours_is_high():
    o = get()
    p = next(a for a in o["actions"] if a["id"] == "promise:PRM-SEED14")  # ours, due 3 days ago, open
    assert p["kind"] == "overdue_promise" and p["severity"] == "high"
    assert p["buttons"][0]["op"] == "open_call" and p["counterparty_id"] == "BR-02"
    S().update("promises", "PRM-SEED14", {"status": "kept"})
    assert "promise:PRM-SEED14" not in ids(get())
    S().put("promises", {"id": "PRM-T1", "counterparty_id": "BR-02", "direction": "theirs", "text": "Send samples", "status": "open",
                         "due": (clock.now().date() - timedelta(days=1)).isoformat(), "call_id": None, "ts": db.now()})  # fmt: skip
    t = next(a for a in get()["actions"] if a["id"] == "promise:PRM-T1")
    assert t["severity"] == "medium"
    S().put(
        "promises",
        {**S().get("promises", "PRM-T1"), "due": (clock.now().date() + timedelta(days=2)).isoformat()},
    )
    assert "promise:PRM-T1" not in ids(get())  # not due yet


def test_approval_appears_and_disappears_after_decide():
    o = get()
    aps = [a for a in o["actions"] if a["kind"] == "approval"]
    assert len(aps) == 1
    a = aps[0]
    assert a["rule"] == "negotiation.margin_floor_pct" and a["recommendation"] and a["agent"] == "anchor"
    assert {b["op"] for b in a["buttons"]} >= {"approve", "reject"}
    apid = a["id"].split(":")[1]
    r = common.decide_approval_row(apid, "approve")  # the seeded approval is genuinely approvable
    assert r["ok"], r
    o2 = get()
    assert (
        a["id"] not in ids(o2) and o2["headline"]["actions"] == o["headline"]["actions"] - 2
    )  # the approval and its escalated call
    assert not [
        x for x in o2["actions"] if x["id"].endswith(":escalated")
    ]  # no longer escalated once decided


def test_approval_reject_also_clears():
    apid = next(a["id"] for a in get()["actions"] if a["kind"] == "approval").split(":")[1]
    assert common.decide_approval_row(apid, "reject")["ok"]
    assert not [a for a in get()["actions"] if a["kind"] == "approval"]


def test_latency_average_comes_from_call_ended_events():
    lists = [
        e["payload"]["latency_ms"]
        for e in S().find("events")
        if e["agent"] == "anchor" and e["title"].startswith("Call ended")
    ]
    flat = [v for lst in lists for v in lst]
    a = agent(get(), "anchor")
    assert a["latency_calls"] == len(lists) and a["avg_latency_ms"] == round(sum(flat) / len(flat))
    common.log_event(
        "CALL-X", "anchor", "call", "Call ended: Anchor ↔ X", {"summary": "x", "latency_ms": [20000] * 10}
    )
    flat2 = [*flat, *[20000] * 10]
    b = agent(get(), "anchor")
    assert b["latency_calls"] == len(lists) + 1 and b["avg_latency_ms"] == round(sum(flat2) / len(flat2))
    assert b["status"] == "watch" and "response time" in b["focus"]


def test_success_rate_and_null_safety_without_calls():
    o = get()
    h = agent(o, "harbor")
    assert (
        h["success_rate"] == 67 and "2 of 3" in h["success_basis"]
    )  # the seeded driver call that dropped produced nothing
    st = S()
    for c in st.find("calls"):
        st.delete("calls", c["id"])
    for e in st.find("events"):
        st.delete("events", e["id"])
    o = get()
    for a in o["agents"]:
        assert a["success_rate"] is None and a["avg_latency_ms"] is None and a["latency_calls"] == 0
        assert a["calls_total"] == 0 and a["last_call"] is None and a["actions_done"] == 0
    assert o["headline"]["calls_today"] == 0 and "errors" not in o


def test_success_alert_when_most_calls_produce_nothing():
    st = S()
    for i in range(3):
        st.put("calls", {"id": f"CALL-N{i}", "agent": "beacon", "counterparty_id": "PAWPURE", "task_id": None, "mode": "mock",
                         "started": db.now(), "ended": db.now(), "transcript": [{"role": "agent", "text": "hi"}]})  # fmt: skip
    b = agent(get(), "beacon")
    assert b["success_rate"] == 40 and b["status"] == "alert"  # 2 of 5 ended calls
    assert agent(get(), "harbor")["status"] != "alert"


def test_call_issues_dropped_empty_and_escalation_undo():
    st = S()
    long_ago = (clock.now() - timedelta(hours=2)).isoformat(timespec="seconds")
    st.put("calls", {"id": "CALL-DROP", "agent": "harbor", "counterparty_id": "DRV-07", "task_id": None, "mode": "mock",
                     "started": long_ago, "ended": None, "transcript": []})  # fmt: skip
    st.put("calls", {"id": "CALL-LIVE", "agent": "harbor", "counterparty_id": "DRV-07", "task_id": None, "mode": "mock",
                     "started": db.now(), "ended": None, "transcript": []})  # still running: not an issue  # fmt: skip
    st.put("calls", {"id": "CALL-EMPTY", "agent": "beacon", "counterparty_id": "PAWPURE", "task_id": None, "mode": "mock",
                     "started": long_ago, "ended": db.now(), "transcript": []})  # fmt: skip
    # an undoable write inside the escalated call -> an Undo button
    ev = common.log_event("CALL-ACT01", "anchor", "write", "w", {}, {"restore": [], "delete": []})
    o = get()
    assert "call:CALL-DROP:dropped" in ids(o, "call_issue") and "call:CALL-EMPTY:empty" in ids(
        o, "call_issue"
    )
    assert not [i for i in ids(o) if "CALL-LIVE" in i]
    esc = next(a for a in o["actions"] if a["id"] == "call:CALL-ACT01:escalated")
    assert {b["op"] for b in esc["buttons"]} == {"open_call", "undo"}
    assert next(b for b in esc["buttons"] if b["op"] == "undo")["event_id"] == ev["id"]
    assert ev["id"]


def test_held_booking_appears_with_confirm_link_then_clears_on_confirm():
    ctx = make_ctx("compass", "PAWPURE-MKT", call_id="CALL-HOLD")
    pid = run_tool(ctx, "build_asset_package", {"brand": "PawPure", "budget_inr": 150_000})["package_id"]
    run_tool(ctx, "quote_package", {"package": pid, "discount_pct": 5})
    assert run_tool(ctx, "book_assets", {"package": pid, "confirmed": True})["ok"]
    o = get()
    assert f"held_booking:{pid}" in ids(o, "held_booking")
    service.finalize_call_deals("CALL-HOLD")
    o = get()
    h = next(a for a in o["actions"] if a["id"] == f"held_booking:{pid}")
    ops = {b["op"]: b for b in h["buttons"]}
    assert ops["open_view"]["view"] == "growth" and ops["link"]["href"].startswith("/api/adsales/confirm/")
    assert ops["open_call"]["agent"] == "compass" and ops["open_call"]["counterparty_id"] == "PAWPURE-MKT"
    assert h["due"] and h["severity"] == "medium"
    assert agent(o, "compass")["value"]["sub"].startswith("via Compass") and o["headline"][
        "value_text"
    ].endswith("awaiting confirmation")
    token = ops["link"]["href"].rsplit("/", 1)[1]
    assert service.confirm_booking(token)["ok"]
    o = get()
    assert f"held_booking:{pid}" not in ids(o) and o["headline"]["value_text"].endswith("ad revenue booked")
    assert agent(o, "compass")["value"]["display"] != "₹0"


def test_agent_values_come_from_rows():
    o = get()
    assert (
        agent(o, "anchor")["value"]["display"] == "26.5%"
    )  # two agreed terms: 27 and 26; the 22% offer is not agreed
    assert agent(o, "anchor")["value"]["sub"].endswith("target 28%")
    assert agent(o, "beacon")["value"]["display"] == "0 of 3"
    S().update("brand_applications", "APP-MUN", {"status": "approved"})
    assert agent(get(), "beacon")["value"]["display"] == "1 of 3"
    from categorydesk import (
        performance,  # the headline is the PO-weighted OTIF of the vendor scorecards (same numbers the agents quote)
    )

    scs = [performance.vendor_scorecard(v["id"])["overall"] for v in S().find("vendors")]
    pct = round(sum(o_["otif_pct"] * o_["pos"] for o_ in scs) / sum(o_["pos"] for o_ in scs))
    assert agent(o, "harbor")["value"]["display"] == f"{pct}%"
    S().delete("terms", "V-WHI")
    S().delete("terms", "V-MUN")
    a = agent(get(), "anchor")["value"]
    assert a["display"] is None and a["progress"] is None


def test_dispute_due_soon_is_an_action():
    assert "dispute:DSP-2207" not in ids(get())  # seeded next step is 3 days out
    S().update(
        "disputes", "DSP-2207", {"next_step_date": (clock.now().date() + timedelta(days=2)).isoformat()}
    )
    o = get()
    assert "errors" not in o, o["errors"]
    assert next(a for a in o["actions"] if a["id"] == "dispute:DSP-2207")["severity"] == "medium"
    S().update(
        "disputes", "DSP-2207", {"next_step_date": (clock.now().date() - timedelta(days=1)).isoformat()}
    )
    assert next(a for a in get()["actions"] if a["id"] == "dispute:DSP-2207")["severity"] == "high"


def test_focus_is_ranked_capped_and_has_each_kind():
    o = get()
    f = o["focus"]
    assert 1 <= len(f) <= 8 and [x["rank"] for x in f] == list(range(1, len(f) + 1))
    assert (
        f[0]["kind"] == "relationship" and "Munchkin" in f[0]["title"] and f[0]["button"]["op"] == "open_call"
    )
    kinds = {x["kind"] for x in f}
    assert {"relationship", "po"} <= kinds
    assert o["headline"]["at_risk"] == 1


def test_one_failing_section_does_not_break_the_endpoint(monkeypatch):
    def boom(ctx):
        raise RuntimeError("nope")

    monkeypatch.setattr(overview, "_dispute_actions", boom)
    monkeypatch.setattr(overview, "_po_focus", boom)
    with TestClient(app) as c:
        r = c.get("/api/overview")
    assert r.status_code == 200
    o = r.json()
    assert "actions.disputes" in o["errors"] and "focus.pos" in o["errors"]
    assert o["agents"] and o["actions"]


def test_seed_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("DEMO_HISTORY", "0")
    seed.reset()
    assert S().find("calls") == [] and S().find("events") == [] and S().find("approvals") == []
    o = get()  # an empty store still renders
    assert all(a["success_rate"] is None for a in o["agents"]) and "errors" not in o


# ---------------- Harbor: OTIF, fill, orders ----------------


def _set_deliveries(rows):
    """Replace every delivery row with controlled ones: (counterparty_id, days_ago, data)."""
    st = S()
    for r in st.find("po_history"):  # these tests exercise the delivery-event fallback; the scorecard path has its own test below
        st.delete("po_history", r["id"])
    for r in st.find("rel_events", {"kind": "delivery"}):
        st.delete("rel_events", r["id"])
    for i, (cp, ago, data) in enumerate(rows):
        ts = (clock.now() - timedelta(days=ago)).isoformat()
        st.put("rel_events", {"id": f"REL-T{i:02d}", "counterparty_id": cp, "ts": ts, "kind": "delivery", "data": data})


def test_harbor_otif_math_and_vendor_ordering():
    _set_deliveries([
        ("V-WHI", 5, {"qty": 10, "on_time": True, "fill_pct": 100, "grn_delay_days": 0}),   # OTIF
        ("V-WHI", 9, {"qty": 10, "on_time": True, "fill_pct": 95, "grn_delay_days": 1}),    # OTIF (at the 95% in-full line)
        ("V-WHI", 12, {"qty": 10, "on_time": False, "fill_pct": 100}),                      # late
        ("V-WHI", 15, {"qty": 10, "on_time": True, "fill_pct": 90}),                        # short
        ("BR-02", 6, {"qty": 10, "on_time": True, "fill_pct": 80, "grn_delay_days": 2}),    # short
        ("BR-02", 8, {"qty": 10, "on_time": False, "fill_pct": 100}),                       # late
        ("BR-02", 400, {"qty": 10, "on_time": True, "fill_pct": 100}),                      # outside the 90-day window
        ("DRV-07", 4, {"qty": 10, "on_time": True, "fill_pct": 100}),                       # driver: not a vendor row
        ("PAWPURE", 3, {"qty": 10, "on_time": True}),                                       # no fill_pct: not in OTIF
    ])
    h = agent(get(), "harbor")
    inw = h["inward"]
    assert inw["deliveries"] == 7 and inw["target_otif_pct"] == 90  # vendor rows only: the driver row is left out
    assert inw["otif_pct"] == pytest.approx(100 * 2 / 6, abs=0.1)  # WHI x2, over the 6 vendor rows with both fields
    assert inw["on_time_pct"] == pytest.approx(100 * 5 / 7, abs=0.1)
    assert inw["fill_pct"] == pytest.approx((100 + 95 + 100 + 90 + 80 + 100) / 6, abs=0.1)
    assert inw["grn_delay_days"] == pytest.approx(1.0)
    names = [v["vendor_id"] for v in inw["vendors"]]
    assert names[:2] == ["V-MUN", "V-WHI"]  # worst OTIF first
    mun, whi = inw["vendors"][0], inw["vendors"][1]
    assert mun["otif_pct"] == 0 and mun["deliveries"] == 2 and mun["fill_pct"] == 90 and mun["on_time_pct"] == 50
    assert whi["otif_pct"] == 50 and whi["deliveries"] == 4 and whi["below_target"]
    assert {v["vendor_id"] for v in inw["vendors"]} == {"V-MUN", "V-WHI", "V-PAW"}  # no driver or warehouse rows
    paw = next(v for v in inw["vendors"] if v["vendor_id"] == "V-PAW")
    assert paw["otif_pct"] is None and paw["on_time_pct"] == 100 and paw["below_target"] is False
    assert inw["vendors"][-1]["vendor_id"] == "V-PAW"  # a vendor without OTIF data sorts last
    v = h["value"]
    assert v["label"] == "OTIF (on time, in full)" and v["display"] == "33%" and v["progress"] == 0.33
    assert "target 90%" in v["sub"] and "7 deliveries" in v["sub"]
    assert h["status"] == "watch" and h["focus"].startswith("Munchkin Naturals OTIF 0% (target 90%)")
    assert "fill 90%" in h["focus"] and "on time 50%" in h["focus"]
    assert all("inward" not in agent(get(), a) for a in ("anchor", "beacon", "compass"))
    assert {"harbor_otif", "harbor_fill", "harbor_orders"} <= set(get()["sources"])


def test_harbor_otif_at_target_is_ok_and_focus_gets_otif_why():
    _set_deliveries([("V-WHI", 5 + i, {"qty": 10, "on_time": True, "fill_pct": 99}) for i in range(5)])
    h = agent(get(), "harbor")
    assert h["inward"]["otif_pct"] == 100 and h["value"]["display"] == "100%"
    assert h["inward"]["vendors"][0]["below_target"] is False
    assert not (h["focus"] or "").startswith("Munchkin")
    _set_deliveries([("BR-02", 5, {"qty": 10, "on_time": False, "fill_pct": 100})])
    o = get()
    mun = [f for f in o["focus"] if "Munchkin" in f["title"] and f["kind"] in ("relationship", "po")]  # stock and price items name Munchkin SKUs too
    assert mun and all("OTIF 0% vs 90% target" in f["why"] for f in mun)
    assert len({f["title"] for f in o["focus"]}) == len(o["focus"])  # no duplicate items


def test_harbor_orders_match_purchase_orders():
    pos = S().find("purchase_orders")
    o = agent(get(), "harbor")["inward"]["orders"]
    open_ = [p for p in pos if p["status"] not in ("received", "grn_done")]
    now = clock.now()
    assert o["open"] == len(open_) and o["received"] == len(pos) - len(open_)
    assert o["in_transit"] == sum(1 for p in pos if p["status"] == "dispatched")
    assert o["no_driver"] == sum(1 for p in open_ if p["status"] in ("raised", "dispatched") and not p["driver_id"])
    assert o["units_ordered"] == sum(p["qty_ordered"] for p in pos)
    assert o["units_received"] == sum(p["qty_received"] for p in pos)
    assert o["order_fill_pct"] == pytest.approx(100 * sum(p["qty_dispatched"] for p in open_) / sum(p["qty_ordered"] for p in open_), abs=0.1)
    # a PO landing in 3 hours is due within 24 h; one landing in 3 days is not
    S().update("purchase_orders", "PO-2041", {"eta": (now + timedelta(hours=3)).isoformat()})
    S().update("purchase_orders", "PO-2038", {"eta": (now + timedelta(days=3)).isoformat()})
    S().update("purchase_orders", "PO-2039", {"eta": (now + timedelta(days=3)).isoformat()})
    S().update("purchase_orders", "PO-2040", {"eta": (now + timedelta(days=3)).isoformat(), "status": "grn_done", "qty_received": 80})
    o = agent(get(), "harbor")["inward"]["orders"]
    assert o["due_24h"] == 1 and o["open"] == 3 and o["received"] == 1 and o["units_received"] == 80
    assert o["no_driver"] == 2  # PO-2038 and PO-2039 have no driver


def test_harbor_null_without_deliveries_or_orders():
    _set_deliveries([])
    for p in S().find("purchase_orders"):
        S().delete("purchase_orders", p["id"])
    o = get()
    h = agent(o, "harbor")
    assert h["value"]["display"] is None and h["value"]["progress"] is None
    inw = h["inward"]
    assert inw["otif_pct"] is None and inw["on_time_pct"] is None and inw["fill_pct"] is None and inw["grn_delay_days"] is None
    assert inw["deliveries"] == 0 and inw["vendors"] == []
    assert inw["orders"]["open"] == 0 and inw["orders"]["order_fill_pct"] is None
    assert h["status"] != "watch" or "OTIF" not in (h["focus"] or "")
    assert "errors" not in o


def test_overview_vendor_numbers_equal_the_agent_scorecard():
    from categorydesk import performance

    inw = agent(get(), "harbor")["inward"]
    assert inw["vendors"], "seeded vendors have order history"
    for v in inw["vendors"]:
        sc = performance.vendor_scorecard(v["vendor_id"])
        assert v["otif_pct"] == sc["overall"]["otif_pct"] and v["fill_pct"] == sc["overall"]["fill_rate_pct"]
        assert v["on_time_pct"] == sc["overall"]["on_time_pct"] and v["deliveries"] == sc["overall"]["pos"]

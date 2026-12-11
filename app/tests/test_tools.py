from categorydesk import memory
from categorydesk.session import make_ctx
from categorydesk.store import get_store as S
from categorydesk.tools import common
from categorydesk.tools.common import run_tool


def call(who, name, cp="DRV-07", **args):
    return run_tool(make_ctx(who, cp), name, args)


def po():
    return S().one("purchase_orders", {"id": "PO-2041"})


def test_declarations_cover_all_tools():
    from categorydesk import agents

    for a in agents.AGENTS:
        decls = common.declarations(agents.tool_names(a))
        assert len(decls) == len(agents.tool_names(a))
    decl = {d["name"]: d for d in common.declarations(["reschedule_slot"])}["reschedule_slot"]
    assert decl["parameters"]["required"] == ["po_id", "slot_id"]


def test_harbor_reads():
    r = call("harbor", "get_po", po_id="PO-2041")
    assert r["ok"] and r["po"]["qty_ordered"] == 100 and r["slot"]["start"] == "10:00"
    r = call("harbor", "get_free_slots")
    assert [s["start"] for s in r["free_slots"]] == ["11:30", "14:00"]
    r = call("harbor", "get_free_slots", not_before="12:00")
    assert [s["start"] for s in r["free_slots"]] == ["14:00"]


def test_every_write_refuses_without_confirmation():
    cases = [
        ("harbor", "update_dispatch", dict(po_id="PO-2041", qty_dispatched=90)),
        ("harbor", "reschedule_slot", dict(po_id="PO-2041", slot_id="SL-1130")),
        ("harbor", "flag_short_shipment", dict(po_id="PO-2041", qty_actual=80)),
        ("harbor", "notify_warehouse", dict(po_id="PO-2041", message="hi")),
        ("harbor", "record_grn", dict(po_id="PO-2041", qty_received=100)),
        ("anchor", "record_agreement", dict(vendor="V-PAW", margin_pct=28, credit_days=30, moq_units=400)),
        ("beacon", "mark_doc_promised", dict(application="PawPure", doc="fssai_licence", due_date="2026-12-04")),
        ("beacon", "mark_doc_received", dict(application="PawPure", doc="fssai_licence")),
        ("beacon", "set_onboarding_status", dict(application="PawPure", status="conditional")),
        ("compass", "create_task", dict(agent="beacon", counterparty_id="PAWPURE", goal="x")),
        ("compass", "decide_approval", dict(approval_id="APR-X", decision="approve")),
    ]
    before = (S().find("purchase_orders"), S().find("terms"),
              S().find("brand_applications"), S().find("tasks"))  # fmt: skip
    for who, name, args in cases:
        r = call(who, name, cp="MGR-01" if who == "compass" else "WH-01" if name == "record_grn" else "DRV-07", **args)  # each write by the role that owns it
        assert r["ok"] is False and "read back and get a yes first" in r["error"], name
    after = (S().find("purchase_orders"), S().find("terms"),
             S().find("brand_applications"), S().find("tasks"))  # fmt: skip
    assert before == after
    assert not S().find("approvals")


def test_reschedule_and_undo():
    r = call("harbor", "reschedule_slot", po_id="PO-2041", slot_id="SL-1130", confirmed=True)
    assert r["ok"] and r["new_slot"] == "11:30-12:00"
    p = po()
    assert p["slot_id"] == "SL-1130" and p["status"] == "rescheduled"
    assert S().one("dock_slots", {"id": "SL-1000"})["po_id"] is None
    ev = S().one("events", {"type": "write"}, order_by="id", desc=True)
    assert "reschedule_slot" in ev["title"] and "11:30" in ev["title"]
    assert common.undo_event(ev["id"])["ok"]
    p = po()
    assert p["slot_id"] == "SL-1000" and p["status"] == "raised"
    assert S().one("dock_slots", {"id": "SL-1000"})["po_id"] == "PO-2041"
    assert S().one("dock_slots", {"id": "SL-1130"})["po_id"] is None
    assert not common.undo_event(ev["id"])["ok"]  # already undone


def test_reschedule_to_taken_slot_refused():
    r = call("harbor", "reschedule_slot", po_id="PO-2041", slot_id="SL-1030", confirmed=True)
    assert r["ok"] is False and "inward.slot_capacity" == r["rule"]


def test_short_shipment_within_tolerance_writes():
    r = call("harbor", "flag_short_shipment", po_id="PO-2041", qty_actual=92, confirmed=True)
    assert r["ok"] and po()["qty_dispatched"] == 92


def test_short_shipment_creates_approval_and_apply():
    r = call("harbor", "flag_short_shipment", po_id="PO-2041", qty_actual=80, confirmed=True)
    assert r["approval_required"] and r["rule"] == "inward.short_shipment_tolerance_pct"
    assert po()["qty_dispatched"] == 100  # held
    ap = S().one("approvals", {"id": r["approval_id"]})
    assert ap["status"] == "pending" and ap["rule"] == "inward.short_shipment_tolerance_pct"
    payload = ap["payload"]
    assert payload["check"]["rule"] == ap["rule"] and payload["po_id"] == "PO-2041" and payload["vendor"] == "PawPure"
    res = common.decide_approval_row(r["approval_id"], "approve", "ok")
    assert res["ok"] and po()["qty_dispatched"] == 80
    assert S().one("approvals", {"id": r["approval_id"]})["status"] == "approved"
    ev = S().one("events", {"type": "write"}, order_by="id", desc=True)
    assert common.undo_event(ev["id"])["ok"] and po()["qty_dispatched"] == 100
    assert not common.decide_approval_row(r["approval_id"], "approve")["ok"]  # no double apply


def test_reject_approval_does_not_write():
    r = call("harbor", "flag_short_shipment", po_id="PO-2041", qty_actual=70, confirmed=True)
    assert common.decide_approval_row(r["approval_id"], "reject", "no")["ok"]
    assert po()["qty_dispatched"] == 100


def test_update_dispatch_notify_grn():
    assert call("harbor", "update_dispatch", po_id="PO-2041", qty_dispatched=100, vehicle_no="KA01", confirmed=True)["ok"]
    assert po()["status"] == "dispatched" and po()["vehicle_no"] == "KA01"
    r = call("harbor", "notify_warehouse", po_id="PO-2041", message="Slot moved", confirmed=True)
    t = S().one("tasks", {"id": r["task_id"]})
    assert t["counterparty_id"] == "WH-01"
    r = call("harbor", "record_grn", cp="WH-01", po_id="PO-2041", qty_received=98, confirmed=True)  # the GRN is the warehouse lead's act
    assert r["ok"] and po()["status"] == "grn_done" and po()["qty_received"] == 98
    r = call("harbor", "record_grn", cp="WH-01", po_id="PO-2038", qty_received=30, confirmed=True)
    assert r["approval_required"]


def test_anchor_flow():
    t = call("anchor", "get_vendor_terms", cp="PAWPURE", vendor="PawPure")
    assert t["terms"]["margin_pct"] == 22 and t["terms"]["credit_days"] == 45
    assert call("anchor", "get_targets", cp="MGR-01")["targets"]["margin_floor_pct"] == 25
    assert "margin_floor_pct" not in call("anchor", "get_targets")["targets"]  # a vendor-facing call never gets the floor
    ev = call("anchor", "evaluate_offer", vendor="V-PAW", margin_pct=26, credit_days=45, moq_units=400, promo_funding_pct=5)
    assert ev["within_limits"] is False and ev["violations"][0]["rule"] == "negotiation.max_credit_days"
    r = call("anchor", "record_agreement", vendor="V-PAW", margin_pct=26, credit_days=45, moq_units=400,
             promo_funding_pct=5, confirmed=True)  # fmt: skip
    assert r["approval_required"] and r["rule"] == "negotiation.max_credit_days"
    assert S().one("terms", {"vendor_id": "V-PAW"})["credit_days"] == 45
    # manager approves with 30 days
    res = common.decide_approval_row(r["approval_id"], "approve", "30 + early pay", overrides={"credit_days": 30})
    assert res["ok"]
    t = S().one("terms", {"vendor_id": "V-PAW"})
    assert t["margin_pct"] == 26 and t["credit_days"] == 30 and t["status"] == "agreed"
    ev = S().one("events", {"type": "write"}, order_by="id", desc=True)
    common.undo_event(ev["id"])
    t = S().one("terms", {"vendor_id": "V-PAW"})
    assert t["margin_pct"] == 22 and t["status"] == "offer"


def test_anchor_in_policy_writes_directly():
    r = call("anchor", "record_agreement", vendor="V-PAW", margin_pct=27, credit_days=30, moq_units=400,
             promo_funding_pct=5, confirmed=True)  # fmt: skip
    assert r["ok"] and S().one("terms", {"vendor_id": "V-PAW"})["margin_pct"] == 27
    r = call("anchor", "record_agreement", vendor="V-PAW", margin_pct=23, credit_days=30, moq_units=400, confirmed=True)
    assert r["approval_required"] and r["rule"] == "negotiation.margin_floor_pct"


def test_beacon_flow():
    c = call("beacon", "get_doc_checklist", cp="PAWPURE", application="PawPure")
    assert c["missing"] == ["fssai_licence"]
    r = call("beacon", "set_onboarding_status", application="PawPure", status="conditional", confirmed=True)
    assert r["approval_required"] and r["rule"] == "onboarding.mandatory_docs"
    r = call("beacon", "mark_doc_promised", application="PawPure", doc="fssai_licence", due_date="2026-12-04", confirmed=True)
    assert r["ok"]
    r = call("beacon", "set_onboarding_status", application="PawPure", status="conditional", confirmed=True)
    assert r["ok"]
    app = S().one("brand_applications", {"id": "APP-PAW"})
    assert app["status"] == "conditional" and "promised:2026-12-04" in app["docs"].values()
    r = call("beacon", "set_onboarding_status", application="PawPure", status="approved", confirmed=True)
    assert r["approval_required"]
    assert call("beacon", "mark_doc_received", application="PawPure", doc="fssai_licence", confirmed=True)["ok"]
    r = call("beacon", "set_onboarding_status", application="PawPure", status="approved", confirmed=True)
    assert r["approval_required"] and r["rule"] == "onboarding.manager_approval"  # Beacon only recommends; the manager decides
    assert S().one("brand_applications", {"id": "APP-PAW"})["status"] == "conditional"


def test_compass_tools():
    m = call("compass", "get_category_metrics", cp="MGR-01", subcategory="treats")
    assert m["subcategories"][0]["latest_growth_pct"] == -12
    g = call("compass", "find_assortment_gaps", cp="MGR-01")
    assert g["gaps"][0]["subcategory"] == "grain_free_treats"
    a = call("compass", "list_brand_applications", cp="MGR-01", status="new")
    assert {x["brand"] for x in a["applications"]} >= {"PawPure"}
    r = call("compass", "create_task", cp="MGR-01", agent="beacon", counterparty_id="PAWPURE", goal="Onboard PawPure", confirmed=True)
    assert r["ok"] and S().one("tasks", {"id": r["task_id"]})["agent"] == "beacon"
    ev = S().one("events", {"type": "write"}, order_by="id", desc=True)
    common.undo_event(ev["id"])
    assert not S().find("tasks")
    ap = call("harbor", "flag_short_shipment", po_id="PO-2041", qty_actual=80, confirmed=True)
    ls = call("compass", "list_approvals", cp="MGR-01")
    assert [x["id"] for x in ls["approvals"]] == [ap["approval_id"]]
    d = call("compass", "decide_approval", cp="MGR-01", approval_id=ap["approval_id"], decision="approve", confirmed=True)
    assert d["ok"] and po()["qty_dispatched"] == 80


def test_unknown_tool_and_scope():
    ctx = make_ctx("harbor")
    ctx.allowed_tools = {"get_po"}
    assert not run_tool(ctx, "record_grn", {"po_id": "PO-2041", "qty_received": 1, "confirmed": True})["ok"]


def test_memory_seed_and_mock_write():
    mem = memory.load("DRV-07")
    assert len(mem["entries"]) == 1 and "prefers Hindi" in mem["latest"]["preferences"]
    assert "Hindi" in memory.prompt_text(mem)
    ctx = make_ctx("beacon", "PAWPURE", "CALL-X")
    run_tool(ctx, "mark_doc_promised", {"application": "PawPure", "doc": "fssai_licence", "due_date": "2026-12-04", "confirmed": True})
    import asyncio

    entry = asyncio.run(memory.write_entry(ctx, [{"role": "caller", "text": "haan Friday tak bhej dunga"}]))
    assert entry["commitments"][0]["due"] == "2026-12-04"
    loaded = memory.load("PAWPURE")
    assert loaded["open_commitments"][0]["text"] == "Send fssai_licence"

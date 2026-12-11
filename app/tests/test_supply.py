"""Round 4: replenishment (forecast, cover, reorder, PO tools) and pricing (gaps, margin impact, approvals). Runs on both stores (conftest)."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from categorydesk import agents, preload, pricing, replenishment, seed
from categorydesk import replenishment as R
from categorydesk.main import app
from categorydesk.packs import beauty, pet_care
from categorydesk.session import make_ctx
from categorydesk.store import get_store as S
from categorydesk.tools import common
from categorydesk.tools.common import run_tool


def call(who, name, cp="MGR-01", **args):
    return run_tool(make_ctx(who, cp), name, args)


def row(sku_id):
    return next(r for r in R.assess_all() if r["sku_id"] == sku_id)


# ---------------- forecast, cover, reorder maths (pure) ----------------

END = date(2026, 12, 6)  # a Sunday


def series(fn, days=56):
    return [fn(END - timedelta(days=days - 1 - i)) for i in range(days)]


def test_weekday_factors_find_the_weekend_peak_and_average_one():
    units = series(lambda d: 200 if d.weekday() >= 5 else 100)
    f = R.weekday_factors(units, END)
    assert f[5] == pytest.approx(f[6]) and f[5] > 1.4 > 0.8 > f[0]
    assert sum(f) / 7 == pytest.approx(1.0)
    assert R.weekday_factors([5] * 10, END) == [1.0] * 7  # too little history: no pattern


def test_flat_demand_forecasts_flat_and_trend_is_carried_then_held(monkeypatch):
    flat = R.fit([50.0] * 56, END)
    assert flat["level"] == pytest.approx(50) and flat["trend_per_day"] == pytest.approx(0)
    assert R.forecast_days(flat, END + timedelta(days=1), 3) == pytest.approx([50, 50, 50])
    monkeypatch.setattr(R, "weekday_factors", lambda u, e, weeks=8: [1.0] * 7)  # isolate the trend from the weekday pattern
    ramp = R.fit([float(i) for i in range(56)], END)  # +1 unit a day
    assert ramp["trend_per_day"] == pytest.approx(1.0)
    assert ramp["level"] == pytest.approx(55, abs=0.01)  # weighted average moved forward to the last day
    f = R.forecast_days(ramp, END + timedelta(days=1), 30)
    assert f[0] == pytest.approx(56) and f[13] == pytest.approx(69) and f[29] == pytest.approx(69)  # trend carried 14 days, then flat


def test_cover_simulation_counts_stock_on_order_and_arrival_day():
    daily = [10.0] * 20
    assert R.simulate_cover(35, daily, [])[0] == pytest.approx(3.5)
    assert R.simulate_cover(35, daily, [(3, 100)])[0] == pytest.approx(13.5)  # 135 units last 13.5 days if the 100 land on day 3
    assert R.simulate_cover(35, daily, [(5, 100)])[0] == pytest.approx(3.5)  # arrives too late
    assert R.simulate_cover(1000, daily, [])[0] is None


def test_suggested_order_rounds_up_to_the_case_pack_and_waits_for_the_reorder_point():
    assert R.round_up(301, 12) == 312 and R.round_up(300, 12) == 300 and R.round_up(0, 12) == 0
    s = R.suggest_units(position=50, demand_lead=50, demand_cycle=140, safety=30, case_pack=12)
    assert s["reorder_point"] == 80 and s["units"] == 180  # 50+140+30-50 = 170 -> 180
    assert R.suggest_units(position=90, demand_lead=50, demand_cycle=140, safety=30, case_pack=12)["units"] == 0  # above the reorder point


def test_severity_is_about_whether_an_order_today_lands_in_time():
    assert R.severity_of(3.0, 5, True) == "critical" and R.severity_of(8.0, 5, True) == "high"
    assert R.severity_of(30.0, 5, True) == "watch" and R.severity_of(None, 5, False) == "ok" and R.severity_of(3.0, 5, False) == "critical"


def test_moq_is_met_on_the_whole_po_and_off_forecast_lines_are_flagged():
    sku = {"sku_id": "X", "name": "X", "suggested_units": 96, "case_pack": 12, "cost_inr": 10.0}
    b = R.build_lines([sku], {"moq_units": 400}, None)
    assert b["lines"][0]["units"] == 408 and b["moq_note"] and b["lines"][0]["suggested_units"] == 408  # the vendor minimum is the baseline
    assert R.off_forecast(b["lines"]) == []
    big = R.build_lines([sku], {"moq_units": 0}, 600)["lines"]
    off = R.off_forecast(big)
    assert off and off[0]["deviation_pct"] == 525.0  # 600 vs 96
    assert R.off_forecast([{"sku_id": "Y", "name": "Y", "units": 12, "suggested_units": 0}])[0]["deviation_pct"] is None


# ---------------- seeded data ----------------


def test_seed_has_ninety_days_weekly_pattern_and_trending_skus():
    rows = S().find("supply_skus")
    assert len(rows) == len(pet_care.SUPPLY["skus"]) and all(len(r["daily_units"]) == 90 for r in rows)
    assert rows[0]["history_end"] == (date.today() - timedelta(days=1)).isoformat()
    by = {r["id"]: r for r in rows}
    t1 = by["PAW-T1"]["daily_units"]
    assert sum(t1[-14:]) > 1.4 * sum(t1[:14])  # a trending SKU
    f = R.weekday_factors(t1, date.today() - timedelta(days=1))
    assert max(f) > 1.05 and min(f) < 0.95  # weekly seasonality (seed noise varies by date)
    assert row("PAW-T1")["trend_pct_per_week"] > 2 and abs(row("WHI-D2")["trend_pct_per_week"]) < 3  # below the 3%/wk "mention it" bar


def test_risk_list_is_ranked_and_counts_stock_on_order():
    r = R.risks(7)
    ids = [x["sku_id"] for x in r["stocks_out_in_window"]]
    assert ids[:2] == ["MUN-L2", "PAW-T2"] and "MUN-T1" in ids  # critical first, then high
    assert [x["severity"] for x in r["stocks_out_in_window"]][:2] == ["critical", "critical"]
    assert {x["sku_id"] for x in r["reorder_soon"]} == {"WHI-D1"}
    pouches = row("WHI-W1")  # 40 on hand would last 1 day, but PO-2039 lands tomorrow
    assert pouches["inbound_units"] == 1200 and pouches["severity"] == "ok" and pouches["days_of_cover_on_hand"] < 2
    assert row("PAW-T1")["inbound"][0]["po_id"] == "PO-2041" and row("PAW-T1")["inbound_units"] == 1000  # the existing demo PO counts
    crit = row("MUN-L2")
    assert crit["stocks_out_before_delivery"] and crit["stockout_in_days"] < crit["lead_time_days"] and crit["sales_at_risk_inr"] > 0
    assert crit["suggested_units"] % crit["case_pack"] == 0 and crit["reorder_needed"]
    assert R.risks(7, "V-PAW")["stocks_out_in_window"][0]["sku_id"] == "PAW-T2"


def test_a_short_shipment_grn_adds_stock_and_removes_the_inbound():
    before = row("MUN-L1")
    call("harbor", "record_grn", cp="WH-01", po_id="PO-2040", qty_received=80, confirmed=True)
    after = row("MUN-L1")
    assert after["inbound_units"] == 0 and after["on_hand_units"] == before["on_hand_units"] + 480


# ---------------- PO tools and guardrails ----------------


def test_supply_writes_refuse_without_confirmation_and_change_nothing():
    cases = [("compass", "draft_po", dict(target="PAW-T2")), ("compass", "submit_po", dict(po_id="PO-2042")),
             ("compass", "propose_price_change", dict(sku="MUN-T1", new_price_inr=165)),
             ("harbor", "confirm_po_with_vendor", dict(po_id="PO-2042", qty_cartons=10, dispatch_date="2026-12-20"))]  # fmt: skip
    before = [S().find(t) for t in ("purchase_orders", "supply_pos", "supply_skus", "approvals")]
    for who, name, args in cases:
        r = call(who, name, **args)
        assert r["ok"] is False and "read back and get a yes first" in r["error"], name
    assert before == [S().find(t) for t in ("purchase_orders", "supply_pos", "supply_skus", "approvals")]


def test_new_tools_are_declared_for_the_right_agents():
    compass = set(agents.tool_names("compass"))
    assert {"get_stockout_risks", "preview_po", "draft_po", "submit_po", "get_price_gaps", "propose_price_change"} <= compass
    assert "confirm_po_with_vendor" in agents.tool_names("harbor") and "draft_po" not in agents.tool_names("harbor")
    assert "confirm_po_with_vendor" not in agents.tool_names("anchor")
    for a in agents.AGENTS:
        common.declarations(agents.tool_names(a))
    assert not common.TOOLS["get_stockout_risks"].write and common.TOOLS["draft_po"].write and common.TOOLS["submit_po"].write


def test_stockout_tool_answers_what_is_going_out_of_stock_this_week():
    r = call("compass", "get_stockout_risks")
    assert r["ok"] and [x["sku_id"] for x in r["stocks_out_in_window"]][:2] == ["MUN-L2", "PAW-T2"]
    top = r["stocks_out_in_window"][0]
    assert top["stockout_date"] and top["suggested_cartons"] and top["suggested_order_value_text"].startswith("₹") and "why" in top
    assert call("compass", "get_stockout_risks", vendor="Munchkin")["stocks_out_in_window"][0]["vendor"] == "Munchkin Naturals"
    assert call("compass", "get_stockout_risks", vendor="nobody")["ok"] is False


def test_draft_po_is_a_draft_not_an_order_and_undo_removes_it():
    pv = call("compass", "preview_po", target="PAW-T2")
    assert pv["ok"] and pv["total_units"] == 408 and pv["moq_note"] and not pv["will_need_manager_ok_on_submit"]
    assert not [p for p in S().find("purchase_orders") if p["status"] == "draft"]  # a preview saves nothing
    r = call("compass", "draft_po", target="PAW-T2", confirmed=True)
    assert r["ok"] and r["po_id"] == "PO-2042" and r["status"] == "draft"
    po = S().get("purchase_orders", "PO-2042")
    assert po["status"] == "draft" and po["qty_ordered"] == 34 and po["vendor_id"] == "V-PAW" and po["qty_dispatched"] == 0
    assert S().get("supply_pos", "PO-2042")["total_units"] == 408
    assert r["harbor_task"]["agent"] == "harbor" and r["harbor_task"]["counterparty_id"] == "PAWPURE" and "PO-2042" in r["harbor_task"]["goal"]
    assert row("PAW-T2")["draft_po"] == "PO-2042" and row("PAW-T2")["inbound_units"] == 0  # a draft is not stock on the way
    ev = S().find("events", order_by="id", desc=True, limit=1)[0]
    assert common.undo_event(ev["id"])["ok"]
    assert not S().get("purchase_orders", "PO-2042") and not S().get("supply_pos", "PO-2042")
    top = call("compass", "get_stockout_risks", vendor="V-MUN")["stocks_out_in_window"][0]
    assert top["vendor_counterparty_id"] == "BR-02"  # the id create_task needs, not the vendor id


def test_submit_within_limits_raises_the_po_and_counts_as_inbound():
    po_id = call("compass", "draft_po", target="PAW-T2", confirmed=True)["po_id"]
    r = call("compass", "submit_po", po_id=po_id, confirmed=True)
    assert r["ok"] and r["status"] == "submitted" and not S().find("approvals")
    po = S().get("purchase_orders", po_id)
    assert po["status"] == "raised" and po["eta"][:10] == (date.today() + timedelta(days=5)).isoformat()
    t2 = row("PAW-T2")
    assert t2["inbound_units"] == 408 and t2["draft_po"] is None
    assert call("compass", "submit_po", po_id=po_id, confirmed=True)["ok"] is False  # not twice


def test_a_po_above_the_value_limit_goes_to_approvals_citing_the_rule_and_applies_when_approved():
    po_id = call("compass", "draft_po", target="V-MUN", confirmed=True)["po_id"]
    sp = S().get("supply_pos", po_id)
    assert sp["value_inr"] > replenishment.cfg()["po_value_limit_inr"] and len(sp["lines"]) == 2
    r = call("compass", "submit_po", po_id=po_id, confirmed=True)
    assert r["ok"] is False and r["approval_required"] and r["label"].startswith("purchase order value limit")
    assert S().get("purchase_orders", po_id)["status"] == "draft"  # nothing is sent while it waits
    ap = S().get("approvals", r["approval_id"])
    assert ap["kind"] == "po_submit" and ap["status"] == "pending" and ap["payload"]["vendor_id"] == "V-MUN"
    again = call("compass", "submit_po", po_id=po_id, confirmed=True)
    assert again["ok"] is False and again["approval_id"] == r["approval_id"] and len(S().find("approvals")) == 1  # no duplicate approval
    out = common.decide_approval_row(r["approval_id"], "approve")
    assert out["ok"] and S().get("purchase_orders", po_id)["status"] == "raised"
    assert S().get("supply_pos", po_id)["status"] == "submitted"
    assert common.undo_event(S().find("events", order_by="id", desc=True, limit=1)[0]["id"])["ok"]
    assert S().get("purchase_orders", po_id)["status"] == "draft"


def test_an_off_forecast_quantity_goes_to_approvals_even_when_cheap():
    r = call("compass", "draft_po", target="MUN-T1", qty_units=48, confirmed=True)  # suggested is 576; 48 units is lifted to the vendor minimum (288) and is still 50% below
    assert r["ok"] and S().get("supply_pos", r["po_id"])["value_inr"] < replenishment.cfg()["po_value_limit_inr"]
    s = call("compass", "submit_po", po_id=r["po_id"], confirmed=True)
    assert s["approval_required"] and s["label"] == "forecast order tolerance 25%" and s["off_forecast_lines"][0]["deviation_pct"] < -25
    rej = common.decide_approval_row(s["approval_id"], "reject", "too small")
    assert rej["ok"] and S().get("purchase_orders", r["po_id"])["status"] == "draft"
    # after a rejection the same PO can be submitted again (a new approval)
    assert call("compass", "submit_po", po_id=r["po_id"], confirmed=True)["approval_id"] != s["approval_id"]


def test_draft_po_input_checks():
    assert call("compass", "draft_po", target="zzz", confirmed=True)["ok"] is False
    assert "one SKU" in call("compass", "draft_po", target="V-PAW", qty_units=100, confirmed=True)["error"]
    assert "reorder point" in call("compass", "draft_po", target="PAW-T1", confirmed=True)["error"]  # nothing suggested
    assert call("compass", "draft_po", target="PAW-T1", qty_units=100, confirmed=True)["ok"]  # but a quantity forces one
    assert call("compass", "submit_po", po_id="PO-9999", confirmed=True)["ok"] is False
    assert call("compass", "draft_po", target="MUN-L2", qty_units=37, confirmed=True)["ok"]


def test_quantity_is_rounded_up_to_the_case_pack():
    r = call("compass", "preview_po", target="MUN-L2", qty_units=301)
    assert r["lines"][0]["units"] == 304 and r["lines"][0]["cartons"] == 76


def test_harbor_logs_only_what_the_vendor_says_and_flags_a_different_quantity():
    po_id = call("compass", "draft_po", target="PAW-T2", confirmed=True)["po_id"]  # 34 cartons
    assert call("harbor", "confirm_po_with_vendor", cp="PAWPURE", po_id=po_id, qty_cartons=34,
                dispatch_date=(date.today() + timedelta(days=3)).isoformat(), confirmed=True)["ok"] is False  # still a draft
    assert call("compass", "submit_po", po_id=po_id, confirmed=True)["ok"]
    d1 = (date.today() + timedelta(days=3)).isoformat()
    r = call("harbor", "confirm_po_with_vendor", cp="PAWPURE", po_id=po_id, qty_cartons=34, dispatch_date=d1, confirmed=True)
    assert r["ok"] and r["matches_order"] and r["dispatch_after_stockout"] == []
    sp = S().get("supply_pos", po_id)
    assert sp["vendor_qty_cartons"] == 34 and sp["vendor_dispatch_date"] == d1 and sp["status"] == "vendor_confirmed"
    assert S().get("purchase_orders", po_id)["qty_ordered"] == 34 and not S().find("approvals")
    # a vendor who says fewer cartons than the tolerance allows: logged, the PO is unchanged, the manager decides
    d2 = (date.today() + timedelta(days=9)).isoformat()
    r = call("harbor", "confirm_po_with_vendor", cp="PAWPURE", po_id=po_id, qty_cartons=20, dispatch_date=d2, confirmed=True)
    assert r["ok"] and not r["matches_order"] and r["approval_required"] and r["label"] == "shortage limit 10%"
    assert r["dispatch_after_stockout"] and S().get("purchase_orders", po_id)["qty_ordered"] == 34
    ap = S().get("approvals", r["approval_id"])
    assert ap["kind"] == "po_vendor_qty"
    common.decide_approval_row(ap["id"], "approve")
    assert S().get("purchase_orders", po_id)["qty_ordered"] == 20 and S().get("supply_pos", po_id)["total_units"] == 240
    # a small difference inside the tolerance needs no approval
    big = call("compass", "draft_po", target="V-MUN", confirmed=True)["po_id"]
    sub = call("compass", "submit_po", po_id=big, confirmed=True)
    if sub.get("approval_required"):  # a big PO needs the manager's OK before it reaches the vendor
        assert common.decide_approval_row(sub["approval_id"], "approve")["ok"]
    qty = S().get("purchase_orders", big)["qty_ordered"]
    r = call("harbor", "confirm_po_with_vendor", cp="BR-02", po_id=big, qty_cartons=qty - 2, dispatch_date=d1, confirmed=True)
    assert r["ok"] and not r["matches_order"] and "approval_required" not in r


def test_vendor_confirmation_rejects_bad_dates_and_unknown_pos():
    po_id = call("compass", "draft_po", target="PAW-T2", confirmed=True)["po_id"]
    for bad in ("tomorrow", (date.today() - timedelta(days=2)).isoformat(), (date.today() + timedelta(days=400)).isoformat()):
        assert call("harbor", "confirm_po_with_vendor", cp="PAWPURE", po_id=po_id, qty_cartons=34, dispatch_date=bad, confirmed=True)["ok"] is False
    assert call("harbor", "confirm_po_with_vendor", cp="PAWPURE", po_id="PO-2041", qty_cartons=100, dispatch_date=date.today().isoformat(), confirmed=True)["ok"] is False
    assert S().get("supply_pos", po_id)["vendor_qty_cartons"] is None


def test_live_grounding_refuses_a_quantity_the_vendor_never_said():
    po_id = call("compass", "draft_po", target="PAW-T2", confirmed=True)["po_id"]
    assert call("compass", "submit_po", po_id=po_id, confirmed=True)["ok"]
    d = (date.today() + timedelta(days=3)).isoformat()

    def attempt(turns):
        ctx = make_ctx("harbor", "PAWPURE")
        ctx.require_evidence = True
        ctx.transcript = turns
        return run_tool(ctx, "confirm_po_with_vendor", {"po_id": po_id, "qty_cartons": 34, "dispatch_date": d, "confirmed": True})

    r = attempt([{"role": "agent", "text": "Kitne cartons bhej sakte ho?"}, {"role": "caller", "text": "haan ji theek hai"}])
    assert r["ok"] is False and r.get("not_understood") and S().get("supply_pos", po_id)["vendor_qty_cartons"] is None
    ok = attempt([{"role": "agent", "text": "Kitne cartons?"}, {"role": "caller", "text": "34 cartons bhej denge, haan"}])
    assert ok["ok"] and S().get("supply_pos", po_id)["vendor_qty_cartons"] == 34


# ---------------- pricing ----------------


def test_scenario_margin_math_uses_the_elasticity_guess():
    sc = pricing.scenario(100.0, 90.0, 60.0, 100, -2.0)  # 10% cheaper, 100 units a week
    assert sc["new_margin_pct"] == pytest.approx(33.3, abs=0.05) and sc["weekly_margin_before_inr"] == 4000
    assert sc["weekly_units_after"] == 123 and sc["weekly_margin_after_inr"] == 3704 and sc["weekly_margin_change_inr"] == -296
    assert not sc["below_margin_floor"] and pricing.scenario(100.0, 70.0, 60.0, 100, -2.0)["below_margin_floor"]  # 14.3% < 25% floor
    assert pricing.margin_pct(349, 223.36) == 36.0


def _g(sku_id):
    return next(g for g in pricing.gaps(0)["gaps"] if g["sku_id"] == sku_id)


def test_price_gap_report_picks_a_sensible_action_for_each_case():
    g = pricing.gaps()
    assert g["threshold_pct"] == 5 and g["gaps"][0]["sku_id"] == "WHI-T1" and g["gaps"][0]["urgent"]  # 11% gap first
    assert {x["sku_id"]: x["action"] for x in g["gaps"]} == {
        "WHI-T1": "ask_vendor_funding", "WHI-D1": "ask_vendor_funding", "PAW-D1": "ask_vendor_funding", "PAW-T1": "match", "MUN-T1": "promo",
        "MUN-L2": "hold", "PAW-T2": "hold", "MUN-L1": "raise"}  # fmt: skip
    assert g["in_line"] == ["WHI-W1"]
    funding = _g("WHI-T1")
    assert funding["match"]["below_margin_floor"] and funding["vendor_funding"]["per_unit_inr"] == pytest.approx(16.5, abs=0.1)
    assert funding["vendor_ask"]["agent"] == "anchor" and funding["vendor_ask"]["counterparty_id"] == "V-WHI"
    assert "floor" not in funding["vendor_ask"]["task_goal"] and "Do not agree" in funding["vendor_ask"]["task_goal"]
    stock_short = _g("MUN-L2")  # costlier, but it is about to run out: do not discount
    assert stock_short["stock_is_short"] and "restock" in " ".join(stock_short["reasoning"]).lower()
    assert _g("PAW-T1")["match"]["weekly_margin_change_inr"] > 0 and _g("MUN-T1")["match"]["weekly_margin_change_inr"] < 0
    assert _g("MUN-L1")["suggested_price_inr"] > _g("MUN-L1")["our_price_inr"] and _g("MUN-L1")["position"] == "cheaper"


def test_get_price_gaps_tool_and_threshold():
    r = call("compass", "get_price_gaps")
    assert r["ok"] and r["gaps"][0]["sku_id"] == "WHI-T1" and r["margin_floor_pct"] == 25
    assert r["gaps"][0]["vendor_ask"]["task_goal"] and "if_we_match" in r["gaps"][0]
    assert {x["sku_id"] for x in call("compass", "get_price_gaps", min_gap_pct=10)["gaps"]} == {"WHI-T1"}
    assert {x["vendor"] for x in call("compass", "get_price_gaps", vendor="Whiskerly")["gaps"]} == {"Whiskerly Foods"}


def test_price_changes_never_apply_on_the_call_and_always_cite_a_rule():
    before = S().get("supply_skus", "MUN-T1")["price_inr"]
    r = call("compass", "propose_price_change", sku="MUN-T1", new_price_inr=165, reason="match Woof Basket", confirmed=True)
    assert r["ok"] is False and r["approval_required"] and r["label"] == "price changes need the category manager's OK" and not r["below_margin_floor"]
    assert S().get("supply_skus", "MUN-T1")["price_inr"] == before  # not applied
    ap = S().get("approvals", r["approval_id"])
    impact = ap["payload"]["margin_impact"]
    assert ap["kind"] == "price_change" and ap["payload"]["vendor_id"] == "V-MUN" and impact["new_margin_pct"] == 29.5 and impact["weekly_margin_change_inr"] < 0
    assert "Price change" in ap["payload"]["summary"]
    assert common.decide_approval_row(r["approval_id"], "approve")["ok"]
    assert S().get("supply_skus", "MUN-T1")["price_inr"] == 165
    assert S().get("price_watch", "MUN-T1")["our_history"][-1] == 165
    assert S().get("g_skus", "MUN-T1")["price_inr"] == 165  # the growth data keeps its own copy in step
    assert pricing.margin_pct(165, S().get("supply_skus", "MUN-T1")["cost_inr"]) == 29.5
    assert common.undo_event(S().find("events", order_by="id", desc=True, limit=1)[0]["id"])["ok"]
    assert S().get("supply_skus", "MUN-T1")["price_inr"] == before and S().get("g_skus", "MUN-T1")["price_inr"] == 179


def test_a_price_below_the_margin_floor_cites_the_floor():
    r = call("compass", "propose_price_change", sku="Whiskerly Chicken Biscuits", new_price_inr=269, confirmed=True)  # name lookup
    assert r["approval_required"] and r["below_margin_floor"] and r["label"] == "margin floor 25%" and r["new_margin_pct"] < 25
    assert S().get("supply_skus", "WHI-T1")["price_inr"] == 299
    ap = S().get("approvals", r["approval_id"])
    assert ap["rule"] == "negotiation.margin_floor_pct" and "below the floor" in ap["payload"]["check"]["message"]


def test_price_change_input_checks():
    assert call("compass", "propose_price_change", sku="nope", new_price_inr=100, confirmed=True)["ok"] is False
    assert call("compass", "propose_price_change", sku="MUN-T1", new_price_inr=0, confirmed=True)["ok"] is False
    assert call("compass", "propose_price_change", sku="MUN-T1", new_price_inr=179, confirmed=True)["ok"] is False  # unchanged
    assert not S().find("approvals")


def test_compass_can_hand_the_vendor_funding_ask_to_anchor_with_the_existing_task_tool():
    ask = _g("WHI-T1")["vendor_ask"]
    t = call("compass", "create_task", agent="anchor", counterparty_id=ask["counterparty_id"], goal=ask["task_goal"], confirmed=True)
    assert t["ok"] and S().get("tasks", t["task_id"])["agent"] == "anchor" and "fund a price match" in S().get("tasks", t["task_id"])["goal"]


# ---------------- command center, API, context ----------------


def test_command_center_shows_urgent_items_in_decide_now_and_the_rest_in_the_watch_list():
    with TestClient(app) as c:
        o = c.get("/api/overview").json()
        sup = c.get("/api/supply").json()
    assert "errors" not in o, o.get("errors")
    ids = {a["id"]: a for a in o["actions"]}
    assert {"stockout:MUN-L2", "stockout:PAW-T2", "price_gap:WHI-T1"} <= set(ids)
    assert ids["stockout:MUN-L2"]["severity"] == "high" and ids["stockout:MUN-L2"]["buttons"][0]["agent"] == "compass"
    assert ids["price_gap:WHI-T1"]["severity"] == "medium" and "ask the vendor" in ids["price_gap:WHI-T1"]["recommendation"]
    assert o["headline"]["actions"] == len(o["actions"])
    kinds = {f["kind"] for f in o["focus"]}
    assert {"relationship", "po"} <= kinds and len(o["focus"]) <= 8
    assert sup["loaded"] and [r["sku_id"] for r in sup["risks"]][:2] == ["MUN-L2", "PAW-T2"] and sup["gaps"][0]["sku_id"] == "WHI-T1"


def test_focus_items_for_stock_and_price_exist_and_drafts_are_not_late_orders():
    from categorydesk import overview, supply_overview

    ctx = overview._Ctx()
    items = supply_overview.focus(ctx, overview._open_call)
    assert {i["kind"] for i in items} == {"stockout", "pricegap"}
    assert any("WHI-D1" in i["title"] or "Whiskerly Adult Dog Food" in i["title"] for i in items if i["kind"] == "stockout")
    call("compass", "draft_po", target="PAW-T2", confirmed=True)
    assert not [f for f in overview._po_focus(overview._Ctx()) if "PO-2042" in f["title"]]
    assert overview.build_overview()["agents"]  # drafts do not break the agent scorecards


def test_compass_and_harbor_get_their_instructions_through_the_preloaded_context():
    ctx = preload.build("compass", S().get("counterparties", "MGR-01"), None)
    assert "STOCK-OUTS AND PRICES" in ctx and "SUPPLY AND PRICE SNAPSHOT" in ctx and "Munchkin Naturals Clumping Litter 10kg" in ctx
    po_id = call("compass", "draft_po", target="PAW-T2", confirmed=True)["po_id"]
    h = preload.build("harbor", S().get("counterparties", "PAWPURE"), {"goal": f"Confirm {po_id} quantity and dispatch date"})
    assert "REPLENISHMENT ORDER CONFIRMATION" in h and po_id in h and "34 cartons" in h and "never suggest or offer a quantity" in h
    # without a task the draft is not picked as the vendor's PO
    assert "REPLENISHMENT ORDER CONFIRMATION" not in preload.build("harbor", S().get("counterparties", "PAWPURE"), None)


# ---------------- packs ----------------


def test_beauty_pack_has_the_same_supply_shape_and_runs_both_features(monkeypatch):
    assert set(pet_care.SUPPLY) == set(beauty.SUPPLY)
    monkeypatch.setenv("CATEGORY_PACK", "beauty")
    seed.reset()
    r = call("compass", "get_stockout_risks")
    assert r["ok"] and r["stocks_out_in_window"] and all("Glowleaf" in x["vendor"] or "Velvet" in x["vendor"] or "Dermavie" in x["vendor"] for x in r["stocks_out_in_window"])
    assert call("compass", "get_price_gaps")["gaps"]
    assert call("compass", "draft_po", target="DER-S2", confirmed=True)["ok"]
    assert row("GLO-S1")["inbound"][0]["po_id"] == "PO-2041"
    text = str(call("compass", "get_price_gaps")).lower() + preload.build("compass", S().get("counterparties", "MGR-01"), None).lower()
    assert not any(w in text for w in ("dog", "kitten", "treat", "litter", "kibble"))


def test_a_pack_without_supply_data_degrades_gracefully(monkeypatch):
    for t in ("supply_skus", "supply_vendors", "price_watch", "supply_pos"):
        for r in S().find(t):
            S().delete(t, r["id"])
    for name, args in (("get_stockout_risks", {}), ("preview_po", {"target": "PAW-T2"}), ("get_price_gaps", {}),
                       ("draft_po", {"target": "PAW-T2", "confirmed": True}), ("propose_price_change", {"sku": "PAW-T2", "new_price_inr": 300, "confirmed": True})):  # fmt: skip
        r = call("compass", name, **args)
        assert r["ok"] is False and r["supply_data_loaded"] is False and "not loaded for this category pack" in r["error"], name
    assert preload.build("compass", S().get("counterparties", "MGR-01"), None).count("SUPPLY AND PRICE SNAPSHOT") == 0
    with TestClient(app) as c:
        assert c.get("/api/supply").json()["loaded"] is False
        o = c.get("/api/overview").json()
    assert "errors" not in o and not [a for a in o["actions"] if a["kind"] in ("stockout", "price_gap")]

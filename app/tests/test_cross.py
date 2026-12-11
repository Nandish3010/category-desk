"""Cross-category growth: affinity maths, play selection, Compass tools, brand-call privacy, approval flow, API. Both store backends (conftest)."""

import re
from datetime import date, timedelta

from fastapi.testclient import TestClient

from categorydesk.growth import cross, crosscat
from categorydesk.main import app
from categorydesk.session import make_ctx
from categorydesk.store import get_store as S
from categorydesk.tools import common
from categorydesk.tools.common import run_tool

AS_OF = date(2026, 6, 30)
SKUS = [
    {"id": "F1", "subcategory": "dry_food", "pet_type": "dog", "brand": "x"},
    {"id": "T1", "subcategory": "treats", "pet_type": "dog", "brand": "y"},
    {"id": "L1", "subcategory": "litter", "pet_type": "cat", "brand": "z"},
]


def cust(i, pet, buys):
    """buys: [(days_before_as_of, sku, inr)]"""
    return {"id": f"C{i}", "pet_type": pet, "purchases": [{"date": (AS_OF - timedelta(days=d)).isoformat(), "sku": s, "qty": 1, "inr": v} for d, s, v in buys]}


def tiny():
    cs = []
    # 10 dog food buyers (old, mature): 4 buy treats 5 days later, 6 never do. Plus 10 dogs that only buy treats late (baseline).
    for i in range(4):
        cs.append(cust(i, "dog", [(100, "F1", 1000), (95, "T1", 300)]))
    for i in range(4, 10):
        cs.append(cust(i, "dog", [(100, "F1", 1000)]))
    for i in range(10, 20):
        cs.append(cust(i, "dog", [(40, "T1", 300)]))
    cs.append(cust(99, "cat", [(100, "F1", 900)]))  # a cat: cannot buy dog treats, excluded from the dog-only B
    return cs


def link(aff, a, b):
    return crosscat.find_link(aff, a, b)


def test_affinity_confidence_gap_and_not_yet():
    aff = crosscat.affinity(tiny(), SKUS, AS_OF, 14)
    ln = link(aff, "dry_food", "treats")
    assert ln["a_buyers"] == 10 and ln["a_mature"] == 10  # the cat is excluded: no dog-only B for cats? treats are dog SKUs
    assert ln["pairs"] == 4 and ln["confidence_pct"] == 40.0 and ln["median_gap_days"] == 5
    assert ln["not_yet"] == 6 and ln["avg_b_order_inr"] == 300 and ln["addressable_inr"] == 1800
    assert ln["expected_inr"] == round(6 * 0.4 * 300)
    assert ln["support_pct"] == round(100 * 4 / 21, 1) and ln["lift"] > 1


def test_only_mature_purchases_count_and_pet_eligibility():
    cs = tiny() + [cust(200 + i, "dog", [(3, "F1", 1000)]) for i in range(5)]  # bought food 3 days ago: window not over, not in confidence
    ln = link(crosscat.affinity(cs, SKUS, AS_OF, 14), "dry_food", "treats")
    assert ln["a_buyers"] == 15 and ln["a_mature"] == 10 and ln["confidence_pct"] == 40.0
    assert ln["not_yet"] == 11 and ln["ready_now"] == 5  # recent buyers are "ready now"
    lit = link(crosscat.affinity(tiny(), SKUS, AS_OF, 14), "dry_food", "litter")
    assert lit["a_buyers"] == 1  # only the cat can buy litter


def test_strength_and_ranking_rules():
    assert crosscat.strength(40, 3.0) == "strong" and crosscat.strength(5, 1.0) == "weak"
    aff = crosscat.affinity(tiny(), SKUS, AS_OF, 14)
    ranks = [x["ranked"] for x in aff["links"]]
    assert ranks == sorted(ranks, reverse=True)  # ranked links first
    assert not link(aff, "dry_food", "treats")["ranked"]  # only 4 co-buyers: below MIN_PAIRS


def test_demo_data_has_the_planted_links():
    aff = cross._load()[2]
    ln = link(aff, "dry_food", "treats")
    assert ln["ranked"] and ln["strength"] == "strong" and ln["confidence_pct"] > 30 and ln["lift"] > 2 and ln["not_yet"] > 100
    top = [x["id"] for x in aff["links"][:6]]
    assert "dry_food>treats" in top and "grooming>tick_flea" in top
    assert {s["id"] for s in aff["subcategories"]} >= {"dry_food", "treats", "litter", "tick_flea", "accessories", "grooming"}


def test_play_selection():
    d, customers, aff = cross._load()
    lab = cross.labels()
    plan = crosscat.plan_plays(d, customers, link(aff, "dry_food", "treats"), lab)
    assert plan["recommended"] == "bundle_slot" and {p["kind"] for p in plan["plays"]} == {"bundle_slot", "campaign", "joint_deal"}
    bundle = next(p for p in plan["plays"] if p["kind"] == "bundle_slot")
    assert bundle["eligible"] and bundle["brand"] and bundle["slots_available"] > 0
    # litter has no marketing contact among the brands: falls back from a bundle to something else, never to a blocked play
    p2 = crosscat.plan_plays(d, customers, link(aff, "dry_food", "litter"), lab)
    assert next(p for p in p2["plays"] if p["kind"] == p2["recommended"])["eligible"]
    assert not re.search(r"floor|walk|rate.card", str(plan).lower())


def call(name, cp="MGR-01", **args):
    return run_tool(make_ctx("compass", cp), name, args)


def test_tool_links_and_unknown_subcategory():
    r = call("cross_category_links", subcategory="treats", direction="to")
    assert r["ok"] and r["links"] and all(x["to"] == "treats" for x in r["links"])
    first = r["links"][0]
    assert first["from"] == "dry_food" and first["confidence_pct"] > 30 and first["recommended_play"]["kind"] in crosscat.PLAY_KINDS
    assert call("cross_category_links", subcategory="spaceships")["ok"] is False
    assert call("cross_category_links", direction="sideways")["ok"] is False
    r = call("cross_category_links", subcategory="Treats", direction="from", limit=3)  # label text resolves too
    assert r["ok"] and len(r["links"]) <= 3


def test_tool_play_and_next_steps():
    r = call("cross_sell_play", from_subcategory="dry_food", to_subcategory="treats")
    assert r["ok"] and r["selected"] == "bundle_slot" and r["next_steps"][0]["tool"] == "build_asset_package"
    c = call("cross_sell_play", from_subcategory="dry_food", to_subcategory="treats", play="campaign")
    assert c["next_steps"][0]["tool"] == "draft_campaign" and S().get("g_segments", c["next_steps"][0]["args"]["segment"])
    j = call("cross_sell_play", from_subcategory="dry_food", to_subcategory="treats", play="joint_deal")
    assert j["next_steps"][0]["tool"] == "create_task"
    assert call("cross_sell_play", from_subcategory="treats", to_subcategory="treats")["ok"] is False
    assert call("cross_sell_play", from_subcategory="dry_food", to_subcategory="treats", play="nope")["ok"] is False


def test_bundle_package_only_has_combo_slots():
    r = call("build_asset_package", brand="PawPure", placement="bundle", budget_inr=65000)
    assert r["ok"]
    pk = S().get("g_packages", r["package_id"])
    assert pk["items"] and {i["asset_id"] for i in pk["items"]} == {crosscat.COMBO_ASSET}


def test_brand_pitch_hides_private_prices_and_other_brands():
    ctx = make_ctx("compass", "PAWPURE-MKT")
    r = run_tool(ctx, "cross_sell_pitch", {})
    assert r["ok"] and "dry food" in str(r).lower() and r["bundle_slots_available"] > 0
    assert not re.search(r"floor|walk_away|rate_card|rate_inr|price", str(r).lower())
    other = run_tool(ctx, "cross_sell_pitch", {"brand": "Munchkin"})
    assert other["ok"] is False
    for t in ("cross_category_links", "cross_sell_play"):  # manager-only
        assert run_tool(ctx, t, {"subcategory": "treats", "from_subcategory": "dry_food", "to_subcategory": "treats"})["ok"] is False


def test_propose_play_approval_apply_and_undo():
    r = cross.propose_play("dry_food", "treats", "bundle_slot")
    assert r["ok"] and S().get("approvals", r["approval_id"])["status"] == "pending"
    again = cross.propose_play("dry_food", "treats", "bundle_slot")
    assert again.get("already_pending") and again["approval_id"] == r["approval_id"]
    ap = S().get("approvals", r["approval_id"])
    assert ap["kind"] == "cross_sell_play" and ap["status"] == "pending"
    before = len(S().find("g_packages"))
    res = common.decide_approval_row(r["approval_id"], "approve")
    assert res["ok"] and len(S().find("g_packages")) > before
    camp = cross.propose_play("dry_food", "treats", "campaign")
    assert common.decide_approval_row(camp["approval_id"], "approve")["ok"]
    assert S().find("g_campaigns")
    assert cross.propose_play("dry_food", "treats", "bogus")["ok"] is False


def test_growth_cross_api(monkeypatch):
    monkeypatch.setenv("DEMO_PASSCODE", "Secret99")
    with TestClient(app) as c:
        x = c.get("/api/growth/cross").json()
        assert x["loaded"] and x["links"] and x["matrix"]["nodes"] and "dry_food>treats" in x["matrix"]["cells"]
        d = c.get("/api/growth/cross/dry_food/treats").json()
        assert d["link"]["id"] == "dry_food>treats" and d["plays"] and d["recommended"] == "bundle_slot"
        assert c.get("/api/growth/cross/dry_food/nothing").status_code == 404
        assert c.post("/api/growth/cross/dry_food/treats/play", json={"kind": "campaign"}).status_code in (401, 403)
        ok = c.post("/api/growth/cross/dry_food/treats/play", json={"kind": "campaign"}, headers={"x-demo-passcode": "Secret99"})
        assert ok.status_code == 200 and ok.json()["ok"]
        assert c.post("/api/growth/cross/dry_food/treats/play", json={"kind": "bogus"}, headers={"x-demo-passcode": "Secret99"}).status_code == 400
        assert "cross_sell_play" in str(c.get("/api/state").json()["approvals"])


def test_compass_prompts_pin_the_live_verified_cross_sell_behaviour():
    from categorydesk.growth import prompts

    assert "FIRST tool call is cross_sell_pitch" in prompts.PITCH_GUIDE
    assert "propose_cross_sell_play" in prompts.MANAGER_GUIDE and "do not exist on a manager call" in prompts.MANAGER_GUIDE


def _approvals(kind="cross_sell_play"):
    return [a for a in S().find("approvals") if a["kind"] == kind]


def test_propose_cross_sell_play_files_one_deduped_approval_after_the_yes():
    mgr = make_ctx("compass", "MGR-01")
    args = {"from_subcategory": "dry food", "to_subcategory": "treats", "play": "bundle_slot"}
    r = common.run_tool(mgr, "propose_cross_sell_play", args)  # no yes yet: nothing filed
    assert r["ok"] is False and not _approvals()
    r = common.run_tool(mgr, "propose_cross_sell_play", {**args, "confirmed": True})
    assert r["ok"] and r["approval_id"] and len(_approvals()) == 1
    again = common.run_tool(mgr, "propose_cross_sell_play", {**args, "confirmed": True})
    assert again["ok"] and again.get("already_pending") and len(_approvals()) == 1
    assert common.run_tool(mgr, "propose_cross_sell_play", {"from_subcategory": "nonsense", "to_subcategory": "treats", "confirmed": True})["ok"] is False


def test_propose_cross_sell_play_is_manager_only_and_needs_a_spoken_yes_live():
    from categorydesk import guard

    assert "propose_cross_sell_play" in guard.MANAGER_ONLY and "propose_cross_sell_play" in guard.STRICT_MANAGER_WRITES
    for cp in ("PAWPURE-MKT", "PAWPURE"):
        r = common.run_tool(make_ctx("compass", cp), "propose_cross_sell_play", {"from_subcategory": "dry food", "to_subcategory": "treats", "confirmed": True})
        assert r.get("access_denied")
    assert not _approvals()
    live = make_ctx("compass", "MGR-01")
    live.mode = "live"
    live.transcript = [{"role": "agent", "text": "Shall I file it?"}, {"role": "caller", "text": "What is the budget?"}]
    r = common.run_tool(live, "propose_cross_sell_play", {"from_subcategory": "dry food", "to_subcategory": "treats", "confirmed": True})
    assert r["ok"] is False and not _approvals()
    live.transcript = [{"role": "agent", "text": "Shall we look at the bundle slot play?"}, {"role": "caller", "text": "Okay, go ahead."}]
    r = common.run_tool(live, "propose_cross_sell_play", {"from_subcategory": "dry food", "to_subcategory": "treats", "confirmed": True})
    assert r["ok"] is False and not _approvals()  # a yes to a question that was not the filing ask
    live.transcript = [{"role": "agent", "text": "Shall I file the bundle slot play for your approval?"}, {"role": "caller", "text": "Yes, go ahead."}]
    assert common.run_tool(live, "propose_cross_sell_play", {"from_subcategory": "dry food", "to_subcategory": "treats", "confirmed": True})["ok"]
    assert len(_approvals()) == 1

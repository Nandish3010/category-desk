"""Compass growth: ROI maths, marketability, budget split, ad-sales floor/approval/booking, campaign forecast, API.

Runs on both store backends (conftest parametrises SQLite and the fake Firestore)."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from categorydesk import agents, clock, preload
from categorydesk.growth import calc, service
from categorydesk.main import app
from categorydesk.session import make_ctx
from categorydesk.store import get_store as S
from categorydesk.tools import common
from categorydesk.tools.common import run_tool


def call(name, cp="MGR-01", **args):
    if name in ("quote_package", "book_assets") and cp == "MGR-01":
        cp = "PAWPURE-MKT"  # quotes and holds exist only on the brand's own call (guard.BRAND_ONLY)
    return run_tool(make_ctx("compass", cp), name, args)


# ---------------- ROI ----------------


def test_agg_roi_sums_before_dividing():
    rows = [
        {"spend_inr": 100_000, "revenue_inr": 300_000, "incremental_revenue_inr": 150_000, "orders": 600, "new_customers": 100,
         "days": 30, "impressions": 10, "clicks": 5},
        {"spend_inr": 300_000, "revenue_inr": 300_000, "incremental_revenue_inr": 60_000, "orders": 400, "new_customers": 200,
         "days": 90, "impressions": 10, "clicks": 5},
    ]  # fmt: skip
    one = calc.agg_roi(rows[:1], 30.0)
    assert one["roas"] == 3.0 and one["incremental_roas"] == 1.5 and one["cac_inr"] == 1000
    assert one["payback_days"] == round(30 * 100_000 / (150_000 * 0.30), 1)  # 66.7 days
    both = calc.agg_roi(rows, 30.0)
    assert both["roas"] == 1.5 and both["incremental_roas"] == 0.53  # 210k / 400k, not the mean of 1.5 and 0.2
    assert both["cac_inr"] == round(400_000 / 300)


def test_asset_roi_tools_match_the_story():
    r = call("asset_roi", brand="PawPure", asset="homepage_banner")
    assert r["ok"] and len(r["rows"]) == 1
    row = r["rows"][0]
    assert row["roas"] > 1.5 and row["incremental_roas"] < 0.6  # looks fine raw, barely incremental
    best = call("best_assets_for", brand="PawPure")
    assert best["ranked_assets"][0]["asset_id"] == "whatsapp_broadcast" and best["ranked_assets"][0]["basis"] == "own history"
    assert [a["asset_id"] for a in best["avoid"]] == ["homepage_banner"]
    # an asset the brand never ran falls back to the category benchmark, labelled as such
    email = next(a for a in best["ranked_assets"] if a["asset_id"] == "email")
    assert email["basis"].startswith("category benchmark")
    assert not call("asset_roi", brand="Nope")["ok"]


# ---------------- marketability ----------------


def test_marketability_drivers_add_up():
    r = call("marketability", target="PAW-T1")
    assert r["ok"] and r["kind"] == "sku"
    assert [x["driver"] for x in r["drivers"]] == list(calc.MARKETABILITY_WEIGHTS)
    assert abs(sum(x["weight"] for x in r["drivers"]) - 1.0) < 1e-9
    assert abs(sum(x["points"] for x in r["drivers"]) - r["score"]) < 0.2
    assert all(0 <= x["score"] <= 100 for x in r["drivers"])
    low = call("marketability", target="WHI-T3")  # 8 days of stock, price index 108, returns 3.1%
    assert low["score"] < r["score"]
    assert any("restock" in f for f in low["flags"])
    brand = call("marketability", target="PawPure")
    assert brand["kind"] == "brand" and len(brand["drivers"]) == 7 and brand["best_sku"]["id"] == "PAW-T1"


def test_push_candidates_block_low_stock_and_rank_grain_free():
    r = call("product_push_candidates", subcategory="treats")
    assert r["ok"] and r["candidates"][0]["sku_id"] == "PAW-T1"
    assert "WHI-T3" in [b["sku_id"] for b in r["blocked"]]
    assert "WHI-T3" not in [c["sku_id"] for c in r["candidates"]]
    assert all(c["reasons"] for c in r["candidates"])


# ---------------- budget split / plan ----------------


@pytest.mark.parametrize("budget", [500_000, 123_456, 60_000, 1_000_000])
def test_split_budget_sums_to_budget(budget):
    w, caps = [5.0, 3.0, 2.0, 1.0], [1e9, 40_000, 1e9, 15_000]
    alloc, unalloc = calc.split_budget(budget, w, caps)
    assert sum(alloc) + unalloc == budget
    assert all(a <= c for a, c in zip(alloc, caps, strict=True)) and all(a >= 0 for a in alloc)
    assert unalloc == 0  # two uncapped items can always absorb the rest
    alloc, unalloc = calc.split_budget(budget, [1, 1], [10_000, 5_000])  # everything capped: the rest is reported
    assert sum(alloc) + unalloc == budget and alloc == [10_000, 5_000]


def test_growth_plan_for_treats():
    p = call("growth_plan", subcategory="treats", budget_inr=500_000, horizon_weeks=4)
    assert p["ok"] and p["budget_text"] == "₹5 lakh"
    assert -13 < p["situation"]["mom_pct"] < -11
    assert sum(x["budget_inr"] for x in p["budget_split"]) + p["unallocated_inr"] == 500_000
    assert len(p["push_list"]) == 3 and p["push_list"][0]["sku_id"] == "PAW-T1"
    assert all(x["incremental_roas"] >= calc.MIN_USEFUL_IROAS for x in p["budget_split"])
    # never buys the asset that did not work for the brand (PawPure homepage banner, 0.4x incremental)
    assert not any(x["brand"] == "PawPure" and x["asset_id"] == "homepage_banner" for x in p["budget_split"])
    e = p["expected"]
    assert e["incremental_revenue_inr"] > 0 and e["covers_target_pct"] is not None
    # the plan makes money on its own: positive net incremental margin, every placement pays back, vendor money is separate
    assert e["net_incremental_margin_after_spend_inr"] > 0
    assert abs(e["net_incremental_margin_after_spend_inr"] - (e["incremental_gross_margin_inr"] - e["spend_inr"])) <= 1
    assert all(x["expected_gross_margin_inr"] > x["budget_inr"] for x in p["budget_split"])
    assert p["vendor_cofunding"]["upside_inr"] > 0
    assert p["vendor_cofunding"]["net_margin_if_vendors_cofund_inr"] == e["net_incremental_margin_after_spend_inr"] + p["vendor_cofunding"]["upside_inr"]
    # the 5 lakh cannot all be deployed profitably: Compass says so
    assert 0 < p["recommended_spend_inr"] < 500_000 and p["held_back_inr"] == 500_000 - p["recommended_spend_inr"]
    assert "the rest doesn't pay back" in p["advice"] and p["recommended_spend_text"] in p["advice"]
    assert any(a["agent"] == "anchor" and a["counterparty_id"] == "PAWPURE" and a["type"] == "promo_funding" for a in p["vendor_asks"])
    assert any("stock cover" in r for r in p["risks"])  # PAW-T1: 14 days against a 4-week push
    # saved, and the console endpoint serves it
    assert S().get("g_plans", "PLAN-treats")["budget_inr"] == 500_000
    assert service.current_plan()["default"] is False


def test_growth_plan_small_budget_is_fully_deployed_and_never_loses_money():
    p = call("growth_plan", subcategory="treats", budget_inr=50_000, horizon_weeks=4)
    assert p["ok"] and p["unallocated_inr"] == 0 and p["recommended_spend_inr"] == 50_000
    assert p["expected"]["net_incremental_margin_after_spend_inr"] > 0 and "pays back" in p["advice"]
    big = call("growth_plan", subcategory="treats", budget_inr=5_000_000, horizon_weeks=4)
    mid = call("growth_plan", subcategory="treats", budget_inr=500_000, horizon_weeks=4)
    assert big["recommended_spend_inr"] == mid["recommended_spend_inr"]  # more money does not buy more profitable spend
    assert big["expected"]["net_incremental_margin_after_spend_inr"] > 0


def test_growth_plan_spends_nothing_when_nothing_pays_back(monkeypatch):
    monkeypatch.setattr(calc, "CATEGORY_FOCUS_HAIRCUT", 0.1)
    p = call("growth_plan", subcategory="treats", budget_inr=500_000, horizon_weeks=4)
    assert p["ok"] and p["recommended_spend_inr"] == 0 and p["budget_split"] == [] and p["unallocated_inr"] == 500_000
    assert "would not spend" in p["advice"] and p["expected"]["net_incremental_margin_after_spend_inr"] == 0


def test_synthetic_data_is_in_realistic_ranges():
    from categorydesk.growth import data as gdata

    assert all(25 <= s["margin_pct"] <= 40 for s in gdata.skus())
    d = service.load()
    best = sorted((calc.agg_roi([r])["incremental_roas"] for r in d.history), reverse=True)[:5]
    assert all(2 <= x <= 6.5 for x in best)


def test_growth_plan_rejects_bad_input():
    assert not call("growth_plan", subcategory="cars", budget_inr=1000)["ok"]
    assert not call("growth_plan", subcategory="treats", budget_inr=0)["ok"]


# ---------------- ad sales ----------------


def _package(budget=150_000):
    r = call("build_asset_package", cp="PAWPURE-MKT", brand="PawPure", budget_inr=budget)
    assert r["ok"], r
    return r


def test_inventory_and_pitch_ranking():
    inv = call("asset_inventory")
    assert inv["ok"] and inv["total_slots"] == 72 and inv["sold"] + inv["unsold"] == 72
    assert inv["unsold_value_inr"] == sum(a["unsold_value_inr"] for a in inv["assets"])
    picks = call("pick_brands_to_pitch")
    assert picks["brands"][0]["brand"] == "PawPure" and picks["brands"][0]["marketing_contact_id"] == "PAWPURE-MKT"
    h = call("brand_ad_history", brand="PawPure")
    assert h["best"]["asset_id"] == "whatsapp_broadcast" and h["worst"]["asset_id"] == "homepage_banner"
    assert not call("asset_inventory", month="2020-01")["ok"]


def _rate_card_total(pid):
    return S().get("g_packages", pid)["expected"]["price"]["list_total_inr"]


def test_package_fits_budget_and_uses_unsold_slots_only():
    r = _package(150_000)
    assert _rate_card_total(r["package_id"]) <= 150_000
    ids = [i["slot_id"] for i in r["items"]]
    assert len(set(ids)) == len(ids)
    for i in r["items"]:
        s = S().get("g_slots", i["slot_id"])
        assert s["status"] == "unsold" and i["incremental_roas"] >= calc.MIN_USEFUL_IROAS
        assert i["start_date"] >= date.today().isoformat()
    assert all(i["asset_id"] != "homepage_banner" for i in r["items"])
    assert any(i["target_segment"] and i["target_segment"]["id"] == "dog_chicken_treat_no_grainfree" for i in r["items"])
    assert not any("floor" in k for i in r["items"] for k in i)  # floors stay private
    # the model sees the opening and target price, never the rate card or the walk-away
    assert set(r["price"]) == {"opening_price_inr", "target_price_inr"} and "walk" not in str(r).lower() and "floor_total" not in str(r)
    oh = r["objection_handling"]
    assert "incremental" in oh["if_they_say_roi_was_low"] and oh["smaller_test_offer"]["budget_inr"] < _rate_card_total(r["package_id"])
    assert S().get("g_packages", oh["smaller_test_offer"]["package_id"]) is not None


def test_brand_types_all_three_appear_and_pawpure_is_premium_with_reasons():
    d = service.load()
    types = {b["id"]: calc.classify_brand(d, b) for b in d.brands}
    assert {t["type"] for t in types.values()} == {"premium", "standard", "strategic"}
    assert types["pawpure"]["type"] == "premium" and types["munchkin"]["type"] == "strategic" and types["whiskerly"]["type"] == "standard"
    assert all(t["reasons"] for t in types.values())
    for t in types.values():
        assert (t["open_pct"], t["target_pct"], t["walk_away_pct"]) == calc.BRAND_TYPES[t["type"]]
    assert calc.BRAND_TYPES == {"premium": (130, 120, 100), "standard": (120, 100, 100), "strategic": (100, 100, 80)}


def test_price_points_follow_the_brand_type():
    items = [{"rate_inr": 10_000}, {"rate_inr": 20_000}]  # rate card 30,000
    for t, (o, tg, w) in calc.BRAND_TYPES.items():
        p = calc.price_package(items, 0, calc.BRAND_TYPES[t])
        assert (p["open_total_inr"], p["target_total_inr"], p["floor_total_inr"]) == (300 * o, 300 * tg, 300 * w)
        assert p["net_total_inr"] == p["open_total_inr"] and p["within_floor"]
    prem = calc.price_package(items, 23.0, calc.BRAND_TYPES["premium"])  # 130 -> 100.1 of 100: still inside
    assert prem["within_floor"] and not calc.price_package(items, 24.0, calc.BRAND_TYPES["premium"])["within_floor"]
    strat = calc.price_package(items, 20.0, calc.BRAND_TYPES["strategic"])  # 100 -> 80: exactly the walk-away
    assert strat["within_floor"] and not calc.price_package(items, 21.0, calc.BRAND_TYPES["strategic"])["within_floor"]


def test_pitch_instruction_has_type_style_and_never_the_walk_away():
    cp = S().get("counterparties", "PAWPURE-MKT")
    ctx = preload.build("compass", cp, None, "CALL-Z")
    assert "BRAND TYPE: premium" in ctx and "scarcity" in ctx.lower()
    si = agents.system_instruction("compass", cp, "none", None, ctx).lower()
    assert "walk-away price of" not in si and "floor price of" not in si
    mk = S().get("counterparties", "BR-02-MKT")
    assert "BRAND TYPE: strategic" in preload.build("compass", mk, None, "CALL-Z")


def test_discount_below_the_walk_away_needs_approval_and_cites_the_rule():
    pid = _package()["package_id"]
    rate_card = _rate_card_total(pid)
    ok = call("quote_package", package=pid, discount_pct=10)  # PawPure is premium: opens at 130% of the rate card
    assert ok["ok"] and ok["opening_price_inr"] == round(rate_card * 1.3) and ok["target_price_inr"] == round(rate_card * 1.2)
    assert ok["net_total_inr"] == round(ok["opening_price_inr"] * 0.9) and ok["status"] == "quoted" and not ok["at_or_above_target"]
    assert abs(ok["suggested_counter_discount_pct"] - 7.7) < 0.1
    assert "list_total_inr" not in ok and "max_discount_without_approval_pct" not in ok
    assert call("quote_package", package=pid, discount_pct=22.9)["ok"]  # just above the walk-away (100% of the rate card)
    r = call("quote_package", package=pid, discount_pct=40)
    again = call("quote_package", package=pid, discount_pct=15)  # a counter-offer does not kill the held request
    assert again["ok"] and S().get("approvals", r["approval_id"])["status"] == "pending"
    assert call("book_assets", package=pid, confirmed=True)["ok"]  # but holding inside the limit supersedes it
    assert S().get("approvals", r["approval_id"])["status"] == "rejected"
    pid = _package(155_000)["package_id"]
    r = call("quote_package", package=pid, discount_pct=40)
    assert r["ok"] is False and r["approval_required"] and r["rule"] == "adsales.rate_card_floor"
    walk = calc.price_package(S().get("g_packages", pid)["items"], 0, calc.BRAND_TYPES["premium"])["floor_total_inr"]
    assert r["label"] == "rate-card floor price" and str(walk) not in str(r).replace(",", "")  # the model never sees the walk-away amount
    assert "floor_total_inr" not in r and "max_discount_pct" not in r and r["suggested_counter_discount_pct"] < 10
    ap = S().get("approvals", r["approval_id"])
    assert ap["status"] == "pending" and ap["kind"] == "asset_discount" and ap["payload"]["check"]["rule"] == "adsales.rate_card_floor"
    assert ap["payload"]["check"]["limit"] == walk  # the manager's screen does show it
    assert S().get("g_packages", pid)["status"] == "pending_approval"
    assert "approval" in call("book_assets", package=pid, confirmed=True)["error"]  # cannot hold while the approval is pending
    res = common.decide_approval_row(r["approval_id"], "approve")  # manager approves: the held quote is applied
    assert res["ok"]
    pk = S().get("g_packages", pid)
    assert pk["status"] == "quoted" and pk["quote"]["approved_below_floor"] and pk["quote"]["discount_pct"] == 40
    held = call("book_assets", package=pid, confirmed=True)
    assert held["ok"] and held["held_revenue_inr"] == pk["quote"]["net_total_inr"]


def test_strategic_brand_opens_at_rate_card_and_may_go_to_80():
    r = call("build_asset_package", cp="BR-02-MKT", brand="Munchkin Naturals", budget_inr=150_000)
    assert r["ok"] and r["brand_type"]["type"] == "strategic"
    pid = r["package_id"]
    rate_card = _rate_card_total(pid)
    q = call("quote_package", cp="BR-02-MKT", package=pid, discount_pct=0)
    assert q["opening_price_inr"] == q["target_price_inr"] == rate_card and q["suggested_counter_discount_pct"] == 0
    assert call("quote_package", cp="BR-02-MKT", package=pid, discount_pct=19.9)["ok"]
    assert call("quote_package", cp="BR-02-MKT", package=pid, discount_pct=25)["approval_required"]


def test_book_assets_holds_then_unrelated_undo_releases():
    pk = _package()
    pid = pk["package_id"]
    before = S().find("g_slots")
    r = call("book_assets", package=pid)  # no confirmation
    assert r["ok"] is False and "read back and get a yes first" in r["error"]
    assert S().find("g_slots") == before
    call("quote_package", package=pid, discount_pct=5)
    r = call("book_assets", package=pid, confirmed=True)
    assert r["ok"] and r["status"] == "held" and r["slots_held"] == len(pk["items"]) and r["hold_hours"] == 48
    assert "HELD" in r["message"] and "booked" in r["message"]
    held = [S().get("g_slots", i["slot_id"]) for i in pk["items"]]
    assert all(s["status"] == "held" and s["brand_id"] == "pawpure" and s["package_id"] == pid for s in held)
    assert sum(s["sold_price_inr"] for s in held) == r["held_revenue_inr"] == round(round(_rate_card_total(pid) * 1.3) * 0.95)
    assert S().get("g_packages", pid)["status"] == "verbal_yes"
    assert not call("book_assets", package=pid, confirmed=True)["ok"]  # already held
    assert not call("quote_package", package=pid)["ok"]
    inv = call("asset_inventory")
    assert inv["booked_revenue_inr"] == sum(a["sold_revenue_inr"] for a in inv["assets"]) and inv["held"] == len(pk["items"])
    assert all(i["slot_id"] not in [x["slot_id"] for x in call("build_asset_package", cp="PAWPURE-MKT", brand="PawPure", budget_inr=150_000)["items"]]
               for i in pk["items"])  # held slots are not offered again
    ev = S().one("events", {"type": "write"}, order_by="id", desc=True)
    assert ev["title"].startswith("book_assets PawPure")
    assert common.undo_event(ev["id"])["ok"]
    assert all(S().get("g_slots", i["slot_id"])["status"] == "unsold" for i in pk["items"])
    assert S().get("g_packages", pid)["status"] == "quoted"


def _hold(budget=150_000, discount=5):
    pid = _package(budget)["package_id"]
    ctx = make_ctx("compass", "PAWPURE-MKT", call_id="CALL-HOLD")
    assert run_tool(ctx, "quote_package", {"package": pid, "discount_pct": discount})["ok"]
    assert run_tool(ctx, "book_assets", {"package": pid, "confirmed": True})["ok"]
    return pid


def test_deal_summary_email_after_the_call_then_confirm_link_books():
    pid = _hold()
    pk = S().get("g_packages", pid)
    assert S().find("g_outbox") == []  # nothing is sent while the call is still on
    rows = service.finalize_call_deals("CALL-HOLD")  # what main.py does the moment the call ends
    assert len(rows) == 1 and service.finalize_call_deals("CALL-HOLD") == []  # once only
    m = S().find("g_outbox")[0]
    assert m["kind"] == "deal_summary" and m["package_id"] == pid and m["status"] == "sent" and m["to_name"].startswith("PawPure marketing")
    assert (clock.parse(m["created_ts"]) - clock.parse(m["call_ended_ts"])).total_seconds() <= service.MAX_EMAIL_DELAY_MIN * 60
    net = pk["quote"]["net_total_inr"]
    assert calc.inr_full(net) in m["body"] and pk["items"][0]["label"] in m["body"] and "48 hours" in m["body"] and m["token"] in m["body"]
    ev = S().one("events", {"type": "email"}, order_by="id", desc=True)
    assert ev["call_id"] == "CALL-HOLD" and "Deal-summary email" in ev["title"]
    # console view
    with TestClient(app) as c:
        ads = c.get("/api/growth/adsales").json()
        assert ads["outbox"][0]["package_id"] == pid and ads["outbox"][0]["minutes_after_call_end"] <= 5
        assert ads["held_value_inr"] == net and ads["booked_via_compass_inr"] == 0
        assert next(r for r in ads["pipeline"] if r["brand"] == "PawPure")["package_status"] == "verbal_yes"
        page = c.get(f"/api/adsales/confirm/{m['token']}")  # the brand opens the link: a page with a button, nothing changes yet
        assert page.status_code == 200 and "Confirm booking" in page.text and "method=post" in page.text
        assert S().get("g_packages", pid)["status"] == "verbal_yes" and c.get("/api/growth/adsales").json()["booked_via_compass_inr"] == 0
        page = c.post(f"/api/adsales/confirm/{m['token']}")  # the button
        assert page.status_code == 200 and "Booking confirmed" in page.text
        assert c.post(f"/api/adsales/confirm/{m['token']}").status_code == 200  # idempotent
        assert "Booking confirmed" in c.get(f"/api/adsales/confirm/{m['token']}").text
        assert c.get("/api/adsales/confirm/nope").status_code == 404 and c.post("/api/adsales/confirm/nope").status_code == 404
        ads = c.get("/api/growth/adsales").json()
        assert ads["booked_via_compass_inr"] == net and ads["held_value_inr"] == 0 and ads["outbox"][0]["status"] == "confirmed"
    assert S().get("g_packages", pid)["status"] == "booked"
    assert all(S().get("g_slots", i["slot_id"])["status"] == "sold" for i in pk["items"])
    assert S().one("events", {"type": "booking"})["title"].startswith("PawPure confirmed")


def test_unconfirmed_hold_is_released_after_48_hours_with_a_follow_up_task():
    pid = _hold()
    pk = S().get("g_packages", pid)
    service.finalize_call_deals("CALL-HOLD")
    token = S().find("g_outbox")[0]["token"]
    clock.advance(hours=47)
    assert service.expire_holds() == [] and S().get("g_packages", pid)["status"] == "verbal_yes"
    clock.advance(hours=2)
    assert service.expire_holds() == [pid]
    assert S().get("g_packages", pid)["status"] == "expired"
    assert all(S().get("g_slots", i["slot_id"])["status"] == "unsold" and S().get("g_slots", i["slot_id"])["package_id"] is None for i in pk["items"])
    t = S().one("tasks", {"created_by": "system"})
    assert t["counterparty_id"] == "PAWPURE-MKT" and pid in t["goal"] and t["status"] == "open"
    assert S().one("events", {"type": "hold"}) and S().find("g_outbox")[0]["status"] == "expired"
    with TestClient(app) as c:  # a late click does not book released slots
        assert c.get(f"/api/adsales/confirm/{token}").status_code == 410 and c.post(f"/api/adsales/confirm/{token}").status_code == 410
    assert service.expire_holds() == [] and len(S().find("tasks", {"created_by": "system"})) == 1


def test_book_refuses_a_slot_sold_meanwhile():
    pk = _package()
    pid = pk["package_id"]
    S().update("g_slots", pk["items"][0]["slot_id"], {"status": "sold", "brand_id": "tailwag", "sold_price_inr": 1})
    r = call("book_assets", package=pid, confirmed=True)
    assert r["ok"] is False and "no longer available" in r["error"]
    assert S().get("g_packages", pid)["status"] != "booked"


# ---------------- customers and campaigns ----------------


def test_segments_match_the_customer_table():
    custs = S().find("g_customers")
    assert len(custs) == 2000
    skus = S().find("g_skus")
    computed = {s["id"]: s["size"] for s in calc.compute_segments(custs, skus, date.today())}
    stored = {s["id"]: s["size"] for s in S().find("g_segments")}
    assert computed == stored and stored["dog_chicken_treat_no_grainfree"] > 100
    # every member of the demo segment really bought chicken treats 25-35 days ago and never grain-free
    by_sku = {s["id"]: s for s in skus}
    seg = [c for c in custs if calc.in_segment("dog_chicken_treat_no_grainfree", c, by_sku, date.today())]
    for c in seg[:50]:
        assert c["pet_type"] == "dog" and not any(by_sku[p["sku"]]["grain_free"] for p in c["purchases"])


def test_find_segments_and_recommendations():
    r = call("find_customer_segments", target="PAW-T1")
    assert r["ok"] and r["segments"][0]["segment_id"] == "dog_chicken_treat_no_grainfree"
    assert call("find_customer_segments", target="PawPure")["segments"][0]["segment_id"] == "dog_chicken_treat_no_grainfree"
    rec = call("recommend_products_for", segment="dog_chicken_treat_no_grainfree")
    assert [p["sku_id"] for p in rec["products"]][0] == "PAW-T1"
    assert all(S().get("g_skus", p["sku_id"])["grain_free"] for p in rec["products"])
    prof = call("segment_profile", segment="chicken treat repeat")
    assert prof["ok"] and prof["segment_id"] == "dog_chicken_treat_no_grainfree" and prof["best_channel"]["channel"] == "whatsapp"


def test_offer_is_capped_by_the_margin_rule():
    assert calc.max_offer_pct(36, 25) == 14.6  # 1 - 0.64/0.75
    assert calc.margin_after_offer(36, 14.6) >= 25
    assert calc.max_offer_pct(24, 25) == 0.0
    r = call("draft_campaign", segment="dog_chicken_treat_no_grainfree", product="PAW-T1", channel="whatsapp", offer_pct=40)
    assert r["ok"] and r["offer"]["pct"] == 14.6 and r["offer"]["capped"] and r["offer"]["margin_after_pct"] >= 25


def test_copy_is_validated_and_language_follows_the_segment():
    base = dict(segment="dog_chicken_treat_no_grainfree", product="PAW-T1", channel="whatsapp")
    bad = call("draft_campaign", message="Get 99% off today!", **base)
    assert bad["ok"] is False and "99" in bad["error"]
    good = call("draft_campaign", message="Hi! PawPure Grain-Free Chicken Treats 200g, 8% off, now ₹321.", **base)
    assert good["ok"] and good["copy"]["source"].startswith("written by Compass")
    long = call("draft_campaign", message="x" * 400, **{**base, "channel": "push"})
    assert long["ok"] is False and "at most" in long["error"]
    hing = call("draft_campaign", segment="puppy_parents_starter", product="PAW-T2", channel="push")
    assert hing["ok"] and hing["language"] == "hinglish" and "ab sirf" in hing["copy"]["body"]
    assert not call("draft_campaign", segment="cat_litter_replenish_due", product="PAW-T1", channel="push")["ok"]  # does not fit
    assert not call("draft_campaign", segment="dog_chicken_treat_no_grainfree", product="WHI-T3", channel="push")["ok"]  # low stock


def test_campaign_forecast_launch_and_results():
    d = call("draft_campaign", segment="dog_chicken_treat_no_grainfree", product="PAW-T1", channel="whatsapp")
    cid = d["campaign_id"]
    f = call("forecast_campaign", campaign=cid)
    seg = S().get("g_segments", "dog_chicken_treat_no_grainfree")
    rate = S().get("g_response", "dog_chicken_treat_no_grainfree|whatsapp")
    reach = seg["data"]["channel_reach"]["whatsapp"]
    assert f["reachable"] == reach and f["audience_size"] == seg["size"]
    factor = min(1.6, max(0.7, 1 + 0.04 * (f["offer_pct"] - rate["avg_offer_pct"])))
    assert f["expected_conversion_pct"] == round(rate["conv_rate_pct"] * factor, 2)
    assert f["expected_orders"] == round(reach * rate["conv_rate_pct"] * factor / 100)
    sku = S().get("g_skus", "PAW-T1")
    price_after = round(sku["price_inr"] * (1 - f["offer_pct"] / 100))
    assert abs(f["expected_revenue_inr"] - f["expected_orders"] * price_after * 1.2) < price_after * 1.2
    assert f["range"]["orders_low"] <= f["expected_orders"] <= f["range"]["orders_high"]
    # results need a launch; launch needs a yes
    assert not call("campaign_results", campaign=cid)["ok"]
    assert "read back" in call("launch_campaign", campaign=cid)["error"]
    assert S().get("g_campaigns", cid)["status"] == "draft"
    r = call("launch_campaign", campaign=cid, confirmed=True)
    assert r["ok"] and r["simulated_send"] and r["messages_sent"] == reach
    assert S().get("g_campaigns", cid)["status"] == "launched"
    assert not call("launch_campaign", campaign=cid, confirmed=True)["ok"]
    a, b = call("campaign_results", campaign=cid), call("campaign_results", campaign=cid)
    assert a["actual"] == b["actual"]  # deterministic
    assert 0.85 * f["expected_orders"] - 1 <= a["actual"]["orders"] <= 1.15 * f["expected_orders"] + 1
    assert a["actual"]["simulated"] and a["forecast"]["orders"] == f["expected_orders"]
    ev = S().one("events", {"type": "write"}, order_by="id", desc=True)
    assert ev["title"].startswith("launch_campaign whatsapp")
    assert common.undo_event(ev["id"])["ok"] and S().get("g_campaigns", cid)["status"] == "draft"


# ---------------- agent wiring, API, mock call ----------------


def test_compass_wiring():
    names = agents.tool_names("compass")
    for t in ("growth_plan", "marketability", "asset_roi", "book_assets", "launch_campaign", "create_task", "pick_brands_to_pitch"):
        assert t in names
    assert len(common.declarations(names)) == len(names)
    assert set(agents.AGENTS["compass"]["kinds"]) == {"manager", "brand_marketing", "vendor", "brand"}  # vendor and brand: performance review calls
    cps = [c["id"] for c in S().find("counterparties") if c["kind"] in agents.AGENTS["compass"]["kinds"]]
    assert {"MGR-01", "PAWPURE-MKT", "BR-02-MKT"} <= set(cps)
    decl = {d["name"]: d for d in common.declarations(["growth_plan"])}["growth_plan"]
    assert decl["parameters"]["required"] == ["subcategory", "budget_inr"]


def _paw_wa_iroas():
    d = service.load()
    r = next(x for x in calc.best_assets(d, d.brand_by_id["pawpure"]) if x["asset_id"] == "whatsapp_broadcast")
    return r["incremental_roas"]


def test_preloaded_context_has_the_snapshot():
    _PAW_WA_IROAS = _paw_wa_iroas()
    cp = S().get("counterparties", "MGR-01")
    ctx = preload.build("compass", cp, None, "CALL-X")
    assert "CATEGORY SNAPSHOT" in ctx and "-12." in ctx and "₹5 lakh" in ctx and "Unsold ad inventory" in ctx
    si = agents.system_instruction("compass", cp, "none", None, ctx)
    assert "growth_plan" in si and "English" in si
    cp = S().get("counterparties", "PAWPURE-MKT")
    ctx = preload.build("compass", cp, None, "CALL-Y")
    assert "BRAND SNAPSHOT: PawPure" in ctx and "WhatsApp broadcast" in ctx and f"{_PAW_WA_IROAS}x" in ctx and "HOW TO PITCH" in ctx


def test_growth_api_endpoints():
    with TestClient(app) as c:
        p = c.get("/api/growth/plan").json()
        assert p["ok"] and p["default"] is True and p["push_list"][0]["drivers"]
        r = c.get("/api/growth/roi").json()
        assert len(r["assets"]) == 10 and len(r["brands"]) == 6 and r["rows"]
        a = c.get("/api/growth/adsales").json()
        assert a["inventory"]["total_slots"] == 72 and a["pipeline"][0]["brand"] == "PawPure"
        k = c.get("/api/growth/campaigns").json()
        assert len(k["segments"]) == 6 and len(k["suggestion"]["previews"]) == 4 and k["campaigns"] == []
        assert c.post("/api/growth/plan").status_code == 405  # read-only


def _drain(ws, kind):
    seen = []
    while True:
        m = ws.receive_json()
        seen.append(m)
        if m["type"] == kind and (kind != "transcript" or m["final"]):
            return seen


def _say(ws, text):
    ws.send_json({"type": "text", "text": text})
    return _drain(ws, "transcript")


def test_mock_manager_flow_plan_campaign_task():
    with TestClient(app) as c, c.websocket_connect("/ws/call") as ws:
        ws.send_json({"type": "start", "agent": "compass", "counterparty_id": "MGR-01"})
        assert ws.receive_json()["type"] == "call_started"
        assert "-12" in _drain(ws, "transcript")[-1]["text"]
        m = _say(ws, "Treats is down 12%, I have 5 lakh this month, what should we do?")
        plan = next(x for x in m if x["type"] == "tool" and x["name"] == "growth_plan")
        assert plan["args"]["budget_inr"] == 500_000 and plan["result"]["ok"]
        assert "PawPure Grain-Free Chicken Treats" in m[-1]["text"]
        m = _say(ws, "Which brand should we pitch?")
        assert any(x["type"] == "tool" and x["name"] == "pick_brands_to_pitch" for x in m) and "PawPure" in m[-1]["text"]
        m = _say(ws, "Run a campaign to the right customers")
        assert any(x["type"] == "tool" and x["name"] == "draft_campaign" for x in m)
        m = _say(ws, "Yes, launch it")
        assert any(x["type"] == "tool" and x["name"] == "launch_campaign" and x["result"]["ok"] for x in m)
        m = _say(ws, "Ask Anchor about promo funding")
        m = _say(ws, "yes")
        assert any(x["type"] == "tool" and x["name"] == "create_task" and x["result"]["ok"] for x in m)
        ws.send_json({"type": "stop"})
        _drain(ws, "call_ended")
    assert S().one("tasks", {"agent": "anchor"})["counterparty_id"] == "PAWPURE"
    assert S().find("g_campaigns", {"status": "launched"})


def test_mock_pitch_flow_objection_discount_booking():
    _PAW_WA_IROAS = _paw_wa_iroas()
    with TestClient(app) as c, c.websocket_connect("/ws/call") as ws:
        ws.send_json({"type": "start", "agent": "compass", "counterparty_id": "PAWPURE-MKT"})
        assert ws.receive_json()["type"] == "call_started"
        first = _drain(ws, "transcript")[-1]["text"]
        assert "WhatsApp broadcast" in first and f"{_PAW_WA_IROAS}x" in first
        m = _say(ws, "Our budget is 1.5 lakh")
        assert any(x["type"] == "tool" and x["name"] == "build_asset_package" and x["result"]["ok"] for x in m)
        m = _say(ws, "Honestly the ROI was low last time")
        assert any(x["type"] == "tool" and x["name"] == "build_asset_package" and x["args"].get("smaller_test") for x in m)
        assert "incremental" in m[-1]["text"]
        m = _say(ws, "Can you do 40% off?")
        q = next(x for x in m if x["type"] == "tool" and x["name"] == "quote_package")
        assert q["result"]["approval_required"] and "rate-card floor price" in m[-1]["text"]
        assert S().find("approvals", {"kind": "asset_discount", "status": "pending"})
        m = _say(ws, "yes book it")
        assert any(x["type"] == "tool" and x["name"] == "book_assets" and x["result"]["ok"] for x in m)
        _drain(ws, "call_ended")
    assert S().find("approvals", {"kind": "asset_discount", "status": "rejected"})  # withdrawn once it was held inside the limit
    assert not S().find("g_packages", {"status": "booked"}) and S().find("g_packages", {"status": "verbal_yes"})
    mail = S().find("g_outbox")  # the deal-summary email was written when the call ended
    assert len(mail) == 1 and mail[0]["status"] == "sent"
    with TestClient(app) as c2:
        assert c2.get(f"/api/adsales/confirm/{mail[0]['token']}").status_code == 200
        assert not S().find("g_packages", {"status": "booked"})  # a GET (mail scanner) never books
        assert c2.post(f"/api/adsales/confirm/{mail[0]['token']}").status_code == 200
    assert S().find("g_packages", {"status": "booked"})


def test_quote_and_hold_are_refused_on_the_manager_call():
    pid = _package()["package_id"]
    mgr = make_ctx("compass", "MGR-01")
    for name, args in (("quote_package", {"package": pid, "discount_pct": 0}), ("book_assets", {"package": pid, "confirmed": True})):
        r = run_tool(mgr, name, args)
        assert r["ok"] is False and r.get("access_denied")
    assert S().get("g_packages", pid)["status"] == "draft" and not [x for x in S().find("g_slots") if x.get("package_id") == pid]
    from categorydesk import guard

    assert not {"quote_package", "book_assets"} & set(guard.tools_for("compass", S().get("counterparties", "MGR-01"), agents.tool_names("compass")))

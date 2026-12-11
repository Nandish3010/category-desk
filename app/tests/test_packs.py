"""Category packs: the platform boots, seeds and takes a mock call with each pack (CATEGORY_PACK)."""

import pytest
from fastapi.testclient import TestClient

from categorydesk import agents, rules, seed
from categorydesk import relationships as rel
from categorydesk.main import app
from categorydesk.packs import available, get_pack
from categorydesk.session import make_ctx
from categorydesk.store import get_store as S
from categorydesk.tools.common import run_tool

from .test_relationships import drain_until, say

PACKS = ["pet_care", "beauty"]


def call(who, name, cp="MGR-01", **args):
    return run_tool(make_ctx(who, cp), name, args)


@pytest.fixture(params=PACKS)
def pack(request, monkeypatch):
    monkeypatch.setenv("CATEGORY_PACK", request.param)
    seed.reset()  # the autouse fixture seeded with the default pack; reseed with this one
    return get_pack()


def test_default_pack_is_pet_care(monkeypatch):
    monkeypatch.delenv("CATEGORY_PACK", raising=False)
    assert get_pack().id == "pet_care" and set(PACKS) <= set(available())


def test_unknown_pack_is_refused(monkeypatch):
    for bad in ("nope", "../x", "pet-care"):
        monkeypatch.setenv("CATEGORY_PACK", bad)
        with pytest.raises(ValueError, match="Unknown CATEGORY_PACK"):
            get_pack()


def test_packs_have_the_same_shape():
    from categorydesk.packs import beauty, pet_care

    a, b = pet_care.PACK, beauty.PACK
    assert set(a.rel_text) == set(b.rel_text) and set(a.ids) == set(b.ids) and set(a.demo) == set(b.demo)
    assert set(a.insight_examples) == set(b.insight_examples) == set(rel.TAGS)
    for p in (a, b):
        assert p.subcategories and p.sku_attributes and p.customer_attributes and p.compliance_docs
        assert set(sum(p.compliance_docs.values(), [])) <= set(p.doc_labels)
        assert set(p.demo["metrics"]) <= set(p.subcategories)  # every metric subcategory is declared
        assert {s for s, _, _ in p.demo["benchmarks"]} <= set(p.demo["metrics"])
    assert "fssai_licence" in a.compliance_docs["pet_food"]
    assert "cdsco_cosmetics_registration" in b.compliance_docs["skincare"] and "fssai_licence" not in str(b.compliance_docs)


def test_boots_and_seeds_with_each_pack(pack):
    ids = pack.ids
    cps = {c["id"] for c in S().find("counterparties")}
    assert {ids["default_brand_cp"], ids["strong_cp"], ids["risk_cp"], ids["driver_cp"], ids["manager_cp"]} <= cps
    assert {v["name"] for v in S().find("vendors")} == {v[1] for v in pack.demo["vendors"]}
    assert {m["subcategory"] for m in S().find("category_metrics")} == set(pack.demo["metrics"])
    assert len(S().find("purchase_orders")) == 4 and S().get("terms", ids["new_vendor"])["status"] == "offer"
    # onboarding documents come from the pack
    for app_row in S().find("brand_applications"):
        need = rules.mandatory_docs(app_row["category"])
        assert need == (pack.compliance_docs.get(app_row["category"]) or rules.playbook()["onboarding"]["mandatory_docs"]["default"])
    with TestClient(app) as c:
        info = c.get("/api/pack").json()
        assert info["id"] == pack.id and info["name"] == pack.name and info["default_brand_cp"] == ids["default_brand_cp"]
        assert set(info["subcategories"]) == set(pack.subcategories)
        assert any(a["id"] == "beacon" and ids["default_brand_cp"] in [x["id"] for x in a["counterparties"]] for a in c.get("/api/agents").json())
        assert len(c.get("/api/state").json()["pos"]) == 4


def test_relationship_seed_follows_the_pack(pack):
    ids = pack.ids
    s = {c: rel.health(c)["score"] for c in (ids["strong_cp"], ids["new_cp"], ids["risk_cp"])}
    assert s[ids["strong_cp"]] >= 75 and s[ids["strong_cp"]] > s[ids["new_cp"]] > s[ids["risk_cp"]]  # delivery drivers = the vendor scorecard
    assert rel.readiness(ids["strong_cp"])["verdict"] == "ready" and rel.readiness(ids["risk_vendor"])["verdict"] == "needs_attention"
    insight = call("anchor", "share_insight", cp=ids["strong_cp"], vendor=ids["strong_cp"])
    assert insight["ok"] and insight["insight"] in (pack.rel_text["sig_strong_own"], pack.rel_text["sig_strong_cat"])  # never the competitor line
    other = {v["name"] for v in S().find("vendors") if v["id"] != ids["strong_cp"]}
    assert not any(n in insight["insight"] for n in other)  # no competitor data, whatever the pack
    # the brief and the meeting flow are category-neutral too
    r = call("compass", "suggest_meeting_slots", vendor=ids["strong_cp"], when="next week")
    assert r["readiness"] == "ready" and r["slots"]
    assert call("compass", "meeting_brief", vendor=ids["strong_cp"])["presentation"]["slides"]


def test_agent_instructions_carry_the_pack_wording(pack):
    for who in ("compass", "beacon", "anchor", "harbor"):
        si = agents.system_instruction(who, {"name": "x"}, "", None)
        assert f"Category pack: {pack.name}" in si and next(iter(pack.subcategories.values())) in si
        assert pack.retailer in si
    other = "beauty" if pack.id == "pet_care" else "pet_care"
    from importlib import import_module

    other_pack = import_module(f"categorydesk.packs.{other}").PACK
    assert other_pack.retailer not in agents.system_instruction("beacon", {"name": "x"}, "", None)


def test_mock_onboarding_call_with_each_pack(pack):
    ids = pack.ids
    missing = next(a for a in pack.demo["applications"] if a[0] == ids["new_app"])
    doc = next(d for d, v in missing[3].items() if v == "missing").replace("_", " ")
    with TestClient(app) as c, c.websocket_connect("/ws/call") as ws:
        ws.send_json({"type": "start", "agent": "beacon", "counterparty_id": ids["default_brand_cp"]})
        assert ws.receive_json()["type"] == "call_started"
        first = drain_until(ws, "transcript")
        assert doc in first[-1]["text"] and any(m["type"] == "tool" and m["name"] == "get_doc_checklist" for m in first)
        say(ws, "Friday tak bhej denge")
        msgs = drain_until(ws, "transcript")
        assert any(m["type"] == "tool" and m["name"] == "mark_doc_promised" and m["result"]["ok"] for m in msgs)
        say(ws, "ok bye")
        drain_until(ws, "call_ended")
    brand = missing[1]
    assert next(a for a in S().find("brand_applications") if a["brand"] == brand)["status"] == "conditional"


def test_mock_compass_call_boots_with_each_pack(pack):
    with TestClient(app) as c, c.websocket_connect("/ws/call") as ws:
        ws.send_json({"type": "start", "agent": "compass", "counterparty_id": pack.ids["manager_cp"]})
        assert ws.receive_json()["type"] == "call_started"
        assert drain_until(ws, "transcript")[-1]["role"] == "agent"
        say(ws, "ok bye")
        drain_until(ws, "call_ended")


PET_WORDS = ("pet", "dog", "cat ", "cats", "puppy", "kitten", "treat", "kibble", "litter", "grooming", "pawpure", "munchkin", "whiskerly", "tailwag")


def test_beauty_growth_says_not_loaded_and_never_talks_pets(monkeypatch):
    """No beauty growth dataset yet: Compass's growth tools and context say so; nothing pet-related leaks in."""
    from categorydesk import preload

    monkeypatch.setenv("CATEGORY_PACK", "beauty")
    seed.reset()
    assert not S().find("g_skus") and not S().find("g_brands")
    for name, args in (("growth_plan", {"subcategory": "skincare", "budget_inr": 500000}), ("product_push_candidates", {"subcategory": "skincare"}),
                       ("asset_roi", {}), ("best_assets_for", {"brand": "Glowleaf"}), ("pick_brands_to_pitch", {}),
                       ("find_customer_segments", {"target": "serum"}), ("marketability", {"target": "serum"})):  # fmt: skip
        r = call("compass", name, **args)
        assert r["ok"] is False and r["growth_data_loaded"] is False and "not loaded for this category pack" in r["error"], name
        assert not any(w in str(r).lower() for w in PET_WORDS), name
    ctx = preload.build("compass", S().get("counterparties", "MGR-01"), None)
    si = agents.system_instruction("compass", {"name": "Priya", "kind": "manager", "id": "MGR-01"}, "", None, ctx)
    assert "not loaded for this category pack" in si and "beauty and personal-care" in si
    assert not any(w in si.lower() for w in PET_WORDS)
    with TestClient(app) as c:
        for path in ("plan", "roi", "adsales", "campaigns"):
            j = c.get(f"/api/growth/{path}").json()
            assert j["ok"] is False and j["growth_data_loaded"] is False


def test_pet_care_growth_still_loaded(monkeypatch):
    monkeypatch.setenv("CATEGORY_PACK", "pet_care")
    seed.reset()
    assert call("compass", "growth_plan", subcategory="treats", budget_inr=500000)["ok"]

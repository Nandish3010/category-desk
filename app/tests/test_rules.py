from categorydesk import rules


def test_margin_floor():
    assert rules.check_margin(25)["ok"]
    r = rules.check_margin(24)
    assert not r["ok"] and r["rule"] == "negotiation.margin_floor_pct" and r["limit"] == 25 and r["value"] == 24


def test_credit_and_moq():
    assert rules.check_credit_days(30)["ok"]
    assert rules.check_credit_days(45)["rule"] == "negotiation.max_credit_days"
    assert not rules.check_credit_days(45)["ok"]
    assert rules.check_moq(500)["ok"] and not rules.check_moq(501)["ok"]


def test_evaluate_offer():
    ev = rules.evaluate_offer(26, 45, 400, 5)
    assert not ev["ok"] and [v["rule"] for v in ev["violations"]] == ["negotiation.max_credit_days"]
    assert not ev["meets_margin_target"]
    assert rules.evaluate_offer(28, 30, 400, 5)["ok"]


def test_short_shipment():
    assert rules.check_short_shipment(100, 90)["ok"]
    r = rules.check_short_shipment(100, 80)
    assert not r["ok"] and r["value"] == 20 and r["rule"] == "inward.short_shipment_tolerance_pct"


def test_docs():
    assert "fssai_licence" in rules.mandatory_docs("pet_food")
    assert rules.mandatory_docs("toys") == ["gst_certificate", "trademark_or_noc"]
    docs = {"fssai_licence": "missing", "gst_certificate": "received", "trademark_or_noc": "received",
            "product_lab_report": "received"}  # fmt: skip
    assert not rules.check_onboarding_status("pet_food", docs, "conditional")["ok"]
    docs["fssai_licence"] = "promised:2026-12-04"
    assert rules.check_onboarding_status("pet_food", docs, "conditional")["ok"]
    assert not rules.check_onboarding_status("pet_food", docs, "approved")["ok"]


def test_labels_are_plain_language():
    assert rules.check_short_shipment(100, 80)["label"] == "shortage limit 10%"
    assert rules.check_credit_days(45)["label"] == "max credit 30 days"
    assert rules.check_margin(20)["label"] == "margin floor 25%"
    for r in (rules.check_moq(900), rules.check_slot_free(None), rules.check_onboarding_status("pet_food", {}, "approved")):
        assert "." not in r["label"] and "_" not in r["label"]

from categorydesk import memory


def _tc(name, ok=True, **args):
    return {"name": name, "args": args, "result": {"ok": ok}}


def test_unrecorded_acceptance_is_rewritten():
    s = "Anchor call with Karan. Karan accepted 27.5% before hanging up. Follow up next week."
    calls = [_tc("evaluate_offer", margin_pct=27.5, credit_days=30)]
    out = memory.ground_summary(s, calls, [])
    assert "accepted" not in out.lower()
    assert "No agreement reached; last offer margin pct 27.5, credit days 30." in out
    assert "Follow up next week." in out


def test_refused_agreement_does_not_count():
    calls = [{"name": "record_agreement", "args": {"margin_pct": 30}, "result": {"ok": False, "approval_required": True}}]
    out = memory.ground_summary("Vendor agreed to 30%.", calls, [])
    assert out.startswith("No agreement reached; last offer margin pct 30")


def test_recorded_agreement_kept():
    s = "Terms agreed at 28%."
    assert memory.ground_summary(s, [_tc("record_agreement", margin_pct=28)], []) == s


def test_no_claim_untouched_and_transcript_fallback():
    assert memory.ground_summary("Discussed shipment.", [], []) == "Discussed shipment."
    out = memory.ground_summary("They agreed.", [], [{"role": "caller", "text": "ok 27.5% final"}])
    assert "last offer 27.5%" in out

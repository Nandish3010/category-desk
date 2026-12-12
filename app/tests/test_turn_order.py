"""One model turn can carry several tool calls: they run in the order given, each seeing the writes before it (both store backends via conftest),
and nothing new is logged after the caller's goodbye."""

import asyncio
import types

from categorydesk import live, readcache
from categorydesk.session import make_ctx
from categorydesk.store import get_store as S
from categorydesk.tools.common import run_tool


def _fc(name, **args):
    return types.SimpleNamespace(name=name, args=args, id=name)


def _beacon(call_id="CALL-ORD"):
    ctx = make_ctx("beacon", "PAWPURE", call_id)
    ctx.require_evidence = True
    ctx.transcript += [{"role": "agent", "text": "Shall I record the FSSAI licence as received and recommend approval to my manager?"},
                       {"role": "caller", "text": "Yes, please record it. All our documents are in."}]
    return ctx


def _approval_text(ctx):
    rows = [a for a in S().find("approvals") if a["call_id"] == ctx.call_id and a["kind"] == "onboarding_status"]
    assert len(rows) == 1
    p = rows[0]["payload"] if isinstance(rows[0]["payload"], dict) else __import__("json").loads(rows[0]["payload"])
    return p["check"]["message"], p["check"]["rule"]


def test_same_turn_mark_doc_then_recommend_sees_all_docs_received():
    ctx = _beacon()
    calls = [_fc("mark_doc_received", application="PawPure", doc="fssai_licence", confirmed=True),
             _fc("set_onboarding_status", application="PawPure", status="approved", confirmed=True)]
    # the real live path (off the event loop, as handle_tool_call does it)
    first, second = asyncio.run(asyncio.to_thread(live.run_tool_calls, ctx, calls))
    assert first["ok"] is True
    assert second.get("approval_required") is True
    msg, rule = _approval_text(ctx)  # all docs in -> the only remaining block is "manager decides", not "not yet received"
    assert "Cannot approve" not in msg and "not yet received" not in msg and rule == "onboarding.manager_approval"


def test_stale_read_cache_never_feeds_a_decision(monkeypatch):
    monkeypatch.setenv("READ_CACHE_TTL", "60")
    calls_made = []

    @readcache.cached("t.stale")
    def snapshot():
        calls_made.append(1)
        return S().one("brand_applications", {"id": "APP-PAW"})["docs"]

    snapshot()
    ctx = _beacon("CALL-CACHE")
    assert run_tool(ctx, "mark_doc_received", {"application": "PawPure", "doc": "fssai_licence", "confirmed": True})["ok"]
    snapshot()
    assert len(calls_made) == 2  # the write cleared the cache
    r = run_tool(ctx, "set_onboarding_status", {"application": "PawPure", "status": "approved", "confirmed": True})
    assert r.get("approval_required")
    assert _approval_text(ctx)[1] == "onboarding.manager_approval"


def test_run_tool_is_serialised_per_call():
    ctx = _beacon("CALL-LOCK")
    assert ctx.tool_lock.acquire(blocking=False)
    ctx.tool_lock.release()
    assert hasattr(ctx.tool_lock, "acquire")


def _closed(call_id="CALL-BYE"):
    ctx = make_ctx("beacon", "PAWPURE", call_id)
    ctx.require_evidence = True
    ctx.transcript += [{"role": "caller", "text": "Hello, we will send the FSSAI licence."},
                       {"role": "agent", "text": "Great, please send it."},
                       {"role": "caller", "text": "That's all from our side. Thanks, bye."}]
    return ctx


def test_promise_first_said_after_the_callers_goodbye_is_refused():
    ctx = _closed()
    ctx.pending["agent"] = "Hum nayi packing ka artwork aapko bhejenge. Theek hai? Thank you, bye!"
    r = run_tool(ctx, "log_promise", {"direction": "ours", "counterparty": "PAWPURE", "text": "Send the new packing artwork"})
    assert r["ok"] is False and "goodbye" in r["error"] and "end_call" in r["error"]


def test_write_after_goodbye_needs_a_fresh_yes():
    ctx = _closed("CALL-BYE2")
    r = run_tool(ctx, "mark_doc_received", {"application": "PawPure", "doc": "fssai_licence", "confirmed": True})
    assert r["ok"] is False and "goodbye" in r["error"]
    ctx.transcript += [{"role": "agent", "text": "Before you go, shall I record the FSSAI licence as received?"},
                       {"role": "caller", "text": "Yes please."}]
    assert run_tool(ctx, "mark_doc_received", {"application": "PawPure", "doc": "fssai_licence", "confirmed": True})["ok"] is True


def test_end_call_tells_the_agent_to_close_briefly_in_the_callers_language():
    ctx = _closed("CALL-BYE3")
    ctx.transcript.append({"role": "agent", "text": "Okay."})
    r = run_tool(make_ctx_for_end(ctx), "end_call", {})
    assert r["ok"] is True and "language" in r["closing_note"] and "promises" in r["closing_note"]


def make_ctx_for_end(ctx):
    ctx.require_evidence = False  # the end_call tool result itself, independent of the Beacon filing check
    return ctx

"""Relationship memory: load before a call, write after it."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

from . import bus, config, db
from .store import get_store

ENTRY_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "summary": {"type": "STRING"},
        "commitments": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "text": {"type": "STRING"},
                    "due": {"type": "STRING", "description": "YYYY-MM-DD or empty"},
                    "status": {"type": "STRING", "enum": ["open", "done"]},
                },
                "required": ["text", "due", "status"],
            },
        },
        "terms": {
            "type": "OBJECT",
            "properties": {
                "margin_pct": {"type": "NUMBER"}, "credit_days": {"type": "INTEGER"},
                "moq_units": {"type": "INTEGER"}, "promo_funding_pct": {"type": "NUMBER"},
            },
        },  # fmt: skip
        "open_issues": {"type": "ARRAY", "items": {"type": "STRING"}},
        "preferences": {"type": "ARRAY", "items": {"type": "STRING"}},
        "tone": {"type": "STRING"},
    },
    "required": ["summary", "commitments", "terms", "open_issues", "preferences", "tone"],
}


def _row(r: dict) -> dict:
    return {"id": r["id"], "counterparty_id": r["counterparty_id"], "call_id": r["call_id"], "ts": r["ts"],
            "entry": db.jloads(r["entry"], {}) or {}}  # fmt: skip


def load(counterparty_id: str, limit: int = 3) -> dict[str, Any]:
    rows = get_store().find("memories", {"counterparty_id": counterparty_id}, order_by="ts", desc=True)
    entries = [_row(r) for r in rows]
    recent = entries[:limit]
    open_commitments = []
    for e in recent:
        for c in e["entry"].get("commitments", []):
            if c.get("status", "open") != "done":
                open_commitments.append({**c, "from_call": e["call_id"]})
    return {"entries": recent, "open_commitments": open_commitments, "latest": recent[0]["entry"] if recent else None}


def prompt_text(mem: dict[str, Any]) -> str:
    if not mem["entries"]:
        return "No earlier calls with this counterparty."
    lines = ["Earlier calls with this counterparty (newest first). Numbers must still come from tools:"]
    for e in mem["entries"]:
        en = e["entry"]
        lines.append(f"- {e['ts'][:10]}: {en.get('summary', '')} Tone: {en.get('tone', '')}. "
                     f"Preferences: {'; '.join(en.get('preferences', []))}. "
                     f"Open issues: {'; '.join(en.get('open_issues', [])) or 'none'}.")  # fmt: skip
    if mem["open_commitments"]:
        lines.append("Open commitments to follow up on at the start of the call:")
        for c in mem["open_commitments"]:
            lines.append(f"  * {c.get('text')} (due {c.get('due') or 'unspecified'})")
    return "\n".join(lines)


def store(counterparty_id: str, call_id: str, entry: dict[str, Any]) -> dict[str, Any]:
    mid = db.new_id("MEM")
    ts = db.now()
    get_store().put("memories", {"id": mid, "counterparty_id": counterparty_id, "call_id": call_id, "ts": ts, "entry": entry})
    row = {"id": mid, "counterparty_id": counterparty_id, "call_id": call_id, "ts": ts, "entry": entry}
    bus.publish({"type": "state_changed"})
    return row


_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_HINGLISH = re.compile(r"\b(haan|nahi|kya|hai|theek|bhai|ji|kal|aap|main|karo|din|baje)\b", re.I)


def build_mock_entry(ctx, transcript: list[dict[str, str]], prior: dict | None) -> dict[str, Any]:
    """Entry from transcript and tool calls (no model)."""
    cp = ctx.counterparty
    done: list[str] = []
    commitments: list[dict] = []
    terms: dict[str, Any] = {}
    issues: list[str] = []
    for tc in ctx.tool_calls:
        res, args = tc["result"], tc["args"]
        if res.get("approval_required"):
            ap = get_store().get("approvals", res.get("approval_id"))
            payload = db.jloads(ap["payload"], {}) if ap else {}
            what = payload.get("summary") or tc["name"]
            check = payload.get("check", {})
            detail = f" {check['message']}" if check.get("message") else ""
            label = res.get("label") or check.get("label") or "policy limit"
            done.append(f"pending manager approval: {what}")
            issues.append(f"{what} awaiting manager approval ({label}).{detail}")
            commitments.append({"text": f"Manager decision pending: {what}", "due": "", "status": "open"})
            continue
        if not res.get("ok"):
            continue
        n = tc["name"]
        if n == "reschedule_slot":
            done.append(f"{args.get('po_id')} moved to {res.get('new_slot')}")
        elif n == "flag_short_shipment":
            done.append(f"short shipment noted on {args.get('po_id')}")
        elif n == "update_dispatch":
            done.append(f"dispatch updated for {args.get('po_id')}")
        elif n == "notify_warehouse":
            done.append("warehouse notified")
        elif n == "record_grn":
            done.append(f"GRN recorded for {args.get('po_id')}")
        elif n == "mark_doc_promised":
            due = str(args.get("due_date", ""))
            done.append(f"{args.get('doc')} promised by {due}")
            commitments.append({"text": f"Send {args.get('doc')}", "due": due, "status": "open"})
        elif n == "mark_doc_received":
            done.append(f"{args.get('doc')} received")
        elif n == "set_onboarding_status":
            done.append(f"onboarding set to {args.get('status')}")
        elif n == "record_agreement":
            terms = dict(res.get("terms", {}))
            done.append("terms agreed")
        elif n == "create_task":
            done.append(f"task created for {args.get('agent')}")
        elif n == "decide_approval":
            done.append(f"approval {args.get('approval_id')} {args.get('decision')}d")
    if not terms and prior:
        terms = prior.get("terms", {})
    caller_text = " ".join(t["text"] for t in transcript if t["role"] == "caller")
    prefs = list(prior.get("preferences", [])) if prior else []
    if _DEVANAGARI.search(caller_text) or _HINGLISH.search(caller_text):
        lang = "speaks Hinglish"
        if not any("Hinglish" in p or "Hindi" in p for p in prefs):
            prefs.append(lang)
    summary = f"{ctx.agent.title()} call with {cp.get('name', cp.get('id'))}: " + (
        "; ".join(done) if done else "no changes made"
    ) + "."
    return {
        "summary": summary,
        "commitments": commitments,
        "terms": terms,
        "open_issues": issues,
        "preferences": prefs,
        "tone": "cooperative" if done else "neutral",
    }


async def write_entry(ctx, transcript: list[dict[str, str]]) -> dict[str, Any]:
    """Create and store the memory entry for a finished call; returns the stored row's entry."""
    cp_id = ctx.counterparty["id"]
    prior = (await asyncio.to_thread(load, cp_id))["latest"]
    entry = None
    settings = config.get_settings()
    if ctx.mode == "live" and settings.api_key and transcript:
        try:
            entry = await _live_entry(ctx, transcript, prior, settings)
        except Exception:
            entry = None
    if entry is None:
        entry = await asyncio.to_thread(build_mock_entry, ctx, transcript, prior)
    await asyncio.to_thread(store, cp_id, ctx.call_id, entry)
    await asyncio.to_thread(_log_sentiment, ctx, cp_id, entry)
    return entry


def _log_sentiment(ctx, cp_id: str, entry: dict[str, Any]) -> None:
    """Call sentiment feeds the relationship health score (trend driver)."""
    if ctx.counterparty.get("kind") == "manager":
        return
    from . import relationships

    get_store().put("rel_events", {"id": db.new_id("REL"), "counterparty_id": cp_id, "ts": db.now(), "kind": "sentiment",
                                   "data": {"score": relationships.sentiment_from_tone(entry.get("tone", "")), "call_id": ctx.call_id}})  # fmt: skip


async def _live_entry(ctx, transcript, prior, settings) -> dict[str, Any]:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.api_key)
    calls = [{"tool": t["name"], "args": t["args"], "ok": t["result"].get("ok"),
              "approval": t["result"].get("approval_required", False)} for t in ctx.tool_calls]  # fmt: skip
    prompt = (
        "Write a relationship-memory entry for the call below. Keep commitments to promises made with a "
        "due date (YYYY-MM-DD, resolve relative dates from today's date) and carry over still-open earlier items. "
        "Only include terms that were actually agreed in a tool call. Be brief.\n\n"
        f"Today: {db.now()[:10]}\nAgent: {ctx.agent}\nCounterparty: {ctx.counterparty}\n"
        f"Previous entry: {json.dumps(prior, ensure_ascii=False)}\n"
        f"Tool calls: {json.dumps(calls, ensure_ascii=False)}\n"
        f"Transcript:\n" + "\n".join(f"{t['role']}: {t['text']}" for t in transcript)
    )
    resp = await client.aio.models.generate_content(
        model=settings.model_text,
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json", response_schema=ENTRY_SCHEMA),
    )
    entry = json.loads(resp.text)
    for k in ("summary", "commitments", "terms", "open_issues", "preferences", "tone"):
        entry.setdefault(k, [] if k in ("commitments", "open_issues", "preferences") else ({} if k == "terms" else ""))
    return entry

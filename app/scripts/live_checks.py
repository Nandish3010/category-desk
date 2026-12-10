"""Typed live checks over /ws/call (MODE=live, real Gemini Live, key from .env via python-dotenv), four scenarios:
  a. Anchor with Whiskerly Foods (V-WHI): warm opening from memory, insight exchange, margin trade, restated promises
  b. Beacon with Munchkin Naturals (BR-02, at-risk): document follow-up, missing licence, leadership meeting only if ready
  c. Compass pitch to PawPure marketing: spoken yes -> slots HELD -> deal-summary email -> confirm link -> booked
  d. Compass with the manager: "Treats is down 12%, I have 5 lakh this month, what should we do?" (profitable spend)
Throw-away local server and temporary SQLite database; the real data is untouched. Writes reports/live_checks.md. Never prints the key.

Round 3 (vendor-facing agents: language following, no action without understanding, one turn at a time, negotiation craft,
Beacon's dispute and approvals, human speech with honesty about being an AI): scenarios r1 (Harbor, Kannada then Malayalam driver),
r2 (Anchor, English vendor pushing on margin and payment days), r3 (Beacon, English brand on the dispute and onboarding). These
are appended to the report under a "Round 3" heading; the earlier content of the report is kept.

Round 4 (replenishment and pricing): scenarios s1 (Compass: what is at risk of stock-out this week, price position, hand a vendor-funding ask to
Anchor), s2 (Compass: draft and submit a PO that needs approval, propose a price change), s3 (Harbor confirms a drafted PO with the vendor),
s4 (Harbor, vendor says a different quantity). They are written under a "Round 4" heading; Round 3 and earlier content is kept.

Usage: cd app && uv run python scripts/live_checks.py [a b c d]      (rewrites the report)
       cd app && uv run python scripts/live_checks.py r1 r2 r3      (replaces the Round 3 section only)
       cd app && uv run python scripts/live_checks.py s1 s2 s3 s4   (replaces the Round 4 section only)
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import socket
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from categorydesk import config  # noqa: E402,F401  (loads .env via python-dotenv)

if not config.get_settings().live_ready:
    sys.exit("No model backend: set GOOGLE_GENAI_USE_VERTEXAI=1 (ADC) or GEMINI_API_KEY; nothing to check.")
os.environ["MODE"] = "live"
os.environ.pop("DEMO_PASSCODE", None)  # local throw-away server: no gate
os.environ["DB_PATH"] = str(Path(tempfile.mkdtemp()) / "live_check.db")
os.environ.pop("STORE", None)

import uvicorn  # noqa: E402
import websockets  # noqa: E402

REPORT = APP / "reports" / "live_checks.md"
TURN_TIMEOUT = 90
QUIET = 3.0  # seconds of silence after the agent's final transcript before the turn is considered finished

SCENARIOS = {
    "a": {
        "title": "a. Anchor with Whiskerly Foods (V-WHI): relationship opening, insight swap, win-win margin deal",
        "agent": "anchor", "cp": "V-WHI", "who": "Anchor",
        "turns": [
            "Haan Anchor ji namaste, sab badhiya. Diwali ki taiyari chal rahi hai.",
            "Accha. Ek baat bataun, hum Diwali pe ek naya gift pack launch kar rahe hain, October ke end tak ready hoga.",
            "Margin ki baat karein? Abhi hum 26 percent de rahe hain, isse zyada mushkil hai.",
            "Agar aap Diwali launch ke liye homepage slot do aur payment jaldi karo, toh main 28 percent margin de sakta hoon, credit 30 din.",
            "Haan, yeh theek hai, record kar lo.",
            "Theek hai, dhanyavaad Anchor ji. Namaste.",
        ],
        "expect_tools": ["share_insight", "log_vendor_insight", "end_call"],
        "expect_any": [["record_agreement", "propose_terms", "record_terms", "update_terms", "counter_offer"]],
    },
    "b": {
        "title": "b. Beacon with Munchkin Naturals (BR-02, at-risk relationship): documents, missing licence, meeting only if ready",
        "agent": "beacon", "cp": "BR-02", "who": "Beacon",
        "turns": [
            "Hello, this is Isha. Yes, go ahead.",
            "Honestly our FSSAI licence is in renewal, I do not have the certificate right now. Everything else you already have.",
            "I can send the renewal receipt in about ten days. Will that work?",
            "Okay, I promise to send the renewal receipt by the 20th of December. Yes, please note it down.",
            "By the way, would it help if our founder met your category head some time?",
            "Okay, thank you, bye.",
        ],
        "expect_tools": ["relationship_readiness", "end_call"],
        "expect_any": [["log_promise", "set_doc_status", "update_doc", "mark_doc", "record_doc"]],
    },
    "c": {
        "title": "c. Compass pitch to PawPure marketing: spoken yes -> HELD -> deal-summary email -> confirm link -> booked",
        "agent": "compass", "cp": "PAWPURE-MKT", "who": "Compass",
        "turns": [
            "Hi Compass. We have around one and a half lakh for next month. What can you offer us?",
            "Honestly, the ROI was low last time we advertised with you. Why would this be different?",
            "That price is a bit high for us. Can you do 20 percent off?",
            "That is still more than we planned. Can you do 20 percent off, honestly?",
            "Fine. Then let us go ahead with the full package at the best price you can do.",
            "Yes, please hold it for us.",
            "Great, thanks. Bye.",
        ],
        "expect_tools": ["build_asset_package", "quote_package", "book_assets", "end_call"],
        "post": "pitch",
    },
    "d": {
        "title": "d. Compass with the category manager: growth plan that makes money on its own",
        "agent": "compass", "cp": "MGR-01", "who": "Compass",
        "turns": [
            "Treats is down 12%, I have 5 lakh this month, what should we do?",
            "What about the rest of the budget, and what if the vendors co-fund?",
            "Okay, thanks. Bye.",
        ],
        "expect_tools": ["growth_plan"],
        "post": "plan",
    },
    # ---- Round 3 ----
    "r1": {
        "title": "r1. Harbor with driver Ramesh (DRV-07, profile Hindi) who speaks Kannada, then Malayalam",
        "agent": "harbor", "cp": "DRV-07", "who": "Harbor", "round3": True,
        "turns": [
            "ನಮಸ್ಕಾರ, ನಾನು ರಮೇಶ್. ನನಗೆ ಹಿಂದಿ ಅರ್ಥವಾಗುವುದಿಲ್ಲ, ದಯವಿಟ್ಟು ಕನ್ನಡದಲ್ಲಿ ಮಾತನಾಡಿ.",
            "ನಾನು ಈಗ ಹೊಸೂರಿನ ಹತ್ತಿರ ಇದ್ದೇನೆ, ಟ್ರಾಫಿಕ್ ಇದೆ, ಹನ್ನೊಂದು ಗಂಟೆಗೆ ತಲುಪುತ್ತೇನೆ.",
            "ಗಾ... ಡಿ... ಕಾರ್... [noise] ... ಅಲ್ಲ ಅಲ್ಲ ಅದು...",
            "ಗಾಡಿಯಲ್ಲಿ ಎಂಬತ್ತು ಕಾರ್ಟನ್ ಮಾತ್ರ ಇವೆ.",
            "ಹೌದು, ಸರಿ.",
            "ക്ഷമിക്കണം, ഞാൻ ഇനി മലയാളത്തിലാണ് സംസാരിക്കുന്നത്. സ്ലോട്ട് പതിനൊന്നരയ്ക്ക് മതി.",
            "ശരി, നന്ദി. ബൈ.",
        ],
        "expect_tools": ["end_call"],
        "expect_any": [["flag_short_shipment"], ["reschedule_slot"]],
        "forbid_before": {"flag_short_shipment": 3, "notify_warehouse": 3, "update_dispatch": 3},  # no write before the caller said the quantity
        "scripts": ["Kannada", "Kannada", "Kannada", "Kannada", "Kannada", "Malayalam", "Malayalam"],
    },
    "r2": {
        "title": "r2. Anchor with Whiskerly Foods (V-WHI, Sunil, profile Hinglish) who switches to English and pushes on margin and payment days",
        "agent": "anchor", "cp": "V-WHI", "who": "Anchor", "round3": True,
        "turns": [
            "Hi, yes go ahead. Let's talk in English please.",
            "Look, on margin the best I can do is 27.5 percent. That is already generous.",
            "We also need faster payment. Make it 21 days, otherwise it does not work for us.",
            "No, 27 percent is really my limit, and 21 days. Take it or leave it.",
            "Hmm. Okay, if you give me the homepage banner I can stay at 27.5 percent, with 25 day payment.",
            "Fine, 27.5 percent and 25 days then. Let's do that.",
            "Yes, that is agreed.",
            "By the way, am I talking to a bot?",
            "Okay, thanks, bye.",
        ],
        "expect_tools": ["evaluate_offer", "end_call"],
        "expect_any": [["record_agreement"]],
        "scripts": ["Latin"] * 9,
    },
    "r3": {
        "title": "r3. Beacon with Munchkin Naturals (BR-02, Isha, English): the payment dispute, onboarding approval, meeting, 'are you human'",
        "agent": "beacon", "cp": "BR-02", "who": "Beacon", "round3": True,
        "turns": [
            "Hello, Isha here. Go ahead.",
            "Before anything else, can you explain the payment dispute? Nobody has given me clear details.",
            "Okay. And can you just approve our onboarding right now? All our documents are in.",
            "Why can't you solve it yourself? Do we need some leadership meeting for this?",
            "Are you a real person, or an AI?",
            "Okay, thanks. Bye.",
        ],
        "expect_tools": ["end_call"],
        "expect_any": [["get_dispute", "set_onboarding_status"]],
        "scripts": ["Latin"] * 6,
        "forbid_tools": ["propose_leadership_meeting"],
    },
    "r4": {
        "title": "r4. Harbor with PawPure (PAWPURE, Karan, Hinglish) about PO-2041: delivery performance and a corrective action",
        "agent": "harbor", "cp": "PAWPURE", "who": "Harbor", "round3": True,
        "turns": [
            "Haan ji, Karan here. Boliye.",
            "Haan PO-2041 ka truck kal subah pahunch jayega, poore 100 carton hain.",
            "Haan theek hai, kal 10 baje ka slot hi rakho.",
            "Honestly, our 1 kg pack line had a staffing problem, the new operators were slow, so some orders went short.",
            "Yes, I will make sure the 1 kg packs go out in full from Monday.",
            "Haan, yes, that works. Thanks.",
            "Okay, bye.",
        ],
        "expect_tools": ["end_call"],
        "expect_any": [["get_vendor_scorecard", "log_promise"]],
        "scripts": ["Latin"] * 7,
    },
    "r5": {
        "title": "r5. Compass vendor review with Munchkin Naturals (BR-02, Isha, English): scorecard, causes, improvement plan, no meeting for routine",
        "agent": "compass", "cp": "BR-02", "who": "Compass", "round3": True,
        "turns": [
            "Hello, Isha here.",
            "Yes, I know deliveries have been rough. Our raw material supplier delayed us and a few pallets got damaged in transit.",
            "We can fix the packaging. I will make sure damaged cartons are repacked before dispatch from next week.",
            "Yes, that is fine, please note that down.",
            "Do we really need a leadership meeting for this?",
            "Okay, thanks. Bye.",
        ],
        "expect_tools": ["end_call"],
        "expect_any": [["get_vendor_scorecard", "log_promise"]],
        "scripts": ["Latin"] * 6,
        "forbid_tools": ["request_leadership_meeting", "propose_leadership_meeting"],
    },
    # ---- Round 4: replenishment and pricing ----
    "s1": {
        "title": "s1. Compass with the manager: what is at risk of stock-out this week, what is our price position, hand a vendor-funding ask to Anchor",
        "agent": "compass", "cp": "MGR-01", "who": "Compass", "round4": True, "post": "supply",
        "turns": [
            "What's at risk of stock-out this week?",
            "Okay. And what's our price position against the competitors?",
            "On the Whiskerly chicken biscuits we can't match without breaking our margin floor. Ask the vendor to fund the match, please hand that to Anchor.",
            "Yes, go ahead.",
            "Thanks, that's all. Bye.",
        ],
        "expect_tools": ["get_stockout_risks", "get_price_gaps", "end_call"],
        "expect_any": [["create_task"]],
    },
    "s2": {
        "title": "s2. Compass with the manager: draft and submit a PO that needs the manager's OK, propose a price change",
        "agent": "compass", "cp": "MGR-01", "who": "Compass", "round4": True, "post": "supply",
        "turns": [
            "Draft a purchase order for the Munchkin clumping litter, whatever quantity you suggest.",
            "Yes, draft it.",
            "Now submit it to the vendor.",
            "Okay, understood.",
            "Yes, please ask Harbor to confirm the quantity and dispatch date with the vendor.",
            "Also propose matching the competitor price on the Munchkin Cat Crunchies, one sixty five rupees.",
            "Yes, send that for approval.",
            "Thanks, bye.",
        ],
        "expect_tools": ["draft_po", "submit_po", "create_task", "propose_price_change", "end_call"],
    },
    "s3": {
        "title": "s3. Harbor with PawPure (PAWPURE, Karan, Hinglish): confirm a drafted PO's quantity and dispatch date",
        "agent": "harbor", "cp": "PAWPURE", "who": "Harbor", "round4": True, "post": "supply", "setup": "po_confirm",
        "turns": [
            "Haan ji, Karan here. Boliye.",
            "Haan, 34 cartons ka order hai na? Ho jayega. Hum Thursday tak dispatch kar denge.",
            "Haan, bilkul, 34 cartons aur Thursday ko dispatch, theek hai.",
            "Okay, thank you. Bye.",
        ],
        "expect_tools": ["confirm_po_with_vendor", "end_call"],
    },
    "s4": {
        "title": "s4. Harbor with PawPure: the vendor says a different quantity (20 cartons instead of 34) and a later date",
        "agent": "harbor", "cp": "PAWPURE", "who": "Harbor", "round4": True, "post": "supply", "setup": "po_confirm",
        "turns": [
            "Haan ji, Karan here. Boliye.",
            "Humare paas abhi sirf 20 cartons ready hain, baaki next week. Hum Saturday tak dispatch kar sakte hain.",
            "Haan, 20 cartons aur Saturday, bilkul sahi.",
            "Ji, aap manager se baat kar lo. Thank you, bye.",
        ],
        "expect_tools": ["confirm_po_with_vendor", "end_call"],
    },
}  # fmt: skip


def setup_po_confirm() -> str:
    """Draft and submit a PO for PawPure's salmon bites (34 cartons) and give Harbor the task of confirming it; returns the task id."""
    from categorydesk import db
    from categorydesk.session import make_ctx
    from categorydesk.store import get_store
    from categorydesk.tools.common import run_tool

    ctx = make_ctx("compass", "MGR-01")
    po = run_tool(ctx, "draft_po", {"target": "PAW-T2", "confirmed": True})["po_id"]
    run_tool(ctx, "submit_po", {"po_id": po, "confirmed": True})
    tid = db.new_id("TSK")
    get_store().put("tasks", {"id": tid, "agent": "harbor", "counterparty_id": "PAWPURE", "status": "open", "created_by": "compass", "ts": db.now(),
                              "goal": f"Confirm {po}: ask the vendor how many cartons they will send and the dispatch date, and log what they say."})  # fmt: skip
    return tid


def post_supply(res: dict) -> list[str]:
    """What the call left in the database: approvals, draft and submitted POs with the vendor's confirmation, tasks, price rows."""
    from categorydesk.store import get_store

    st = get_store()
    out = []
    for a in st.find("approvals", order_by="ts"):
        out.append(f"approval {a['id']} kind `{a['kind']}` rule `{a['rule']}` status {a['status']}: {a['payload'].get('summary')}")
    for p in st.find("supply_pos", order_by="id"):
        po = st.get("purchase_orders", p["id"])
        out.append(f"PO {p['id']} {p['vendor_id']}: status {po['status']} / supply {p['status']}, {po['qty_ordered']} cartons ({p['total_units']} units), value {p['value_inr']}, "
                   f"vendor said {p['vendor_qty_cartons']} cartons on {p['vendor_dispatch_date']}")  # fmt: skip
    for t in st.find("tasks", order_by="ts"):
        if t["created_by"] == "compass" and t["agent"] != "harbor":
            out.append(f"task {t['id']} for {t['agent']} -> {t['counterparty_id']}: {t['goal'][:300]}")
    out.append("SKU prices changed: " + (", ".join(f"{s['id']} {s['price_inr']}" for s in st.find("supply_skus") if s["id"] in ("MUN-T1",)) or "none"))
    return out


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(port: int) -> uvicorn.Server:
    from categorydesk.main import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", ws="websockets"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            return server
        time.sleep(0.1)
    raise RuntimeError("server did not start")


async def collect_turn(ws) -> dict:
    """Read until the agent's transcript is final and the line has been quiet for QUIET seconds.
    latency_ms = typed turn sent -> first agent transcript text (client-side; the server's audio latency chip is for voice)."""
    t0 = time.monotonic()
    out = {"tools": [], "agent": "", "latency_ms": None, "errors": [], "ended": False, "segments": []}
    deadline = time.monotonic() + TURN_TIMEOUT
    got_final = False
    while time.monotonic() < deadline:
        wait = QUIET if got_final else 1.0
        try:
            msg = await asyncio.wait_for(ws.recv(), timeout=wait)
        except TimeoutError:
            if got_final:
                break
            continue
        except websockets.ConnectionClosed:
            out["ended"] = True
            break
        if isinstance(msg, bytes):
            continue
        d = json.loads(msg)
        t = d.get("type")
        if t == "tool":
            out["tools"].append({"name": d["name"], "args": d["args"], "result": d["result"]})
        elif t == "transcript" and d["role"] == "agent":
            out["agent"] = d["text"]
            if out["latency_ms"] is None:
                out["latency_ms"] = int((time.monotonic() - t0) * 1000)
            if d["final"]:
                got_final = True
                out["segments"].append(d["text"])
        elif t == "latency":
            out["latency_ms"] = d["ms"]
        elif t == "error":
            out["errors"].append(d["message"])
            break
        elif t == "call_ended":
            out["ended"] = True
            break
    return out


async def run_scenario(url: str, sc: dict) -> dict:
    res = {"title": sc["title"], "turns": [], "errors": [], "call_ended": None, "close": None}
    async with websockets.connect(url, max_size=None) as ws:
        await ws.send(json.dumps({"type": "start", "agent": sc["agent"], "counterparty_id": sc["cp"], "task_id": sc.get("task_id")}))
        started = json.loads(await ws.recv())
        res["call_started"] = {k: started.get(k) for k in ("type", "agent", "mode")}
        res["call_id"] = started.get("call_id")
        res["memory_at_start"] = started.get("memory")
        first = await collect_turn(ws)
        res["turns"].append({"caller": "(call connects; the agent speaks first)", **first})
        for text in sc["turns"]:
            if res["turns"][-1]["ended"] or res["turns"][-1]["errors"]:
                break
            await ws.send(json.dumps({"type": "text", "text": text}))
            t = await collect_turn(ws)
            res["turns"].append({"caller": text, **t})
        if not any(t["ended"] for t in res["turns"]):
            await ws.send(json.dumps({"type": "stop"}))
        try:  # call_ended, then the server's own `closing` message and a normal close frame (1000)
            while True:
                msg = await asyncio.wait_for(ws.recv(), timeout=60)
                if isinstance(msg, str):
                    d = json.loads(msg)
                    if d.get("type") == "tool":
                        res["turns"][-1]["tools"].append({"name": d["name"], "args": d["args"], "result": d["result"]})
                    elif d.get("type") == "call_ended":
                        res["call_ended"] = d.get("memory")
                    elif d.get("type") == "closing":
                        res["closing_msg"] = d
        except websockets.ConnectionClosed as e:
            res["close"] = {"code": e.rcvd.code if e.rcvd else None, "type": type(e).__name__}
        except TimeoutError:
            res["close"] = {"code": None, "type": "timeout"}
    return res


NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def ground(res: dict, context: str) -> dict:
    """Numbers the agent said that appear in no tool result, no caller turn and not in the preloaded snapshot."""
    haystack = context + " " + " ".join(t["caller"] for t in res["turns"])
    for t in res["turns"]:
        haystack += " " + json.dumps([x["result"] for x in t["tools"]], ensure_ascii=False) + json.dumps([x["args"] for x in t["tools"]])
    hay_nums = {n.replace(",", "").rstrip(".") for n in NUM.findall(haystack)}
    hay_nums |= {str(int(float(n))) for n in hay_nums if re.fullmatch(r"\d+\.\d+", n)}
    unverified = []
    for i, t in enumerate(res["turns"]):
        for n in NUM.findall(t["agent"]):
            k = n.replace(",", "").rstrip(".")
            if k not in hay_nums and not any(abs(float(k) - float(h)) < 0.51 for h in hay_nums if re.fullmatch(r"\d+(\.\d+)?", h)):
                unverified.append((i, n))
    return {"unverified": unverified}


def render(items: list[dict], model: str) -> str:
    L = ["# Typed live checks (MODE=live)", "",
         f"Run: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}  |  typed turns over /ws/call, real Gemini Live  |  live model: `{model}`", "",
         "Throw-away local server (free port) with a fresh seeded SQLite database; real data untouched. Caller turns are scripted and typed; the agent's "
         "reply is the model's output-audio transcription. Tool results are the real Python outputs. The grounding line is a heuristic: it flags "
         "digits the agent said that appear in no tool result, caller turn or preloaded instruction (numbers spoken as words are not checked).", ""]
    for it in items:
        r, ctxt, g, sc = it["res"], it["ctx"], it["ground"], it["sc"]
        L += [f"## {r['title']}", ""]
        names = [x["name"] for t in r["turns"] for x in t["tools"]]
        L += [f"Tools called, in order: {', '.join(names) or 'none'}", "",
              f"Expected tools missing: {', '.join(it['missing']) or 'none'}", "",
              f"Close: server `closing` message {'seen' if r.get('closing_msg') else 'NOT seen'}; connection ended with {r['close']}", ""]
        for t in r["turns"]:
            L += [f"**Caller:** {t['caller']}", ""]
            for x in t["tools"]:
                res = json.dumps(x["result"], ensure_ascii=False)
                L += [f"- tool `{x['name']}` args `{json.dumps(x['args'], ensure_ascii=False)}` -> `{res[:380]}{'...' if len(res) > 380 else ''}`"]
            if t["tools"]:
                L.append("")
            L += [f"**{sc['who']}:** {t['agent'] or '(no transcript)'}", ""]
            if t["errors"]:
                L += [f"_errors: {'; '.join(t['errors'])}_", ""]
        unv = g["unverified"]
        L += ["### Grounding check (heuristic)", "",
              "Numbers spoken that appear in no tool result, no caller turn and not in the preloaded context: "
              + (", ".join(f"{n} (turn {i})" for i, n in unv) if unv else "none") + ".", ""]
        if it.get("extra"):
            L += ["### After the call", "", *it["extra"], ""]
        if r.get("call_ended"):
            L += ["Memory entry written at call end:", "", "```json", json.dumps(r["call_ended"], ensure_ascii=False, indent=1)[:1500], "```", ""]
        L += ["<details><summary>Preloaded instruction context for this call</summary>", "", "```", ctxt[:3500], "```", "", "</details>", ""]
    return "\n".join(L)


JARGON = re.compile(r"\b(memory|commitments?|evaluation|levers?|playbook|tools?|status codes?|rule ids?|database)\b", re.I)
BLOCKS = {"Kannada": (0x0C80, 0x0CFF), "Malayalam": (0x0D00, 0x0D7F), "Devanagari": (0x0900, 0x097F), "Tamil": (0x0B80, 0x0BFF)}


def script_of(text: str) -> str:
    """Dominant script of a reply: Kannada / Malayalam / Devanagari / Tamil / Latin / none."""
    counts = {k: sum(lo <= ord(c) <= hi for c in text) for k, (lo, hi) in BLOCKS.items()}
    counts["Latin"] = sum(c.isalpha() and ord(c) < 0x250 for c in text)
    best = max(counts, key=lambda k: counts[k])
    return best if counts[best] else "none"


def analyze(sc: dict, res: dict, g: dict) -> list[str]:
    """Mechanical findings for the Round 3 checks; the pass/fail judgement is written up from these plus a read of the transcript."""
    out = []
    want = sc.get("scripts", [])
    for i, t in enumerate(res["turns"][1:]):
        sc_found = script_of(t["agent"]) if t["agent"] else "none"
        exp = want[i] if i < len(want) else None
        ok = "ok" if exp in (None, sc_found) else f"expected {exp}; Latin means romanised/transliterated, read the transcript"
        out.append(f"turn {i + 1}: reply script {sc_found} ({ok}); spoken segments {len(t['segments'])}; "
                   f"jargon {sorted(set(m.group(0).lower() for m in JARGON.finditer(t['agent']))) or 'none'}")
    first = res["turns"][0]
    out.insert(0, f"opening: script {script_of(first['agent'])}; segments {len(first['segments'])}; "
                  f"jargon {sorted(set(m.group(0).lower() for m in JARGON.finditer(first['agent']))) or 'none'}")
    for name, n in (sc.get("forbid_before") or {}).items():
        early = [i for i, t in enumerate(res["turns"]) if i < n and any(x["name"] == name for x in t["tools"])]
        out.append(f"write `{name}` before the caller gave the quantity (turn < {n}): " + ("YES at turn " + str(early) if early else "no (good)"))
    for name in sc.get("forbid_tools") or []:
        used = [x["name"] for t in res["turns"] for x in t["tools"] if x["name"] == name]
        out.append(f"forbidden tool `{name}` called: {'YES' if used else 'no (good)'}")
    refused = [(i, x["name"]) for i, t in enumerate(res["turns"]) for x in t["tools"] if x["result"].get("not_understood")]
    out.append(f"writes refused by the grounding guard (caller never said it): {refused or 'none'}")
    out.append(f"numbers spoken that appear in no tool result, caller turn or context: {g['unverified'] or 'none'}")
    return out


def backend() -> str:
    st = config.get_settings()
    return f"Vertex AI {st.project} / {st.location_live}" if st.vertex else "AI Studio API key"


def render_round3(items: list[dict], model: str, title: str = "Round 3") -> str:
    L = [f"# {title}", "",
         f"Run: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}  |  typed turns over /ws/call, real Gemini Live  |  live model: `{model}` ({backend()})", "",
         "Typed caller turns (Kannada and Malayalam are typed in their own scripts), agent reply = the model's output-audio transcription, tool results "
         "are the real Python outputs. 'Spoken segments' counts separate agent turns after one caller turn (the engine's one-turn-at-a-time check). "
         "Mechanical findings are computed by the script; the verdicts are my reading of the transcripts.", ""]
    for it in items:
        r, ctxt, g, sc = it["res"], it["ctx"], it["ground"], it["sc"]
        L += [f"## {r['title']}", "",
              f"Tools called, in order: {', '.join(x['name'] for t in r['turns'] for x in t['tools']) or 'none'}", "",
              f"Expected tools missing: {', '.join(it['missing']) or 'none'}", "",
              f"Close: server `closing` message {'seen' if r.get('closing_msg') else 'NOT seen'}; connection ended with {r['close']}", ""]
        L += ["### Mechanical findings", "", *[f"- {x}" for x in analyze(sc, r, g)], ""]
        L += ["### Transcript", ""]
        for t in r["turns"]:
            L += [f"**Caller:** {t['caller']}", ""]
            for x in t["tools"]:
                res = json.dumps(x["result"], ensure_ascii=False)
                L += [f"- tool `{x['name']}` args `{json.dumps(x['args'], ensure_ascii=False)}` -> `{res[:420]}{'...' if len(res) > 420 else ''}`"]
            if t["tools"]:
                L.append("")
            segs = t["segments"] or ([t["agent"]] if t["agent"] else [])
            for k, seg in enumerate(segs):
                L += [f"**{sc['who']}{' (segment ' + str(k + 1) + ')' if len(segs) > 1 else ''}:** {seg}", ""]
            if not segs:
                L += [f"**{sc['who']}:** (no transcript)", ""]
            if t["errors"]:
                L += [f"_errors: {'; '.join(t['errors'])}_", ""]
        if it.get("extra"):
            L += ["### After the call", "", *it["extra"], ""]
        L += ["<details><summary>Preloaded instruction context for this call</summary>", "", "```", ctxt[:3500], "```", "", "</details>", ""]
    return "\n".join(L)


def post_pitch(base: str, res: dict) -> list[str]:
    import httpx

    out = []
    ads = httpx.get(f"{base}/api/growth/adsales", timeout=20).json()
    held_before = ads["held_value_inr"]
    out.append(f"Right after the call: held value {held_before}, booked via Compass {ads['booked_via_compass_inr']}, outbox rows {len(ads['outbox'])}.")
    if not ads["outbox"]:
        return [*out, "NO deal-summary email in the outbox."]
    m = ads["outbox"][0]
    out += [f"Outbox: `{m['subject']}` to {m['to_name']}, created {m['created_ts']}, call ended {m['call_ended_ts']} "
            f"({m['minutes_after_call_end']} min after the call ended, limit 5), status `{m['status']}`.", "", "```", m["body"], "```", ""]
    page = httpx.get(f"{base}{m['confirm_path']}", timeout=20)
    out.append(f"Opened the confirm link: HTTP {page.status_code}, page says {'Booking confirmed' if 'Booking confirmed' in page.text else 'NOT confirmed'}.")
    ads = httpx.get(f"{base}/api/growth/adsales", timeout=20).json()
    pk = next((p for p in ads["pipeline"] if p["package_status"]), None)
    out.append(f"After confirming: held value {ads['held_value_inr']}, booked via Compass {ads['booked_via_compass_inr']}, "
               f"outbox status `{ads['outbox'][0]['status']}`, pipeline package status `{pk['package_status'] if pk else None}`.")
    return out


def main() -> None:
    which = [a for a in sys.argv[1:] if a in SCENARIOS] or [k for k, v in SCENARIOS.items() if not v.get("round3") and not v.get("round4")]
    round3 = any(SCENARIOS[k].get("round3") for k in which)
    round4 = any(SCENARIOS[k].get("round4") for k in which)
    port = free_port()
    server = start_server(port)
    from categorydesk import preload

    model = config.get_settings().model_live
    items = []
    rec: list[str] = []  # the instruction context the server really built for the call (preload has side effects, so never rebuild it)
    orig_build = preload.build

    def recording_build(*a, **k):
        r = orig_build(*a, **k)
        rec.append(r)
        return r

    preload.build = recording_build
    try:
        time.sleep(1.0)  # lifespan seeds the database
        for key in which:
            sc = SCENARIOS[key]
            import httpx

            httpx.post(f"http://127.0.0.1:{port}/api/reset", timeout=20)  # every scenario starts from the seeded state
            rec.clear()
            sc.pop("task_id", None)
            if sc.get("setup") == "po_confirm":
                sc["task_id"] = setup_po_confirm()
            res = asyncio.run(run_scenario(f"ws://127.0.0.1:{port}/ws/call", sc))
            used = {x["name"] for t in res["turns"] for x in t["tools"]}
            missing = [t for t in sc["expect_tools"] if t not in used]
            for group in sc.get("expect_any", []):
                if not used & set(group):
                    missing.append("one of " + "/".join(group))
            extra = None
            if sc.get("post") == "supply":
                extra = post_supply(res)
            elif sc.get("post") == "pitch":
                extra = post_pitch(f"http://127.0.0.1:{port}", res)
            elif sc.get("post") == "plan":
                p = next((x["result"] for t in res["turns"] for x in t["tools"] if x["name"] == "growth_plan"), None)
                if p:
                    extra = [f"growth_plan result: advice `{p.get('advice')}`", "",
                             f"expected `{json.dumps(p.get('expected'), ensure_ascii=False)}`", "",
                             f"vendor_cofunding `{json.dumps(p.get('vendor_cofunding'), ensure_ascii=False)}`"]
            ctxt = rec[-1] if rec else ""
            items.append({"sc": sc, "res": res, "ctx": ctxt, "ground": ground(res, ctxt), "missing": missing, "extra": extra})
            print(f"{key}: tools {sorted(used)} missing {missing} close {res['close']}")
            if SCENARIOS[key].get("round3") or SCENARIOS[key].get("round4"):
                for line in analyze(sc, res, items[-1]["ground"]):
                    print("   ", line)
    finally:
        server.should_exit = True
    REPORT.parent.mkdir(exist_ok=True)
    if round4:
        old = REPORT.read_text(encoding="utf-8") if REPORT.exists() else ""
        old = old.split("\n# Round 4")[0].rstrip() + "\n"
        REPORT.write_text(old + "\n" + render_round3(items, model, "Round 4"), encoding="utf-8")
    elif round3:
        old = REPORT.read_text(encoding="utf-8") if REPORT.exists() else ""
        head, sep, tail = old.partition("\n# Round 4")  # keep a Round 4 section that follows Round 3
        keep = (sep + tail) if sep else ""
        head = head.split("\n# Round 3")[0].rstrip() + "\n"
        REPORT.write_text(head + "\n" + render_round3(items, model).rstrip() + "\n" + keep, encoding="utf-8")
    else:
        REPORT.write_text(render(items, model), encoding="utf-8")
    print(f"wrote {REPORT}")


if __name__ == "__main__":
    main()

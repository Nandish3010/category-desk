"""Typed live checks over /ws/call (MODE=live, real Gemini Live, key from .env via python-dotenv), four scenarios:
  a. Anchor with Whiskerly Foods (V-WHI): warm opening from memory, insight exchange, margin trade, restated promises
  b. Beacon with Munchkin Naturals (BR-02, at-risk): document follow-up, missing licence, leadership meeting only if ready
  c. Compass pitch to PawPure marketing: spoken yes -> slots HELD -> deal-summary email -> confirm link -> booked
  d. Compass with the manager: "Treats is down 12%, I have 5 lakh this month, what should we do?" (profitable spend)
Throw-away local server and temporary SQLite database; the real data is untouched. Writes reports/live_checks.md. Never prints the key.

Usage: cd app && uv run python scripts/live_checks.py [a b c d]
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

if not os.environ.get("GEMINI_API_KEY", "").strip():
    sys.exit("GEMINI_API_KEY is not set (expected in /Users/NS/build-with-gemini/.env); nothing to check.")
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
        "expect_tools": ["end_call"],
        "expect_any": [["log_promise", "set_doc_status", "update_doc", "mark_doc", "record_doc"], ["relationship_readiness", "relationship_profile"]],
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
}  # fmt: skip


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
    out = {"tools": [], "agent": "", "latency_ms": None, "errors": [], "ended": False}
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
        await ws.send(json.dumps({"type": "start", "agent": sc["agent"], "counterparty_id": sc["cp"], "task_id": None}))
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
    which = [a for a in sys.argv[1:] if a in SCENARIOS] or list(SCENARIOS)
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
            res = asyncio.run(run_scenario(f"ws://127.0.0.1:{port}/ws/call", sc))
            used = {x["name"] for t in res["turns"] for x in t["tools"]}
            missing = [t for t in sc["expect_tools"] if t not in used]
            for group in sc.get("expect_any", []):
                if not used & set(group):
                    missing.append("one of " + "/".join(group))
            extra = None
            if sc.get("post") == "pitch":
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
    finally:
        server.should_exit = True
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(render(items, model), encoding="utf-8")
    print(f"wrote {REPORT}")


if __name__ == "__main__":
    main()

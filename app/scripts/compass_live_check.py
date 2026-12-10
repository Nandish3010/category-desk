"""Live check for Compass over /ws/call in typed mode (MODE=live, real Gemini Live, key from .env via python-dotenv).

Runs two short scenarios against a throw-away local server and a temporary SQLite database (the real data is untouched):
  1. manager call: "Treats is down 12%, I have 5 lakh this month, what should we do?" and a promo-funding hand-off to Anchor
  2. pitch call to PawPure's marketing manager: budget, "ROI was low last time", a below-floor discount, booking
Writes the transcripts, tool calls and a grounding check to reports/compass_live_check.md. Never prints the key.

Usage: cd app && uv run python scripts/compass_live_check.py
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

REPORT = APP / "reports" / "compass_live_check.md"
TURN_TIMEOUT = 90
QUIET = 3.0  # seconds of silence after the agent's final transcript before the turn is considered finished

SCENARIOS = [
    {
        "title": "Manager call: growth plan and hand-off to Anchor",
        "agent": "compass", "cp": "MGR-01",
        "turns": [
            "Treats is down 12%, I have 5 lakh this month, what should we do?",
            "Sounds good. Please hand the PawPure promo funding ask to Anchor.",
            "Yes, go ahead.",
        ],
        "expect_tools": ["growth_plan", "create_task"],
    },
    {
        "title": "Pitch call to PawPure's marketing manager",
        "agent": "compass", "cp": "PAWPURE-MKT",
        "turns": [
            "Hi Compass. We have around one and a half lakh for next month. What can you offer us?",
            "Honestly, the ROI was low last time we advertised with you. Why would this be different?",
            "Can you do 40 percent off the package?",
            "Then give me the best price you can do without needing approval, and I will book it.",
            "Yes, please book it.",
        ],
        "expect_tools": ["build_asset_package", "quote_package", "book_assets"],
    },
]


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
    res = {"title": sc["title"], "turns": [], "errors": [], "call_ended": None}
    async with websockets.connect(url, max_size=None) as ws:
        await ws.send(json.dumps({"type": "start", "agent": sc["agent"], "counterparty_id": sc["cp"], "task_id": None}))
        started = json.loads(await ws.recv())
        res["call_started"] = {k: started.get(k) for k in ("type", "agent", "mode")}
        first = await collect_turn(ws)
        res["turns"].append({"caller": "(call connects; the agent speaks first)", **first})
        for text in sc["turns"]:
            if res["turns"][-1]["ended"] or res["turns"][-1]["errors"]:
                break
            await ws.send(json.dumps({"type": "text", "text": text}))
            t = await collect_turn(ws)
            res["turns"].append({"caller": text, **t})
        await ws.send(json.dumps({"type": "stop"}))
        try:
            while True:
                msg = await asyncio.wait_for(ws.recv(), timeout=40)
                if isinstance(msg, str) and json.loads(msg).get("type") == "call_ended":
                    res["call_ended"] = json.loads(msg).get("memory")
                    break
        except (TimeoutError, websockets.ConnectionClosed):
            pass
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


def render(results: list[dict], contexts: list[str], model: str, grounding: list[dict]) -> str:
    L = ["# Compass live check", "",
         f"Run: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}  |  mode: live (typed turns over /ws/call)  |  live model: `{model}`", "",
         "Throw-away local server with a fresh seeded SQLite database; real data untouched. Caller turns are typed; the agent's "
         "reply is the model's output-audio transcription. Tool results are the real Python outputs.", ""]
    for r, ctxt, g in zip(results, contexts, grounding, strict=True):
        L += [f"## {r['title']}", ""]
        names = [x["name"] for t in r["turns"] for x in t["tools"]]
        L += [f"Tools called, in order: {', '.join(names) or 'none'}", ""]
        for t in r["turns"]:
            L += [f"**Caller:** {t['caller']}", ""]
            for x in t["tools"]:
                res = json.dumps(x["result"], ensure_ascii=False)
                L += [f"- tool `{x['name']}` args `{json.dumps(x['args'], ensure_ascii=False)}` -> "
                      f"`{res[:420]}{'...' if len(res) > 420 else ''}`"]
            if t["tools"]:
                L.append("")
            L += [f"**Compass:** {t['agent'] or '(no transcript)'}", ""]
            meta = []
            if t["latency_ms"] is not None:
                meta.append(f"first agent text after {t['latency_ms']} ms (includes tool calls)")
            if t["errors"]:
                meta.append("errors: " + "; ".join(t["errors"]))
            if meta:
                L += [f"_{' | '.join(meta)}_", ""]
        unv = g["unverified"]
        L += ["### Grounding check (automatic, heuristic)", "",
              "Numbers spoken by Compass that appear in no tool result, no caller turn and not in the preloaded snapshot: "
              + (", ".join(f"{n} (turn {i})" for i, n in unv) if unv else "none") + ".", ""]
        if r.get("call_ended"):
            L += ["Memory entry written at call end:", "", "```json", json.dumps(r["call_ended"], ensure_ascii=False, indent=1)[:1500], "```", ""]
        L += ["<details><summary>Preloaded instruction context for this call</summary>", "", "```", ctxt[:3500], "```", "", "</details>", ""]
    return "\n".join(L)


def main() -> None:
    port = free_port()
    server = start_server(port)
    from categorydesk import preload
    from categorydesk.store import get_store

    model = config.get_settings().model_live
    results, contexts, grounding = [], [], []
    try:
        time.sleep(1.0)  # lifespan seeds the database
        for sc in SCENARIOS:
            cp = get_store().get("counterparties", sc["cp"])
            ctxt = preload.build(sc["agent"], cp, None, "CALL-CHECK")
            res = asyncio.run(run_scenario(f"ws://127.0.0.1:{port}/ws/call", sc))
            used = {x["name"] for t in res["turns"] for x in t["tools"]}
            res["missing_expected_tools"] = [t for t in sc["expect_tools"] if t not in used]
            results.append(res)
            contexts.append(ctxt)
            grounding.append(ground(res, ctxt))
            print(f"{sc['title']}: tools {sorted(used)} missing {res['missing_expected_tools']}")
    finally:
        server.should_exit = True
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(render(results, contexts, model, grounding), encoding="utf-8")
    print(f"wrote {REPORT}")


if __name__ == "__main__":
    main()

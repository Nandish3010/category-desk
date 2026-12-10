"""Smoke-test a deployed instance: /api/state, a typed-turn Harbor call over wss, then /api/reset.

Usage: uv run python scripts/smoke_deployed.py https://<service-url> [passcode]
The passcode defaults to the DEMO_PASSCODE env var, else the repo-root .demo-passcode file (never printed).
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import urllib.request
from pathlib import Path

import websockets


def http(method: str, url: str, passcode: str = "", body: dict | None = None) -> dict:
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None)
    req.add_header("Content-Type", "application/json")
    if passcode:
        req.add_header("X-Demo-Passcode", passcode)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


async def until(ws, kind: str, final: bool = False) -> dict:
    while True:
        m = json.loads(await asyncio.wait_for(_text(ws), 60))
        if m["type"] == "error":
            raise RuntimeError(m["message"])
        if m["type"] == "tool":
            print("  tool:", m["name"], json.dumps(m["args"])[:120], "ok=", m["result"].get("ok"))
        if m["type"] == "transcript" and m.get("final"):
            print(f"  {m['role']}: {m['text'][:140]}")
        if m["type"] == kind and (not final or m.get("final")):
            return m


async def _text(ws):
    while True:
        m = await ws.recv()
        if isinstance(m, str):
            return m


async def call(base: str, passcode: str) -> None:
    try:
        await _call(base, passcode)
    except websockets.exceptions.ConnectionClosed:
        print("  (server closed the call: the agent ended it)")


async def _call(base: str, passcode: str) -> None:
    ws_url = base.replace("https://", "wss://").replace("http://", "ws://") + "/ws/call"
    async with websockets.connect(ws_url, max_size=None) as ws:
        await ws.send(json.dumps({"type": "start", "agent": "harbor", "counterparty_id": "DRV-07", "task_id": None, "passcode": passcode}))
        started = await until(ws, "call_started")
        print("call_started mode:", started["mode"])
        await until(ws, "transcript", final=True)  # agent opening (live model speaks first)
        for text in ("Namaste, main Ramesh bol raha hoon, PO-2041. Traffic bahut hai, kal 14:00 baje ka slot de do.",
                     "Haan, 14:00 baje ka slot confirm hai. Haan, kar do.",
                     "Haan, theek hai. Dhanyavaad, bye."):  # fmt: skip
            await ws.send(json.dumps({"type": "text", "text": text}))
            await until(ws, "transcript", final=True)
            await asyncio.sleep(1)
        await ws.send(json.dumps({"type": "stop"}))
        await until(ws, "call_ended")


def main() -> int:
    base = sys.argv[1].rstrip("/")
    pc = sys.argv[2] if len(sys.argv) > 2 else os.environ.get("DEMO_PASSCODE", "")
    if not pc:
        f = Path(__file__).resolve().parents[2] / ".demo-passcode"
        pc = f.read_text().strip() if f.exists() else ""
    st = http("GET", base + "/api/state")
    ok_state = bool(st["pos"]) and st["mode"] == "live"
    print("state:", "PASS" if ok_state else "FAIL", "mode=", st["mode"], "passcode_required=", st.get("passcode_required"))
    asyncio.run(call(base, pc))
    st = http("GET", base + "/api/state")
    po = next(p for p in st["pos"] if p["id"] == "PO-2041")
    ok_call = po["slot_id"] != "SL-1000" and po["status"] == "rescheduled"
    print("PO-2041 after call:", po["slot_id"], po["status"], "->", "PASS" if ok_call else "FAIL")
    http("POST", base + "/api/reset", pc)
    st = http("GET", base + "/api/state")
    po = next(p for p in st["pos"] if p["id"] == "PO-2041")
    ok_reset = po["slot_id"] == "SL-1000" and po["status"] == "raised"
    print("reset:", "PASS" if ok_reset else "FAIL")
    return 0 if ok_state and ok_call and ok_reset else 1


if __name__ == "__main__":
    sys.exit(main())

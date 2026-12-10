"""Seed the real Firestore DB with Application Default Credentials and run a mock Harbor flow against it.

Usage: uv run python scripts/firestore_smoke.py   (project from GOOGLE_CLOUD_PROJECT, default category-desk-1210-5423)
Prints PASS/FAIL per step; exit code 1 on any failure. Leaves the DB freshly re-seeded.
"""

from __future__ import annotations

import os
import sys

os.environ["STORE"] = "firestore"
os.environ["MODE"] = "mock"
os.environ["GEMINI_API_KEY"] = ""
os.environ.setdefault("GOOGLE_CLOUD_PROJECT", "category-desk-1210-5423")
os.environ.pop("DEMO_PASSCODE", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402

from categorydesk import seed  # noqa: E402
from categorydesk.main import app  # noqa: E402
from categorydesk.store import get_store  # noqa: E402
from categorydesk.tools import common  # noqa: E402

results: list[tuple[str, bool]] = []


def step(name: str, ok: bool) -> None:
    results.append((name, bool(ok)))
    print(f"{'PASS' if ok else 'FAIL'}  {name}")


def until(ws, kind):
    while True:
        m = ws.receive_json()
        if m["type"] == kind and (kind != "transcript" or m["final"]):
            return m


def main() -> int:
    st = get_store()
    seed.reset()
    step("seed: PO-2041 present, slot SL-1000", st.get("purchase_orders", "PO-2041")["slot_id"] == "SL-1000")
    with TestClient(app) as c:
        step("/api/state served from Firestore", len(c.get("/api/state").json()["pos"]) == 4)
        with c.websocket_connect("/ws/call") as ws:
            ws.send_json({"type": "start", "agent": "harbor", "counterparty_id": "DRV-07", "task_id": None})
            until(ws, "call_started")
            until(ws, "transcript")
            ws.send_json({"type": "text", "text": "bhaiya traffic hai, 11 baje tak pahunchunga"})
            until(ws, "transcript")
            ws.send_json({"type": "text", "text": "haan kar do"})
            until(ws, "transcript")
            ws.send_json({"type": "text", "text": "ok bye"})
            until(ws, "call_ended")
        po = st.get("purchase_orders", "PO-2041")
        step("reschedule applied (PO on SL-1130, SL-1000 freed)",
             po["slot_id"] == "SL-1130" and st.get("dock_slots", "SL-1000")["po_id"] is None
             and st.get("dock_slots", "SL-1130")["po_id"] == "PO-2041")  # fmt: skip
        ev = st.one("events", {"type": "write"}, order_by="id", desc=True)
        step("undo restores slots atomically", common.undo_event(ev["id"])["ok"]
             and st.get("purchase_orders", "PO-2041")["slot_id"] == "SL-1000")  # fmt: skip
        step("memory written for DRV-07", len(st.find("memories", {"counterparty_id": "DRV-07"})) == 2)
        step("/api/reset re-seeds", c.post("/api/reset").json()["ok"] and not st.find("approvals"))
    bad = [n for n, ok in results if not ok]
    print("RESULT:", "FAIL " + ", ".join(bad) if bad else "PASS (all steps)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

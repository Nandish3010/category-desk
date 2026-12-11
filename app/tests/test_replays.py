import json
from pathlib import Path

REPLAYS = Path(__file__).resolve().parent.parent / "web" / "replays"


def test_replays_are_wellformed():
    index = json.loads((REPLAYS / "index.json").read_text())["replays"]
    assert {r["id"] for r in index} >= {"harbor", "anchor"}
    for r in index:
        d = json.loads((REPLAYS / f"{r['id']}.json").read_text())
        assert d["recorded_label"] and d["note"] and d["events"]
        ts = [e["t"] for e in d["events"]]
        assert ts == sorted(ts)
        assert {e["kind"] for e in d["events"]} <= {"sys", "caller", "agent", "tool", "latency", "approval"}
    harbor = json.loads((REPLAYS / "harbor.json").read_text())
    assert any(e["kind"] == "approval" for e in harbor["events"])
    assert any(e["kind"] == "latency" for e in harbor["events"])

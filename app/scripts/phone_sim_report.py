"""Run the phone-line simulator matrix and write app/reports/telephony_latency.{md,json}.

Usage:  uv run python scripts/phone_sim_report.py [--levels clean,15,10,5] [--runs 3]
        uv run python scripts/phone_sim_report.py --from-json app/reports/telephony_latency.json   (re-render only)
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
APP_DIR = HERE.parent
sys.path.insert(0, str(HERE))
REPORTS = APP_DIR / "reports"

KEYS = [("11", "ग्यारह", "eleven", "११", "gyarah"), ("30", "तीस", "साढ़े", "साढे", "thirty", "३०", "tees", "saadhe"),
        ("80", "अस्सी", "eighty", "८०", "assi")]  # fmt: skip


def norm(s: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", s.lower()).split())


def pct(xs: list[float], q: float) -> int | None:
    return int(round(float(np.percentile(xs, q)))) if xs else None


def fmt(v) -> str:
    return "-" if v is None else str(v)


def summarize(runs: list[dict]) -> dict:
    by: dict[str, list[dict]] = {}
    for r in runs:
        by.setdefault(r["level"], []).append(r)
    levels = {}
    for level, rs in by.items():
        lat = [t["latency_ms"] for r in rs for t in r["turns"] if t["latency_ms"] is not None]
        lat_nobarge = [t["latency_ms"] for r in rs for t in r["turns"] if t["latency_ms"] is not None and not t["barge_in"]]
        missing = sum(1 for r in rs for t in r["turns"] if t["latency_ms"] is None)
        srv = [m for r in rs for m in r["server_latency_ms"]]
        bc = [t["barge_clear_ms"] for r in rs for t in r["turns"] if t.get("barge_in") and t.get("barge_clear_ms") is not None]
        bn = sum(1 for r in rs for t in r["turns"] if t.get("barge_in"))
        spurious = []
        for r in rs:
            exp = sum(1 for t in r["turns"] if t.get("barge_in") and t.get("barge_clear_ms") is not None)
            spurious.append(max(0, r["total_clears"] - exp))
        heard_hits = []
        sims = []
        for r in rs:
            heard = norm(" ".join(r["heard"]))
            heard_hits.append(sum(any(k.lower() in heard for k in ks) for ks in KEYS))
            ref = norm(" ".join(t["ref"] for t in r["turns"]))
            sims.append(difflib.SequenceMatcher(None, heard, ref).ratio())
        levels[level] = {
            "calls": len(rs), "turns": sum(len(r["turns"]) for r in rs),
            "latency_p50_ms": pct(lat, 50), "latency_p90_ms": pct(lat, 90), "latency_max_ms": max(lat) if lat else None,
            "latency_p50_excl_bargein_ms": pct(lat_nobarge, 50),
            "no_response_turns": missing, "server_latency_p50_ms": pct(srv, 50),
            "task_success": f"{sum(r['outcome']['success'] for r in rs)}/{len(rs)}",
            "resched_ok": f"{sum(r['outcome']['rescheduled_1130'] for r in rs)}/{len(rs)}",
            "short_approval_ok": f"{sum(r['outcome']['short_shipment_approval'] for r in rs)}/{len(rs)}",
            "tool_calls_avg": round(float(np.mean([len(r["tools"]) for r in rs])), 1),
            "latency_p90_excl_bargein_ms": pct(lat_nobarge, 90), "barge_in_clear_ms": bc, "barge_in_attempts": bn,
            "barge_in_cleared": f"{len(bc)}/{bn}", "barge_in_clear_p50_ms": pct(bc, 50),
            "spurious_clears_per_call": round(float(np.mean(spurious)), 1),
            "key_numbers_heard_avg": round(float(np.mean(heard_hits)), 1),
            "heard_similarity_avg": round(float(np.mean(sims)), 2),
            "errors": sum(len(r["errors"]) for r in rs),
        }  # fmt: skip
    return levels


def render(runs: list[dict], levels: dict, meta: dict) -> str:
    L = []
    L.append("# Telephony latency under noisy dock/road conditions (simulated phone line)\n")
    L.append(f"Generated {meta['generated']}. **{len(runs)} calls** through the real `/twilio/stream` endpoint and real Gemini Live "
             f"(`{meta.get('model_live', 'live model')}`{', ' + meta['backend'] if meta.get('backend') else ''}).\n")
    L.append("**What this is, and is not.** A *simulated phone line through the real Twilio Media Streams protocol path and real Gemini "
             "Live*, not a PSTN call. The simulator speaks Twilio's JSON protocol over a local WebSocket (20 ms mu-law 8 kHz frames sent in "
             "real time, `start`/`media`/`mark`/`stop` in, `media`/`mark`/`clear` out), so the server codec, resampling, Gemini Live, tool "
             "calls, DB writes and barge-in are all exercised for real. Not measured: carrier/PSTN transit, Twilio edge to our server, "
             "mobile-network jitter and packet loss, real handset microphones. On a live call, add roughly 100-300 ms of network and "
             "telephony transit each way (to be validated with a real Twilio/Exotel number).\n")
    L.append("## Method\n")
    L.append("- Caller: Gemini TTS (`gemini-3.8-flash-tts`, voice Charon) speaking the Harbor driver script in Hinglish: "
             "\"Haan bhaiya, Ramesh bol raha hoon, traffic mein phasa hoon, 11 baje tak pahunchunga\" -> \"Haan, 11:30 kar do\" -> "
             "\"Aur gaadi mein sirf 80 carton hain\" -> \"Haan sahi hai\". The caller waits for the agent to finish each turn.")
    L.append("- Noise: procedurally generated (numpy). Road: engine/tyre rumble, passing-vehicle swells, truck horns. Dock: 100 Hz machinery hum "
             "with harmonics, ~1 kHz forklift reverse beeps, metallic clangs. Runs cycle road, dock, mixed (road+dock) noise. "
             "SNR is speech (voiced RMS) to noise (long-term RMS) measured after the 300-3400 Hz phone band-limit; then mu-law. "
             "Noise runs for the whole call, including while the agent speaks.")
    L.append("- Latency = caller end of speech (last speech frame sent) -> first agent audio byte received on the Twilio socket "
             "(what the caller hears first). Pooled over all turns of the level's calls. `clean` has no added noise but still gets the "
             "phone band-limit and mu-law.")
    if any(t.get("confirm") for r in runs for t in r["turns"]):
        L.append("- Caller answers read-backs: when the agent's turn ends with a question or read-back ('de dun?', 'sahi?', 'confirm?'), the simulated caller "
                 "says a short yes ('Haan, kar do' / 'Haan, theek hai', same TTS voice, same noise) before the next scripted line (after the last line only if "
                 "the read-back names a quantity). Those extra turns are counted in the latency figures. Harbor reads back and waits for a spoken yes before any "
                 "write, by design; an earlier version of the caller ignored those questions and failed tasks for that reason.")
    L.append("- The last run(s) of each level are barge-in runs (`--barge-runs`): the caller starts speaking about 1.2 s into the agent's greeting. Time-to-clear = "
             "caller speech start -> `clear` message sent by the server. 'Spurious clears' counts `clear` events beyond the intended barge-in "
             "(noise being taken for speech by Gemini's activity detection).")
    L.append("- Task success = after the call, PO-2041 is rescheduled to the 11:30 slot AND a short-shipment approval (80 of 100) exists. "
             "Data is reset before every call. " + ("The call is placed from a delegated Compass task (create_task row) naming PO-2041, as in the real flow." if meta.get("with_task", True) else "No delegated task: Harbor must know the PO by itself.") + "\n")
    L.append("## Results by noise level\n")
    L.append("| SNR | calls | turns | latency p50 (ms) | p90 (ms) | max (ms) | no-response turns | task success | reschedule | short-ship approval | tool calls/call | p50 / p90 excl. barge-in turn (ms) | barge-in cleared | clear p50 (ms) | clear times (ms) | spurious clears/call |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for lv, s in levels.items():
        name = "clean" if lv == "clean" else f"{lv} dB"
        bc = ", ".join(str(x) for x in s["barge_in_clear_ms"]) or ("none cleared" if s["barge_in_attempts"] else "-")
        L.append(f"| {name} | {s['calls']} | {s['turns']} | {fmt(s['latency_p50_ms'])} | {fmt(s['latency_p90_ms'])} | {fmt(s['latency_max_ms'])} | "
                 f"{s['no_response_turns']} | {s['task_success']} | {s['resched_ok']} | {s['short_approval_ok']} | {s['tool_calls_avg']} | {fmt(s['latency_p50_excl_bargein_ms'])} / {fmt(s['latency_p90_excl_bargein_ms'])} | {s['barge_in_cleared']} | {fmt(s['barge_in_clear_p50_ms'])} | {bc} | {s['spurious_clears_per_call']} |")
    L.append("\nServer-side latency (the engine's own measure, last voiced caller frame -> first agent audio; noisy audio makes this clock unreliable): " +
             ", ".join(f"{('clean' if k == 'clean' else k + ' dB')} p50 {fmt(v['server_latency_p50_ms'])} ms" for k, v in levels.items()) + ".\n")
    if meta.get("notes"):
        L.append("## Run notes\n")
        L += [f"- {n}" for n in meta["notes"]]
        L.append("")
    L.append("## Transcription: what Gemini heard vs what was said\n")
    L.append("| SNR | key numbers heard (11 / 30 / 80, of 3, avg) | text similarity to script (0-1, avg; low when Gemini transcribes Hindi in Devanagari) |")
    L.append("|---|---|---|")
    for lv, s in levels.items():
        L.append(f"| {'clean' if lv == 'clean' else lv + ' dB'} | {s['key_numbers_heard_avg']} | {s['heard_similarity_avg']} |")
    L.append("\nSaid (script): " + " / ".join(f"\"{t['ref']}\"" for t in runs[0]["turns"]) + "\n")
    L.append("Heard by Gemini (input transcription as delivered by Live, per call):\n")
    for r in runs:
        L.append(f"- **{'clean' if r['level'] == 'clean' else r['level'] + ' dB'} / run {r['run']} ({r['noise']}{', barge-in' if r['barge_in_run'] else ''})**: " +
                 " | ".join(h.replace("\n", " ") for h in r["heard"]))
    L.append("\n## Per call\n")
    L.append("| SNR | run | noise | barge-in | per-turn latency ms (turn 1..4) | tools per turn | tools called | success | clears | greeting at (ms) | call s |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for r in runs:
        lat = [fmt(t["latency_ms"]) for t in r["turns"]]
        tc = [str(t["tool_calls"]) for t in r["turns"]]
        L.append(f"| {'clean' if r['level'] == 'clean' else r['level'] + ' dB'} | {r['run']} | {r['noise']} | {'yes' if r['barge_in_run'] else ''} | "
                 f"{' / '.join(lat)} | {' / '.join(tc)} | {', '.join(r['tools'])} | {'yes' if r['outcome']['success'] else 'NO'} | {r['total_clears']} | {fmt(r['greeting_ms'])} | {r['duration_s']} |")
    fails = [r for r in runs if not r["outcome"]["success"]]
    if fails:
        L.append("\n## Failed calls\n")
        for r in fails:
            o = r["outcome"]
            L.append(f"- {r['level']} dB run {r['run']} ({r['noise']}): reschedule to 11:30 {'ok' if o['rescheduled_1130'] else 'MISSING'}, "
                     f"short-shipment approval {'ok' if o['short_shipment_approval'] else 'MISSING'}; tools called: {', '.join(r['tools'])}.")
    errs = [(r["level"], r["run"], e) for r in runs for e in r["errors"]]
    if errs:
        L.append("\n## Server errors during calls\n")
        L += [f"- {lv} dB run {n}: {e}" for lv, n, e in errs]
    L.append("\n## Reading the numbers\n")
    L.append("- Turn latency includes Gemini Live model time plus any tool round-trip on that turn (turns 2-4 each make write/read tool calls), "
             "so tool-heavy turns are slower than the plain turn 1.")
    n_min = min(v["calls"] for v in levels.values())
    L.append(f"- Sample: {n_min}+ calls per level, 4 turns each. " + ("Small: treat p90 as 'near the worst seen', not a statistical estimate." if n_min < 8 else
             "Still one region, one session and one synthetic caller voice: p90 over ~40 turns is indicative, not a service-level number."))
    L.append("- To reproduce: `cd app && uv run python scripts/phone_sim_report.py`. Caller audio is cached in `app/sim_audio/`. A real "
             "Twilio/Exotel validation run is the remaining step (point a number's voice URL at `POST /twilio/voice`).")
    return "\n".join(L) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--levels", default="clean,15,10,5")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--from-json", default="")
    ap.add_argument("--no-task", action="store_true")
    ap.add_argument("--barge-runs", type=int, default=1)
    ap.add_argument("--history-name", default="n3")
    ap.add_argument("--history-label", default="earlier n=3 runs (2026-12-10 and 2026-12-11)")
    ap.add_argument("--keep-history", action="store_true", help="archive the current report as history and append it below the new one")
    a = ap.parse_args()
    REPORTS.mkdir(exist_ok=True)
    if a.from_json:
        data = json.loads(Path(a.from_json).read_text())
        runs, meta = data["runs"], data["meta"]
    else:
        import os

        import phone_sim

        if not phone_sim.config.get_settings().live_ready:
            sys.exit("No model backend: use Vertex (ADC + GOOGLE_CLOUD_PROJECT) or set GEMINI_API_KEY")
        runs = phone_sim.run_matrix(a.levels.split(","), a.runs, with_task=not a.no_task, barge_runs=a.barge_runs)
        meta = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "model_live": os.environ.get("MODEL_LIVE") or "gemini-3.8-live", "with_task": not a.no_task, "backend": "Vertex AI asia-south1" if phone_sim.config.get_settings().vertex else "AI Studio", "runs_per_level": a.runs, "barge_runs_per_level": a.barge_runs}
    levels = summarize(runs)
    if a.from_json and data.get("barge_runs"):  # barge-in numbers come from an earlier series (this series had no barge-in runs)
        for lv, bs in summarize(data["barge_runs"]).items():
            if lv in levels:
                levels[lv].update({k: bs[k] for k in ("barge_in_clear_ms", "barge_in_attempts", "barge_in_cleared", "barge_in_clear_p50_ms", "spurious_clears_per_call")})
    out = {"meta": meta, "summary": levels, "runs": runs}
    jhist = REPORTS / f"telephony_latency_{a.history_name}_history.json"
    if a.keep_history:
        if not jhist.exists():
            jhist.write_text((REPORTS / "telephony_latency.json").read_text())
        out["history"] = [{"label": a.history_label, **json.loads(jhist.read_text())}]
    (REPORTS / "telephony_latency.json").write_text(json.dumps(out, indent=2, ensure_ascii=False))
    md = render(runs, levels, meta)
    hist = REPORTS / f"telephony_latency_{a.history_name}_history.md"
    if a.keep_history:
        if not hist.exists():
            hist.write_text((REPORTS / "telephony_latency.md").read_text())
        old = "\n".join(("#" + ln) if ln.startswith("#") else ln for ln in hist.read_text().splitlines())
        md += f"\n---\n\n## History: {a.history_label}, kept as recorded\n\n" + old + "\n"
    (REPORTS / "telephony_latency.md").write_text(md)
    print((REPORTS / "telephony_latency.md").read_text())


if __name__ == "__main__":
    main()

# Telephony latency under noisy dock/road conditions (simulated phone line)

Generated 2026-12-10 21:38. **12 calls** through the real `/twilio/stream` endpoint and real Gemini Live (`gemini-3.8-live`).

**What this is, and is not.** A *simulated phone line through the real Twilio Media Streams protocol path and real Gemini Live*, not a PSTN call. The simulator speaks Twilio's JSON protocol over a local WebSocket (20 ms mu-law 8 kHz frames sent in real time, `start`/`media`/`mark`/`stop` in, `media`/`mark`/`clear` out), so the server codec, resampling, Gemini Live, tool calls, DB writes and barge-in are all exercised for real. Not measured: carrier/PSTN transit, Twilio edge to our server, mobile-network jitter and packet loss, real handset microphones. On a live call, add roughly 100-300 ms of network and telephony transit each way (to be validated with a real Twilio/Exotel number).

## Method

- Caller: Gemini TTS (`gemini-3.8-flash-tts`, voice Charon) speaking the Harbor driver script in Hinglish: "Haan bhaiya, Ramesh bol raha hoon, traffic mein phasa hoon, 11 baje tak pahunchunga" -> "Haan, 11:30 kar do" -> "Aur gaadi mein sirf 80 carton hain" -> "Haan sahi hai". The caller waits for the agent to finish each turn.
- Noise: procedurally generated (numpy). Road: engine/tyre rumble, passing-vehicle swells, truck horns. Dock: 100 Hz machinery hum with harmonics, ~1 kHz forklift reverse beeps, metallic clangs. Run 1 of each level uses road noise, run 2 dock noise, run 3 both. SNR is speech (voiced RMS) to noise (long-term RMS) measured after the 300-3400 Hz phone band-limit; then mu-law. Noise runs for the whole call, including while the agent speaks.
- Latency = caller end of speech (last speech frame sent) -> first agent audio byte received on the Twilio socket (what the caller hears first). Pooled over all turns of the level's calls. `clean` has no added noise but still gets the phone band-limit and mu-law.
- Run 3 of each level is the barge-in run: the caller starts speaking about 1.2 s into the agent's greeting. Time-to-clear = caller speech start -> `clear` message sent by the server. 'Spurious clears' counts `clear` events beyond the intended barge-in (noise being taken for speech by Gemini's activity detection).
- Task success = after the call, PO-2041 is rescheduled to the 11:30 slot AND a short-shipment approval (80 of 100) exists. Data is reset before every call. The call is placed from a delegated Compass task (create_task row) naming PO-2041, as in the real flow.

## Results by noise level

| SNR | calls | turns | latency p50 (ms) | p90 (ms) | max (ms) | no-response turns | task success | reschedule | short-ship approval | tool calls/call | barge-in clear (ms) | spurious clears/call |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 3 | 12 | 2292 | 3294 | 3806 | 0 | 3/3 | 3/3 | 3/3 | 6.3 | 884 | 0.0 |
| 15 dB | 3 | 12 | 2284 | 2840 | 3882 | 0 | 3/3 | 3/3 | 3/3 | 6.7 | 345 | 0.3 |
| 10 dB | 3 | 12 | 1993 | 2947 | 3899 | 0 | 1/3 | 3/3 | 1/3 | 5.7 | 226 | 0.3 |
| 5 dB | 3 | 12 | 2656 | 3012 | 3572 | 0 | 3/3 | 3/3 | 3/3 | 6.3 | 518 | 1.0 |

Server-side latency (the engine's own measure, last voiced caller frame -> first agent audio; noisy audio makes this clock unreliable): clean p50 2155 ms, 15 dB p50 11 ms, 10 dB p50 10 ms, 5 dB p50 10 ms.

## Transcription: what Gemini heard vs what was said

| SNR | key numbers heard (11 / 30 / 80, of 3, avg) | text similarity to script (0-1, avg; low when Gemini transcribes Hindi in Devanagari) |
|---|---|---|
| clean | 3.0 | 0.65 |
| 15 dB | 3.0 | 0.61 |
| 10 dB | 3.0 | 0.37 |
| 5 dB | 2.0 | 0.33 |

Said (script): "Haan bhaiya, Ramesh bol raha hoon, traffic mein phasa hoon, 11 baje tak pahunchunga" / "Haan, 11:30 kar do" / "Aur gaadi mein sirf 80 carton hain" / "Haan sahi hai"

Heard by Gemini (input transcription as delivered by Live, per call):

- **clean / run 1 (none)**: Ramesh bol raha hun. Traffic mein phansa hun. 11:00 baje tak pahunchunga. | हां। 11:30 कर दो। | गाड़ी में सिर्फ 80 कार्टन है। | हा, सही है।
- **clean / run 2 (none)**: Ramesh bol raha hun. Traffic mein phansa hun. 11:00 baje tak pahunchunga. | हां। 11:30 कर दो। | गाड़ी में सिर्फ 80 का टन है। | हां, सही है।
- **clean / run 3 (none, barge-in)**: Ramesh bol raha hun. Traffic mein phansa hun. 11:00 baje tak pahunchunga. | 11:30 कर दो। | गाड़ी में सिर्फ 80 का डालना है। | हां, सही है।
- **15 dB / run 1 (road)**: Ravi Ramesh bol raha hun. 11:00 baje tak pahunchunga. | 11:30 कर दो। | और गाड़ी में सिर्फ 80 कार्टन है। | हां, सही है।
- **15 dB / run 2 (dock)**: Moriya Ramesh bol raha hun. Traffic mein fansa hun. 11:00 baje tak pahunchunga. | 11:30 कर दो। | और गाड़ी में सिर्फ 80 कार्टन है। | हां, सही है।
- **15 dB / run 3 (mixed, barge-in)**: Ravi, Ramesh bol raha hun. Traffic mein phansa hun. 11:00 baje tak pahunchunga. | 11:30 कर दो। | गाड़ी में सिर्फ 80 कार्टन है। | हां, सही है।
- **10 dB / run 1 (road)**: No, via | Lastschrift muss raus. | 11:30 कर दो। | गाड़ी में से 80 कार्टन है। | हां, सही है।
- **10 dB / run 2 (dock)**: Ramesh bol raha hun. 11:00 baje tak pahunchunga. | 11:30 कर दो। | और गाड़ी में सिर्फ 80 कार्टन है। | हां, सही है।
- **10 dB / run 3 (mixed, barge-in)**: No voy a comer, solo | Ah, 11:30 कर दो। | गाड़ी में सिर्फ 80 का डालना है। | हां, सही है।
- **5 dB / run 1 (road)**: novia no me supo dar. | 11 | और गाड़ी में सिर्फ 80 काटना है। | हां। सही है।
- **5 dB / run 2 (dock)**: novia Ramesh bol raha hun. | 11:00 बजे तक पहुंचूंगा। | 11:30 कर दो। | ¿Qué? ¿Y la niña? | हां, सही है।
- **5 dB / run 3 (mixed, barge-in)**: novia | nach | 予約の確認 | No. 11:30 | गाड़ी में फिर रस्सी काटना है। | हा, सही है।

## Per call

| SNR | run | noise | barge-in | per-turn latency ms (turn 1..4) | tools per turn | tools called | success | clears | greeting at (ms) | call s |
|---|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | none |  | 2032 / 2442 / 2293 / 2297 | 2 / 1 / 1 / 2 | get_po, get_free_slots, reschedule_slot, flag_short_shipment, flag_short_shipment, notify_warehouse, end_call | yes | 0 | 2678 | 67.6 |
| clean | 2 | none |  | 2905 / 3806 / 1331 / 2259 | 2 / 2 / 0 / 1 | get_po, get_free_slots, reschedule_slot, notify_warehouse, flag_short_shipment | yes | 0 | 3053 | 77.5 |
| clean | 3 | none | yes | 3337 / 2292 / 1577 / 2281 | 2 / 2 / 1 / 2 | get_po, get_free_slots, reschedule_slot, notify_warehouse, flag_short_shipment, flag_short_shipment, end_call | yes | 1 | 2461 | 52.5 |
| 15 dB | 1 | road |  | 2853 / 2142 / 1846 / 2195 | 2 / 1 / 1 / 2 | get_po, get_free_slots, reschedule_slot, flag_short_shipment, flag_short_shipment, notify_warehouse | yes | 0 | 2919 | 62.1 |
| 15 dB | 2 | dock |  | 2364 / 1787 / 1345 / 3882 | 2 / 1 / 0 / 4 | get_po, get_free_slots, reschedule_slot, reschedule_slot, update_dispatch, flag_short_shipment, notify_warehouse | yes | 1 | 3647 | 72.5 |
| 15 dB | 3 | mixed | yes | 2722 / 2312 / 2591 / 2255 | 2 / 1 / 2 / 2 | get_po, get_free_slots, reschedule_slot, reschedule_slot, flag_short_shipment, flag_short_shipment, notify_warehouse | yes | 1 | 3562 | 61.7 |
| 10 dB | 1 | road |  | 1858 / 2083 / 1906 / 2138 | 2 / 1 / 1 / 3 | get_po, update_dispatch, get_free_slots, reschedule_slot, update_dispatch, reschedule_slot, notify_warehouse | NO | 1 | 2535 | 72.2 |
| 10 dB | 2 | dock |  | 2981 / 2639 / 1524 / 1360 | 2 / 1 / 1 / 0 | get_po, get_free_slots, reschedule_slot, flag_short_shipment | yes | 0 | 2130 | 63.0 |
| 10 dB | 3 | mixed | yes | 1168 / 2080 / 1760 / 3899 | 1 / 1 / 0 / 4 | get_po, get_free_slots, update_dispatch, reschedule_slot, notify_warehouse, end_call | NO | 1 | 3168 | 47.3 |
| 5 dB | 1 | road |  | 3572 / 1683 / 3021 / 2676 | 1 / 1 / 1 / 3 | get_po, get_free_slots, flag_short_shipment, flag_short_shipment, reschedule_slot, notify_warehouse, end_call | yes | 0 | 2773 | 64.1 |
| 5 dB | 2 | dock |  | 2050 / 1094 / 2662 / 2795 | 2 / 0 / 1 / 2 | get_po, get_free_slots, flag_short_shipment, reschedule_slot, flag_short_shipment | yes | 1 | 4894 | 75.4 |
| 5 dB | 3 | mixed | yes | 2649 / 1388 / 2555 / 2928 | 3 / 1 / 1 / 2 | get_po, get_free_slots, get_free_slots, reschedule_slot, reschedule_slot, flag_short_shipment, notify_warehouse | yes | 3 | 2614 | 56.9 |

## Failed calls

- 10 dB run 1 (road): reschedule to 11:30 ok, short-shipment approval MISSING; tools called: get_po, update_dispatch, get_free_slots, reschedule_slot, update_dispatch, reschedule_slot, notify_warehouse.
- 10 dB run 3 (mixed): reschedule to 11:30 ok, short-shipment approval MISSING; tools called: get_po, get_free_slots, update_dispatch, reschedule_slot, notify_warehouse, end_call.

## Reading the numbers

- Turn latency includes Gemini Live model time plus any tool round-trip on that turn (turns 2-4 each make write/read tool calls), so tool-heavy turns are slower than the plain turn 1.
- Small sample (3 calls per level, 4 turns each): treat p90 as 'near the worst seen', not a statistical estimate.
- To reproduce: `cd app && uv run python scripts/phone_sim_report.py`. Caller audio is cached in `app/sim_audio/`. A real Twilio/Exotel validation run is the remaining step (point a number's voice URL at `POST /twilio/voice`).

## After fixes (2026-12-10, same simulator, `--no-task`)

Run: `uv run python scripts/phone_sim.py --levels clean,10 --runs 3 --no-task`, real Gemini Live, 3 calls per level, 12 turns per level. **No delegated task**: Harbor had to know PO-2041 on its own. The baseline above was run with the Compass task present, so it is not a like-for-like comparison. Samples are small; p90 is "near the worst seen".

Changes: the PO, free slots (by time) and relationship summary are preloaded into the system instruction, so `get_po`, `get_free_slots` and relationship lookups no longer cost a model round trip. `update_dispatch` now refuses any quantity below the ordered quantity and points to `flag_short_shipment`, and the tool descriptions say so. Tool calls of one round run in parallel off the event loop, and Gemini gets the tool response before the browser is told. Server VAD silence is set to 500 ms. The engine's server-side latency clock now uses Gemini's `voice_activity` ACTIVITY_END `audio_offset` (minus the 500 ms silence tail) instead of a voiced-RMS threshold.

| SNR | calls | latency p50 (ms) before -> after | p90 before -> after | task success before -> after | tool calls/call before -> after | server-side p50 before -> after | spurious clears/call before -> after |
|---|---|---|---|---|---|---|---|
| clean | 3 | 2292 -> 1608 | 3294 -> 2274 | 3/3 -> 3/3 | 6.3 -> 5.7 | 2155 -> 804 | 0.0 -> 1.3 |
| 10 dB | 3 | 1993 -> 1903 | 2947 -> 2486 | 1/3 -> 3/3 | 5.7 -> 5.0 | 10 -> 971 | 0.3 -> 1.7 |

- Short shipment at 10 dB: both earlier failures (`update_dispatch` instead of `flag_short_shipment`) are gone; all 6 calls ended with the reschedule to 11:30 and a short-shipment approval, and none of the 6 used `update_dispatch`.
- Tool calls dropped less than hoped (about 6 to 5): the lookups are gone, but the model now adds `log_promise` and sometimes repeats `reschedule_slot` or `flag_short_shipment`. In noise one call at 10 dB had a 4180 ms turn.
- Server-side latency is now sane under noise (971 ms p50 at 10 dB instead of 10 ms). It still reads lower than the phone-side number because it excludes network and codec time and the end-of-speech point is estimated from the server's VAD.
- Spurious clears per call went up (the sim counts every `clear` beyond the intended barge-in). The 500 ms silence setting is the likely cause; if it turns out to cut callers off, raise `SILENCE_MS` in `categorydesk/live.py` to 700. Not tested separately.
- Not measured: PSTN, real handsets, a real Twilio or Exotel number.

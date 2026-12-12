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

## Tuning: server VAD silence and start-of-speech sensitivity (2026-12-10)

Why: at 500 ms silence the sim showed 1.3 (clean) to 1.7 (10 dB) spurious `clear` events per call. Setting tried through two env overrides read by `categorydesk/live.py` (`VAD_SILENCE_MS`, `VAD_START_SENSITIVITY` = default|low|high; `google-genai` `AutomaticActivityDetection` has `start_of_speech_sensitivity`, `end_of_speech_sensitivity`, `prefix_padding_ms`, `silence_duration_ms`; only the first and `silence_duration_ms` were varied).

Run per setting: `VAD_SILENCE_MS=... VAD_START_SENSITIVITY=... uv run python scripts/phone_sim.py --levels clean,10 --runs 3 --no-task` (3 calls per level, 12 turns per level, real Gemini Live, same simulator as above). Latency is the phone-side number (end of caller speech to first agent audio byte), pooled over all turns. Spurious clears = `clear` messages beyond the intended barge-in, per call. Samples are small (3 calls); read differences under about 100 ms as noise.

| Setting | Level | latency p50 (ms) | p90 (ms) | spurious clears/call | barge-in clear (ms) | task success | tool calls/call |
|---|---|---|---|---|---|---|---|
| 500 ms, default start | clean | 1890 | 2476 | 0.0 | 293 | 3/3 | 3.7 |
| 500 ms, default start | 10 dB | 1418 | 2190 | 1.7 | 233 | 2/3 | 4.7 |
| **700 ms, default start** | clean | 1939 | 2545 | 0.0 | 324 | 3/3 | 4.3 |
| **700 ms, default start** | 10 dB | 1459 | 2118 | 0.7 | 285 | 3/3 | 3.3 |
| 700 ms, start sensitivity LOW | clean | 2052 | 2396 | 0.0 | 370 | 2/3 | 2.7 |
| 700 ms, start sensitivity LOW | 10 dB | 1371 | 2276 | 0.7 | no clear | 2/3 | 3.3 |
| 500 ms, start sensitivity LOW | clean | 1654 | 2269 | 1.0 | 331 | 2/3 | 4.3 |
| 500 ms, start sensitivity LOW | 10 dB | 1446 | 2158 | 0.7 | no clear | 2/3 | 2.7 |

Reading it: raising the silence to 700 ms cut spurious clears at 10 dB from 1.7 to 0.7 per call (clean stayed at 0.0) for about +50 ms (clean) and +40 ms (10 dB) of p50 latency, and every call finished its task. Low start-of-speech sensitivity did not help beyond that: spurious clears at 10 dB were the same (0.7), the intended barge-in at 10 dB was not detected at all in either low setting (no `clear` sent), and task success fell to 2/3 in all four low-sensitivity cells. **Chosen: `SILENCE_MS = 700`, start sensitivity left at the default.** The earlier note that the 500 ms setting was "the likely cause" is confirmed. Not measured: PSTN, real handsets.

## Vertex AI asia-south1 (gemini-3.8-live, built-in voices)

Generated 2026-12-11 00:20. **6 calls** through the real `/twilio/stream` endpoint and real Gemini Live (`gemini-3.8-live`). Same simulator and protocol path as above, but the Live backend is now Vertex AI (project category-desk-1210-5423, asia-south1, ADC), Harbor's voice Charon with `language_code` hi-IN, `NON_BLOCKING` tool declarations with SILENT scheduling, grounding guard on writes. Caller audio is the same cached Hinglish clips; levels clean and 10 dB only, 3 calls each (run 3 is the barge-in run). Compare with the AI Studio `gemini-3.8-live` numbers above (clean p50 2292 ms, 10 dB p50 1993 ms).

### Results by noise level

| SNR | calls | turns | latency p50 (ms) | p90 (ms) | max (ms) | no-response turns | task success | reschedule | short-ship approval | tool calls/call | barge-in clear (ms) | spurious clears/call |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 3 | 12 | 1516 | 1675 | 1683 | 0 | 3/3 | 3/3 | 3/3 | 3.7 | 326 | 0.0 |
| 10 dB | 3 | 12 | 987 | 1813 | 2260 | 0 | 3/3 | 3/3 | 3/3 | 3.3 | none cleared | 0.3 |

Server-side latency (the engine's own measure, last voiced caller frame -> first agent audio; noisy audio makes this clock unreliable): clean p50 442 ms, 10 dB p50 28 ms.

## Transcription: what Gemini heard vs what was said

| SNR | key numbers heard (11 / 30 / 80, of 3, avg) | text similarity to script (0-1, avg; low when Gemini transcribes Hindi in Devanagari) |
|---|---|---|
| clean | 3.0 | 0.79 |
| 10 dB | 3.0 | 0.8 |

Said (script): "Haan bhaiya, Ramesh bol raha hoon, traffic mein phasa hoon, 11 baje tak pahunchunga" / "Haan, 11:30 kar do" / "Aur gaadi mein sirf 80 carton hain" / "Haan sahi hai"

Heard by Gemini (input transcription as delivered by Live, per call):

- **clean / run 1 (none)**: Haan bhaiya. Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | Haan. 11:30 kar do. | Gaadi mein sirf 80 carton hain. | Haan, sahi hai.
- **clean / run 2 (none)**: Haan bhaiya. Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | 11:30 kar do. | Gaadi mein sirf 80 carton hain. | Haan, sahi hai.
- **clean / run 3 (none, barge-in)**: हां भैया, रमेश बोल रहा हूं। ट्रैफिक में फंसा हूं। 11:00 बजे तक पहुंचूंगा। | हां। 11:30 कर दो। | Gadi mein sirf 80 carton hain. | हां, सही है।
- **10 dB / run 1 (road)**: Haan bhaiya, Ramesh bol raha hoon. | Ramesh bol raha hoon. Traffic mein phansa hoon, 11:00 baje tak pahunchunga. | 11:30 kar do. | Gadi mein sirf 80 carton hain. | Haan, sahi hai.
- **10 dB / run 2 (dock)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | 11:30 kar do. | Aur gaadi mein sirf 80 carton hain. | Haan, sahi hai.
- **10 dB / run 3 (mixed, barge-in)**: 11:30 | Aur? Gaadi mein sirf 80 cartons hain. | Haan, sahi hai.

Reading the Vertex numbers (honest): p50 is lower than the AI Studio runs above (clean 1516 vs 2292 ms; 10 dB 987 vs 1993 ms) and task success is 6/6 (it was 1/3 at 10 dB before), with fewer tool calls per call (3.3-3.7 vs 5.7-6.7; the model no longer narrates or repeats silent writes). Caveats: 3 calls per level, one region, one afternoon; the 10 dB barge-in run did NOT clear the agent's speech ("none cleared": the caller's interruption was not taken as speech over the noise at default VAD sensitivity), which is a regression against the earlier 10 dB barge-in clear time of 226 ms and is the one number here that should be re-measured with more runs before anyone relies on barge-in at 10 dB. The server-side clock is unreliable under noise, as before.

### Vertex barge-in re-measure (follow-up)

The first Vertex batch had one 10 dB barge-in run (3 runs per level) in which the interruption was never taken as speech. Re-measured with a dedicated series: the caller talks over the agent's greeting about 1.2 s in; time-to-clear = caller speech start to the server's `clear`. Same simulator, Vertex asia-south1, the current engine code.

| VAD start sensitivity | level | runs | cleared | clear times (ms) |
|---|---|---|---|---|
| default (shipped) | clean | 3 | 3/3 | 329, 335, 919 |
| default (shipped) | 10 dB | 5 | 4/5 | none (road), 414 (dock), 477, 495 (mixed), 526 (road) |
| high | clean | 2 | 2/2 | 309, 310 |
| high | 10 dB | 6 | 6/6 | 935, 364, 510, 429, 450, 516 (road, dock, mixed, mixed, road, road) |

Cause analysis: the greeting has no tool call, so non-blocking tool scheduling cannot be involved, and the end-of-call watchdog only starts after `end_call`; neither can touch a barge-in during the greeting. The clean-line clear time (about 330 ms) is the same in every run, and the 10 dB misses and slow clears happen on road noise, i.e. the server's voice-activity detection hesitating on noisy interruptions. The old 226 ms figure was one run on the AI Studio endpoint; on Vertex asia-south1 the 10 dB clear is about 360 to 530 ms with an occasional miss (1 in 5 at default sensitivity). Not restored to 226 ms, and I could not find a code-side cause. `VAD_START_SENSITIVITY=high` cleared 6/6 at 10 dB in this small sample, at the price of about one extra (spurious) `clear` per noisy call in both settings; default is kept pending a larger sample (n is small: do not read more into it).

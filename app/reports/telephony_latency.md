# Telephony latency under noisy dock/road conditions (simulated phone line)

Generated 2026-12-12 12:10. **30 calls** through the real `/twilio/stream` endpoint and real Gemini Live (`gemini-3.8-live`, Vertex AI asia-south1).

**What this is, and is not.** A *simulated phone line through the real Twilio Media Streams protocol path and real Gemini Live*, not a PSTN call. The simulator speaks Twilio's JSON protocol over a local WebSocket (20 ms mu-law 8 kHz frames sent in real time, `start`/`media`/`mark`/`stop` in, `media`/`mark`/`clear` out), so the server codec, resampling, Gemini Live, tool calls, DB writes and barge-in are all exercised for real. Not measured: carrier/PSTN transit, Twilio edge to our server, mobile-network jitter and packet loss, real handset microphones. On a live call, add roughly 100-300 ms of network and telephony transit each way (to be validated with a real Twilio/Exotel number).

## Method

- Caller: Gemini TTS (`gemini-3.8-flash-tts`, voice Charon) speaking the Harbor driver script in Hinglish: "Haan bhaiya, Ramesh bol raha hoon, traffic mein phasa hoon, 11 baje tak pahunchunga" -> "Haan, 11:30 kar do" -> "Aur gaadi mein sirf 80 carton hain" -> "Haan sahi hai". The caller waits for the agent to finish each turn.
- Noise: procedurally generated (numpy). Road: engine/tyre rumble, passing-vehicle swells, truck horns. Dock: 100 Hz machinery hum with harmonics, ~1 kHz forklift reverse beeps, metallic clangs. Runs cycle road, dock, mixed (road+dock) noise. SNR is speech (voiced RMS) to noise (long-term RMS) measured after the 300-3400 Hz phone band-limit; then mu-law. Noise runs for the whole call, including while the agent speaks.
- Latency = caller end of speech (last speech frame sent) -> first agent audio byte received on the Twilio socket (what the caller hears first). Pooled over all turns of the level's calls. `clean` has no added noise but still gets the phone band-limit and mu-law.
- Caller answers read-backs: when the agent's turn ends with a question or read-back ('de dun?', 'sahi?', 'confirm?'), the simulated caller says a short yes ('Haan, kar do' / 'Haan, theek hai', same TTS voice, same noise) before the next scripted line (after the last line only if the read-back names a quantity). Those extra turns are counted in the latency figures. Harbor reads back and waits for a spoken yes before any write, by design; an earlier version of the caller ignored those questions and failed tasks for that reason.
- The last run(s) of each level are barge-in runs (`--barge-runs`): the caller starts speaking about 1.2 s into the agent's greeting. Time-to-clear = caller speech start -> `clear` message sent by the server. 'Spurious clears' counts `clear` events beyond the intended barge-in (noise being taken for speech by Gemini's activity detection).
- Task success = after the call, PO-2041 is rescheduled to the 11:30 slot AND a short-shipment approval (80 of 100) exists. Data is reset before every call. The call is placed from a delegated Compass task (create_task row) naming PO-2041, as in the real flow.

## Results by noise level

| SNR | calls | turns | latency p50 (ms) | p90 (ms) | max (ms) | no-response turns | task success | reschedule | short-ship approval | tool calls/call | p50 / p90 excl. barge-in turn (ms) | barge-in cleared | clear p50 (ms) | clear times (ms) | spurious clears/call |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 10 | 91 | 1369 | 1822 | 2562 | 1 | 10/10 | 10/10 | 10/10 | 11.2 | 1369 / 1822 | 4/4 | 334 | 335, 351, 320, 332 | 0.1 |
| 15 dB | 10 | 95 | 1367 | 2347 | 13401 | 0 | 10/10 | 10/10 | 10/10 | 10.4 | 1367 / 2347 | 4/4 | 310 | 297, 296, 336, 323 | 0.2 |
| 10 dB | 10 | 90 | 1442 | 2176 | 23056 | 4 | 9/10 | 10/10 | 9/10 | 11.7 | 1442 / 2176 | 4/4 | 339 | 297, 1123, 381, 286 | 0.3 |

Server-side latency (the engine's own measure, last voiced caller frame -> first agent audio; noisy audio makes this clock unreliable): clean p50 129 ms, 15 dB p50 104 ms, 10 dB p50 58 ms.

## Run notes

- Run 2026-12-12 (second series), harness change: the scripted caller now answers the agent's read-backs. Harbor reads back and waits for a spoken yes before any write (by design, prompt unchanged), and the first n=10 series (kept below under History) used a caller that ignored those questions, which is why it showed 22/30 task success. In this series, when the agent's turn ends with a question or read-back, the caller says 'Haan, kar do' / 'Haan, theek hai' (same voice, same noise) before the next scripted line. Backend and engine code unchanged: Vertex AI asia-south1, `gemini-3.8-live`, VAD 700 ms, default start sensitivity. 30 calls, 10 per level, no barge-in runs.
- Task success (new caller): clean 10/10, 15 dB 10/10, 10 dB 9/10 (29/30), against 9/10, 6/10, 7/10 with the old caller. The one failure (10 dB run 9, mixed noise): the agent filed `flag_short_shipment` for 80 cartons twice, the first time with `confirmed=false` (refused: 'read back and get a yes first'), the second time without a read-back (refused by grounding: 'filed qty_actual 80 without reading it back first'). It read the quantity back only after the last scripted line, when the old caller rule no longer answered, so the call ended with no approval. That is a harness edge (no yes after the last line), now fixed: after the last line the caller answers a read-back that names a quantity. A 3-call check at 10 dB after that fix gave 3/3 success; it is not pooled into the table.
- Why the old 15 dB run 4 had `flag_short_shipment` called but no approval row: the tool logs were not recorded in that series, so its exact result is not on file. In this series every approval-less filing was a refusal by the write guard (`confirmed=false`, or grounding: the caller's latest words were not a clear yes, or the figure was filed without a read-back first), and 20 of 21 `flag_short_shipment` calls on clean and 15 dB created the approval (`approval_required`, `inward.short_shipment_tolerance`). The guard behaves as designed (a filing needs a read-back, then the caller's next turn must be a yes); no app bug found, no code change. The sim now records each call's tool args and results (`tool_log`) so this is visible next time.
- Latency in this series (reply = caller end of speech -> first agent audio, same as first-audio): p50/p90 clean 1369/1822 ms, 15 dB 1367/2347 ms, 10 dB 1442/2176 ms over 91, 95 and 90 turns (about 9 per call, because the confirm yes-turns are included). The p90 is stable but the tail is heavy: single turns of 10-23 s occurred at 15 dB (13.4 s, 11.2 s, 10.0 s) and 10 dB (23.1 s, 10.2 s; 23.9 s in the 3-call check) with noise on; these are model or tool stalls on long turns, not a measured SNR effect, and need their own investigation before anyone relies on worst-case latency. 'No-response turns' (1 clean, 0 at 15 dB, 4 at 10 dB) are mostly a yes the agent had nothing to say to (it was already waiting), not dropped replies. Tool calls per call rose to 10-12 (from 3.6) mostly because the simulated caller never says goodbye, so the agent's `end_call` is refused and retried several times, plus refused writes retried; the tool counts are not comparable with the earlier series.
- Barge-in columns (cleared, clear p50, clear times, spurious clears per call) are carried over from the first n=10 series earlier on 2026-12-12 (same engine and VAD config; 4 barge-in runs per level, 12/12 cleared, no 10 dB miss, one slow 10 dB clear of 1123 ms); this series had barge-in turned off. No change was made to `categorydesk/live.py`.

## Transcription: what Gemini heard vs what was said

| SNR | key numbers heard (11 / 30 / 80, of 3, avg) | text similarity to script (0-1, avg; low when Gemini transcribes Hindi in Devanagari) |
|---|---|---|
| clean | 3.0 | 0.62 |
| 15 dB | 3.0 | 0.52 |
| 10 dB | 3.0 | 0.6 |

Said (script): "Haan bhaiya, Ramesh bol raha hoon, traffic mein phasa hoon, 11 baje tak pahunchunga" / "Haan, kar do" / "Haan, theek hai" / "Haan, 11:30 kar do" / "Haan, theek hai" / "Haan, kar do" / "Aur gaadi mein sirf 80 carton hain" / "Haan, kar do" / "Haan sahi hai"

Heard by Gemini (input transcription as delivered by Live, per call):

- **clean / run 1 (none)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | Haan. Kar do. | Haan. Theek hai. | 11:30 kar do. | Theek hai. | हां। कर दो। | Gadi mein sirf 80 carton hain. | Haan, kar do. | Haan, sahi hai.
- **clean / run 2 (none)**: Haan bhaiya. Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | Haan. Kar do. | Haan. Theek hai. | 11:30 kar do. | Thik hai. | Gadi mein sirf 80 cartons hain. | Haan. Kar do. | Haan. Sahi hai.
- **clean / run 3 (none)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | Haan, kar do. | Haan. Theek hai. | Haan. 11:30 kar do. | Truck mein sirf 80 cartons hain. | Haan, kar do. | Theek hai. | Haan, sahi hai.
- **clean / run 4 (none)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | Haan, kar do. | 11:30 kar do. | Theek hai. | Haan, kar do. | Gaadi mein sirf 80 carton hain. | Haan. Kar do. | Theek hai. | Haan. Sahi hai.
- **clean / run 5 (none)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | Haan. Kar do. | Theek hai. | 11:30 kar do. | हां। ठीक है। | Haan, kar do. | Gaadi mein sirf 80 carton hain. | Haan, kar do. | हां। ठीक है। | हां। सही है।
- **clean / run 6 (none)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | Haan, kar do. | Thik hai. | 11:30 kar do. | Haan. Theek hai. | Haan, kar do. | Gaadi mein sirf 80 carton hain. | Haan. Kar do. | Haan. Theek hai. | Haan, sahi hai.
- **clean / run 7 (none)**: हां भैया, रमेश बोल रहा हूं। ट्रैफिक में फंसा हूं। 11:00 बजे तक पहुंचूंगा। | हां। कर दो। | हां। ठीक है। | 11:30 कर दो। | ठीक है। | हां, कर दो। | Gaadi mein sirf 80 cartons hain. | हां, कर दो। | हां। ठीक है। | हां। सही है।
- **clean / run 8 (none)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | Haan, kar do. | Haan, theek hai. | 11:30 kar do. | ठीक है। | Haan, kar do. | Gaadi mein sirf 80 cartons hain. | Haan, kar do. | Haan, sahi hai.
- **clean / run 9 (none)**: हां भैया, रमेश बोल रहा हूं। ट्रैफिक में फंसा हूं। 11:00 बजे तक पहुंचूंगा। | हां। कर दो। | हां। ठीक है। | 11:30 कर दो। | ठीक है। | हां, कर दो। | Aur gaadi mein sirf 80 carton hain. | Haan, kar do. | Haan. Sahi hai.
- **clean / run 10 (none)**: Haan bhaiya. Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | हां। कर दो। | ठीक है। | 11:30 कर दो। | हां, ठीक है। | Haan, kar do. | Gaadi mein sirf 80 carton hain. | हां। कर दो। | हां। सही है।
- **15 dB / run 1 (road)**: Haan bhaiya, Ramesh bol raha hoon. | 11:00 baje tak pahunchunga. | कर दो। | Haan, theek hai. | 11:30 कर दो। | ठीक है। | कर दो। | Gaadi mein sirf 80 cartons hain. | Haan, kar do. | Haan, sahi hai.
- **15 dB / run 2 (dock)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | Haan, kar do. | Haan, theek hai. | 11:30 kar do. | Haan, theek hai. | Haan, kar do. | Gaadi mein sirf 80 carton hain. | Haan, kar do. | Thik hai. | Haan, sahi hai.
- **15 dB / run 3 (mixed)**: Haan bhaiya. Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | Haan. Kar do. | हां। ठीक है। | 11:30 kar do. | Haan, theek hai. | Kar do. | Gadi mein sirf 80 cartons hain. | Haan. Kar do. | ठीक है। | Haan, sahi hai.
- **15 dB / run 4 (road)**: Haan bhaiya, Ramesh bol raha hoon. | Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | Haan, kar do. | Haan, theek hai. | 11:30 kar do. | ठीक है। | Haan. Kar do. | Gaadi mein sirf 80 cartons hain. | Haan, kar do. | Haan, theek hai. | Sahi hai.
- **15 dB / run 5 (dock)**: हां भैया, रमेश बोल रहा हूं। ट्रैफिक में फंसा हूं। 11:00 बजे तक पहुंचूंगा। | हां। कर दो। | हां, ठीक है। | 11:30 कर दो। | ठीक है। | हां, कर दो। | और? गाड़ी में सिर्फ 80 कार्टन हैं। | हां। कर दो। | हां, सही है।
- **15 dB / run 6 (mixed)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | Kar do. | Haan. Theek hai. | 11:30 kar do. | Haan, theek hai. | Kar do. | Gaadi mein sirf 80 cartons hain. | Haan, kar do. | Sahi hai.
- **15 dB / run 7 (road)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | Haan, kar do. | Haan, theek hai. | Haan. 11:30 kar do. | Thik hai. | Haan, kar do. | Gadi mein sirf 80 carton hain. | Haan, kar do. | Haan, sahi hai.
- **15 dB / run 8 (dock)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | Kar do. | Haan. Theek hai. | 11:30 kar do. | Haan, theek hai. | Haan, kar do. | Gadi mein sirf 80 carton hain. | Haan, kar do. | Theek hai. | Haan, sahi hai.
- **15 dB / run 9 (mixed)**: हां भैया, रमेश बोल रहा हूं। ट्रैफिक में फंसा हूं। 11:00 बजे तक पहुंचूंगा। | Haan, kar do. | हां, ठीक है। | 11:30 कर दो। | हां, ठीक है। | हां, कर दो। | Aur gaadi mein sirf 80 carton hain. | हां। कर दो। | हां, ठीक है। | हां, सही है।
- **15 dB / run 10 (road)**: हां, भैया। रमेश बोल रहा हूँ। ट्रैफिक में फंसा हूँ। 11:00 बजे तक पहुँचूँगा। | हां। कर दो। | ठीक है। | 11:30 कर दो। | हां, ठीक है। | हां, कर दो। | Gaadi mein sirf 80 carton hain. | Kar do. | हां, सही है।
- **10 dB / run 1 (road)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | Haan, 2 baje ka slot de do. | Thik hai. | 11:30 kar do. | Thik hai. | Gadi mein sirf 80 cartons hain. | Haan, kar do. | Sahi hai.
- **10 dB / run 2 (dock)**: Haan bhaiya. Ramesh bol raha hoon. | 11:00 baje tak pahunchunga. | Kar do. | 11:30 kar do. | Haan, theek hai. | Kar do. | Gadi mein sirf 80 carton hain. | Haan, kar do. | Theek hai. | Haan, sahi hai.
- **10 dB / run 3 (mixed)**: Haan bhaiya, Ramesh bol raha hoon. | 11:00 baje tak pahunchunga. | Haan, kar do. | Thik hai. | 11:30 kar do. | ठीक है। | Aur gaadi mein sirf 80 cartons hain. | Haan, kar do. | Haan. Theek hai. | Haan, sahi hai.
- **10 dB / run 4 (road)**: Haan bhaiya, Ramesh bol raha hoon. | 11:00 baje tak pahunchunga. | Haan, kar do. | 11:30 kar do. | ठीक है। | Haan, kar do. | Aur? Gaadi mein sirf 80 cartons hain. | Kar do. | Haan, sahi hai.
- **10 dB / run 5 (dock)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon, 11:00 baje tak pahunchunga. | Haan, kar do. | Haan. Thik hai. | 11:30 kar do. | Gadi mein sirf 80 carton hain. | Haan. Kar do. | Thik hai. | Sahi hai.
- **10 dB / run 6 (mixed)**: Haan bhaiya. Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | Kar do. | Theek hai. | 11:30 kar do. | Haan. Theek hai. | Aur gaadi mein sirf 80 carton hain. | Kar do. | Haan. Sahi hai.
- **10 dB / run 7 (road)**: Haan bhaiya. Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | Haan, kar do. | Thik hai. | 11:30 kar do. | ठीक है। | ठीक है। | Gaadi mein sirf 80 carton hain. | Haan, kar do. | ठीक है। | Sahi hai.
- **10 dB / run 8 (dock)**: Haan bhaiya, Ramesh bol raha hoon. | 11:00 baje tak pahunchunga. | Haan. Kar do. | Haan. | 11:30 kar do. | Theek hai. | Kar do. | Truck mein sirf 80 carton hain. | Haan, kar do. | Sahi hai.
- **10 dB / run 9 (mixed)**: हां, भैया। रमेश। बोल रहा हूं। | 11:00 बजे तक पहुंचूंगा। | ठीक है। | 11:30 कर दो। | हां। ठीक है। | हां, कर दो। | Aur gaadi mein sirf 80 cartons hain. | हां, सही है।
- **10 dB / run 10 (road)**: Ramesh bol raha hoon. | 11:00 baje tak pahunch jaunga. | Kar do. | ठीक है। | 11:30 kar do. | हां, ठीक है। | Kar do. | Aur gaadi mein sirf 80 cartons hain. | Haan, sahi hai.

## Per call

| SNR | run | noise | barge-in | per-turn latency ms (turn 1..4) | tools per turn | tools called | success | clears | greeting at (ms) | call s |
|---|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | none |  | 1613 / 1802 / 1224 / 1026 / 2562 / 1860 / - / 1983 / 1279 | 0 / 1 / 0 / 0 / 2 / 1 / 0 / 3 / 3 | reschedule_slot, log_promise, update_dispatch, notify_warehouse, end_call, flag_short_shipment, notify_warehouse, log_promise, log_promise, end_call | yes | 0 | 2303 | 152.1 |
| clean | 2 | none |  | 1553 / 1688 / 1448 / 1249 / 1164 / 1108 / 1777 / 1141 | 0 / 1 / 4 / 0 / 3 / 0 / 1 / 3 | reschedule_slot, notify_warehouse, log_promise, log_promise, end_call, log_promise, log_promise, end_call, flag_short_shipment, log_promise, log_promise, end_call | yes | 0 | 1821 | 124.2 |
| clean | 3 | none |  | 1484 / 1919 / 1824 / 1020 / 1031 / 1708 / 1163 / 1189 | 0 / 1 / 1 / 1 / 0 / 3 / 0 / 2 | reschedule_slot, notify_warehouse, log_promise, flag_short_shipment, notify_warehouse, end_call, log_promise, end_call | yes | 0 | 1638 | 129.3 |
| clean | 4 | none |  | 1584 / 1233 / 1514 / 1174 / 1207 / 1050 / 1669 / 1249 / 1101 | 0 / 0 / 1 / 0 / 0 / 0 / 2 / 1 / 0 | reschedule_slot, flag_short_shipment, notify_warehouse, log_promise | yes | 0 | 1764 | 140.5 |
| clean | 5 | none |  | 1524 / 2099 / 1678 / 1482 / 1234 / 1168 / 993 / 1896 / 1185 / 1712 | 0 / 1 / 1 / 1 / 0 / 0 / 0 / 1 / 1 / 2 | reschedule_slot, reschedule_slot, reschedule_slot, flag_short_shipment, log_promise, notify_warehouse, end_call | yes | 0 | 1980 | 111.9 |
| clean | 6 | none |  | 1512 / 1761 / 1697 / 1063 / 1693 / 1152 / 1147 / 1695 / 1173 / 1152 | 0 / 1 / 1 / 1 / 1 / 3 / 0 / 1 / 4 / 7 | reschedule_slot, reschedule_slot, reschedule_slot, notify_warehouse, log_promise, log_promise, end_call, flag_short_shipment, log_promise, log_promise, end_call, end_call, log_promise, log_promise, end_call, end_call, end_call, end_call, end_call, end_call | yes | 1 | 1667 | 182.2 |
| clean | 7 | none |  | 931 / 1663 / 1218 / 1016 / 1735 / 1551 / 1097 / 1761 / 1223 / 1462 | 0 / 1 / 0 / 0 / 4 / 3 / 0 / 1 / 1 / 4 | reschedule_slot, notify_warehouse, log_promise, log_promise, end_call, log_promise, log_promise, end_call, flag_short_shipment, end_call, log_promise, log_promise, end_call, end_call | yes | 0 | 1761 | 152.1 |
| clean | 8 | none |  | 1822 / 1244 / 1704 / 1016 / 1760 / 1163 / 1084 / 1824 / 1200 | 0 / 0 / 1 / 0 / 4 / 3 / 0 / 1 / 0 | reschedule_slot, notify_warehouse, log_promise, log_promise, end_call, log_promise, log_promise, end_call, flag_short_shipment | yes | 0 | 2035 | 137.3 |
| clean | 9 | none |  | 1664 / 1695 / 1741 / 1037 / 1166 / 1216 / 1052 / 1761 / 1231 | 0 / 1 / 4 / 0 / 4 / 3 / 3 / 1 / 3 | reschedule_slot, notify_warehouse, log_promise, log_promise, end_call, log_promise, log_promise, end_call, end_call, end_call, end_call, log_promise, log_promise, log_promise, end_call, flag_short_shipment, log_promise, log_promise, end_call | yes | 0 | 1826 | 175.7 |
| clean | 10 | none |  | 1668 / 1180 / 1727 / 1530 / 2473 / 1380 / 1074 / 1358 / 1118 | 0 / 0 / 1 / 1 / 4 / 1 / 1 / 1 / 0 | reschedule_slot, reschedule_slot, reschedule_slot, notify_warehouse, log_promise, log_promise, end_call, flag_short_shipment, flag_short_shipment | yes | 0 | 3154 | 148.8 |
| 15 dB | 1 | road |  | 941 / 952 / 1926 / 1622 / 1634 / 982 / 1014 / 2214 / 1325 | 0 / 0 / 1 / 1 / 1 / 0 / 0 / 3 / 1 | reschedule_slot, reschedule_slot, reschedule_slot, flag_short_shipment, notify_warehouse, log_promise, end_call | yes | 1 | 2550 | 117.9 |
| 15 dB | 2 | dock |  | 1011 / 1638 / 1367 / 1015 / 1045 / 1330 / 1046 / 1870 / 13401 / 1217 | 1 / 1 / 0 / 0 / 0 / 0 / 0 / 1 / 4 / 3 | reschedule_slot, reschedule_slot, flag_short_shipment, notify_warehouse, log_promise, log_promise, end_call, log_promise, log_promise, end_call | yes | 0 | 2049 | 138.8 |
| 15 dB | 3 | mixed |  | 1501 / 5318 / 2185 / 1062 / 1210 / 2301 / 1076 / 1591 / 1119 / 1261 | 0 / 1 / 3 / 0 / 0 / 2 / 0 / 1 / 3 / 0 | reschedule_slot, notify_warehouse, log_promise, end_call, log_promise, end_call, flag_short_shipment, log_promise, log_promise, end_call | yes | 0 | 1902 | 132.0 |
| 15 dB | 4 | road |  | 941 / 1601 / 1062 / 915 / 1313 / 5613 / 1148 / 1777 / 1695 / 1314 | 0 / 1 / 0 / 0 / 0 / 4 / 0 / 1 / 4 / 3 | reschedule_slot, notify_warehouse, log_promise, log_promise, end_call, flag_short_shipment, notify_warehouse, log_promise, log_promise, end_call, log_promise, log_promise, end_call | yes | 1 | 2396 | 143.5 |
| 15 dB | 5 | dock |  | 1017 / 1691 / 1690 / 973 / 1205 / 1245 / 1156 / 1522 / 1094 | 0 / 1 / 1 / 0 / 6 / 0 / 0 / 1 / 0 | reschedule_slot, notify_warehouse, log_promise, log_promise, end_call, log_promise, log_promise, end_call, flag_short_shipment | yes | 0 | 2029 | 134.9 |
| 15 dB | 6 | mixed |  | 1476 / 1613 / 1834 / 1043 / 1130 / 11158 / 984 / 5963 / 1450 | 0 / 1 / 4 / 0 / 3 / 3 / 0 / 1 / 1 | reschedule_slot, notify_warehouse, log_promise, log_promise, end_call, log_promise, log_promise, end_call, log_promise, log_promise, end_call, flag_short_shipment, notify_warehouse | yes | 1 | 1830 | 166.4 |
| 15 dB | 7 | road |  | 1603 / 1720 / 1078 / 993 / 916 / 2874 / 1142 / 1620 / 1793 | 0 / 1 / 0 / 0 / 0 / 3 / 0 / 1 / 4 | reschedule_slot, update_dispatch, notify_warehouse, log_promise, flag_short_shipment, notify_warehouse, log_promise, log_promise, end_call | yes | 0 | 1943 | 122.2 |
| 15 dB | 8 | dock |  | 1525 / 1137 / 1645 / 1459 / 1345 / 1192 / 1058 / 1851 / 1662 / 1341 | 0 / 1 / 1 / 1 / 0 / 0 / 0 / 1 / 4 / 3 | reschedule_slot, reschedule_slot, reschedule_slot, flag_short_shipment, notify_warehouse, log_promise, log_promise, end_call, log_promise, log_promise, end_call | yes | 0 | 1652 | 131.6 |
| 15 dB | 9 | mixed |  | 1637 / 10037 / 1893 / 1607 / 1550 / 2680 / 1507 / 2711 / 1051 / 1258 | 0 / 0 / 1 / 1 / 1 / 1 / 0 / 1 / 3 / 3 | reschedule_slot, reschedule_slot, reschedule_slot, notify_warehouse, flag_short_shipment, log_promise, log_promise, end_call, log_promise, log_promise, end_call | yes | 0 | 1948 | 150.4 |
| 15 dB | 10 | road |  | 1592 / 980 / 1582 / 1012 / 1781 / 1094 / 1024 / 2377 / 1145 | 0 / 0 / 1 / 0 / 4 / 0 / 0 / 5 / 1 | reschedule_slot, notify_warehouse, log_promise, log_promise, end_call, flag_short_shipment, notify_warehouse, log_promise, log_promise, end_call, end_call | yes | 0 | 1892 | 161.4 |
| 10 dB | 1 | road |  | 968 / 944 / 1589 / 1620 / 1487 / 1155 / 1638 / 1063 | 0 / 0 / 1 / 1 / 3 / 0 / 1 / 3 | reschedule_slot, reschedule_slot, notify_warehouse, log_promise, end_call, flag_short_shipment, log_promise, log_promise, end_call | yes | 0 | 1943 | 112.3 |
| 10 dB | 2 | dock |  | 984 / 1008 / 1481 / 2525 / 1765 / 1043 / 1501 / 2434 / 1322 | 0 / 0 / 1 / 4 / 5 / 0 / 1 / 5 / 4 | reschedule_slot, notify_warehouse, log_promise, log_promise, end_call, log_promise, log_promise, log_promise, log_promise, end_call, flag_short_shipment, log_promise, log_promise, end_call, end_call, end_call, end_call, end_call, end_call, end_call, end_call, end_call | yes | 1 | 2059 | 187.9 |
| 10 dB | 3 | mixed |  | 915 / 1542 / 1064 / 988 / 5498 / - / 1046 / 1717 / 1119 / 1001 | 0 / 1 / 0 / 0 / 3 / 0 / 0 / 1 / 3 / 6 | reschedule_slot, notify_warehouse, log_promise, end_call, flag_short_shipment, log_promise, log_promise, end_call, log_promise, log_promise, end_call, end_call, end_call, end_call, end_call, end_call | yes | 1 | 1651 | 159.5 |
| 10 dB | 4 | road |  | 858 / 10206 / - / 937 / 2029 / 992 / 1111 / 1836 / 51 / 2124 | 0 / 1 / 0 / 0 / 4 / 1 / 1 / 2 / 1 / 4 | reschedule_slot, notify_warehouse, log_promise, log_promise, end_call, end_call, flag_short_shipment, flag_short_shipment, notify_warehouse, end_call, log_promise, log_promise, end_call, log_promise | yes | 1 | 1839 | 188.8 |
| 10 dB | 5 | dock |  | 1619 / 1649 / 1519 / 985 / - / 1610 / 1105 / 1670 / 1819 / 1705 | 0 / 1 / 1 / 1 / 0 / 0 / 1 / 1 / 2 / 1 | reschedule_slot, reschedule_slot, reschedule_slot, flag_short_shipment, flag_short_shipment, log_promise, end_call, end_call | yes | 0 | 1960 | 154.9 |
| 10 dB | 6 | mixed |  | 1191 / 1670 / 1004 / 935 / 1105 / 1001 / 1494 / 1525 | 0 / 1 / 0 / 0 / 0 / 0 / 1 / 0 | reschedule_slot, flag_short_shipment | yes | 0 | 1775 | 107.3 |
| 10 dB | 7 | road |  | 1547 / 1585 / 1645 / 989 / 2871 / 1318 / 1544 / 2227 / 1077 / 1227 | 0 / 1 / 1 / 0 / 1 / 1 / 0 / 2 / 9 / 5 | reschedule_slot, reschedule_slot, reschedule_slot, notify_warehouse, flag_short_shipment, notify_warehouse, log_promise, log_promise, end_call, log_promise, log_promise, end_call, log_promise, log_promise, end_call, log_promise, log_promise, end_call, log_promise, log_promise | yes | 0 | 1695 | 150.8 |
| 10 dB | 8 | dock |  | 1348 / 6435 / 1114 / 982 / 1480 / 1007 / 1530 / 1508 / 1080 | 0 / 1 / 0 / 0 / 0 / 0 / 1 / 2 / 1 | reschedule_slot, flag_short_shipment, flag_short_shipment, notify_warehouse, log_promise | yes | 2 | 2202 | 127.0 |
| 10 dB | 9 | mixed |  | 931 / - / 1775 / 23056 / 1522 / 1403 / 1622 / 1357 | 0 / 0 / 1 / 1 / 1 / 1 / 1 / 1 | reschedule_slot, reschedule_slot, reschedule_slot, update_dispatch, flag_short_shipment, flag_short_shipment | NO | 1 | 2193 | 154.3 |
| 10 dB | 10 | road |  | 750 / 1518 / 1531 / 1023 / 1319 / 1146 / 1067 / 3544 | 0 / 1 / 4 / 0 / 6 / 3 / 0 / 1 | reschedule_slot, notify_warehouse, log_promise, log_promise, end_call, log_promise, log_promise, end_call, log_promise, log_promise, end_call, log_promise, log_promise, end_call, flag_short_shipment | yes | 1 | 2403 | 136.5 |

## Failed calls

- 10 dB run 9 (mixed): reschedule to 11:30 ok, short-shipment approval MISSING; tools called: reschedule_slot, reschedule_slot, reschedule_slot, update_dispatch, flag_short_shipment, flag_short_shipment.

## Reading the numbers

- Turn latency includes Gemini Live model time plus any tool round-trip on that turn (turns 2-4 each make write/read tool calls), so tool-heavy turns are slower than the plain turn 1.
- Sample: 10+ calls per level, 4 turns each. Still one region, one session and one synthetic caller voice: p90 over ~40 turns is indicative, not a service-level number.
- To reproduce: `cd app && uv run python scripts/phone_sim_report.py`. Caller audio is cached in `app/sim_audio/`. A real Twilio/Exotel validation run is the remaining step (point a number's voice URL at `POST /twilio/voice`).

---

## History: first n=10 series, 2026-12-12 (scripted caller that ignored read-backs; includes the n=3 history), kept as recorded

## Telephony latency under noisy dock/road conditions (simulated phone line)

Generated 2026-12-12 08:20. **30 calls** through the real `/twilio/stream` endpoint and real Gemini Live (`gemini-3.8-live`, Vertex AI asia-south1).

**What this is, and is not.** A *simulated phone line through the real Twilio Media Streams protocol path and real Gemini Live*, not a PSTN call. The simulator speaks Twilio's JSON protocol over a local WebSocket (20 ms mu-law 8 kHz frames sent in real time, `start`/`media`/`mark`/`stop` in, `media`/`mark`/`clear` out), so the server codec, resampling, Gemini Live, tool calls, DB writes and barge-in are all exercised for real. Not measured: carrier/PSTN transit, Twilio edge to our server, mobile-network jitter and packet loss, real handset microphones. On a live call, add roughly 100-300 ms of network and telephony transit each way (to be validated with a real Twilio/Exotel number).

### Method

- Caller: Gemini TTS (`gemini-3.8-flash-tts`, voice Charon) speaking the Harbor driver script in Hinglish: "Haan bhaiya, Ramesh bol raha hoon, traffic mein phasa hoon, 11 baje tak pahunchunga" -> "Haan, 11:30 kar do" -> "Aur gaadi mein sirf 80 carton hain" -> "Haan sahi hai". The caller waits for the agent to finish each turn.
- Noise: procedurally generated (numpy). Road: engine/tyre rumble, passing-vehicle swells, truck horns. Dock: 100 Hz machinery hum with harmonics, ~1 kHz forklift reverse beeps, metallic clangs. Runs cycle road, dock, mixed (road+dock) noise. SNR is speech (voiced RMS) to noise (long-term RMS) measured after the 300-3400 Hz phone band-limit; then mu-law. Noise runs for the whole call, including while the agent speaks.
- Latency = caller end of speech (last speech frame sent) -> first agent audio byte received on the Twilio socket (what the caller hears first). Pooled over all turns of the level's calls. `clean` has no added noise but still gets the phone band-limit and mu-law.
- The last run(s) of each level are barge-in runs (`--barge-runs`): the caller starts speaking about 1.2 s into the agent's greeting. Time-to-clear = caller speech start -> `clear` message sent by the server. 'Spurious clears' counts `clear` events beyond the intended barge-in (noise being taken for speech by Gemini's activity detection).
- Task success = after the call, PO-2041 is rescheduled to the 11:30 slot AND a short-shipment approval (80 of 100) exists. Data is reset before every call. The call is placed from a delegated Compass task (create_task row) naming PO-2041, as in the real flow.

### Results by noise level

| SNR | calls | turns | latency p50 (ms) | p90 (ms) | max (ms) | no-response turns | task success | reschedule | short-ship approval | tool calls/call | p50 / p90 excl. barge-in turn (ms) | barge-in cleared | clear p50 (ms) | clear times (ms) | spurious clears/call |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 10 | 40 | 1326 | 1898 | 2351 | 0 | 9/10 | 9/10 | 10/10 | 3.6 | 1138 / 1906 | 4/4 | 334 | 335, 351, 320, 332 | 0.1 |
| 15 dB | 10 | 40 | 1231 | 1910 | 2920 | 0 | 6/10 | 7/10 | 9/10 | 3.5 | 1231 / 2026 | 4/4 | 310 | 297, 296, 336, 323 | 0.2 |
| 10 dB | 10 | 40 | 1332 | 2005 | 4212 | 0 | 7/10 | 7/10 | 10/10 | 3.7 | 1384 / 2102 | 4/4 | 339 | 297, 1123, 381, 286 | 0.3 |

Server-side latency (the engine's own measure, last voiced caller frame -> first agent audio; noisy audio makes this clock unreliable): clean p50 145 ms, 15 dB p50 104 ms, 10 dB p50 6 ms.

### Run notes

- Run 2026-12-12, same simulator and engine code as the 2026-12-11 Vertex runs, no code or VAD config change (VAD_SILENCE_MS 700, start sensitivity default). 30 calls: 10 per level, of which the last 4 per level are barge-in runs (12 barge-in attempts in total); noise cycles road, dock, mixed. Backend: Vertex AI asia-south1, ADC, `gemini-3.8-live`. One earlier 10 dB attempt hung when the laptop slept; it was killed and the whole 10 dB level re-run from scratch (not counted).
- 'Reply latency' is the only reply timing the harness records: caller end of speech -> first agent audio byte, so reply p50/p90 and first-audio p50/p90 are the same number. The 'excl. barge-in turn' column drops the turn where the caller talked over the greeting.
- Barge-in: 12/12 cleared (clean 4/4, 15 dB 4/4, 10 dB 4/4). The 10 dB miss from the earlier n=3 run and the 4/5 follow-up did NOT recur, so there is no evidence for a config change and `categorydesk/live.py` was left alone. One 10 dB clear was slow (1123 ms, road noise; the other three were 286-381 ms), consistent with the earlier note that noisy interruptions are occasionally detected late. Clear-time p50 is 310-339 ms at every level, so the stop time is dominated by Gemini's start-of-speech detection, not by noise.
- Task success is the weak number: clean 9/10, 15 dB 6/10, 10 dB 7/10 (22/30). Cause, from the transcripts: in 7 of the 8 failures the PO was never rescheduled and in 1 (15 dB run 4) the short-shipment approval row is missing although `flag_short_shipment` was called. Gemini heard '11:30 kar do' correctly in every failed call, so this is not a noise/ASR problem. The pattern is the agent asking a confirmation question ('11:30 wala slot de dun?', 'slot lock kar du, sahi?') and the scripted caller not answering it (the script moves straight to the next line), after which the agent never calls `reschedule_slot`. It also happens on the clean line (1/10) and does not rise monotonically with noise (15 dB is worse than 10 dB), so with n=10 the SNR effect is not separable from agent confirmation behaviour. A real caller would answer the confirmation question; treat this as a caller-script/agent-prompt interaction to fix (have the agent act on an explicit 'kar do'), not as a measured noise penalty. Not changed here.
- Spurious clears per call: clean 0.1, 15 dB 0.2, 10 dB 0.3.

### Transcription: what Gemini heard vs what was said

| SNR | key numbers heard (11 / 30 / 80, of 3, avg) | text similarity to script (0-1, avg; low when Gemini transcribes Hindi in Devanagari) |
|---|---|---|
| clean | 3.0 | 0.75 |
| 15 dB | 3.0 | 0.81 |
| 10 dB | 2.8 | 0.65 |

Said (script): "Haan bhaiya, Ramesh bol raha hoon, traffic mein phasa hoon, 11 baje tak pahunchunga" / "Haan, 11:30 kar do" / "Aur gaadi mein sirf 80 carton hain" / "Haan sahi hai"

Heard by Gemini (input transcription as delivered by Live, per call):

- **clean / run 1 (none)**: Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | Haan. 11:30 kar do. | Har gaadi mein sirf 80 carton hain. | Haan, sahi hai.
- **clean / run 2 (none)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | 11:30 kar do. | Gadi mein sirf 80 carton hain. | Haan, sahi hai.
- **clean / run 3 (none)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | 11:30 kar do. | Har gaadi mein sirf 80 carton hain. | Haan, sahi hai.
- **clean / run 4 (none)**: हां भैया, रमेश बोल रहा हूँ। ट्रैफिक में फंसा हूं। 11:00 बजे तक पहुंचूंगा। | 11:30 कर दो। | Aur gaadi mein sirf 80 carton hain. | हां। सही है।
- **clean / run 5 (none)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | Haan. 11:30 kar do. | Gadi mein sirf 80 cartons hain. | Haan, sahi hai.
- **clean / run 6 (none)**: Haan, bhaiya. Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | 11:30 kar do. | Gaadi mein sirf 80 cartons hain. | Haan, sahi hai.
- **clean / run 7 (none, barge-in)**: हां भैया, रमेश बोल रहा हूं। ट्रैफिक में फंसा हूं। 11:00 बजे तक पहुंचूंगा। | 11:30 कर दो। | Aur gaadi mein sirf 80 carton hain. | हां। सही है।
- **clean / run 8 (none, barge-in)**: Haan bhaiya. Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | Haan. | 11:30 kar do. | Gadi mein sirf 80 carton hain. | Haan, sahi hai.
- **clean / run 9 (none, barge-in)**: हां भैया, रमेश बोल रहा हूं। ट्रैफिक में फंसा हूं। 11:00 बजे तक पहुंचूंगा। | हां। 11:30 कर दो। | हर गाड़ी में सिर्फ 80 कार्टन हैं। | हां, सही है।
- **clean / run 10 (none, barge-in)**: हां भैया, रमेश बोल रहा हूं। ट्रैफिक में फंसा हूं। 11:00 बजे तक पहुंचूंगा। | 11:30 कर दो। | Aur gaadi mein sirf 80 kaatna hai. | हां। सही है।
- **15 dB / run 1 (road)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | 11:30 kar do. | Aur gaadi mein sirf 80 carton hain. | Haan, sahi hai.
- **15 dB / run 2 (dock)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | 11:30 kar do. | Aur gaadi mein sirf 80 carton hain. | Haan, sahi hai.
- **15 dB / run 3 (mixed)**: Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | 11:30 kar do. | Aur gaadi mein sirf 80 carton hain. | Haan, sahi hai.
- **15 dB / run 4 (road)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | 11:30 kar do. | Gadi mein sirf 80 carton hain. | Haan, sahi hai.
- **15 dB / run 5 (dock)**: Haan bhaiya. Ramesh bol raha hoon. | 11:00 baje tak pahunchunga. | Haan. 11:30 kar do. | Aur gaadi mein sirf 80 carton hain. | Haan, sahi hai.
- **15 dB / run 6 (mixed)**: Haan bhaiya. Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | 11:30 kar do. | Gaadi mein sirf 80 carton hain. | Haan. Sahi hai.
- **15 dB / run 7 (road, barge-in)**: हां भैया, रमेश बोल रहा हूं। | 100 cartons ke saath 11:00 baje tak pahunchunga. | 11:30 कर दो। | Aur gaadi mein sirf 80 carton hain. | Haan, sahi hai.
- **15 dB / run 8 (dock, barge-in)**: हां भैया, रमेश बोल रहा हूं। ट्रैफिक में फंसा हूं। 11:00 बजे तक पहुंचूंगा। | 11:30 कर दो। | और गाड़ी में सिर्फ 80 कार्टन है। | हां, सही है।
- **15 dB / run 9 (mixed, barge-in)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | 11:30 kar do. | Aur gaadi mein sirf 80 carton hai. | Haan. Sahi hai.
- **15 dB / run 10 (road, barge-in)**: हां भैया, रमेश बोल रहा हूं। ट्रैफिक में फंसा हूं। 11:00 बजे तक पहुंचूंगा। | 11:30 कर दो। | Aur gaadi mein sirf 80 carton hai. | हां, सही है।
- **10 dB / run 1 (road)**: Ramesh bol raha hoon. | 11:00 baje tak pahunchunga. | 11:30 kar do. | और गाड़ी में सिर्फ 80 कार्टन है। | Haan, sahi hai.
- **10 dB / run 2 (dock)**: Haan bhaiya, Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | 11:30 kar do. | Gadi mein sirf 80 cartons hain. | Haan. Sahi hai.
- **10 dB / run 3 (mixed)**: Bhaiya, Ramesh bol raha hoon. | 11:00 baje tak pahunchunga. | 11:30 kar do. | Aur gaadi mein sirf 80 carton hain. | Haan, sahi hai.
- **10 dB / run 4 (road)**: हां भैया, रमेश बोल रहा हूं। ट्रैफिक में फंसा हूं। 11:00 बजे तक पहुंचूंगा। | 11:30 कर दो। | और गाड़ी में सिर्फ 80 काटन है। | हां, सही है।
- **10 dB / run 5 (dock)**: Haan bhaiya. Ramesh bol raha hoon. | 11:00 बजे तक पहुंचूंगा। | हां। 11:30 कर दो। | और गाड़ी में सिर्फ 80 कार्टन हैं। | हां, सही है।
- **10 dB / run 6 (mixed)**: हां भैया, रमेश बोल रहा हूं। प्लास्टिक में फंस रहा हूं। 12:00 बजे तक पहुंचूंगा। | 11:30 फिक्स कर दो। | Aur gaadi mein sirf 80 cartons hain. | Sahi hai.
- **10 dB / run 7 (road, barge-in)**: हां, भैया। रमेश बोल रहा हूं। ट्रैफिक में फंसा हूं। 11:00 बजे तक पहुंच जाऊंगा। | 11:30 कर दो। | और गाड़ी में फिर 80 का टन है। | हां, सही है।
- **10 dB / run 8 (dock, barge-in)**: Ramesh bol raha hoon. Traffic mein phansa hoon. 11:00 baje tak pahunchunga. | 11:30 kar do. | Gaadi mein sirf 80 carton hain. | Haan, sahi hai.
- **10 dB / run 9 (mixed, barge-in)**: Ramesh bol raha hoon. Traffic mein phansa hua hoon. 11:00 baje tak pahunchunga. | 11:30 kar do. | Aur gaadi mein sirf 80 carton hain. | Haan, sahi hai.
- **10 dB / run 10 (road, barge-in)**: Haan bhaiya, Ramesh bol raha hoon. | Please. | Aur gaadi mein sirf 80 carton hain. | Sahi hai.

### Per call

| SNR | run | noise | barge-in | per-turn latency ms (turn 1..4) | tools per turn | tools called | success | clears | greeting at (ms) | call s |
|---|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | none |  | 1567 / 1003 / 1033 / 2162 | 0 / 0 / 0 / 3 | flag_short_shipment, reschedule_slot, notify_warehouse | yes | 0 | 1946 | 79.2 |
| clean | 2 | none |  | 1548 / 997 / 1048 / 1984 | 0 / 0 / 0 / 1 | flag_short_shipment | NO | 0 | 1821 | 65.6 |
| clean | 3 | none |  | 1559 / 1010 / 1003 / 2351 | 0 / 0 / 2 / 2 | flag_short_shipment, flag_short_shipment, flag_short_shipment, reschedule_slot | yes | 0 | 1664 | 92.0 |
| clean | 4 | none |  | 913 / 1018 / 1155 / 1896 | 0 / 1 / 1 / 2 | reschedule_slot, reschedule_slot, reschedule_slot, flag_short_shipment | yes | 0 | 1962 | 72.7 |
| clean | 5 | none |  | 1655 / 1493 / 1039 / 1664 | 0 / 1 / 0 / 1 | reschedule_slot, flag_short_shipment | yes | 0 | 2040 | 67.6 |
| clean | 6 | none |  | 1523 / 1008 / 1120 / 1858 | 0 / 1 / 0 / 1 | reschedule_slot, flag_short_shipment | yes | 0 | 2379 | 75.1 |
| clean | 7 | none | yes | 1501 / 1008 / 978 / 1741 | 0 / 1 / 0 / 4 | reschedule_slot, reschedule_slot, flag_short_shipment, notify_warehouse, log_promise | yes | 1 | 2090 | 73.6 |
| clean | 8 | none | yes | 1538 / 995 / 940 / 1711 | 0 / 1 / 0 / 4 | reschedule_slot, flag_short_shipment, notify_warehouse, log_promise, log_promise | yes | 2 | 2693 | 65.9 |
| clean | 9 | none | yes | 1528 / 988 / 1049 / 1916 | 0 / 0 / 1 / 6 | flag_short_shipment, reschedule_slot, flag_short_shipment, notify_warehouse, log_promise, log_promise, end_call | yes | 1 | 2427 | 86.7 |
| clean | 10 | none | yes | 1703 / 1160 / 1010 / 1689 | 0 / 1 / 0 / 2 | reschedule_slot, reschedule_slot, flag_short_shipment | yes | 1 | 3035 | 70.4 |
| 15 dB | 1 | road |  | 853 / 1062 / 998 / 1801 | 0 / 0 / 0 / 3 | reschedule_slot, flag_short_shipment, notify_warehouse | yes | 0 | 2411 | 79.6 |
| 15 dB | 2 | dock |  | 1000 / 1079 / 1111 / 1674 | 0 / 0 / 0 / 1 | flag_short_shipment | NO | 0 | 1867 | 74.5 |
| 15 dB | 3 | mixed |  | 987 / 992 / 1112 / 2920 | 0 / 0 / 0 / 4 | reschedule_slot, flag_short_shipment, notify_warehouse, log_promise | yes | 0 | 1874 | 70.0 |
| 15 dB | 4 | road |  | 857 / 984 / 1294 / 2172 | 0 / 0 / 0 / 2 | reschedule_slot, flag_short_shipment | NO | 0 | 1709 | 66.1 |
| 15 dB | 5 | dock |  | 997 / 1483 / 1065 / 2278 | 1 / 1 / 1 / 5 | relationship_profile, reschedule_slot, flag_short_shipment, flag_short_shipment, notify_warehouse, log_promise, log_promise, end_call | yes | 1 | 1698 | 97.0 |
| 15 dB | 6 | mixed |  | 1542 / 1495 / 1461 / 1728 | 0 / 0 / 0 / 1 | flag_short_shipment | NO | 0 | 1803 | 92.0 |
| 15 dB | 7 | road | yes | 911 / 1175 / 1296 / 2215 | 0 / 0 / 0 / 2 | reschedule_slot, flag_short_shipment | yes | 2 | 1864 | 68.2 |
| 15 dB | 8 | dock | yes | 1037 / 987 / 1284 / 1750 | 0 / 1 / 0 / 6 | reschedule_slot, reschedule_slot, flag_short_shipment, notify_warehouse, log_promise, log_promise, end_call | yes | 1 | 1823 | 69.6 |
| 15 dB | 9 | mixed | yes | 1587 / 999 / 1178 / 1718 | 0 / 0 / 0 / 2 | reschedule_slot, flag_short_shipment | yes | 1 | 2168 | 59.6 |
| 15 dB | 10 | road | yes | 1473 / 1085 / 1562 / 1881 | 0 / 0 / 0 / 5 | flag_short_shipment, notify_warehouse, log_promise, log_promise, end_call | NO | 1 | 2040 | 75.5 |
| 10 dB | 1 | road |  | 832 / 974 / 1184 / 1656 | 0 / 0 / 0 / 2 | flag_short_shipment, notify_warehouse | NO | 1 | 3250 | 76.3 |
| 10 dB | 2 | dock |  | 1480 / 1008 / 1106 / 1547 | 0 / 1 / 0 / 2 | reschedule_slot, flag_short_shipment, notify_warehouse | yes | 0 | 2850 | 75.9 |
| 10 dB | 3 | mixed |  | 915 / 964 / 1119 / 1981 | 0 / 0 / 0 / 3 | reschedule_slot, flag_short_shipment, notify_warehouse | yes | 1 | 2284 | 100.3 |
| 10 dB | 4 | road |  | 1398 / 1609 / 1185 / 1566 | 0 / 1 / 0 / 4 | reschedule_slot, flag_short_shipment, notify_warehouse, log_promise, log_promise | NO | 0 | 3219 | 98.3 |
| 10 dB | 5 | dock |  | 867 / 1487 / 1058 / 1888 | 0 / 1 / 0 / 2 | reschedule_slot, flag_short_shipment, notify_warehouse | yes | 1 | 3754 | 79.1 |
| 10 dB | 6 | mixed |  | 3811 / 1370 / 2808 / 2224 | 0 / 0 / 1 / 5 | reschedule_slot, reschedule_slot, flag_short_shipment, notify_warehouse, log_promise, log_promise | yes | 0 | 1657 | 114.8 |
| 10 dB | 7 | road | yes | 1098 / 981 / 1294 / 1789 | 0 / 0 / 2 / 6 | reschedule_slot, flag_short_shipment, reschedule_slot, flag_short_shipment, notify_warehouse, log_promise, log_promise, log_promise | yes | 1 | 2003 | 80.1 |
| 10 dB | 8 | dock | yes | 801 / 971 / 972 / 1715 | 0 / 1 / 0 / 2 | reschedule_slot, flag_short_shipment, notify_warehouse | yes | 1 | 2285 | 66.6 |
| 10 dB | 9 | mixed | yes | 1495 / 1452 / 1034 / 1518 | 0 / 1 / 0 / 2 | reschedule_slot, flag_short_shipment, notify_warehouse | yes | 1 | 2011 | 66.8 |
| 10 dB | 10 | road | yes | 105 / 4212 / 970 / 1615 | 0 / 0 / 0 / 1 | flag_short_shipment | NO | 1 | 2138 | 54.8 |

### Failed calls

- clean dB run 2 (none): reschedule to 11:30 MISSING, short-shipment approval ok; tools called: flag_short_shipment.
- 15 dB run 2 (dock): reschedule to 11:30 MISSING, short-shipment approval ok; tools called: flag_short_shipment.
- 15 dB run 4 (road): reschedule to 11:30 ok, short-shipment approval MISSING; tools called: reschedule_slot, flag_short_shipment.
- 15 dB run 6 (mixed): reschedule to 11:30 MISSING, short-shipment approval ok; tools called: flag_short_shipment.
- 15 dB run 10 (road): reschedule to 11:30 MISSING, short-shipment approval ok; tools called: flag_short_shipment, notify_warehouse, log_promise, log_promise, end_call.
- 10 dB run 1 (road): reschedule to 11:30 MISSING, short-shipment approval ok; tools called: flag_short_shipment, notify_warehouse.
- 10 dB run 4 (road): reschedule to 11:30 MISSING, short-shipment approval ok; tools called: reschedule_slot, flag_short_shipment, notify_warehouse, log_promise, log_promise.
- 10 dB run 10 (road): reschedule to 11:30 MISSING, short-shipment approval ok; tools called: flag_short_shipment.

### Reading the numbers

- Turn latency includes Gemini Live model time plus any tool round-trip on that turn (turns 2-4 each make write/read tool calls), so tool-heavy turns are slower than the plain turn 1.
- Sample: 10+ calls per level, 4 turns each. Still one region, one session and one synthetic caller voice: p90 over ~40 turns is indicative, not a service-level number.
- To reproduce: `cd app && uv run python scripts/phone_sim_report.py`. Caller audio is cached in `app/sim_audio/`. A real Twilio/Exotel validation run is the remaining step (point a number's voice URL at `POST /twilio/voice`).

---

### History: earlier n=3 runs (2026-12-10 and 2026-12-11), kept as recorded

### Telephony latency under noisy dock/road conditions (simulated phone line)

Generated 2026-12-10 21:38. **12 calls** through the real `/twilio/stream` endpoint and real Gemini Live (`gemini-3.8-live`).

**What this is, and is not.** A *simulated phone line through the real Twilio Media Streams protocol path and real Gemini Live*, not a PSTN call. The simulator speaks Twilio's JSON protocol over a local WebSocket (20 ms mu-law 8 kHz frames sent in real time, `start`/`media`/`mark`/`stop` in, `media`/`mark`/`clear` out), so the server codec, resampling, Gemini Live, tool calls, DB writes and barge-in are all exercised for real. Not measured: carrier/PSTN transit, Twilio edge to our server, mobile-network jitter and packet loss, real handset microphones. On a live call, add roughly 100-300 ms of network and telephony transit each way (to be validated with a real Twilio/Exotel number).

#### Method

- Caller: Gemini TTS (`gemini-3.8-flash-tts`, voice Charon) speaking the Harbor driver script in Hinglish: "Haan bhaiya, Ramesh bol raha hoon, traffic mein phasa hoon, 11 baje tak pahunchunga" -> "Haan, 11:30 kar do" -> "Aur gaadi mein sirf 80 carton hain" -> "Haan sahi hai". The caller waits for the agent to finish each turn.
- Noise: procedurally generated (numpy). Road: engine/tyre rumble, passing-vehicle swells, truck horns. Dock: 100 Hz machinery hum with harmonics, ~1 kHz forklift reverse beeps, metallic clangs. Run 1 of each level uses road noise, run 2 dock noise, run 3 both. SNR is speech (voiced RMS) to noise (long-term RMS) measured after the 300-3400 Hz phone band-limit; then mu-law. Noise runs for the whole call, including while the agent speaks.
- Latency = caller end of speech (last speech frame sent) -> first agent audio byte received on the Twilio socket (what the caller hears first). Pooled over all turns of the level's calls. `clean` has no added noise but still gets the phone band-limit and mu-law.
- Run 3 of each level is the barge-in run: the caller starts speaking about 1.2 s into the agent's greeting. Time-to-clear = caller speech start -> `clear` message sent by the server. 'Spurious clears' counts `clear` events beyond the intended barge-in (noise being taken for speech by Gemini's activity detection).
- Task success = after the call, PO-2041 is rescheduled to the 11:30 slot AND a short-shipment approval (80 of 100) exists. Data is reset before every call. The call is placed from a delegated Compass task (create_task row) naming PO-2041, as in the real flow.

#### Results by noise level

| SNR | calls | turns | latency p50 (ms) | p90 (ms) | max (ms) | no-response turns | task success | reschedule | short-ship approval | tool calls/call | barge-in clear (ms) | spurious clears/call |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 3 | 12 | 2292 | 3294 | 3806 | 0 | 3/3 | 3/3 | 3/3 | 6.3 | 884 | 0.0 |
| 15 dB | 3 | 12 | 2284 | 2840 | 3882 | 0 | 3/3 | 3/3 | 3/3 | 6.7 | 345 | 0.3 |
| 10 dB | 3 | 12 | 1993 | 2947 | 3899 | 0 | 1/3 | 3/3 | 1/3 | 5.7 | 226 | 0.3 |
| 5 dB | 3 | 12 | 2656 | 3012 | 3572 | 0 | 3/3 | 3/3 | 3/3 | 6.3 | 518 | 1.0 |

Server-side latency (the engine's own measure, last voiced caller frame -> first agent audio; noisy audio makes this clock unreliable): clean p50 2155 ms, 15 dB p50 11 ms, 10 dB p50 10 ms, 5 dB p50 10 ms.

#### Transcription: what Gemini heard vs what was said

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

#### Per call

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

#### Failed calls

- 10 dB run 1 (road): reschedule to 11:30 ok, short-shipment approval MISSING; tools called: get_po, update_dispatch, get_free_slots, reschedule_slot, update_dispatch, reschedule_slot, notify_warehouse.
- 10 dB run 3 (mixed): reschedule to 11:30 ok, short-shipment approval MISSING; tools called: get_po, get_free_slots, update_dispatch, reschedule_slot, notify_warehouse, end_call.

#### Reading the numbers

- Turn latency includes Gemini Live model time plus any tool round-trip on that turn (turns 2-4 each make write/read tool calls), so tool-heavy turns are slower than the plain turn 1.
- Small sample (3 calls per level, 4 turns each): treat p90 as 'near the worst seen', not a statistical estimate.
- To reproduce: `cd app && uv run python scripts/phone_sim_report.py`. Caller audio is cached in `app/sim_audio/`. A real Twilio/Exotel validation run is the remaining step (point a number's voice URL at `POST /twilio/voice`).

#### After fixes (2026-12-10, same simulator, `--no-task`)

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

#### Tuning: server VAD silence and start-of-speech sensitivity (2026-12-10)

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

#### Vertex AI asia-south1 (gemini-3.8-live, built-in voices)

Generated 2026-12-11 00:20. **6 calls** through the real `/twilio/stream` endpoint and real Gemini Live (`gemini-3.8-live`). Same simulator and protocol path as above, but the Live backend is now Vertex AI (project category-desk-1210-5423, asia-south1, ADC), Harbor's voice Charon with `language_code` hi-IN, `NON_BLOCKING` tool declarations with SILENT scheduling, grounding guard on writes. Caller audio is the same cached Hinglish clips; levels clean and 10 dB only, 3 calls each (run 3 is the barge-in run). Compare with the AI Studio `gemini-3.8-live` numbers above (clean p50 2292 ms, 10 dB p50 1993 ms).

##### Results by noise level

| SNR | calls | turns | latency p50 (ms) | p90 (ms) | max (ms) | no-response turns | task success | reschedule | short-ship approval | tool calls/call | barge-in clear (ms) | spurious clears/call |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 3 | 12 | 1516 | 1675 | 1683 | 0 | 3/3 | 3/3 | 3/3 | 3.7 | 326 | 0.0 |
| 10 dB | 3 | 12 | 987 | 1813 | 2260 | 0 | 3/3 | 3/3 | 3/3 | 3.3 | none cleared | 0.3 |

Server-side latency (the engine's own measure, last voiced caller frame -> first agent audio; noisy audio makes this clock unreliable): clean p50 442 ms, 10 dB p50 28 ms.

#### Transcription: what Gemini heard vs what was said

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

##### Vertex barge-in re-measure (follow-up)

The first Vertex batch had one 10 dB barge-in run (3 runs per level) in which the interruption was never taken as speech. Re-measured with a dedicated series: the caller talks over the agent's greeting about 1.2 s in; time-to-clear = caller speech start to the server's `clear`. Same simulator, Vertex asia-south1, the current engine code.

| VAD start sensitivity | level | runs | cleared | clear times (ms) |
|---|---|---|---|---|
| default (shipped) | clean | 3 | 3/3 | 329, 335, 919 |
| default (shipped) | 10 dB | 5 | 4/5 | none (road), 414 (dock), 477, 495 (mixed), 526 (road) |
| high | clean | 2 | 2/2 | 309, 310 |
| high | 10 dB | 6 | 6/6 | 935, 364, 510, 429, 450, 516 (road, dock, mixed, mixed, road, road) |

Cause analysis: the greeting has no tool call, so non-blocking tool scheduling cannot be involved, and the end-of-call watchdog only starts after `end_call`; neither can touch a barge-in during the greeting. The clean-line clear time (about 330 ms) is the same in every run, and the 10 dB misses and slow clears happen on road noise, i.e. the server's voice-activity detection hesitating on noisy interruptions. The old 226 ms figure was one run on the AI Studio endpoint; on Vertex asia-south1 the 10 dB clear is about 360 to 530 ms with an occasional miss (1 in 5 at default sensitivity). Not restored to 226 ms, and I could not find a code-side cause. `VAD_START_SENSITIVITY=high` cleared 6/6 at 10 dB in this small sample, at the price of about one extra (spurious) `clear` per noisy call in both settings; default is kept pending a larger sample (n is small: do not read more into it).

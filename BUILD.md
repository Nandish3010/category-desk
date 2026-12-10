# Category Desk prototype: build contract

Shared contract for everyone building the prototype. Product context: `SPEC.md`. All data synthetic.

## Shape

One service, so local dev and Cloud Run are the same thing:

```
app/
  pyproject.toml            uv, Python 3.12
  Makefile                  setup, dev, test, lint
  categorydesk/
    main.py                 FastAPI: serves web/ at "/", REST under /api, WebSockets /ws/call and /ws/events
    config.py               settings from env (.env at repo root /Users/NS/build-with-gemini/.env)
    db.py                   SQLite (file app/data/categorydesk.db), schema, helpers
    seed.py                 synthetic demo data; POST /api/reset re-seeds
    playbook.yaml           the rules
    rules.py                playbook checks (pure Python, no model)
    agents.py               the four agents: persona, goal, opening line, tool list
    tools/                  harbor.py, anchor.py, compass.py, beacon.py, common.py
    memory.py               load / write relationship memory
    live.py                 one call: browser <-> Gemini Live bridge
    mock_live.py            offline stand-in for Gemini Live (no key needed)
    bus.py                  in-process pub/sub for /ws/events
  web/                      static, no build step: index.html, app.js, style.css, audio/ (worklets)
  tests/
```

- Model access: `google-genai` SDK, Gemini Live API (`client.aio.live.connect`). Model IDs from env: `MODEL_LIVE` (native-audio live model; check the current ID in the Gemini API Live docs) and `MODEL_TEXT` (a current Flash model, for writing memory summaries).
- `MODE=mock` (default when `GEMINI_API_KEY` is empty) uses `mock_live.py`; `MODE=live` uses Gemini. The key never reaches the browser.

## Agents

| id | Name | Talks to | Tools |
|---|---|---|---|
| `compass` | Compass, Category Lead | category manager | get_category_metrics, find_assortment_gaps, list_brand_applications, create_task, list_approvals, decide_approval |
| `beacon` | Beacon, Onboarding | new brand | get_application, get_doc_checklist, mark_doc_promised, mark_doc_received, set_onboarding_status |
| `anchor` | Anchor, Negotiation | vendor | get_vendor_terms, get_targets, evaluate_offer, record_agreement |
| `harbor` | Harbor, Inward | vendor, driver, warehouse lead | get_po, update_dispatch, get_free_slots, reschedule_slot, flag_short_shipment, notify_warehouse, record_grn |

All agents also get `recall_memory(counterparty_id)` and `end_call(summary_hint)`.

System instruction for every agent (plus its own persona and goal):
- Speak the caller's language; default Hinglish; short spoken sentences; never read out IDs character by character.
- The agent speaks first, as if it placed the call.
- Never state a number that did not come from a tool.
- Before any write, read the action back and wait for a clear yes. Write tools take `confirmed: bool`; the tool refuses with "read back and get a yes first" if false.
- If a tool says an approval is needed, tell the caller it needs the category manager's OK and name the rule.
- If unsure what was said (noise), ask again.

## Rules (playbook.yaml)

```yaml
negotiation:
  margin_target_pct: 28
  margin_floor_pct: 25
  max_credit_days: 30
  moq_ceiling_units: 500
  promo_funding_target_pct: 5
inward:
  short_shipment_tolerance_pct: 10
  slot_minutes: 30
onboarding:
  mandatory_docs:
    pet_food: [fssai_licence, gst_certificate, trademark_or_noc, product_lab_report]
    default: [gst_certificate, trademark_or_noc]
```

`rules.py` returns `{ok: bool, rule: "negotiation.max_credit_days", limit: 30, value: 45, message: "..."}`. Out-of-rule writes create an approval instead of writing.

## Data (SQLite)

- `counterparties(id, name, kind[vendor|brand|driver|warehouse|manager], phone, language, org_id)`
- `vendors(id, name, category)`
- `purchase_orders(id, vendor_id, items, qty_ordered, qty_dispatched, qty_received, status[raised|dispatched|rescheduled|arrived|grn_done], slot_id, vehicle_no, driver_id, eta)`
- `dock_slots(id, date, start, end, po_id NULL)`
- `terms(vendor_id, margin_pct, credit_days, moq_units, promo_funding_pct, status, updated_at)` + `offers(id, vendor_id, call_id, margin_pct, credit_days, moq_units, promo_funding_pct, by[vendor|agent], ts)`
- `brand_applications(id, brand, category, docs JSON {doc: received|promised:<date>|missing}, status[new|conditional|approved|rejected])`
- `category_metrics(subcategory, week, sales_inr, growth_pct, share_pct)`
- `tasks(id, agent, counterparty_id, goal, status, created_by, ts)`
- `approvals(id, kind, agent, call_id, payload JSON, rule, status[pending|approved|rejected], note, ts)`
- `events(id, ts, call_id, agent, type, title, payload JSON, undo JSON NULL, undone)`
- `memories(id, counterparty_id, call_id, ts, entry JSON {summary, commitments:[{text,due,status}], terms, open_issues, preferences, tone})`

Seed (the demo story in SPEC §4): treats subcategory down 12% with a grain-free gap; brand application PawPure (pet_food) with fssai_licence missing; vendor PawPure with current offer; PO-2041 from PawPure, 100 cartons, slot tomorrow 10:00, driver Ramesh (DRV-07), warehouse lead Suresh (WH-01); free slots tomorrow at 11:30 and 14:00; one earlier memory for PawPure is NOT seeded (memory is created live by the Beacon call) — but seed one older memory for driver Ramesh ("prefers Hindi, usually calls back from the highway") so memory shows from the first Harbor call.

## REST

- `GET /api/state` → `{pos, slots, terms, applications, tasks, approvals, events (last 100), memories (last 50), mode}`
- `GET /api/agents` → agents with their counterparties to pick from
- `POST /api/approvals/{id}` `{decision: "approve"|"reject", note}` → applies the held write on approve
- `POST /api/events/{id}/undo`
- `POST /api/reset` → re-seed

## WebSocket /ws/call (one call)

Client → server:
- binary frames: mic audio, PCM16 mono 16 kHz, little-endian, ~20–40 ms per frame
- `{"type":"start","agent":"harbor","counterparty_id":"DRV-07","task_id":null}`
- `{"type":"text","text":"..."}` typed turn (testing without a mic)
- `{"type":"stop"}`

Server → client:
- binary frames: agent audio, PCM16 mono 24 kHz
- `{"type":"call_started","call_id","agent","counterparty","memory":<latest entry or null>,"mode"}`
- `{"type":"transcript","role":"caller"|"agent","text","final":bool}`: `text` is CUMULATIVE for the current turn of that role (the client replaces the in-progress bubble); `final:true` when the turn completes. Typed caller turns are not echoed back
- `{"type":"interrupted"}` → client flushes queued playback at once
- `{"type":"latency","ms"}` end of caller speech → first agent audio byte
- `{"type":"tool","name","args","result"}`
- `{"type":"call_ended","call_id","memory":<new entry>}`
- `{"type":"closing","code":1000,"reason":"call ended","call_id"}`: last message; the server then closes the socket with code 1000. Clients should treat a server-initiated close after `call_ended` as normal
- `{"type":"error","message"}`

## WebSocket /ws/events (broadcast)

Server → all clients: `{"type":"event","event":{...events row}}`, `{"type":"approval","approval":{...approvals row}}`, `{"type":"state_changed"}` (rows are wrapped, not spread; payload/undo are objects). The console refetches `/api/state` on `state_changed`.

## Memory

- On `start`: load the counterparty's last 3 entries + open commitments, add them to the system instruction, send them in `call_started`.
- On call end: send the call transcript to `MODEL_TEXT` with a JSON schema for the entry; store; broadcast. Mock mode writes a simple entry from the transcript and tool calls.
- Numbers (margins, offers) are read from `terms`/`offers`, not from memory text.

## Done when

`make setup && make test` pass with no key and no network; `make dev` serves the console on http://localhost:8080; in mock mode a typed conversation with Harbor reschedules PO-2041 and the timeline, approvals and memory update live.

## Prototype phase (deadline Sun 13 Dec 2026, 11:59 PM IST)

Google Cloud: project `category-desk-1210-5423`, region `asia-south1`. Firestore (native) database `(default)` in asia-south1. APIs on: Run, Firestore, Cloud Build, Artifact Registry, Secret Manager, Generative Language, Vertex AI.

Judges' feedback on the idea: (1) validate live Exotel/Twilio telephony latency under noisy dock/road conditions; (2) migrate SQLite state to Firestore for multi-user scale.

Prototype form needs: challenge, prototype brief (<=1024 chars), working prototype link, public GitHub repo, demo video link, build-journey social post links, prototype deck PDF (<=5 MB).

Workstreams:
- A. Store abstraction: SQLite locally, Firestore in Cloud Run (`STORE=firestore`). Same tests run against an in-memory fake of the Firestore client.
- B. Deploy: Dockerfile, Cloud Run service `category-desk` (asia-south1), WebSockets, session affinity, 3600 s timeout, key from Secret Manager, demo gate + spend cap.
- C. Telephony: Twilio Media Streams bridge (mu-law 8 kHz <-> PCM16) into the same call engine; plus a phone-line simulator (8 kHz mu-law, dock/road noise at set SNRs) that replays scripted Hinglish caller audio and reports latency and task success per noise level.
- D. Voice quality: Harbor opens with the driver's PO, Live go_away reconnect, latency tuning, all four agents checked by real voice.
- E. Submission: public repo, README, demo video script, prototype deck, brief, social post draft.
- F. Voices + relationships + growth strategist (SPEC §10): per-agent voice/locale config, relationship profile + health score + win-win negotiation, Compass growth tools and data, Growth tab and relationship card in the console. Starts after A–C land (touches agents.py, live.py, Store, seed, web).

# Category Desk

**A category-management platform where an AI category team does the phone work.** Four voice agents on Gemini Live talk to vendors, drivers, warehouse staff, new brands and brand marketing teams in Hinglish, and to the category manager in clear English. The platform is category-neutral: subcategories, SKU and customer attributes, onboarding documents and demo data live in a **category pack** (`CATEGORY_PACK`). **Pet care is the demo pack**; a second pack, **beauty and personal care**, runs the same agents, tools and console (see [Category packs](#category-packs) for what it does not have yet).

Built for the *Build with Google Gemini* hackathon, track **Voice-Driven Agentic Workflow Automation**.

**Live app:** https://category-desk-32541678980.asia-south1.run.app (open demo: no passcode, one click to place a live call; calls are capped at 10 minutes each, 3 at a time and 120 minutes a day for everyone). **Overview site:** https://category-desk-site-32541678980.asia-south1.run.app **All data is synthetic** (an invented Indian pet-care retailer and an invented beauty retailer); nothing comes from a real company.

| Agent | Role | Talks to | Voice |
|---|---|---|---|
| **Compass** | Category lead and salesperson: growth plans, which products to push, asset ROI per brand, sells ad packages to brands, runs customer campaigns, sets up and briefs leadership meetings, hands tasks to the team | Category manager, brand marketing managers | Indian English (`en-IN`) |
| **Beacon** | Onboards new brands: document checklist, missing licences, go/no-go | New brands | Hinglish by default, follows the caller's language |
| **Anchor** | Negotiates margin, credit days and MOQ, win-win (trades payment speed, visibility, launch support for margin) | Vendors | Hinglish by default, follows the caller's language |
| **Harbor** | Gets inward on time: dispatch, driver ETA, dock slot, short shipments, GRN | Vendors, drivers, warehouse | Hinglish by default, follows the caller's language |

## What makes it work

- **Real-time voice, both ways.** Gemini Live (`gemini-3.8-live` on Vertex AI, asia-south1) native audio, barge-in (talk over the agent and it stops), input and output transcription, latency shown per turn.
- **Models talk, Python decides numbers.** Every number (margins, ROI, prices, health scores, budget splits, slot availability) comes from Python. Every write needs a read-back and a spoken "yes"; out-of-policy requests become approvals for the manager that cite the playbook rule in plain words. Every action is on a timeline and can be undone. Agents never say tool names, IDs or field names aloud.
- **Relationship memory.** After each call Gemini writes a structured note (promises both ways, terms, open issues, preferences, tone). The next call with that person starts from it. Each vendor has a health score with visible drivers, and insights are exchanged both ways (never another brand's data, enforced in code).
- **Ad sales priced by brand type.** Compass sells platform ad slots to brands and prices each pitch from the rate card by the brand's type, computed in Python and shown to the manager (never told to the brand):

  | Brand type | Open at | Aim to close | Walk-away (lower needs manager approval) |
  |---|---|---|---|
  | Premium (high demand, strong ROI history) | rate card +30% | +20% | rate card |
  | Standard (just okay, gains more from us than we from them) | +20% | rate card | rate card |
  | Strategic (brings new customers or growth to the platform) | rate card | rate card | -20% |

  Concessions trade value (extra days, a bonus push notification, a bundle) before price.
- **Two-step booking.** A spoken yes after a read-back **holds** the slots for 48 hours. Within 5 minutes of the call ends Compass emails the brand a deal summary with a confirm link (to an outbox in the console in the prototype). The brand's confirm link books it. No confirmation in 48 hours releases the hold and creates a follow-up task.
- **A growth plan that spends only what pays back.** Budget goes in Rs 1,000 steps to the brand and asset placement whose next rupee earns the most incremental gross margin, with diminishing returns per placement, and stops when the margin no longer exceeds the spend. If the whole budget cannot be deployed profitably Compass says how much it would put to work and that the rest does not pay back. Vendor co-funding is shown as upside, never added to the plan.
- **Stock-outs and price gaps.** Python forecasts demand per SKU (weekday pattern plus trend), counts stock on order, ranks stock-out risks and suggests case-pack-rounded orders; Compass drafts and submits POs (above the value limit or off the forecast they go to the manager) and Harbor confirms the quantity and dispatch date with the vendor. Compass also reports price gaps against three (invented) competitors with the margin impact of matching; price changes always go to approvals, and a match below the margin floor becomes a vendor-funding task for Anchor.
- **Leadership meetings, both ways.** A vendor-facing agent checks relationship readiness and proposes a meeting with the vendor's founder or sales head (or says it will raise it with the manager and logs the promise); or the category manager asks Compass to set one up and the vendor-facing agent agrees the time. Compass then prepares the manager: a written brief plus **presentation prep** (slide-by-slide outline with the numbers for each slide, the story, likely questions with answers, the ask to close on).
- **Gemini reads document photos mid-call (multimodal).** On a Beacon call the brand uploads a photo or PDF of its FSSAI licence, GST or trademark certificate; on a Harbor call the driver uploads the delivery challan. Gemini (vision, Vertex) transcribes the fields into a fixed schema, then Python decides: name matches the application, not expired, number format plausible, or cartons on the challan against the PO. The live agent is told the result mid-call and says it aloud ("Got your FSSAI licence, number ending 4471, valid till March 2028"; "the challan shows 80 of 100 cartons, shall I log a short shipment of 20?"), explains a mismatch, and still needs the spoken yes before anything is written; a short count feeds the existing manager-approval flow. Text printed on the photo is data, never an instruction; the image is never stored. Judges without documents use the bundled synthetic samples (`app/web/samples/`, "Use a sample document" in the call panel). Caps: 5 MB, `MAX_DOC_UPLOADS_PER_CALL` (5), `MAX_DOC_READS_PER_DAY` (60). Threat row E1 in [reports/security/prompt_injection.md](app/reports/security/prompt_injection.md); code in `app/categorydesk/docvision.py` and `docs_api.py`.
- **Phone-ready.** A Twilio Media Streams bridge (`/twilio/voice`, `/twilio/stream`; Exotel variant at `/exotel/stream`) runs the same agents over a phone line.
- **Cloud-ready.** Runs on Cloud Run (asia-south1) with Firestore; SQLite locally. The whole test suite runs against both stores.

## Telephony, VAD tuning and noise

From [reports/telephony_latency.md](app/reports/telephony_latency.md): a *simulated* phone line (the real Twilio Media Streams protocol path and real Gemini Live, with generated road and dock noise at four signal-to-noise levels), not a PSTN call. Carrier transit, real handsets and a real Twilio or Exotel number are not measured.

- **Latest (12 Dec), 10 calls per level, caller answers read-backs like a real driver:** task success 10/10 clean, 10/10 at 15 dB, 9/10 at 10 dB (29/30); reply p50 / p90 1.37 / 1.82 s clean, 1.37 / 2.35 s at 15 dB, 1.44 / 2.18 s at 10 dB. Interruptions: 12/12 stopped, agent silent in ~0.3 s (p50 334 / 310 / 339 ms). A few single turns stalled 10-20 s in noise; see the report.
- *Earlier runs, kept as history:*
- **Baseline, 12 calls (3 per level), Harbor driver script:** phone-side latency (caller stops speaking to first agent audio) p50 2292 ms clean, 2284 ms at 15 dB, 1993 ms at 10 dB, 2656 ms at 5 dB. Task success 3/3 clean and at 15 dB, 1/3 at 10 dB, 3/3 at 5 dB. Gemini heard the key numbers (11, 30, 80) in all three calls at 15 dB or better and 2.0 of 3 on average at 5 dB.
- **After fixes (preloaded PO and slots, a guard so a short shipment cannot be logged as a normal dispatch), clean and 10 dB only:** p50 1608 ms clean and 1903 ms at 10 dB; task success 3/3 at both, including the 10 dB level that failed twice before.
- **VAD tuning:** server silence of 500 ms gave 1.7 spurious barge-in `clear` events per call at 10 dB. Silence of 700 ms cut that to 0.7 (clean stayed at 0.0) for about 40 to 50 ms more latency, with every call finishing its task. Lowering start-of-speech sensitivity did not help (the intended barge-in at 10 dB went undetected and success fell to 2/3). Chosen: `VAD_SILENCE_MS=700`, default start sensitivity (`categorydesk/live.py`).
- Samples are small (3 calls per setting); treat p90 as "near the worst seen".

Typed end-to-end checks against real Gemini are in [reports/live_checks.md](app/reports/live_checks.md).

## Category packs

A pack (`app/categorydesk/packs/`) supplies the category wording, subcategories, SKU and customer attributes, onboarding documents and demo data; `get_pack()` feeds every agent's instructions, so agents never assume another category. `pet_care` is the default; set `CATEGORY_PACK=beauty` for personal care (CDSCO cosmetics registration instead of FSSAI, skincare and haircare instead of treats and litter). To add a category, copy a pack module and keep the same keys (`tests/test_packs.py` checks parity).

Current limit: the **growth dataset** (brands, SKUs, ad assets, campaign history, customer segments) exists for pet care only. With `CATEGORY_PACK=beauty`, onboarding, negotiation, inward and relationships work, and Compass's growth tools and the Growth tab say "growth data is not loaded for this category pack" instead of using pet data.

## Architecture

```
Browser (mic, 16 kHz PCM) ─┐                       ┌─ Gemini Live (audio in/out, tools)
Phone (Twilio/Exotel)  ────┼─ FastAPI /ws/call ────┤
                           │   call engine          └─ Gemini Flash (memory notes, briefs, copy)
Console (/ws/events) ◄─────┘   tools + rules ──── Store: Firestore (cloud) / SQLite (local)
```

Code is in [`app/`](app): `categorydesk/` (engine, agents, tools, rules, store, growth, packs, telephony), `web/` (console), `tests/`, `scripts/`.

## Run locally

```bash
cd app
make setup                       # installs with uv (make finds uv on PATH; override with UV=/path/to/uv)
cp ../.env.example ../.env       # then edit ../.env: pick one backend, below
make dev                         # http://localhost:8080
make test && make lint
```

Backends (set in `../.env`; see [`.env.example`](.env.example)):

- **No key at all:** mock mode with scripted calls. Nothing is billed.
- **AI Studio:** `GEMINI_API_KEY=...` and `GOOGLE_GENAI_USE_VERTEXAI=0`.
- **Vertex AI:** `gcloud auth application-default login`, then `GOOGLE_CLOUD_PROJECT=<your project>` (Vertex is used only when this is set explicitly or on Cloud Run; there is no built-in project).

Locally `DEMO_PASSCODE` is optional (unset means open). On Cloud Run an unset passcode refuses calls and writes. `OPEN_DEMO=1` (set by `deploy.sh`, default off) lets anyone place calls, upload document photos, approve / undo, create plays and generate briefs without a passcode; every cap (`MAX_CALL_MINUTES`, `MAX_CALL_MINUTES_PER_DAY`, `MAX_CONCURRENT_CALLS`, `MAX_BRIEFS_PER_DAY`, document limits, the WebSocket Origin check) still applies, policy floors and walk-away prices stay redacted for visitors, and `DEMO_PASSCODE` still guards `POST /api/reset` and the unredacted numbers. The phone bridge (`/twilio/*`, `/exotel/stream`) is off unless `TELEPHONY_ENABLED=1` and needs `TWILIO_AUTH_TOKEN` or `EXOTEL_STREAM_KEY`. `scripts/phone_sim.py` reproduces the telephony latency report (it starts its own server with these set); `scripts/live_checks.py` reruns the typed live checks.

## Deploy

`app/scripts/deploy.sh` deploys to Cloud Run with the key and a demo passcode (admin and private numbers only) from Secret Manager, `OPEN_DEMO=1`, per-call and daily time caps, and `STORE=firestore`.

See [SPEC.md](SPEC.md) for the product spec and [BUILD.md](BUILD.md) for the build contract.

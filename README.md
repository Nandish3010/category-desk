# Category Desk

**An AI category team on Gemini Live.** Four voice agents do a category manager's phone work: in Hinglish with vendors, drivers and warehouse staff, and in clear English with the manager and brand marketing teams.

Built for the *Build with Google Gemini* hackathon, track **Voice-Driven Agentic Workflow Automation**. All data in this repo is synthetic (an Indian pet-care e-commerce category).

| Agent | Role | Talks to | Voice |
|---|---|---|---|
| **Compass** | Category lead and salesperson: growth plans, which products to push, asset ROI per brand, sells ad packages to brands, runs customer campaigns, hands tasks to the team | Category manager, brand marketing managers | Indian English (`en-IN`) |
| **Beacon** | Onboards new brands: document checklist, missing licences, go/no-go | New brands | Hinglish (`hi-IN`) |
| **Anchor** | Negotiates margin, credit days and MOQ, win-win (trades payment speed, visibility, launch support for margin) | Vendors | Hinglish (`hi-IN`) |
| **Harbor** | Gets inward on time: dispatch, driver ETA, dock slot, short shipments, GRN | Vendors, drivers, warehouse | Hinglish (`hi-IN`) |

## What makes it work

- **Real-time voice, both ways.** Gemini Live (`gemini-3.8-live`) native audio, barge-in (talk over the agent and it stops), input and output transcription, latency shown per turn.
- **Models talk, Python decides numbers.** Every number (margins, ROI, health scores, budget splits, slot availability) comes from Python. Every write needs a read-back and a spoken "yes"; out-of-policy requests become approvals for the manager that cite the playbook rule in plain words. Every action is on a timeline and can be undone.
- **Relationship memory.** After each call Gemini writes a structured note (promises both ways, terms, open issues, preferences, tone). The next call with that person starts from it. Each vendor has a health score with visible drivers, insights exchanged both ways (never another brand's data, enforced in code), and leadership meetings with a written brief.
- **Growth and sales.** Compass ranks products to push by marketability, splits a budget across platform assets by incremental ROAS, pitches ad packages to brands by voice (never below the rate-card floor without approval), and targets customer segments with channel-specific campaigns.
- **Phone-ready.** A Twilio Media Streams bridge (`/twilio/voice`, `/twilio/stream`; Exotel variant at `/exotel/stream`) runs the same agents over a phone line. [reports/telephony_latency.md](app/reports/telephony_latency.md) measures latency and task success through that path at four road/dock noise levels.
- **Cloud-ready.** Runs on Cloud Run (asia-south1) with Firestore; SQLite locally. The whole test suite runs against both stores.

## Architecture

```
Browser (mic, 16 kHz PCM) ─┐                       ┌─ Gemini Live (audio in/out, tools)
Phone (Twilio/Exotel)  ────┼─ FastAPI /ws/call ────┤
                           │   call engine          └─ Gemini Flash (memory notes, briefs, copy)
Console (/ws/events) ◄─────┘   tools + rules ──── Store: Firestore (cloud) / SQLite (local)
```

Code is in [`app/`](app): `categorydesk/` (engine, agents, tools, rules, store, growth, telephony), `web/` (console), `tests/`, `scripts/`.

## Run locally

```bash
cd app
make setup                       # installs with uv
echo "GEMINI_API_KEY=..." > ../.env
make dev                         # http://localhost:8080
make test
```

Without a key the app runs in mock mode with scripted calls. `scripts/phone_sim.py` reproduces the telephony latency report.

## Deploy

`app/scripts/deploy.sh` deploys to Cloud Run with the key and a demo passcode from Secret Manager, per-call and daily time caps, and `STORE=firestore`.

See [SPEC.md](SPEC.md) for the product spec and [BUILD.md](BUILD.md) for the build contract.

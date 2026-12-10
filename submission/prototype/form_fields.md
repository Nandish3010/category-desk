# Prototype submission form: values to paste

Deadline: Sun 13 Dec 2026, 11:59 PM IST. Track: Voice-Driven Agentic Workflow Automation. Team: Category Desk. Leader: Nandish.

## Challenge / track
Voice-Driven Agentic Workflow Automation

## Prototype brief (limit 1024 characters; this is 945)
Paste the contents of `prototype_brief.txt` (same folder). Text:

Category Desk: an AI category team that does a category manager's phone work, for any category (pet care is the demo pack). Four Gemini Live voice agents on Vertex AI (Mumbai): Compass (growth plans, ad sales; English), Beacon (onboarding), Anchor (negotiation), Harbor (inward/GRN). Indian-accented male and female voices; vendor agents open in Hinglish and follow the caller's language, even mid-call. Honest: asked if it is a bot, the agent says it is Category Desk's AI assistant. Python decides every number; read-back plus spoken yes before every write; approvals cite playbook rules; undo; relationship memory. Judges' feedback: telephony latency under noise tested on a simulated phone line (tuned 1.5-1.9 s earlier; Vertex median [[VERTEX_P50]]); state on Firestore, Cloud Run. Phone line and email simulated; data synthetic. Live: https://category-desk-32541678980.asia-south1.run.app Code: https://github.com/Nandish3010/category-desk

## Working prototype link
https://category-desk-32541678980.asia-south1.run.app

Note for the form's "access" field if it asks: calls are passcode-gated to protect the Vertex AI / Google Cloud credit budget; the console is readable without the passcode. Give the judges the passcode through the form's private field or message, not in public text (it is in /Users/NS/build-with-gemini/.demo-passcode; never paste the value into any file).

## Public GitHub repository
https://github.com/Nandish3010/category-desk

## Demo video link
PLACEHOLDER: upload the recording (YouTube unlisted or public, or Google Drive with "anyone with the link"), then paste the URL here. Script: `demo_video_script.md`.

## Build-journey social post link(s)
PLACEHOLDER: publish `linkedin_post.md` (LinkedIn version and/or the X version), then paste the public post URL(s) here.

## Prototype deck (PDF, 5 MB limit)
/Users/NS/build-with-gemini/submission/prototype/CategoryDesk_PrototypeDeck.pdf (under 5 MB, 14 slides). Editable source: CategoryDesk_PrototypeDeck.pptx in the same folder.

## Placeholders to fill before submitting
Search for the double-bracket marker in this folder and the deck to confirm none remain.

| Placeholder | Meaning | Appears in |
|---|---|---|
| `[[VERTEX_P50]]` | Median phone-side latency re-measured on Vertex AI (asia-south1). The earlier 2.0-2.7 s (tuned 1.5-1.9 s) was on the API-key path; do not invent a number | `prototype_brief.txt`, `form_fields.md` (brief copy), `demo_video_script.md` (closing proof narration and checklist), the deck |
| `[[COMPASS_VOICE]]` | Name of the chosen female Indian voice for Compass (Anchor = Puck, Harbor = Charon, Beacon = Kore) | `demo_video_script.md` (voices line), the deck |

If `[[VERTEX_P50]]` is replaced in the brief, recheck the length with `wc -m prototype_brief.txt` (limit 1024) and update the count above and the brief copy in this file. Also still to fill: the demo video link and social post link (PLACEHOLDER items above).

## Before you submit
- Replace both PLACEHOLDER values and both double-bracket placeholders.
- Open the live link in a private window to confirm it loads, and place one test call with the passcode.
- Everything simulated is labelled in the deck: phone line (through the real Twilio protocol path), email outbox, synthetic data.

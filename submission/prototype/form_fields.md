# Prototype submission form: values to paste

Deadline: Sun 13 Dec 2026, 11:59 PM IST. Track: Voice-Driven Agentic Workflow Automation. Team: Category Desk. Leader: Nandish.

## Challenge / track
Voice-Driven Agentic Workflow Automation

## Prototype brief (limit 1024 characters; this is 975)
Paste the contents of `prototype_brief.txt` (same folder). Text:

Category Desk: an AI category team doing a category manager's phone work, any category (pet care demo). Four Gemini Live voice agents on Vertex AI (Mumbai): Compass (growth, ad sales, price watch; English), Beacon (onboarding), Anchor (negotiation), Harbor (inward, replenishment, vendor performance). Indian male/female voices; Beacon, Anchor and Harbor follow the caller's language, even mid-call; all say they are AI if asked. Python decides every number; read-back plus spoken yes before every write; approvals cite playbook rules; undo; memory; command center. Simulated phone line under noise: Vertex median reply 1.5 s clean, 1.0 s at 10 dB, task 3/3 after fixes (n=3 per level). Firestore, Cloud Run. ₹12–16 per agent call · one avoided GRN delay protects ₹25–43k · ~6 h a week back per manager (assumption). Phone line and email simulated; data synthetic. Live: https://category-desk-32541678980.asia-south1.run.app Code: https://github.com/Nandish3010/category-desk

## Impact / business case (use for any impact, value or unit-economics field)
Measured: 6 phone-line-simulator calls on Vertex AI asia-south1 (gemini-3.8-live). Average call 82 s (range 67-103 s), agent speaking 32 s of it, 3.5 tool calls per call. Reply latency p50 1,516 ms clean and 987 ms at 10 dB (p90 1,675 and 1,813 ms). Task success 3/3 at each noise level after fixes (n=3 per level). Barge-in at 10 dB cleared 4 of 5 interruptions (one miss on road noise). Small samples: differences under ~100 ms are noise.

Cost (published prices read 11 Dec 2026 × measured seconds): Gemini Live ₹2.5-6.7 per call (gemini-3.8-live on Vertex: audio $3 in / $12 out per 1M tokens, text $0.75 / $4.50; 32 audio tokens per second; the high end assumes context is re-billed every turn). Flash memory note ₹0.3. Optional phone line ₹9.2 (Twilio India outbound to mobile $0.0496/min, 2 billed minutes). USD/INR 92.78 (ECB cross-rate, 10 Dec 2026). Total about ₹12-16 per completed phone call, ₹3-7 in the app. Sources: cloud.google.com/vertex-ai/generative-ai/pricing, aistudio.google.com/docs/tokens, twilio.com/en-us/voice/pricing/in. Exotel publishes no per-minute rate.

Impact. Field inputs (source: typical Indian e-commerce category team, from the builder's category-management experience; rounded): a category manager makes ~25 calls a day, 2–10 min each, plus occasional 35–45 min meetings (CTC ₹8–13 LPA). A separate coordination team makes ~100 calls a day (follow-ups, GRN, dispatch, order details, forecasts). Onboarding a new vendor end to end takes ~1 month (~30 days). Inward is 50–60 vehicles/invoices a day, of which 7–8 have a delayed GRN, with revenue impact of ~₹2–3 lakh a day.

Derived from those inputs: GRN 7–8 ÷ 50–60 ≈ 12–16% of inwards delayed. ₹2–3 lakh ÷ 7–8 ≈ ₹25k–43k revenue at risk per delayed GRN, or ≈ ₹60–90 lakh a month (30 days). Agents handling coordination call volume: 100 × ₹12–16 ≈ ₹1,200–1,600 a day ≈ ₹36k–48k a month.

Assumption-based (not a measured result): 25 calls × ~6 min average ≈ 2.5 h a day; if agents take half, ~1.25 h a day ≈ 6 h a week back per manager. CTC ÷ ~1,800 h ≈ ₹450–720/h, so ≈ ₹11k–18k a month of manager time (20 working days).

Target (not a result): onboarding is ~30 days today; Beacon chases documents daily; the target is to halve it.

ROI: One avoided GRN delay (₹25k–43k at risk) pays for roughly 1,500–3,500 agent calls (₹12–16 each).

Headline: ₹12–16 per agent call · one avoided GRN delay protects ₹25–43k · ~6 h a week back per manager (assumption).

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
Still to fill: the demo video link and the social post link (PLACEHOLDER items above). The impact slots are filled; the hours-a-week figure is labelled assumption-based and the onboarding figure is a target, not a result.

## Before you submit
- Replace both PLACEHOLDER values.
- Open the live link in a private window to confirm it loads, and place one test call with the passcode.
- Everything simulated is labelled in the deck: phone line (through the real Twilio protocol path), email outbox, synthetic data.

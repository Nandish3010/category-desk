# Prototype submission form: values to paste

Deadline: Sun 13 Dec 2026, 11:59 PM IST. Track: Voice-Driven Agentic Workflow Automation. Team: Category Desk. Leader: Nandish.

## Challenge / track
Voice-Driven Agentic Workflow Automation

## Prototype brief (limit 1024 characters; this is 1010)
Paste the contents of `prototype_brief.txt` (same folder). Text:

Category Desk: an AI category team doing a category manager's phone work, any category (pet care demo). Four Gemini Live voice agents on Vertex AI: Compass (growth, cross-category plays, ad sales; English), Beacon (onboarding), Anchor (negotiation), Harbor (inward). Indian voices that follow the caller's language. Gemini reads photos mid-call: Beacon checks FSSAI/GST licences (name, number, expiry); Harbor reads challans and flags short shipments. Compass finds cross-category growth (dry food buyers: 39% buy treats in 14 days, lift ~4x). Python decides every number; spoken yes after read-back before writes; approvals cite rules; memory; command center. Measured on Vertex: ₹12–16 per call, reply p50 ~1.4 s on a noisy simulated phone line, 29/30 tasks (n=10 per level), photo read 5–14 s. Phone line simulated; data synthetic. Live: https://category-desk-32541678980.asia-south1.run.app Site: https://category-desk-site-32541678980.asia-south1.run.app Code: https://github.com/Nandish3010/category-desk

## Impact / business case (use for any impact, value or unit-economics field)
Measured telephony (12 Dec 2026, app/reports/telephony_latency.md): 30 calls over a simulated phone line through the real /twilio/stream path and real Gemini Live (gemini-3.8-live, Vertex AI asia-south1), n=10 calls per noise level, Harbor reschedule + short-shipment task, the caller answering the agent's read-backs like a real driver. Task success: clean 10/10, 15 dB 10/10, 10 dB 9/10 (29/30). Reply p50 / p90: clean 1.37 / 1.82 s, 15 dB 1.37 / 2.35 s, 10 dB 1.44 / 2.18 s. Barge-in (separate n=10 series, 4 barge-in runs per level): 12/12 cleared, the agent stops in about 0.3 s (p50 334 / 310 / 339 ms). Still a simulated line, not PSTN; single turns occasionally stall 10-20 s in noise (5 of 276 turns), under investigation. Call length for the cost estimate: 82 s average with 32 s of agent speech, from an earlier 6-call measurement (the n=10 series uses longer scripted calls).

Document photos (live on Vertex AI, gemini-3.8-flash): 4 real reads. A valid FSSAI licence was accepted (number ending 4471, valid to Mar 2028); licences with the wrong company name and an expired date were rejected with the reason; a delivery challan was read as 80 of 100 cartons, then a short-shipment read-back, a yes, and a manager approval. Photo read takes about 5-14 s. The image is not stored.

Cross-category growth (Python on synthetic order history, 2,000 shoppers): 39.2% of dry-food buyers buy treats within 14 days (lift about 4x, ≈ ₹50k expected from ₹1.27 lakh addressable); grooming → tick & flea 25% (lift 9.6x); dry food → litter 31% (cat owners). Plays: a bundle slot sold to the brand, a targeted campaign, or a joint deal via Anchor, each approved by the manager in the Command center.

Cost (published prices read 11 Dec 2026 × measured seconds): Gemini Live ₹2.5-6.7 per call (gemini-3.8-live on Vertex: audio $3 in / $12 out per 1M tokens, text $0.75 / $4.50; 32 audio tokens per second; the high end assumes context is re-billed every turn). Flash memory note ₹0.3. Optional phone line ₹9.2 (Twilio India outbound to mobile $0.0496/min, 2 billed minutes). USD/INR 92.78 (ECB cross-rate, 10 Dec 2026). Total about ₹12-16 per completed phone call, ₹3-7 in the app. Sources: cloud.google.com/vertex-ai/generative-ai/pricing, aistudio.google.com/docs/tokens, twilio.com/en-us/voice/pricing/in. Exotel publishes no per-minute rate.

Impact. Field inputs (source: typical Indian e-commerce category team, from the builder's category-management experience; rounded): a category manager makes ~25 calls a day, 2–10 min each, plus occasional 35–45 min meetings (CTC ₹8–13 LPA). A separate coordination team makes ~100 calls a day (follow-ups, GRN, dispatch, order details, forecasts). Onboarding a new vendor end to end takes ~1 month (~30 days). Inward is 50–60 vehicles/invoices a day, of which 7–8 have a delayed GRN, with revenue impact of ~₹2–3 lakh a day.

Derived from those inputs: GRN 7–8 ÷ 50–60 ≈ 12–16% of inwards delayed. ₹2–3 lakh ÷ 7–8 ≈ ₹25k–43k revenue at risk per delayed GRN, or ≈ ₹60–90 lakh a month (30 days). Agents handling coordination call volume: 100 × ₹12–16 ≈ ₹1,200–1,600 a day ≈ ₹36k–48k a month.

Assumption-based (not a measured result): 25 calls × ~6 min average ≈ 2.5 h a day; if agents take half, ~1.25 h a day ≈ 6 h a week back per manager. CTC ÷ ~1,800 h ≈ ₹450–720/h, so ≈ ₹11k–18k a month of manager time (20 working days).

Target (not a result): onboarding is ~30 days today; Beacon chases documents daily; the target is to halve it.

ROI: One avoided GRN delay (₹25k–43k at risk) pays for roughly 1,500–3,500 agent calls (₹12–16 each).

Headline (measured first): ₹12–16 per agent call · reply p50 ~1.4 s on a noisy phone line · 29 of 30 tasks (n = 10 per level). Business case: one avoided GRN delay protects ₹25–43k (derived from field inputs) · ~6 h a week back per manager (assumption).

## Working prototype link
https://category-desk-32541678980.asia-south1.run.app

Landing page (overview for judges): https://category-desk-site-32541678980.asia-south1.run.app

Judge passcode (form's access / credentials field): PLACEHOLDER: the user pastes the passcode here in the form only. Never put it in this file or any public text. Live calls are the main judge path: enter the passcode, pick an agent and a counterparty, press Call. Calls are passcode-gated to protect the Google Cloud credit budget; the console is readable without it.

## Public GitHub repository
https://github.com/Nandish3010/category-desk

## Demo video link
PLACEHOLDER: upload the recording (YouTube unlisted or public, or Google Drive with "anyone with the link"), then paste the URL here. Script: `demo_video_script.md`.

## Build-journey social post link(s)
PLACEHOLDER: publish `linkedin_post.md` (LinkedIn version and/or the X version), then paste the public post URL(s) here.

## Prototype deck (PDF, 5 MB limit)
/Users/NS/build-with-gemini/submission/prototype/CategoryDesk_PrototypeDeck.pdf (under 5 MB, 15 slides). Editable source: CategoryDesk_PrototypeDeck.pptx in the same folder.

## Placeholders to fill before submitting
Still to fill: the demo video link, the social post link(s) and the judge passcode (pasted only in the form, never in this file). The impact slots are filled; the hours-a-week figure is labelled assumption-based and the onboarding figure is a target, not a result.

## Before you submit
- Replace the PLACEHOLDER values (video link, post link; the passcode goes only in the form's field).
- Open the live link in a private window to confirm it loads, and place one test call with the passcode.
- Everything simulated is labelled in the deck: phone line (through the real Twilio protocol path), email outbox, synthetic data.

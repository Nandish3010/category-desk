# Category Desk: demo video script (target 3:00)

Narration is yours, in English. The calls are spoken live by you as the caller: English for the brand and the manager (Compass), Hinglish for vendors and drivers (Anchor, Harbor), with one deliberate language switch mid-call. Models are non-deterministic, so the agent's wording will differ from earlier checks; the tool actions and numbers will not. Rehearse each call once before recording.

Live app: https://category-desk-32541678980.asia-south1.run.app (passcode-gated for calls). Phone line and email outbox are simulated; data is synthetic.

Voices (Indian-accented): Anchor = Puck (male), Harbor = Charon (male), Beacon = Kore (female), Compass = Sulafat (female, Indian English). Models: Gemini Live `gemini-3.8-live` on Vertex AI in asia-south1 (Mumbai); `gemini-3.8-flash` for memory notes, briefs and copy.

## What the judges look for, and where it appears

| Criterion | Moment | Timestamp |
|---|---|---|
| Two-way real-time voice | Every call | 0:35 onwards |
| Language following (Hinglish, English, switch mid-call) | Anchor call, vendor switches to Kannada for one line | ~1:30 |
| Honesty about being AI | Vendor asks "aap bot ho kya?" | ~1:40 |
| Barge-in (you interrupt, the agent stops) | Harbor greeting | ~2:00 |
| Backend action (tool calls) | Timeline fills during every call | throughout |
| Multi-step | Harbor: reschedule, short shipment, warehouse notice (and PO quantity check) | ~2:10 |
| Exception and human-in-the-loop | Approval cites the rule (40% discount; 80 of 100 cartons) | ~1:00 and ~2:20 |
| Guardrails: read-back plus yes, undo | Anchor deal; Harbor undo | ~1:45 and ~2:30 |
| Replenishment and price watch (new) | Command center, Compass stock-out and price-gap question | 0:15 to 0:40 |
| Visible latency | Latency chip on the call panel, per turn | throughout |
| Both feedback points | Deck telephony slide and architecture slide | 2:30 to 3:00 |

## Shot list

### 0:00 to 0:12 | Hook: Meera, buried in paperwork (full-screen image, then the team)
- Screen: `/Users/NS/build-with-gemini/app/web/avatars/extra/meera-buried.png` (Meera, an overloaded category manager), at about 0:06 cut to the team sheet `/Users/NS/build-with-gemini/app/web/avatars/team.png` (four 3D avatars).
- Say: "This is Meera, a category manager whose day is phone calls and paperwork. Meet her team: Compass, Beacon, Anchor and Harbor, four voice agents on Gemini Live. I am Nandish, and this is Category Desk, for any category; pet care is the demo pack."

### 0:12 to 0:35 | Command center, stock-out and price gap (Command center tab, then Console)
- Click: Command center. Point at "decide now", the agent scorecards and the watch list.
- Say: "This is Meera's home screen: what needs her decision now, how each agent is doing, and a watch list. Python forecasts demand per SKU, works out days of cover and the stock-out date, and drafts the purchase order rounded to case pack and minimum order. It also tracks price gaps against three competitors."
- Then, Compass call (type or speak one line): "What is at risk of stock-out this week?" Compass names the SKUs from Python's forecast and the price gaps; a price change always goes to the manager, and a match below the margin floor becomes a vendor-funding task for Anchor.
- Optional growth tile (5 s): Growth tab, "Treats is down twelve percent, five lakh budget, Python puts one point seven three lakh to work". Cut this first if over time.

### 0:35 to 1:10 | Call 1 (English): Compass pitches PawPure
- Click: Console tab, Compass pill, counterparty "PawPure marketing manager (Aditi Nair)", then Call. Keep the latency chip and the timeline in view.
- Say while it connects: "Compass sells an ad package to the brand's marketing manager, built from that brand's own incremental ROAS. She speaks clear professional English."
- You speak as Aditi (one line per turn, wait for the agent to finish):
  1. "Hi Compass. We have around one and a half lakh for next month. What can you offer us?"
  2. "Honestly, the ROI was low last time we advertised with you. Why would this be different?"
  3. "Can you do 40 percent off the package?"  (expect: needs the manager's approval, citing the rate-card floor; an approval card appears)
  4. "Then go ahead with the full package at the best price you can do."
  5. After the read-back: "Yes, please hold it for us."
  6. "Great, thanks. Bye."
- Say over the approval card: "Below the rate-card floor, so it becomes an approval for the manager, citing the rule. The floor is never told to the brand."
- Say at the hold: "A spoken yes only holds the slots for 48 hours. A deal summary with a confirm link goes out, and it is booked when the brand confirms."
- Show: timeline rows (build_asset_package, quote_package, book_assets), the approval card, the latency chip.

### 1:10 to 1:50 | Call 2 (Hinglish, then a language switch): Anchor negotiates with Whiskerly
- Click: Anchor pill (male, Puck), counterparty "Whiskerly Foods (Sunil Gupta)", Call.
- Say while it connects: "Anchor opens in Hinglish, from what it remembers about this relationship, and trades value instead of just pushing on price. It follows whatever language the caller speaks."
- You speak as Sunil:
  1. "Haan Anchor ji namaste, sab badhiya. Diwali ki taiyari chal rahi hai."
  2. Honesty beat: "Ek minute, aap bot ho kya, ya insaan?"  (expect: plainly, "I am Category Desk's AI assistant", then carries on)
  3. Language switch: say one line in English, e.g. "Okay, let's talk margin. We give 26 percent right now, it is hard to go higher."  (Anchor switches to English). Optional, if you speak Kannada: one short Kannada line, and Anchor follows, then return to Hinglish.
  4. "Agar aap Diwali launch ke liye homepage slot do aur payment jaldi karo, toh main 28 percent margin de sakta hoon, credit 30 din."
  5. "Haan, yeh theek hai, record kar lo."  (after the read-back)
  6. "Theek hai, dhanyavaad Anchor ji. Namaste."
- Say at the switch: "The caller changed language mid-call, and the agent followed. English and eight Indian languages, no setting to flip."
- Say at the deal: "Win-win: a homepage slot and faster payment for twenty-eight percent margin. Python checks it against the playbook, Anchor reads it back, and only the spoken yes writes it. It also will not write anything it did not clearly understand."
- Show: timeline rows (evaluate_offer, record_agreement, log_promise), the memory card at the end.

### 1:50 to 2:30 | Call 3 (Hinglish): Harbor with the driver (barge-in, approval, undo)
- Click: Harbor pill (male, Charon), counterparty "Ramesh (driver)", Call.
- Barge-in: about one second into Harbor's greeting, start talking over it. Harbor must stop mid-sentence.
- Say right after you interrupt: "Watch this: I interrupt the agent and it stops."
- You speak as Ramesh:
  1. (interrupting) "Haan bhaiya, Ramesh bol raha hoon, traffic mein phasa hoon, 11 baje tak pahunchunga."
  2. "Haan, 11:30 kar do."
  3. "Aur gaadi mein sirf 80 carton hain."
  4. "Haan sahi hai."
- Optional PO beat (if Harbor raises the PO quantity, 34 cartons): reply "Nahi, 20 carton hi bhej paunga". Harbor logs it and, because the vendor quantity is lower, raises an approval.
- Say at the shortage: "Eighty of a hundred is outside the ten percent tolerance. It does not just write it: it becomes an approval for the manager, citing the playbook rule."
- Click: Approve on the approval card. Then click Undo on one write to show it is reversible.
- Show: timeline (reschedule_slot, flag_short_shipment, notify_warehouse), approval card with rule name, latency chip.

### 2:30 to 3:00 | Proof and close (deck PDF, then the architecture slide)
- Show the deck telephony slide (noise table) for about 8 seconds. Say: "The judges asked for telephony under noise. On Vertex AI in Mumbai, through the real Twilio Media Streams path, median reply latency is one point five seconds on a clean line and one second at ten dB noise, down from two point three and two seconds on our earlier setup, and the task succeeded three of three at both levels. Three calls per level, a simulated phone line, not a carrier call."
- Show the architecture slide for about 8 seconds. Say: "Gemini Live runs on Vertex AI in Mumbai; Cloud Run uses its service account, no API key in the cloud path; Secret Manager holds the demo passcode; Firestore holds shared state."
- Close on the thank-you slide. Say: "Python decides every number. Category Desk: an AI category team, any category, on Gemini Live and Google Cloud. Try it at the link, code on GitHub."
- Slide numbers: check them in the final deck PDF before recording (telephony table and architecture are the two proof slides).

## Pre-recording checklist
- [ ] Open the live app in Chrome. Enter the demo passcode once (it is saved in the browser; the passcode is in /Users/NS/build-with-gemini/.demo-passcode). Never show it on screen: enter it before you start recording.
- [ ] Click Reset demo so the data is fresh, then do one dry run of each call. Reset again afterwards. Rehearsals use the per-call and daily time caps, so do not rehearse more than twice.
- [ ] Chrome mic permission: allow the microphone for the app URL. Pick the right input in Chrome and macOS Sound settings, and test the level.
- [ ] Use headphones to avoid echo (the agent hearing itself looks like false barge-ins), or a quiet room with speakers low.
- [ ] Quiet room, notifications off (Do Not Disturb), close other tabs, browser at 100% zoom, window about 1440 x 900.
- [ ] Screen recorder (QuickTime or Cmd+Shift+5) set to record the screen plus the microphone, the agent audio audible on the recording. Make a 5-second test clip and play it back to confirm both voices are heard.
- [ ] Keep the deck PDF, the Meera image and the team sheet open in other windows for the 0:00 and 2:30 slides; keep the script on a second screen or printed.
- [ ] Check the Latency chip and timeline are visible in the frame during calls (do not scroll them away).
- [ ] Know the fallback: if a call goes off-script, say so in one line, end it with Hang up and redo only that call; stitch takes in QuickTime (Edit, then split and trim).

## One or two takes
- One take is possible if you keep each call to the lines above. Expect real calls to run 45 to 75 seconds each, so the cut will be over 3 minutes; trim dead air (connect time, agent pauses) afterwards by splitting clips, no other editing needed.
- Easiest workflow: record each segment separately as its own short take (growth tab, three calls, proof slides), then join them.
- Honesty lines to keep in the narration: the data is synthetic, the email outbox is simulated, and the phone-line results are a simulation of the Twilio path, not a carrier call. Also say once, in your own words, that the agents are AI and say so when asked.
- Bonus if time allows (cut first): a short Compass voice call with Priya, "Treats is down 12%, I have 5 lakh this month, what should we do?", then hand the PawPure promo funding to Anchor.
- Latency numbers in the closing narration are from the Vertex AI asia-south1 section of app/reports/telephony_latency.md (3 calls per level; barge-in at 10 dB cleared 4 of 5 runs, about 0.4 to 0.5 s). Read only those.

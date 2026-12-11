# Category Desk: AI category team on Gemini Live

Working spec, 2026-12-01. Built from scratch in this folder; designed to merge into CategoryOS later. All data synthetic.

## 1. What the hackathon actually asks for, and when

| Date (IST) | Phase | What we hand in |
|---|---|---|
| **Thu 3 Dec, 11:59 PM** | Idea Submission | Track choice, 4 text answers (max 1024 chars each), a deck PDF on the **official template**, max 5 MB |
| Fri 4 Dec | Top teams announced | Shortlist from idea evaluation (an **AI evaluation score** is used) |
| (likely 4–6 Dec) | Prototype submission | Working prototype + demo (details not yet published; watch Announcements) |
| 7–13 Dec | Prototype evaluation | |
| 15 Dec | Top teams | |
| 18–19 Dec | Finale | |

Consequence: **by 3 Dec we need a sharp idea + deck, not a working app.** But the prototype window after the shortlist is only ~2–3 days, so the build starts now, in parallel, and the deck uses real screenshots from it if ready.

Official template: https://docs.google.com/presentation/d/11t36O4Rk9FCKSBir6NKc_iDv-tQIrtX3YuQYqInm1Ow (from the Submissions page). Resources tab is empty.

**Track: Voice-Driven Agentic Workflow Automation (Track 2).** Multi-agent, multi-step, exceptions, human approval, workflow visibility: that is Track 2's scoring list almost word for word.

## 2. The product in one line

An **AI category team** that does the category manager's phone work in Hinglish: it reviews growth with the manager, onboards new brands, negotiates with vendors and makes sure goods actually land in the warehouse, with Python enforcing the rules and the manager approving anything outside them.

### Who and where
- **Category manager** at an Indian e-commerce / quick-commerce / retail chain, on the move, phone in hand.
- **Vendors and brand owners** (often MSMEs, more comfortable in Hindi/Hinglish/Tamil).
- **Delivery drivers** (on the road, noisy) and **warehouse inward teams** (dock floor, noisy).

### The friction
- A category manager spends a large part of the day on calls and WhatsApp follow-ups: chasing dispatch, re-booking dock slots, chasing GRNs, haggling terms, chasing missing brand documents.
- These conversations are in Hinglish, happen in noise, and their outcomes are typed into systems late or never → missed slots, late GRNs, stock-outs, margin leakage, slow onboarding.

## 3. The team (agents)

All agents share one engine; each is a **playbook**: persona + goal + tools + rules.

| Agent | Talks to | Goal | Key tools | Rules (enforced in Python) | Goes to the manager when |
|---|---|---|---|---|---|
| **Compass** — Category Lead (orchestrator) | Category manager | Growth review, priorities, approvals, delegation | `get_category_metrics`, `find_assortment_gaps`, `list_brand_applications`, `create_task`, `list_approvals`, `decide_approval` | Only cites numbers returned by tools | (it *is* the manager's interface) |
| **Beacon** — Onboarding | New brand | Complete document checklist, collect basics, go / no-go | `get_application`, `get_doc_checklist`, `mark_doc_promised`, `set_onboarding_status` | Mandatory docs per category (e.g. FSSAI licence for food/treats) | Brand can't supply a mandatory doc |
| **Anchor** — Negotiation | Vendor | Hit target margin / MOQ / payment terms / promo funding | `get_vendor_terms`, `get_targets`, `evaluate_offer`, `record_agreement` | Floor margin, max credit days, MOQ ceiling from the playbook | Offer below floor or outside limits |
| **Harbor** — Inward | Vendor, driver, warehouse lead | PO arrives in its slot, GRN done on time | `get_po`, `update_dispatch`, `get_free_slots`, `reschedule_slot`, `flag_short_shipment`, `notify_warehouse`, `record_grn` | Short-shipment tolerance (e.g. >10% needs approval), slot capacity | Short shipment over tolerance, no slot available |

**Handoff:** the Lead creates a task in a shared task table; the target agent's session starts from that task. Every tool call writes an event to a timeline table.

**Relationship memory (all agents):**
- One memory record per counterparty (vendor, brand, driver, warehouse lead), shared across agents.
- At call end, Gemini writes a structured entry: commitments and promises (with due dates), agreed terms and past offers, open issues, preferences (language, best time to call), tone. Stored in a `memories` table with the call id.
- At call start, the agent loads that counterparty's recent entries + open promises into its instructions, and opens with the relevant one ("Pichli baar aapne Friday tak FSSAI bola tha, mil gaya?").
- Overdue promises surface to Compass as follow-up tasks.
- Within a single long call, Live API session resumption / context compression keeps the thread; across calls, the memory table does.
- Numbers recalled from memory (past margin, past offer) are re-read from the deals table, not from the summary text.

**Trust rules (all agents):**
- Read back every action that changes data, get a spoken yes, then execute.
- Numbers come from tools, never from the model's memory (CategoryOS principle: models talk, Python decides).
- Low-confidence understanding (noise, unclear) → ask again, never guess.
- Every write is undoable from the screen.

## 4. The demo story (one thread through all four agents)

1. **Growth review (Lead ↔ manager):** "Treats category 12% neeche hai, kya karein?" → Lead pulls metrics, spots a grain-free treats gap, and notes that a new brand, *PawPure*, applied last week. Manager: "Onboard karo." → task created.
2. **Onboarding (agent ↔ PawPure):** checklist call; FSSAI licence missing; brand promises it by Friday → doc marked promised, status "Conditional".
3. **Negotiation (Anchor ↔ PawPure):** agent opens from memory of the onboarding call ("Pichli baar aapne Friday tak FSSAI bola tha, mil gaya?"); vendor opens at 22% margin; target 28%, floor 25%. Vendor **interrupts** mid-pitch. Agent trades: 26% + 5% promo funding for the launch month. 26% ≥ floor, so it is within limits, but credit days asked (45) exceed max (30) → **approval** to the manager by voice; manager approves 30 + early-payment discount. Agreement recorded.
4. **Inward (agent ↔ driver, warehouse):** PO raised. Driver on a noisy road: "bhaiya traffic hai, 11 baje tak" → agent finds a free slot at 11:30, reads it back, reschedules. Driver mentions 80 cartons, not 100 → 20% short, over tolerance → approval. Warehouse lead told of the new slot and quantity, GRN requested.
5. **Screen:** timeline of every agent, tool call, approval and status change; latency per turn; transcripts.

Required demo elements covered: two-way live voice ✔ interruption ✔ Hinglish ✔ background noise ✔ real backend actions (mocked DB) ✔ multi-step workflow ✔ exception handling ✔ human-in-the-loop ✔ visible latency ✔ action view ✔.

## 5. Tech stack

- **Voice + reasoning:** Gemini Live API, native-audio model (exact model ID checked in AI Studio on the day), function calling for all tools, server-side voice activity detection for barge-in.
- **Agents:** Google ADK (`LlmAgent` per playbook, live runner), Python 3.12, `uv`.
- **Backend:** FastAPI + WebSocket (browser mic ↔ backend ↔ Gemini Live; API key never in the browser). SQLite with seeded synthetic data.
- **Frontend:** one Next.js (or plain Vite/React) page: call panel (agent picker, mic, live transcript, latency), timeline, approvals inbox, PO / brand / deal cards.
- **Calls** happen in the browser; humans play vendor/driver/warehouse. Phone (Exotel/Twilio) is roadmap.
- **Deploy:** Cloud Run (one service) if the prototype phase requires a URL.
- **Later:** Firestore, Cloud Tasks, telephony, CategoryOS merge.

## 6. Data (synthetic)

- `category_metrics`: treats subcategory sales by week, share, gaps.
- `brand_applications`: PawPure + 2 others, documents provided/missing.
- `playbook.yaml`: margin target/floor, max credit days, MOQ ceiling, short-shipment tolerance, mandatory docs per category.
- `vendors`, `purchase_orders`, `dock_slots`, `tasks`, `approvals`, `events`.

## 7. Build plan

Execution delegated to smaller models; this session plans and reviews.

| Step | What | Done when |
|---|---|---|
| B0 | Get a Gemini API key (AI Studio) into `.env`; verify the Live native-audio model ID and pricing | A 5-line script holds a spoken Hinglish exchange |
| B1 | Repo skeleton, SQLite schema + seed, playbook.yaml, tool functions + tests | `make test` passes, no network |
| B2 | Live engine: WebSocket bridge, one agent, function calling, read-back-then-act, event logging, latency | Talk to the Inward agent in the browser; a reschedule hits the DB |
| B3 | Remaining three playbooks + handoff tasks + approvals | Full demo story runs end to end |
| B4 | Screen polish: timeline, approvals inbox, cards | Demo is readable by a judge without narration |
| B5 | Record demo video, screenshots for deck | |

Order of priority if time runs out: Inward → Negotiation → Lead → Onboarding.

## 8. Idea-phase deliverables (due 3 Dec)

- Text answers: `submission/answers.md` (each ≤ 1024 chars).
- Deck: official template, PDF ≤ 5 MB, ~10 slides: problem, users & setting, solution (team of agents), demo story, architecture, Gemini usage, trust & safety, impact & unit economics, roadmap, team.

## 9. Open decisions

1. Gemini API key: existing AI Studio key, or create one (free tier first)?
2. Team: solo or with teammates (Team Formation is open till 3 Dec)?
3. Impact numbers: use public / estimated figures, or your own experience from category work (stronger, if you can share approximate ones)?

## 10. Prototype additions (decided 2026-12-10)

### Voices
- **Procurement agents (Beacon, Anchor, Harbor)** sound like a local Indian procurement executive: Hinglish by default for Hindi-belt contacts, Indian phone manners ("haan ji", "bhaiya", "sir"), and from the caller's first words they mirror the caller's language (English, Hindi, Kannada, Tamil, Telugu, Malayalam, Marathi, Bengali, Gujarati) and switch mid-call. Backend: Vertex AI (project `category-desk-1210-5423`, Live model `gemini-3.8-live` in asia-south1, text models global; ADC locally, the Cloud Run service account in prod, which needs `roles/aiplatform.user`; `GOOGLE_GENAI_USE_VERTEXAI=0` switches to an AI Studio key). Voices are built-in Gemini voices (the en-in-/hi-in- enterprise voice ids are not available on this backend; unknown names are rejected): Beacon Kore, Anchor Puck, Harbor Charon, Compass Sulafat (placeholder, en-IN). Vendor agents use `language_code` hi-IN as an accent hint; live checks show the model still follows English, Kannada and Malayalam callers (`VENDOR_LANGUAGE_CODE=` drops it). Affective dialog is not supported on Vertex Live yet (rejected with 1007); expressiveness comes from the persona instructions. A distinct prebuilt voice per agent; a rejected voice fails the call instead of falling back.
- **Compass** talks to the category manager in clear, standard professional English (en-IN locale, neutral accent, no Hindi unless the manager switches).

### Relationship-building with vendors (Beacon, Anchor, Harbor)
- Each vendor/brand has a **relationship profile**: contact person and how they like to be addressed, language, best time to call, personal notes they shared (festival, family, a new warehouse), open promises both ways, history of deals and concessions, and a **relationship health score** computed in Python from on-time dispatch %, fill rate, GRN delays, payment disputes, promises kept and call sentiment trend.
- Calls open warmly using that context and the last call ("Pichli baar aap Diwali stock ki baat kar rahe the, kaisa gaya?"), close by restating what each side promised, and follow up on promises.
- Negotiation is **win-win**: Anchor trades non-price value (faster payment, homepage slot, launch support, bigger PO) for margin, and never burns the relationship to win a point. Concessions given and received are logged.
- Console: relationship card per counterparty (health score with its drivers, open promises, last 3 interactions).

### Compass as a growth strategist
Compass must make good growth plans, know which platform assets work and their ROI per brand, decide which products to push, and judge how marketable a product or brand is. Python computes every number; Gemini reasons and explains.
- **Data (synthetic pet category):** platform assets (homepage banner, category-page banner, sponsored search listing, push notification, WhatsApp broadcast, email, app pop-up, influencer post, free sampling in orders, combo/bundle placement) with cost model; brand × asset campaign history (spend, impressions, clicks, orders, revenue, incremental revenue vs baseline); SKU metrics (sales trend, margin, rating, review count, repeat rate, search demand, stock cover, price index vs competitors, content quality score, returns).
- **Tools:** `asset_roi(brand?, asset?)` (ROAS and incremental ROAS, CAC, payback), `best_assets_for(brand)`, `product_push_candidates(subcategory)` (scored list with reasons), `marketability(sku|brand)` (score from demand, margin, rating, repeat, content, price competitiveness, stock, with each driver shown), `growth_plan(subcategory, budget_inr, horizon_weeks)` (target, levers, which SKUs/brands to push on which assets, budget split by incremental ROAS, expected revenue and margin impact, risks, vendor asks to hand to Anchor), `create_task` to hand vendor asks to Anchor/Beacon.
- **Console:** a Growth tab showing the plan Compass built (budget split, push list with marketability scores, asset ROI table per brand).
- Demo moment: manager asks "Treats 12% neeche hai, is mahine ₹5 lakh hai, kya karein?" in English or Hinglish; Compass answers in English with a plan: push 3 SKUs, on the 2 assets with the best incremental ROAS for those brands, ask PawPure for promo funding (task to Anchor), expected impact.

### Compass is the category's salesperson (decided 2026-12-10)
Compass sells in two directions, online, never in person. Python picks targets and computes every number; Gemini pitches and writes.

**1. Sells platform assets to brands (retail media sales).**
- Knows the asset inventory (slots, dates, reach, price), what is still unsold this month, and each brand's past ROI per asset.
- Picks which brands to pitch: high marketability, headroom in the category, good past ROI, unspent co-marketing budget, a launch or festive moment coming.
- Builds a package per brand (e.g. sponsored search 2 weeks + category banner Diwali week + WhatsApp broadcast to a matched segment), with expected reach, orders, ROAS from that brand's own history and the category's benchmarks.
- **Pitches by voice call** to the brand's marketing manager in professional English (switching to Hinglish if they do): leads with their own numbers, handles objections ("ROI kam tha last time" → shows incremental not raw ROAS, offers a smaller test), negotiates package size and price within rate-card floors (Python), books the slots on a spoken yes (read back first), sends a proposal summary. Discounts below the rate-card floor go to the manager for approval.
- Tools: `asset_inventory(month)`, `brand_ad_history(brand)`, `pick_brands_to_pitch()`, `build_asset_package(brand, budget_inr)`, `quote_package(package)`, `book_assets(package, confirmed)`.

**2. Sells products to the right customers online.**
- Finds the right customers from synthetic purchase data: pet type and life stage, breed size, last purchase and repurchase cycle, categories bought, price sensitivity, channel engagement (WhatsApp/push/email opens).
- Matches products to segments (e.g. dog parents who bought chicken treats 25–35 days ago and never tried grain-free → PawPure grain-free treats, first-order combo).
- Writes the message per segment and channel (WhatsApp, push, email, in-app), in English or Hinglish as each segment prefers, with the offer within margin rules.
- Estimates segment size, expected conversion and revenue (Python, from past campaign response rates), "sends" it (simulated send, logged), and later reports results vs prediction.
- Tools: `find_customer_segments(product|brand)`, `segment_profile(segment)`, `recommend_products_for(segment)`, `draft_campaign(segment, product, channel)`, `forecast_campaign(campaign)`, `launch_campaign(campaign, confirmed)`, `campaign_results(campaign)`.

**How it ties into the demo story:** Compass's growth plan for treats → sells PawPure a launch package (sponsored search + WhatsApp to the matched segment) on a voice call → launches the customer campaign to "chicken-treat repeat buyers, no grain-free yet" → Anchor gets the promo-funding ask → Harbor makes sure the stock lands before the campaign goes live.

**Console:** Growth tab gets two panes: Ad sales (inventory sold vs unsold, pipeline of brand pitches, booked revenue) and Customer campaigns (segments, message previews per channel, forecast vs actual).

### Relationship building: insight exchange and escalation to leadership (decided 2026-12-10)
Vendor-facing agents (Beacon, Anchor, Harbor) treat every call as a chance to deepen the relationship, not just close a task.

**Give a small insight, get one back.**
- Each call the agent shares one useful, non-confidential insight from platform data, chosen by Python so it is true and safe to share: e.g. "Aapke 1 kg pack ki search 30% badhi hai is mahine", "Bangalore mein aapka repeat rate category average se upar hai", "Customers reviews mein packaging ki tareef kar rahe hain". Rules: only the vendor's own numbers or anonymised category trends; never another brand's data, margins or prices (playbook rule `no_competitor_data`).
- And asks for one back, naturally: upcoming launches, price changes, capacity or raw-material issues, festive plans, what they see at competitors/offline, their own targets. Answers are saved as **vendor insights** (tagged: launch, pricing, supply risk, festive, competition, target) and surface to Compass for growth plans.

**Plan bigger meetings with their senior management.**
- The agent spots when a relationship is ready for a step up (high health score, growing business, a joint opportunity such as an exclusive launch or annual plan) or needs one (repeated issues).
- It proposes a **leadership meeting** (vendor founder/sales head with our category head), gets the vendor contact to agree a slot, and logs it.
- It prepares a **meeting brief** for our manager: the vendor's business with us (growth, fill rate, ROI on assets), what they've told us (insights), what we want (margin, exclusivity, funding), what they want, and **how to impress them**: the 3 numbers that show the partnership is working for them, a joint growth proposal with the upside in their terms, recognition of what they did well, and pitfalls to avoid. Python assembles the numbers; Gemini writes the brief.
- Tools: `share_insight(vendor)`, `log_vendor_insight(vendor, tag, text)`, `relationship_readiness(vendor)`, `propose_leadership_meeting(vendor, purpose, slot, confirmed)`, `meeting_brief(vendor)`.

**Console:** relationship card adds "insights shared / received" and "next leadership meeting" with a link to the brief.

### Ad-sales pricing by brand type (decided 2026-12-10, from Nandish)
Compass prices every pitch from the rate card using the brand's **type**, computed in Python from data, and knows how to pitch each type and each contact:

| Brand type | How we decide it | Open at | Aim to close | Walk-away (lower needs manager approval) |
|---|---|---|---|---|
| **Premium**: high demand, the slot is worth more to them, strong ROI history | high marketability, high incremental ROAS, unsold demand for the slot, festive/launch moment | rate card +30% (₹130 on ₹100) | +20% (₹120) | rate card (₹100) |
| **Standard**: "just okay", or the brand gains more from the platform than the platform gains from them | average metrics, high dependence on our platform, low growth contribution | +20% (₹120) | rate card (₹100) | rate card (₹100) |
| **Strategic**: brings growth to the platform (new customers, category builder, exclusive/launch partner) | high share of new-customer acquisition, fast growth, exclusives | rate card (₹100) | rate card (₹100) | −20% (₹80) |

- The type, the reasons and the three price points are shown to the manager on screen; the floor is never told to the brand.
- Pitch style adapts to the type and to the contact (founder vs marketing manager vs agency): premium → scarcity and their own ROI; standard → value and our reach, firm on price; strategic → partnership and growth together, flexible.
- Concessions trade value first (extra days, a bonus push notification, bundle) before price.

### Booking: two confirmations (decided 2026-12-10)
1. Spoken yes on the call, after a read-back → the slots are **held** (status `verbal_yes`, held 48 h), not booked.
2. Within 5 minutes of the call Compass **emails** the brand a deal summary (package, dates, price, terms, a confirm link). In the prototype the email goes to an outbox shown in the console (with a real send optional later).
3. The brand confirms by email (prototype: the confirm link / reply) → status `booked` (100%). No confirmation in 48 h → hold released and a follow-up task is created.

### Positioning: a platform tool, any category (decided 2026-12-10)
Category Desk is marketed as a **category-management platform for any e-commerce/quick-commerce category** (FMCG, beauty, electronics accessories, grocery, pet). Pet care is the **demo category pack** (Nandish's background makes it the strongest demo), not the limit. Category specifics (subcategories, SKU attributes, compliance documents, assets, customer attributes like pet type) live in a category pack; agents and tools are category-neutral.

### Leadership meetings both ways (decided 2026-12-10)
- The agent can propose one (as before), **and** the KAM / category manager can ask Compass to set one up ("set up a meeting with PawPure's founder next week").
- The brief adds **presentation prep**: a slide-by-slide outline for the meeting deck, the key points and the story to tell, the numbers for each slide, likely questions with answers, and the ask to close on.

### Growth plan economics (implemented 2026-12-10)
- A growth plan must make money on its own. Budget is placed in ₹1,000 steps on the brand × asset placement whose next rupee earns the most incremental gross margin, and only while that margin exceeds 1 (incremental ROAS × 80% category-focus haircut × brand margin %). Each placement has diminishing returns: marginal incremental ROAS falls by 1/e for every 3× of the brand's usual spend pace on that asset (half the average pace for assets the brand never ran), capped by unsold inventory at rate card.
- If the full budget cannot be deployed profitably Compass says so ("I'd put ₹X of the 5 lakh to work; the rest doesn't pay back"). Plan fields: `recommended_spend_inr`, `held_back_inr`, `advice`, `expected.net_incremental_margin_after_spend_inr` (never negative), and `vendor_cofunding` (upside, shown separately and never added to the plan).
- Synthetic data was moved to realistic Indian pet e-commerce levels so profitable plans are not tiny: SKU gross margins clamped to 25–40%; asset raw ROAS and incrementality raised so the best assets return 4–6× incremental ROAS (WhatsApp, email, push, sponsored search, combo) while homepage banners stay poor; six-month brand × asset history spend ×3 (₹1–3.4 lakh per asset). The demo story (PawPure homepage banner: ~2× raw, ~0.4× incremental) is unchanged.

### Round 3: vendor-facing voice agents (decided 2026-12-10, from voice tests)
- **Language**: `preferred_language` (counterparty profile) sets the opening only; the agent mirrors the caller and asks "Sorry, phir se boliye?" when unsure. **Never act without understanding**: a write needs the facts in the caller's own words or a clear yes after a read-back (checked in code, `grounding.py`, on live vendor calls).
- **One turn at a time**: at most one question per turn; note-taking tools (log_promise, log_vendor_insight, log_concession, share_insight, mark_promise, end_call) are NON_BLOCKING with SILENT responses so they never trigger a new spoken turn; the prompt tells the agent to continue (not restart) after a noise interruption. Start-of-speech sensitivity stays default (LOW cost real barge-in at 10 dB in the earlier VAD tests; `VAD_START_SENSITIVITY=low` is available).
- **No internal jargon** (memory, commitment, tool, limit, lever, playbook, rule ids, status codes). Plain words only.
- **Negotiation craft** (Anchor; Beacon never concedes): open at target, never volunteer a concession, never accept the first counter, concede in half-point steps and only for something in return, hold the floor. Python decides the next move (`evaluate_offer.next_move`); the closing recap is built in Python from the recorded agreement (`record_agreement.recap`) and is the only thing the agent may recite.
- **Beacon**: payment disputes live in a `disputes` table (invoice, amounts, dates, reason, owner, next step) and are explained from `get_dispute`; Beacon can never approve a brand (status approved files a recommendation for the category manager); leadership meetings only for strategic matters or when the readiness check says so.
- **Human speech, honest identity**: short uneven turns, light fillers and backchannels, occasional self-correction, casual confirmations, numbers said the Indian way. If asked whether it is a bot or a person it says plainly it is Category Desk's AI assistant and carries on.

### Round 4: replenishment and competitor price watch (decided 2026-12-11)
- **Replenishment (Compass, Harbor).** Synthetic daily sales history (about 90 days per SKU, weekday pattern, a few trending SKUs) plus stock, purchase orders on the way, vendor lead times, case packs and the negotiated MOQ. Python (`replenishment.py`) forecasts demand (weekday pattern x weighted moving average + trend carried at most 14 days), runs stock down against it counting open POs (days of cover, stock-out date), and computes reorder point (lead-time demand + safety days) and a suggested order rounded UP to the case pack (the vendor MOQ is met on the whole PO). A ranked stock-out list sorts by whether an order placed today would still land too late ("critical"), then sales at risk. Tools: `get_stockout_risks`, `preview_po`, `draft_po` (write, creates a DRAFT PO row, never sent), `submit_po` (write; a PO above the playbook value limit or a line more than 25% from the forecast quantity goes to the manager's approvals citing the rule), and Harbor's `confirm_po_with_vendor` (logs only the quantity in cartons and the dispatch date the vendor says; a quantity beyond the shortage tolerance opens an approval and the PO is not changed). Live calls ground `qty_cartons` like every other quantity.
- **Pricing and competitor watch (Compass).** Three invented competitors per category; price history, our price, margin and an elasticity guess. `pricing.py` reports gaps against the lowest competitor, the margin and weekly margin if we matched, and one action with reasons: match, hold (also when the SKU is about to stock out), promo, raise, or ask the vendor to fund the match when matching would break the margin floor. Tools: `get_price_gaps`, `propose_price_change` (write; ALWAYS goes to approvals with its margin impact, citing the margin floor when the price breaks it). The funding ask comes back as a ready task goal for Anchor (`create_task`).
- **Command center and Growth tab.** Critical stock-outs and urgent price gaps (11% or more) appear in Decide now; the rest in the watch list ("Stock-out risks", "Price gaps"); a compact panel in the Growth tab (`/api/supply`). Packs: the pet-care data lives in `packs/pet_care.py` (`SUPPLY`), beauty has a smaller equivalent, and a pack without it says "not loaded" instead of inventing figures. Tables: `supply_skus`, `supply_vendors`, `price_watch`, `supply_pos`; thresholds in `playbook.yaml` (`replenishment`, `pricing`).

### Vendor performance scorecard

`categorydesk/performance.py::vendor_scorecard(vendor_id)` is the single source of vendor delivery numbers. It is computed on every call from line-level PO history (`po_history`: ordered vs received, promised vs actual dates, GRN date; seeded by `perf_seed.py`, 12 to 14 POs over 90 days per vendor): fill rate (units received / ordered), on-time and in-full (OTIF: PO received on or before the promised date at or above the playbook's in-full percent), on-time, average delay, short shipments, GRN delay, last four weeks vs before, weakest SKUs, open POs at risk and a `chronic` flag. Targets live in the playbook (`performance:` fill 95, OTIF 90) and are spoken in plain words. The read tool `get_vendor_scorecard` is available to Harbor, Anchor (as leverage, never volunteered) and Compass; Harbor raises it with vendor and brand contacts (never drivers or the warehouse) and logs the agreed corrective action as a grounded promise with a due date; Compass runs a vendor performance review call (console: Compass now lists vendor and brand contacts) and mentions a senior conversation only when the scorecard says chronic. The dashboard's per-vendor OTIF, fill and on-time in `overview.py` come from the same function (test: `test_overview_vendor_numbers_equal_the_agent_scorecard`).

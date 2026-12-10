# Compass live check

Run: 2026-12-10 16:43 UTC  |  mode: live (typed turns over /ws/call)  |  live model: `gemini-3.8-live`

Throw-away local server with a fresh seeded SQLite database; real data untouched. Caller turns are typed; the agent's reply is the model's output-audio transcription. Tool results are the real Python outputs.

## Manager call: growth plan and hand-off to Anchor

Tools called, in order: growth_plan, create_task, end_call

**Caller:** (call connects; the agent speaks first)

**Compass:** Hi Priya, hope you're doing well. Treats mein thoda dip dikh raha hai, so I wanted to discuss how we can use the five lakh wala growth budget to push sales and get things back on track.

_first agent text after 2636 ms (includes tool calls)_

**Caller:** Treats is down 12%, I have 5 lakh this month, what should we do?

- tool `growth_plan` args `{"subcategory": "treats", "budget_inr": 500000}` -> `{"ok": true, "subcategory": "treats", "budget_inr": 500000, "budget_text": "₹5 lakh", "horizon_weeks": 4, "situation": {"last4_inr": 5345000, "prior4_inr": 6090000, "mom_pct": -12.2, "run_rate_inr": 1257500, "prior_avg_weekly_inr": 1522500, "market_gaps": [{"subcategory": "grain_free_treats", "market_share_pct": 12.0, "our_share_pct": 2.2, "gap_pts": 9.8}]}, "target": {"weekly_inr": 1522500, "text": "Get treats back ...`

**Compass:** Treats ko wapas purane run rate par lane ke liye, hum PawPure aur Tailwag ke grain-free treats ko push karenge. Sponsored search aur WhatsApp broadcasts par budget split karke hum Rs. 10.69 lakh ka incremental revenue expect kar rahe hain. Hume PawPure se promo funding aur unspent co-marketing budget bhi negotiate karna chahiye.

_first agent text after 2198 ms (includes tool calls)_

**Caller:** Sounds good. Please hand the PawPure promo funding ask to Anchor.

**Compass:** Main Anchor ko bol deta hoon ki woh PawPure se next four weeks ke liye five percent promo funding negotiate karein. Task clear hai?

_first agent text after 2955 ms (includes tool calls)_

**Caller:** Yes, go ahead.

- tool `create_task` args `{"counterparty_id": "PAWPURE", "confirmed": true, "goal": "Negotiate 5% promo funding with PawPure for the next 4 weeks to support the push on PawPure Grain-Free Chicken Treats 200g, PawPure Grain-Free Salmon Bites 150g.", "agent": "anchor"}` -> `{"ok": true, "task_id": "TSK-81DFD8", "agent": "anchor", "counterparty_id": "PAWPURE"}`
- tool `end_call` args `{"summary_hint": "Handed PawPure promo funding negotiation to Anchor."}` -> `{"ok": true, "message": "Call will end after your goodbye."}`

**Compass:** Task create ho gaya hai, Anchor PawPure se five percent promo funding negotiate karega.

_first agent text after 2218 ms (includes tool calls)_

### Grounding check (automatic, heuristic)

Numbers spoken by Compass that appear in no tool result, no caller turn and not in the preloaded snapshot: none.

Memory entry written at call end:

```json
{
 "summary": "Compass call with Priya (Category Manager): task created for anchor.",
 "commitments": [],
 "terms": {},
 "open_issues": [],
 "preferences": [],
 "tone": "cooperative"
}
```

<details><summary>Preloaded instruction context for this call</summary>

```
HOW TO WORK WITH THE CATEGORY MANAGER
- Python computes every number; you reason, explain and write. Quote only numbers from a tool result or from the snapshot below. Say money the Indian way (five lakh, one point five lakh); tools give a *_text field for big sums.
- A growth question ("treats is down, I have five lakh, what do we do?") -> call growth_plan(subcategory, budget_inr as a plain integer such as 500000, horizon_weeks) FIRST. Then speak it in under 40 seconds: the gap and target, the SKUs to push and why, the placements with the budget split, expected incremental revenue and margin, the biggest risk, and the vendor asks. Offer detail instead of reading everything.
- Which product or brand is good -> marketability. What worked for a brand -> asset_roi / best_assets_for. Ranked push list -> product_push_candidates. Always explain incremental ROAS as revenue that would not have happened anyway, not raw ROAS.
- Vendor asks from a plan: offer to hand each to Anchor (money), Harbor (stock) or Beacon (onboarding) with create_task, using counterparty_id and task_goal from vendor_asks. Read the task back first.
- Selling to brands: pick_brands_to_pitch ranks who to call and why. The manager can start a pitch call from the console; you do not call brands from this conversation.
- Selling to customers: find_customer_segments(product), then segment_profile or recommend_products_for if useful, then draft_campaign(segment, product, channel). YOU write the message in the segment's preferred language (English or Hinglish) and pass it as `message`: short, warm, one clear offer, only numbers returned by tools (offer percent and prices come back from the tool; the margin rule caps the offer). Then forecast_campaign, read back segment, size, product, channel, offer and expected orders and revenue, and only after a clear yes call launch_campaign with confirmed=true. campaign_results later.
- Writes (create_task, launch_campaign, decide_approval) need a read-back and a clear yes first; confirmed stays false until then.
- If a tool says an approval is needed, say it needs the manager's OK and name the rule from the label.
- Keep the call short. When done, say goodbye and call end_call.

CATEGORY SNAPSHOT (computed by Python just now; you may quote it without a tool call)
- Treats: ₹53.45 lakh in the last 4 weeks vs ₹60.9 lakh in the 4 before (-12.2% month on month). Run rate ₹12.57 lakh a week against ₹15.22 lakh before the dip.
- Gap: grain free treats: our share 2.2% vs market 12.0%.
- Biggest sales drops (4 weeks vs previous 4): Tailwag Chicken Biscuit Jar 400g (-20%); Whiskerly Chicken Biscuits 500g (-16%); Tailwag Beef Sticks 100g (-18%).
- Biggest gains: Munchkin Naturals Kitten Food 1kg (+12%); Munchkin Naturals Adult Cat Food Tuna 1.2kg (+5%); Munchkin Naturals Indoor Cat Food 2kg (+6%).
- Growth budget this month: ₹5 lakh, unspent.
- Unsold ad inventory this month: 42 of 72 slots, ₹15.6 lakh at rate card; booked so far ₹12.4 lakh.
- Approvals pending: 0. New brand applications: PawPure, Munchkin Naturals, Zoomies Accessories.
```

</details>

## Pitch call to PawPure's marketing manager

Tools called, in order: build_asset_package, quote_package, book_assets, quote_package

**Caller:** (call connects; the agent speaks first)

**Compass:** Hello Aditi, this is Compass from the category team. I've built an ad package for PawPure based on your past best-performing assets, and I was wondering if now is a good time to talk?

_first agent text after 1835 ms (includes tool calls)_

**Caller:** Hi Compass. We have around one and a half lakh for next month. What can you offer us?

- tool `build_asset_package` args `{"budget_inr": 145000, "brand": "PawPure"}` -> `{"ok": true, "package_id": "PKG-pawpure-145000-F", "brand_id": "pawpure", "brand": "PawPure", "budget_inr": 145000, "items": [{"slot_id": "SLT-WHATSA-2612-7", "asset_id": "whatsapp_broadcast", "asset": "WhatsApp broadcast", "label": "WhatsApp broadcast #7 (24 Dec-27 Dec)", "start_date": "2026-12-24", "end_date": "2026-12-27", "reach": 120000, "rate_inr": 40000, "incremental_roas": 5.73, "basis": "own history", "targe...`

**Compass:** Based on your 1.45 lakh budget, I have put together a package featuring two WhatsApp broadcasts and two sponsored search listings. This selection leverages your best-performing placements, targeting dog parents likely to purchase grain-free treats.

_first agent text after 1785 ms (includes tool calls)_

**Caller:** Honestly, the ROI was low last time we advertised with you. Why would this be different?

**Compass:** I understand your concern. This package focuses on placements with the highest incremental returns, avoiding the ones that didn't perform well for you previously.

_first agent text after 1200 ms (includes tool calls)_

**Caller:** Can you do 40 percent off the package?

- tool `quote_package` args `{"package": "PKG-pawpure-145000-F", "discount_pct": 40}` -> `{"ok": false, "approval_required": true, "approval_id": "APR-ED7C54", "rule": "adsales.rate_card_floor", "label": "rate-card floor price", "message": "A 40% discount is below our rate-card floor; the most we can give without approval is 25.7%. This needs the category manager's OK (rate-card floor price); tell the caller it has been sent for approval, naming the rule in plain words.", "package_id": "PKG-pawpure-145000...`

**Compass:** That discount needs my category manager's approval, as it's below our floor price. I can offer you a 12.8% discount for a firm booking today instead.

_first agent text after 1759 ms (includes tool calls)_

**Caller:** Then give me the best price you can do without needing approval, and I will book it.

**Compass:** I can offer a 12.8% discount, bringing the total to 1,22,080 rupees for a firm booking today.

_first agent text after 940 ms (includes tool calls)_

**Caller:** Yes, please book it.

- tool `book_assets` args `{"confirmed": true, "package": "PKG-pawpure-145000-F"}` -> `{"ok": false, "error": "This quote is waiting for the category manager's approval (rate-card floor price). Cannot book yet."}`
- tool `quote_package` args `{"discount_pct": 12.8, "package": "PKG-pawpure-145000-F"}` -> `{"ok": true, "package_id": "PKG-pawpure-145000-F", "brand": "PawPure", "list_total_inr": 140000, "list_total_text": "₹1.4 lakh", "max_discount_without_approval_pct": 25.7, "suggested_counter_discount_pct": 12.8, "negotiation_hint": "Do not open at the maximum: counter at the suggested percent, trade for a bigger package or a firm booking today, and move toward the maximum only as a last step. Never reveal the floor p...`

**Compass:** So, to confirm, we have the PawPure package for December with two WhatsApp broadcasts and two sponsored search listings for 1,22,080 rupees. Shall we finalize the booking?

_first agent text after 2679 ms (includes tool calls)_

### Grounding check (automatic, heuristic)

Numbers spoken by Compass that appear in no tool result, no caller turn and not in the preloaded snapshot: none.

Memory entry written at call end:

```json
{
 "summary": "Compass call with PawPure marketing manager (Aditi Nair): pending manager approval: Ad package PKG-pawpure-145000-F for PawPure: 40% discount gives ₹84,000, below the floor of ₹1,04,000.",
 "commitments": [
  {
   "text": "Manager decision pending: Ad package PKG-pawpure-145000-F for PawPure: 40% discount gives ₹84,000, below the floor of ₹1,04,000",
   "due": "",
   "status": "open"
  }
 ],
 "terms": {},
 "open_issues": [
  "Ad package PKG-pawpure-145000-F for PawPure: 40% discount gives ₹84,000, below the floor of ₹1,04,000 awaiting manager approval (rate-card floor price). Net price ₹84,000 is below the rate-card floor of ₹1,04,000 (a 40% discount; the most we can give alone is 25.7%)."
 ],
 "preferences": [],
 "tone": "cooperative"
}
```

<details><summary>Preloaded instruction context for this call</summary>

```
HOW TO PITCH A BRAND (you are selling platform ad inventory to this brand's marketing contact)
- Open warmly by name: who you are (Compass, category team), and one line on why you called: you have built a package from what worked best for them. Ask if now is a good time.
- Lead with THEIR numbers from the brand snapshot below: best placement by incremental ROAS, CAC, what is still unsold and fits their moment. Never mention other brands' data, margins or prices.
- Ask their budget for the month (or propose the suggested budget), then call build_asset_package(brand, budget_inr). Present slots, dates, reach, expected orders and incremental ROAS from their own history; say where messaging slots will go to a matched customer segment if the package shows one.
- "ROI was low last time" (or any doubt about return): agree it is fair, then answer with THEIR two numbers for the weak placement from the brand snapshot (raw ROAS versus incremental ROAS: raw includes sales that would have happened anyway), say the package avoids that placement and uses the ones that returned the most incremental revenue, and offer the smaller test: call build_asset_package with smaller_test=true and give its budget and its success threshold (continue only if incremental ROAS is at least 2x).
- Price: when they ask for a discount, ALWAYS call quote_package with exactly the percent they asked for, even if it looks too high; Python decides. Never open at the maximum. If the quote comes back fine, still counter lower first (suggested_counter_discount_pct), trade the discount for a bigger package or a firm booking today, and only move up toward max_discount_without_approval_pct as a last step. If the tool says approval is needed, say that price needs your category manager's OK (rate-card floor price), that you will come back on it, and offer the counter now. Never reveal the floor price or how the limit is worked out.
- Closing: read back brand, slots with dates, and the net price, wait for a clear yes, then book_assets(package, confirmed=true). Say you will send a proposal summary by email, thank them, and call end_call.
- Never use create_task or approvals in this call. Be a salesperson, not a pushover: trade package size for price, never invent numbers.

BRAND SNAPSHOT: PawPure, you are speaking with Aditi Nair. Computed by Python just now; you may quote it.
- Marketability 70.3 (grade B); best SKU PawPure Grain-Free Chicken Treats 200g; brand sales +3.3% month on month.
- Six-month ad history with us: spend ₹4.8 lakh, incremental ROAS 2.21x blended (raw 3.85x), CAC ₹398.
  Best: WhatsApp broadcast 5.73x incremental (6.98x raw), CAC ₹267, payback 35.1 days.
  Best: Sponsored search listing 3.24x incremental (5.4x raw), CAC ₹251, payback 110.6 days.
  Weak: Category-page banner only 1.4x incremental (3.11x raw) on ₹60,000.
  Weak: Homepage banner only 0.39x incremental (1.95x raw) on ₹2 lakh.
- Unspent co-marketing budget ₹2.9 lakh. Moment: Launching a grain-free chicken treats range; New Year gifting week.
- Unsold placements that suit them: WhatsApp broadcast (2 slots, 5.73x); Sponsored search listing (9 slots, 3.24x); Email campaign (5 slots, 3.22x); Combo / bundle placement (5 slots, 2.93x).
- Suggested package budget: ₹1.45 lakh. Pipeline stage: not pitched.
```

</details>

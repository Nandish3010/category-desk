# Facts used on the page, with sources

Line numbers are as of 2026-12-11 and may drift. `LC` = app/reports/live_checks.md, `TL` = app/reports/telephony_latency.md.

## Measured (page: hero stats and "Measured" section)
| Shown | Value | Source |
|---|---|---|
| Median reply, clean line | 1516 ms | TL:124 (Vertex section, "clean | 3 | 12 | 1516") |
| Median reply at 10 dB noise | 987 ms (shown as 1.0 s in hero) | TL:125 |
| Task success | 6/6 | TL:124-125 (3/3 clean, 3/3 at 10 dB) and TL:118 ("6 calls") |
| Barge-in clear, clean line | ~326 ms | TL:124 (326); re-measure 329, 335, 919 ms at TL:155 |
| 10 dB interruption cleared 4 of 5 (honest note) | 4/5 | TL:156 |
| Simulated phone line caveat, no PSTN | text | TL:118 and README.md "Telephony" section |
| 4 voice agents | 4 | README.md:9-14 |
| 9 languages (English plus 8 Indian) the vendor agents mirror; English, Kannada, Malayalam confirmed in live checks | 9 | SPEC.md:118 (list: English, Hindi, Kannada, Tamil, Telugu, Malayalam, Marathi, Bengali, Gujarati) |
| 205 automated test functions | 205 | `grep -rhoE "def test_" app/tests \| wc -l` on 2026-12-11; README.md:35 says the suite runs against both stores |

## Film story numbers
| Shown | Source |
|---|---|
| Treats down 12.2%; ₹60.9 lakh to ₹53.45 lakh (4 weeks vs the 4 before); ₹5 lakh growth budget unspent | LC:525, LC:529 |
| New applications PawPure, Munchkin Naturals, Zoomies Accessories | LC:531 |
| Application docs: PawPure FSSAI missing, GST/NOC/lab report received; Zoomies trademark/NOC missing; Munchkin FSSAI renewal receipt promised for 20 Dec | app/categorydesk/packs/pet_care.py:33-35; LC (section b, `mark_doc_promised`, due 2026-12-20) |
| Beacon never approves a brand, meetings only when ready | SPEC.md:205 |
| Whiskerly memory: health 89/100 strong, Pongal pack plan due 14 Dec, Diwali stock, Hosur warehouse, homepage banner given, repeat rate 41% insight | LC:82-86, LC:35 |
| Anchor/Sunil lines, 28% ask, 27.5% offer, 21 days, 25 days + banner, agreed; `get_trade_levers` faster payment 1.0 pts; `record_agreement` text | LC r2 section (~626-700); trade lever text in the tool result at LC ~640 |
| Anchor says it is an AI assistant | LC:697-699 |
| Whiskerly price match leaves 18.9% margin vs 25% floor, vendor funding task | LC:1044, LC:1056 (s1) |
| growth_plan: ₹1.73 lakh to work, ₹3.27 lakh held, ₹6.45 lakh incremental revenue, ₹2.04 lakh gross margin, ₹31,029 net, co-funding +₹86,500, covers 61% of target | LC:470-494 (section d). Labelled "plan forecast, computed by Python" |
| Treats is down 12% / 5 lakh / "rest doesn't pay back" lines | LC:468-480 |
| PO-2042: PawPure Grain-Free Salmon Bites 150g, 34 cartons (408 units), ₹100,931 value, stock expected 2026-12-16 | LC s4 section: PO status line and preloaded context (~1295-1345) |
| Harbor: read-back, `confirm_po_with_vendor` args and result (matches_order false, ordered 34, shortage limit 10%), `log_promise` x2, `end_call` | LC s4 (~1261-1320) |
| 20 of 34 cartons | derived from the vendor saying 20 and the PO saying 34 (same section) |
| APR-66327D, rule inward.short_shipment_tolerance_pct, "Accept vendor quantity on PO-2042: 20 cartons against 34 ordered" | LC:1311 |
| APR-8FBCA4, rule negotiation.margin_floor_pct, "Agreement with PawPure: 23.5% / 30d / MOQ 300" | LC:1310 |
| PawPure marketing: around 1.5 lakh budget, WhatsApp broadcast + sponsored search, quote ₹1.82 lakh opening, held 4 slots ₹1.68 lakh, 48 h hold, deal summary email, booked on confirm | LC:361-438 (section c) |
| Customer WhatsApp messages | NOT from the logs: illustrative sample copy, labelled as such on the page |
| Rules named in Trust tiles: inward.short_shipment_tolerance_pct, negotiation.margin_floor_pct, pricing.manager_review (price 179 to 165, margin 35.0% to 29.5%, APR-57444A) | LC:1310-1311, LC "Round 4 notes" (~1346-1350) |
| "read back and get a yes first" refusal text | LC:53 |
| "numbers spoken that appear in no tool result: none" | LC:68 (a) and the s4/r2 mechanical findings |

## Product claims (no numbers)
README.md:17-35 (guardrails, memory, ad pricing, two-step booking, replenishment, Twilio/Exotel bridge, Cloud Run + Firestore), README.md:44-52 (packs; beauty growth data not loaded), SPEC.md:44-62 (agents, tools, trust rules), SPEC.md:80 (Cloud Tasks, CategoryOS merge as "Later"), SPEC.md:185 (real email send later).
Voices: Compass Sulafat, Beacon Kore, Anchor Puck, Harbor Charon: SPEC.md:118.
Beauty pack names: Glowleaf Botanics, Dermavie Labs, subcategories and documents: app/categorydesk/packs/beauty.py:23-24, 116-126.

## Intentionally not claimed
No uptime, user counts, revenue, or "results". Roadmap items beyond README/SPEC are not invented.

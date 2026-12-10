# Idea submission answers (draft)

Track: Voice-Driven Agentic Workflow Automation

## What is your Idea about? (Explain your solution)

Category Desk is an AI category team that does a category manager's phone work in Hinglish, by voice, on Gemini Live. Four agents share one voice engine: Compass, the lead, reviews growth with the manager and delegates; Beacon onboards new brands and closes document gaps; Anchor negotiates margin, MOQ, credit days and promo funding; Harbor coordinates vendor, driver and warehouse so each PO hits its dock slot and gets its GRN on time. Agents handle interruptions and noise, reply in the caller's language and act through tools. A persistent memory per vendor, driver and brand recalls past calls, promises, agreed terms and preferences, so each call picks up where the last ended and relationships build over time. Python enforces the playbook (margin floor, credit limit, shortage tolerance); anything outside it goes to the manager for spoken approval, citing the rule. Every action is read back, logged and undoable.

## What problem are you trying to solve?

Category managers in Indian retail and e-commerce run their categories on the phone. Their day is spent chasing vendors for dispatch, drivers for arrival times, warehouse teams for GRNs and new brands for missing documents, and haggling terms in between. These conversations happen in Hinglish and regional languages, in noisy docks and on the road, with MSME vendors and drivers who will not use an app or type in English. The outcomes reach systems late or never, and the context lives only in one person's head: missed dock slots, late GRNs, stock-outs, margin given away under pressure, promises forgotten, and new brands that take weeks to go live. A manager who could grow the category is instead a full-time coordinator. Chatbots and English dashboards do not fix this because the work is spoken, multi-party and multilingual.

## Technology Stack being used

Gemini Live API with a native audio-to-audio Gemini model for real-time, interruptible, code-switched voice; Gemini function calling for every action. Google ADK: one agent per role (Compass, Beacon, Anchor, Harbor) with a shared live runner and task handoff. Relationship memory: after each call Gemini writes a structured summary (commitments, agreed terms, open issues, preferences) per counterparty, loaded into the next call's context. Python 3.12 + FastAPI with a WebSocket bridge (key never in the browser). Python rules engine over a YAML playbook: margin floor, credit days, MOQ, shortage tolerance, mandatory documents. SQLite for POs, dock slots, deals, memory, approvals and an event timeline (Firestore in production). Next.js console: live call with latency, timeline, approvals. Cloud Run. Roadmap: telephony (Exotel/Twilio), WhatsApp, CategoryOS integration.

## Impact of your solution

Gives category managers back the hours spent on coordination calls and puts them on growth. Inward: slots confirmed and rescheduled before they are missed, short shipments caught at the gate, GRNs closed same day, fewer stock-outs. Negotiation: no deal crosses the margin floor or credit limit without explicit approval, and the agent remembers every past offer, so margin stops leaking on calls. Relationships: vendors never repeat themselves, promises are followed up, and history survives when a manager changes. Onboarding: document gaps closed by one call instead of days of email. Works in the language vendors and drivers actually speak, bringing MSME suppliers into a digital workflow without an app. Measured by: calls per manager per day, on-time slot and GRN rate, margin vs target, promises kept, days to onboard a brand, latency, languages covered and cost per completed task.

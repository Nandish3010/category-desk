# Build-journey post drafts (public links for the submission form)

## LinkedIn (about 215 words)

Category managers in Indian e-commerce run their category on the phone: chasing vendors, drivers and warehouse teams, and haggling margin in between. In Hinglish, from noisy docks and roads. Most of it never reaches a system.

For the Build with Google Gemini hackathon I built Category Desk: an AI category team on Gemini Live, running on Vertex AI in Mumbai. Four voice agents (Compass, Beacon, Anchor, Harbor) make those calls with Indian-accented male and female voices. Beacon, Anchor and Harbor open in Hinglish and follow the caller (Compass speaks English): if the vendor switches to English or Kannada mid-call, so does the agent. Asked "aap bot ho kya?", they say plainly they are Category Desk's AI assistant.

The team now also forecasts stock-outs and drafts purchase orders, watches competitor price gaps, and tracks vendor performance, all on a manager's command center. Python decides every number, every write needs a read-back and a spoken "yes", and anything outside the playbook becomes an approval.

On a simulated phone line with road and dock noise, median reply latency on Vertex AI is about 1.4 s at every noise level (2.3 s on my earlier setup), tasks succeeded 29 of 30 (10 calls per noise level), and when you talk over the agent it stops in about 0.3 s. The lesson: the model is great at talking and unreliable at numbers, so I stopped letting it touch numbers.

Unit economics: ₹12–16 per agent call · one avoided GRN delay protects ₹25–43k · ~6 h a week back per manager (assumption). One avoided GRN delay (₹25k–43k at risk) pays for roughly 1,500–3,500 agent calls (₹12–16 each).

Live demo and code: https://category-desk-32541678980.asia-south1.run.app and https://github.com/Nandish3010/category-desk

#BuildWithGemini #GeminiLive #VertexAI #VoiceAI #AIAgents #Retail #CloudRun

(Phone line and email outbox are simulated and the data is synthetic; the post says "simulated phone line" so keep that wording if you edit.)

## X / Twitter (under 280 characters, plus link)

Category Desk #BuildWithGemini: 4 Gemini Live voice agents on Vertex AI (Mumbai) do a category manager's phone work. ₹12–16 per agent call · one avoided GRN delay protects ₹25–43k · ~6 h a week back per manager (assumption). https://github.com/Nandish3010/category-desk

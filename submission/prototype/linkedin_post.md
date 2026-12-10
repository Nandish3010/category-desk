# Build-journey post drafts (public links for the submission form)

## LinkedIn (about 225 words)

Category managers in Indian e-commerce run their category on the phone: chasing vendors for dispatch, drivers for ETAs, warehouse teams for GRNs, and haggling margin in between. In Hinglish, from noisy docks and roads. Most of it never reaches a system.

For the Build with Google Gemini hackathon I built Category Desk: an AI category team on Gemini Live, now running on Vertex AI in Mumbai. Four voice agents, Compass (growth and ad sales), Beacon (onboarding), Anchor (negotiation) and Harbor (inward), make those calls. They have Indian-accented male and female voices, open in Hinglish with vendors, and follow the caller: if the vendor switches to English or Kannada mid-call, so does the agent. If someone asks "aap bot ho kya?", it says plainly it is Category Desk's AI assistant, then carries on.

Python decides every number, every write needs a read-back and a spoken "yes", and anything outside the playbook becomes an approval for the manager.

Gemini Live made the part I thought was hardest the easiest: native audio, barge-in and Indian languages in one stream. What took the time was everything around it. I measured a simulated phone line at four noise levels, and in noise the agent twice picked the wrong tool for a short shipment. Making the tool refuse the wrong input fixed it. The lesson: the model is great at talking and unreliable at numbers, so I stopped letting it touch numbers.

Live demo and code: https://category-desk-32541678980.asia-south1.run.app and https://github.com/Nandish3010/category-desk

#BuildWithGemini #GeminiLive #VertexAI #VoiceAI #AIAgents #Retail #CloudRun

(Phone line and email outbox are simulated and the data is synthetic; the post says "simulated phone line" so keep that wording if you edit.)

## X / Twitter (under 280 characters, plus link)

Category Desk for #BuildWithGemini: four Gemini Live voice agents on Vertex AI (Mumbai) doing a category manager's phone work. Indian male/female voices, they follow the caller's language, and say they're AI if asked. Python decides the numbers. https://github.com/Nandish3010/category-desk

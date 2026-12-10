# Your voice — recording script

You record **two files**. Phone voice memo is fine (m4a / wav / mp3 — I convert them).

## Before you record
- Quiet room, no fan/AC noise, no music. Soft furnishings help (bedroom > bathroom).
- Phone 15–20 cm from your mouth, slightly to the side. Don't move it while talking.
- Speak in your **normal phone-call voice** — the way you actually talk to a vendor. Don't "perform".
- No editing, no filters, no noise removal. Google only accepts an **unmodified recording of a real voice**.
- Leave 1 second of silence at the start and end.

---

## File 1 — `consent.m4a` (about 10 seconds)

Read this **exactly, word for word**, in English, in one take. Google checks the words against this sentence, so any change (even an extra "um") makes it fail. If you stumble, start again.

> I am the owner of this voice and I consent to Google using this voice to create a synthetic voice model.

---

## File 2 — `voice_sample.m4a` (about 60–90 seconds)

Read all five parts in one recording, in English, with a short pause between them. Natural pace, your normal accent; small hesitations are fine here.

**1. Opening a call (friendly)**
> Hi Sunil, good morning! This is from the category team. How have you been? All good? Listen, I just needed a couple of minutes on the PawPure order, if that's okay.

**2. Negotiating (calm, firm)**
> Look, I completely understand where you're coming from. But twenty-seven percent is going to be tough for us. If you can be a little flexible on the payment terms, I can speak to my manager and see what we can do. Does that work?

**3. Logistics (quick, practical)**
> Hey, where's the truck right now? We've got the eleven o'clock slot at the warehouse. If you're running late, just tell me now and I'll move it to eleven thirty. How many cartons are on board?

**4. Pitching a brand (professional)**
> Hi Isha, I wanted to walk you through last month's numbers. Your repeat rate is up nicely, and honestly, I think there's a real opportunity for the Diwali campaign. Do you have ten minutes sometime this week?

**5. Closing (warm)**
> Perfect, so that's final then. I'll mail you all the details by this evening. Thanks so much, Sunil, really good talking to you. Let's catch up soon.

---

## Sending them
Save both into this folder: `/Users/NS/build-with-gemini/voice/` (or AirDrop / share them here in chat) and tell me "recorded".

## What happens next
1. I convert both to the format Google needs and create your custom voice on your billed project.
2. I record the same test lines in your cloned voice on Anchor, Harbor and Compass so you can hear where it fits best.
3. You pick the agent. Your voice files stay private: they are excluded from the public GitHub repo.

Note: Google's custom-voice feature is new; some developers report errors when creating voices. If it fails I'll tell you exactly why rather than fall back silently.

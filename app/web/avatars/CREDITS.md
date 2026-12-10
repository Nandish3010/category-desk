# Avatars

Served from `/avatars/` (static mount). Square 512x512 webp, one per voice agent.

- All four (compass, beacon, anchor, harbor .webp) were generated on 2026-12-10/11 with `gemini-3.1-flash-image` via Vertex AI
  (GCP project category-desk-1210-5423) using `app/scripts/gen_avatars.py gen2`, so they share one cute 3D animated-film style (big glossy eyes, round face, blush) and framing
  (the cute Compass/Meera render, `candidates/cute-master.png`, is the style/framing master; the earlier realistic set is in `candidates/old2/`). Compass is Meera (`meta_hackathon/video/assets/meera/meera-waving.png`) and Anchor is
  Arjun (`faceless-channel/assets/avatars/arjun.png`), both the team's original characters, passed as identity references.
  Beacon and Harbor are new characters. Previous versions are kept in `candidates/old/`.
  `extra/meera-buried.png` is the original Meera art, kept for the demo video opener.
- team.png: contact sheet of the four (built by `gen_avatars.py sheet`).

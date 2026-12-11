# Category Desk landing page

Landing page for Category Desk, a generic e-commerce category-management platform run by four Gemini Live voice agents (pet care is the example category pack in the demo data; a beauty pack also exists). Vite + TypeScript, no framework, static output in `dist/`. Sections: the 3D scroll film (replaces the old hero and How it works on desktop), Problems, Cross-category network, Hear a call (replay + voices), Guardrails, Numbers, Stack and roadmap, Try it.

## Develop

```bash
cd landing
npm install
npm run dev          # http://localhost:5173
npm run build        # static output in dist/
npm run preview      # serves dist/ on http://localhost:4173
```

## How the page works

- **The film (desktop):** the top of the page is a pinned 900vh scroll film, a light clay 3D diorama built procedurally with three.js (`src/film/`). Eight shots follow one piece of work through the four agents and Meera: establishing, onboard (Beacon), hand over + KAM call (Anchor), growth plan (Compass), order (PO crate on a conveyor), inward (truck, cartons, approval stamp), sell (parcels to shoppers) and a pull back to a grid of category desks. Everything animated is a pure function of scroll progress, so scrolling back rewinds exactly; only idle life (bobbing cards, drifting packets, voice bars, wheels) runs on the clock.
  - `src/film/layout.ts` positions and builds the static world (one merged, vertex-coloured mesh); `src/film/world.ts` creates the dynamic objects (cards, call tubes, packets, checklist, gauge, bars, truck, cartons); `src/film/story.ts` holds the 8-shot timeline, camera keyframes and subtitles; `src/film/index.ts` is the renderer, scroll mapping and subtitle chrome.
  - three.js is a lazy chunk (`film-*.js`, about 150 KB gzip) loaded with a dynamic import only when `public/gate.js` allows it. DPR is capped at 1.75 and drops to 1 if frames stay above 22 ms; rendering pauses when the film is off screen. Typically 40-70 draw calls.
  - Before the chunk loads a light CSS poster (gradient plus the title) is shown. Debug: `?g=3.5` pins the film at shot 4, mid way.
- **Fallbacks:** under 768px, with `prefers-reduced-motion`, `saveData` or no WebGL, `gate.js` sets `nofilm` before first paint: three.js is never requested, the v3 hero is shown, and #how is the vertical list of seven steps (`src/how.ts`, from `src/data.ts`). If the 3D chunk fails to load the page falls back the same way.
- `src/data.ts` holds the diagram nodes, the 7 steps and the 6 problems (all facts come from `FACTS.md`). `src/diagram.ts` is the v3 2D system diagram, still used by Problems and the fallback hero.
- `src/network.ts`: the cross-category section (`#network`): eight example categories linked by Compass, shopper particles along the links, hover/tap/focus a category for its strongest links and the play (bundle slot, cross-sell ad slot, co-marketing, joint negotiation). Plain SVG + buttons + one rAF loop, so it is also the flat fallback; reduced motion turns off particles and the auto tour. Links and percentages are illustrative.
- `src/problems.ts`: problem chips light a route on the diagram and show the output. `src/call.ts` / `src/audio.ts`: call replay player and voice samples.

## Deploy (not run automatically)

```bash
./deploy.sh --dry-run   # npm ci && npm run build only
./deploy.sh             # build, then gcloud run deploy category-desk-site (asia-south1)
```

The Dockerfile only needs `dist/` and `nginx.conf` (nginx 1.27-alpine on port 8080), so the build runs before docker.

## Set the demo video

The "Watch the 3-minute demo" block (`#demo`, right after the film) is fully hidden until you set the attribute on the one video slot in `index.html`, then rebuild:

```html
<div id="demo-video" class="video" data-youtube="https://youtu.be/XXXXXXXXXXX">
```

A full YouTube URL or the 11 character ID both work. The block then shows a thumbnail and loads a `youtube-nocookie.com` iframe on click. Empty means the block stays hidden.

## Facts

Every number on the page is in `FACTS.md` with its source file and line. The live app is passcode-gated; the page only says "Passcode shared with judges".

## Assets

Avatars from `app/web/avatars` (see `app/web/avatars/CREDITS.md`), voice samples from `app/reports/voice_samples/vertex`, re-encoded to mono 48 kbps mp3 in `public/audio`.

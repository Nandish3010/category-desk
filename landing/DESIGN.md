# Category Desk landing: design system (v4)

**Product:** a generic e-commerce category-management platform. Four Gemini Live voice agents run a category on the phone (Beacon: brand onboarding, Anchor: key accounts, Compass: growth and ads, Harbor: inward and stock); a human category manager (Meera) only approves. Pet care is the example category pack in the demo data; a beauty pack also exists. No category-specific motifs in the visuals.

**Thesis:** show HOW it works. v4 is a scroll film: a light clay 3D diorama where work physically moves between the agents (the v3 2D diagram is kept for Problems and the fallback). Light, fresh, neutral commerce look. No dark sections, no black.

## Colour tokens (CSS custom properties in `src/style.css`)
| token | hex | use |
|---|---|---|
| --bg | #FBFAF6 | page (warm white) |
| --bg-alt | #EEF5F1 | alternate sections (soft mint), idle diagram nodes use #F1F6F3 |
| --surface | #FFFFFF | cards, diagram card |
| --ink | #1F2A2E | text (never pure black) |
| --ink-2 | #55636A | body and muted text (5.6:1 on bg and bg-alt) |
| --line | #DCE3DF | borders |
| --wire | #C2CEC8 | idle wires and drifting dots (slightly darker than line so wires read) |
| --primary | #0E8C7A | focus ring, dots, borders, soft fills |
| --primary-deep | #0A7466 | button fill, links, teal text (white on it 5.7:1; white on #0E8C7A is 4.2:1, below AA) |
| --primary-soft | #D7EFE9 | selected chips, tags |
| --signal | #F26B4F | ONLY work moving: wires, packets, pulse ring, active step bar |
| --signal-deep | #CC4326 | fill behind packet labels (white bold text, 4.8:1) |
| --signal-ink | #C23E22 | signal-coloured text: active step number, active status (AA on white) |
| --ok / --ok-ink | #2E9E6A / #1F7A52 | ok shapes / ok text |
| --warn | #C8513A | warning text and borders |
| agent dots | beacon #14A098, anchor #E5674F, compass #E3A21A, harbor #3B82C4, Meera ink | small dots and labels only, never text |

Buttons: primary filled teal, secondary white with line border. No black fills. Shadow: `0 12px 32px -18px rgba(31,42,46,.25)`.

## Type
Inter Tight 600/700 headings (tight tracking), Inter 400/500/600 body, JetBrains Mono 400/500 for IDs, tool names and rules.

## Layout and motion
- Sections: Nav, Film (pinned, 900vh, 8 shots; replaces Hero and How it works on desktop), Problems, Hear a call (+ the four agents once, small), Guardrails, Numbers, Stack + roadmap, Try it.
- The diagram is built once (`src/diagram.ts`) as an SVG (viewBox 900x640) for wires plus absolutely positioned HTML nodes and packets, scaled with a CSS transform. Phone lines solid, handoffs dashed, data dotted. Packets use CSS `offset-path`.
- One rAF-driven scroll handler; only transform and opacity animate. `prefers-reduced-motion`: no drifting packets, active wires highlighted with a static label, steps still change on scroll.
- Under 768px: no pinning; the steps become a vertical list, each with a from-to chip pair and a short animated wire; problems show their route as chips.

## Motion: the film (v4)
- World: matte clay (`MeshStandardMaterial`, roughness .9), warm-white ground (#F2F8F5 slab on #E4EDE8), one hemisphere light plus one warm directional light with a 1536 PCF-soft shadow map, light fog to the background colour. Palette is the token table above; coral is used only for moving work (packets, call tubes, the margin-floor flash). Agent colours tint desks, headsets and glow rings.
- Shots (scroll-scrubbed, reversible): 1 establishing (dusk peach to morning), 2 Beacon onboards (call tube, checklist with 3 ticks and one pending), 3 hand over and Anchor KAM call (packet, 89/100 gauge, 18.9% bar short of the 25% floor), 4 Compass plan bars, 5 PO-2042 crate on the conveyor, 6 inward (truck, 20 of 34 cartons with 14 ghost slots, APR-66327D stamped by Meera), 7 sell (parcels to shoppers, phones light up, ad slot booked), 8 pull back to a grid of nine category desks.
- Camera: per shot an arrival pose and a drift pose; the camera eases from the previous drift pose to the arrival pose during the first 40% of a shot (`ARRIVE` in `src/film/story.ts`). Object animation uses the shot-local window of the global progress `g` (0..8); scroll progress is lightly smoothed (critically damped) so wheel steps feel filmic but rest on the exact value.
- Chrome: one subtitle (white card, ink text, centred low, fades per shot), shot counter pill with the "Example: pet-care demo pack" tag, a 3px progress bar, and two end-card buttons in shot 8. Nothing else overlays the 3D. IDs and numbers appear only as 3D labels.
- Life when idle: card bob, voice bars on cards that are on a call, drifting packets on idle lanes, pulsing rings on active call tubes, wheels turning with the truck.
- Fallbacks: under 768px, reduced motion, saveData or no WebGL the film is never loaded (the v3 hero and vertical steps are shown). The old v3 pinned diagram motion below applies to the fallback and Problems only.

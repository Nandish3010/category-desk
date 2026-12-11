import { Color } from 'three';
import { Clay } from './clay';
import { C } from './tex';

const mkA = (id: string, name: string, x: number, z: number, col: string) => ({ id, name, x, z, col, ry: Math.atan2(x, z) });
export const AGENTS = [
  mkA('beacon', 'Beacon', -4.8, -2.4, C.beacon),
  mkA('anchor', 'Anchor', 1.2, -4.7, C.anchor),
  mkA('compass', 'Compass', -3.2, 3.7, C.compass),
  mkA('harbor', 'Harbor', 4.7, 2.3, C.harbor),
];
export type AgentId = 'beacon' | 'anchor' | 'compass' | 'harbor';
/* point in a station's local frame (+z faces away from the hub), as a world position */
export const loc = (a: typeof AGENTS[number], lx: number, ly: number, lz: number): [number, number, number] =>
  [a.x + lx * Math.cos(a.ry) + lz * Math.sin(a.ry), ly, a.z - lx * Math.sin(a.ry) + lz * Math.cos(a.ry)];

export const STORES = [
  { id: 'munchkin', name: 'Munchkin Naturals', x: -8.4, z: -10.5, body: '#F5EFE3', a1: '#6FC3B8', a2: '#FFFFFF' },
  { id: 'whiskerly', name: 'Whiskerly Foods', x: -3.6, z: -10.5, body: '#EEF3EE', a1: '#F0C566', a2: '#FFFFFF' },
  { id: 'zoomies', name: 'Zoomies Accessories', x: 1.2, z: -10.5, body: '#EDEFF5', a1: '#B9B2E0', a2: '#FFFFFF' },
  { id: 'pawpure', name: 'PawPure', x: -4.3, z: 8.7, body: '#F6EADF', a1: '#8DB8E0', a2: '#FFFFFF' },
];
export const MEERA = { x: 0, z: 0, top: 0.5, r: 2.1 };
export const WH = { x: 12.4, z: 2.9 };
export const DOCK = { x: 8.4, z: 2.9, top: 0.3 };
export const TRUCK_Z = 6.5, TRUCK_STOP = 8.2;
export const VAULT = { x: -2.7, z: -3.7 };
export const HOUSES: [number, number, string][] = [[-0.6, 10.0, '#F3E7DA'], [1.9, 10.8, '#E7EFEA'], [4.3, 9.8, '#EEE9F4'], [7.0, 10.6, '#F3E7DA'], [0.2, 12.5, '#E7EFEA'], [3.2, 12.7, '#EEE9F4']];
export const PAD = { x: -1.2, z: 4.0, r: 1.1 };
export const SLAB = { cx: 1.0, cz: 0.3, w: 31, d: 27.5 };
export const TILE_DX = 33.5, TILE_DZ = 29.5;
export const CARTON = 0.4;
export const mix = (a: string, b: string, t: number) => '#' + new Color(a).lerp(new Color(b), t).getHexString();

/* pad slot i (0..33): 4 x 3 per layer, three layers */
export function padSlot(i: number): [number, number, number] {
  const l = Math.floor(i / 12), k = i % 12, cx = k % 4, cz = Math.floor(k / 4);
  return [DOCK.x - 0.63 + cx * 0.43, DOCK.top + CARTON / 2 + l * (CARTON + 0.005), DOCK.z - 0.43 + cz * 0.43];
}

function stationLocal(sx: number, col: string) {
  const c = new Clay();
  const soft = mix(col, '#FFFFFF', 0.78);
  c.cyl(sx, 0.04, 0, 1.35, 1.35, 0.08, soft, 40);
  c.box(sx, 0.8, 0, 1.7, 0.12, 0.85, '#F8F4EB', 0.05);
  for (const [lx, lz] of [[-0.72, -0.3], [0.72, -0.3], [-0.72, 0.3], [0.72, 0.3]]) c.box(sx + lx, 0.42, lz, 0.09, 0.74, 0.09, '#D2DBD6', 0.03);
  c.box(sx + 0.52, 0.5, 0, 0.5, 0.6, 0.7, '#E5ECE8', 0.05);
  c.box(sx - 0.15, 0.97, -0.15, 0.1, 0.24, 0.1, '#D2DBD6', 0.03);
  c.box(sx - 0.15, 1.37, -0.17, 0.9, 0.56, 0.05, '#EAF0F3', 0.05);
  c.box(sx - 0.15, 1.15, -0.14, 0.9, 0.08, 0.06, col, 0.02);
  c.box(sx - 0.15, 1.46, -0.14, 0.7, 0.03, 0.02, soft, 0.01);
  c.box(sx - 0.15, 1.38, -0.14, 0.5, 0.03, 0.02, soft, 0.01);
  /* headset */
  c.cyl(sx + 0.5, 0.97, 0.12, 0.03, 0.04, 0.3, '#D2DBD6', 10);
  c.torus(sx + 0.5, 1.2, 0.12, 0.17, 0.025, col, Math.PI);
  c.cyl(sx + 0.33, 1.2, 0.12, 0.07, 0.07, 0.06, col, 14, 0, 0, Math.PI / 2);
  c.cyl(sx + 0.67, 1.2, 0.12, 0.07, 0.07, 0.06, col, 14, 0, 0, Math.PI / 2);
  /* chair */
  c.cyl(sx, 0.5, 0.95, 0.3, 0.3, 0.09, '#E9EEEB', 18);
  c.cyl(sx, 0.25, 0.95, 0.05, 0.05, 0.5, '#CBD5D0', 8);
  c.box(sx, 0.85, 1.2, 0.55, 0.5, 0.08, '#E9EEEB', 0.04);
  return c;
}

function store(c: Clay, s: typeof STORES[number]) {
  const x = s.x, z = s.z;
  c.box(x, 1.0, z, 2.6, 2.0, 2.0, s.body, 0.08);
  c.box(x, 2.1, z, 2.9, 0.18, 2.3, '#DCE6E1', 0.06);
  c.box(x, 0.8, z + 1.02, 0.55, 1.2, 0.06, '#C9D8D2', 0.03);
  for (const dx of [-0.85, 0.85]) c.box(x + dx, 1.15, z + 1.02, 0.7, 0.75, 0.06, '#DCEBF2', 0.04);
  const n = 6, w = 2.7 / n;
  for (let i = 0; i < n; i++) c.box(x - 1.35 + w * (i + 0.5), 1.72, z + 1.38, w, 0.07, 0.8, i % 2 ? s.a2 : s.a1, 0.02, 0, 0.32);
  c.box(x, 2.62, z + 0.7, 2.3, 0.66, 0.1, '#FFFFFF', 0.05);
  c.box(x - 0.9, 2.28, z + 0.7, 0.07, 0.3, 0.07, '#CBD5D0', 0.02); c.box(x + 0.9, 2.28, z + 0.7, 0.07, 0.3, 0.07, '#CBD5D0', 0.02);
}

function tree(c: Clay, x: number, z: number, s = 1) {
  c.cyl(x, 0.3 * s, z, 0.07 * s, 0.09 * s, 0.6 * s, '#D9C7AE', 8);
  c.ball(x, 0.95 * s, z, 0.45 * s, mix(C.teal, '#FFFFFF', 0.62));
  c.ball(x + 0.15 * s, 1.35 * s, z - 0.05 * s, 0.3 * s, mix(C.teal, '#FFFFFF', 0.72));
}

function house(c: Clay, x: number, z: number, col: string) {
  c.box(x, 0.33, z, 0.95, 0.66, 0.85, col, 0.06);
  c.cone(x, 0.9, z, 0.78, 0.5, '#CFE3DB', 4, Math.PI / 4);
  c.box(x, 0.25, z + 0.43, 0.22, 0.4, 0.04, '#C9D8D2', 0.02);
  c.box(x + 0.28, 0.4, z + 0.43, 0.2, 0.2, 0.04, '#DCEBF2', 0.02);
}

/* The static diorama (everything that never moves), as one merged geometry. */
export function buildStatic(): Clay {
  const c = new Clay();
  const g = SLAB;
  c.box(g.cx, -0.25, g.cz, g.w, 0.5, g.d, '#F2F8F5', 0.4);
  c.box(g.cx, 0.01, g.cz, g.w - 1.0, 0.04, g.d - 1.0, '#F7FBF9', 0.02);
  /* roads and plazas */
  c.box(1.0, 0.05, TRUCK_Z, 29, 0.04, 2.0, '#DDE7E2', 0.02);
  for (let x = -12; x < 15; x += 2) c.box(x, 0.075, TRUCK_Z, 0.9, 0.02, 0.08, '#FFFFFF', 0.01);
  c.box(-3.2, 0.05, -8.1, 17, 0.04, 1.4, '#E6EEE9', 0.02);
  c.cyl(0, 0.05, 0, 7.0, 7.0, 0.04, '#E8F0EC', 64);
  c.cyl(0, 0.07, 0, 3.0, 3.0, 0.04, '#E0EAE5', 56);
  AGENTS.forEach((a) => { const s = stationLocal(0, a.col); c.append(s, a.x, 0, a.z, a.ry); });
  STORES.forEach((s) => store(c, s));
  [[-11.5, -5], [-11.2, 1], [-11, 12], [-13, 5.5], [15.4, -6], [15.5, 8.5], [12, 12], [-4.5, 13], [8.8, 13.6], [5.2, -9.3], [8.2, -7.6], [-12.4, -9.5], [10.5, -3.8]].forEach(([x, z], i) => tree(c, x, z, 0.9 + (i % 3) * 0.15));

  /* Meera's desk on the hub platform */
  const M = MEERA;
  c.cyl(M.x, M.top / 2, M.z, M.r, M.r + 0.12, M.top, '#E3ECE7', 56);
  c.cyl(M.x, M.top + 0.01, M.z, M.r - 0.12, M.r - 0.12, 0.03, '#EEF4F0', 56);
  c.box(M.x, M.top + 0.43, M.z + 0.2, 1.9, 0.1, 0.9, '#F8F4EB', 0.04);
  for (const lx of [-0.85, 0.85]) c.box(M.x + lx, M.top + 0.2, M.z + 0.2, 0.09, 0.4, 0.09, '#D2DBD6', 0.03);
  c.box(M.x + 0.5, M.top + 0.6, M.z + 0.0, 0.7, 0.45, 0.05, '#EAF0F3', 0.04);
  /* inbox tray */
  c.box(M.x - 0.65, M.top + 0.55, M.z + 0.35, 0.8, 0.08, 0.6, mix(C.teal, '#FFFFFF', 0.45), 0.03);
  c.box(M.x - 1.04, M.top + 0.62, M.z + 0.35, 0.05, 0.2, 0.6, mix(C.teal, '#FFFFFF', 0.45), 0.02);
  c.box(M.x - 0.26, M.top + 0.62, M.z + 0.35, 0.05, 0.2, 0.6, mix(C.teal, '#FFFFFF', 0.45), 0.02);
  c.box(M.x - 0.65, M.top + 0.62, M.z + 0.64, 0.8, 0.2, 0.05, mix(C.teal, '#FFFFFF', 0.45), 0.02);
  /* Meera, seated behind the desk */
  c.cyl(M.x, M.top + 0.45, M.z - 0.7, 0.3, 0.3, 0.09, '#E9EEEB', 18);
  c.cone(M.x, M.top + 0.95, M.z - 0.55, 0.38, 0.95, mix(C.teal, '#FFFFFF', 0.25), 16);
  c.ball(M.x, M.top + 1.58, M.z - 0.5, 0.25, '#F2D3BE');
  c.ball(M.x, M.top + 1.66, M.z - 0.56, 0.26, '#5A4A44', 1);

  /* data and rules vault, tucked between Beacon and Anchor */
  const V = VAULT;
  for (let i = 0; i < 2; i++) {
    c.box(V.x, 0.4 + i * 0.82, V.z, 1.7, 0.74, 1.3, '#E4ECE8', 0.08);
    c.box(V.x, 0.4 + i * 0.82, V.z + 0.66, 1.4, 0.07, 0.03, i === 1 ? C.teal : '#BFD0C9', 0.01);
    c.box(V.x - 0.5, 0.4 + i * 0.82, V.z + 0.66, 0.12, 0.12, 0.04, C.teal, 0.02);
  }
  c.box(V.x, 1.78, V.z, 0.5, 0.38, 0.28, C.teal, 0.06);
  c.torus(V.x, 2.0, V.z, 0.17, 0.04, '#A9BDB5', Math.PI);
  c.cyl(V.x, 0.03, V.z + 1.9, 0.9, 0.9, 0.06, '#DCE9E3', 36);

  /* warehouse and dock */
  const W = WH;
  c.box(W.x, 1.2, W.z, 4.4, 2.4, 4.4, '#EEF1F4', 0.12);
  c.box(W.x - 0.05, 2.5, W.z, 4.7, 0.2, 4.7, '#D6E1E7', 0.06);
  c.box(W.x - 2.22, 0.95, W.z, 0.08, 1.7, 2.2, '#CFDBE3', 0.04);
  for (let i = 0; i < 4; i++) c.box(W.x - 2.27, 0.35 + i * 0.5, W.z, 0.04, 0.04, 2.2, '#BAC9D2', 0.01);
  c.box(W.x - 2.3, 2.1, W.z, 0.1, 0.3, 2.7, C.harbor, 0.03);
  c.box(DOCK.x + 0.4, DOCK.top / 2, DOCK.z, 2.5, DOCK.top, 2.7, '#E1E8E4', 0.05);
  c.box(DOCK.x + 1.65, 0.42, DOCK.z, 0.08, 0.2, 2.7, '#E6C76B', 0.02);

  /* holo pad where Compass projects the plan */
  c.cyl(PAD.x, 0.07, PAD.z, PAD.r, PAD.r, 0.09, mix(C.compass, '#FFFFFF', 0.82), 44);
  /* shoppers */
  HOUSES.forEach(([x, z, col]) => house(c, x, z, col));
  c.cyl(3.0, 0.03, 11.2, 4.7, 4.7, 0.06, '#E8F0EC', 40);
  return c;
}

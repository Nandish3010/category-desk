import {
  Scene, Group, Mesh, MeshBasicMaterial, MeshStandardMaterial, PlaneGeometry, CircleGeometry, TorusGeometry, SphereGeometry, BoxGeometry, CylinderGeometry,
  TubeGeometry, QuadraticBezierCurve3, CatmullRomCurve3, Vector3, InstancedMesh, Object3D, Color, EdgesGeometry, LineSegments, LineBasicMaterial, RingGeometry,
  HemisphereLight, DirectionalLight, Fog, BufferGeometry, BufferAttribute, Curve, Texture, DoubleSide, Matrix4, Quaternion, Vector2,
} from 'three';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';
import { Clay, clayMat } from './clay';
type THREEV = Vector3;
import { AGENTS, STORES, MEERA, WH, DOCK, TRUCK_Z, TRUCK_STOP, HOUSES, PAD, SLAB, TILE_DX, TILE_DZ, CARTON, VAULT, buildStatic, mix, padSlot, loc } from './layout';
import { C, FONT, MONO, labelTex, makeCanvas, rr, type Canv } from './tex';

export const BG = '#FBFAF6';

/* ---------- tubes you can draw progressively ---------- */
export class Pipe {
  mesh: Mesh; mat: MeshBasicMaterial; curve: Curve<Vector3>; per: number; segs: number;
  constructor(curve: Curve<Vector3>, radius: number, color: string, segs = 56, radial = 6) {
    this.curve = curve; this.segs = segs; this.per = radial * 6;
    this.mat = new MeshBasicMaterial({ color, transparent: true, toneMapped: false, depthWrite: false });
    this.mesh = new Mesh(new TubeGeometry(curve, segs, radius, radial, false), this.mat);
    this.mesh.renderOrder = 2;
    this.set(1);
  }
  set(p: number) {
    const n = Math.max(0, Math.min(this.segs, Math.round(p * this.segs)));
    this.mesh.geometry.setDrawRange(0, n * this.per);
    this.mesh.visible = n > 0;
  }
}
const arc = (a: Vector3, b: Vector3, h: number) => {
  const m = a.clone().lerp(b, 0.5); m.y += h * 2;
  return new QuadraticBezierCurve3(a, m, b);
};

export interface Card { group: Group; cv: Canv; draw: (status: string, calling: boolean, t: number) => void; key: string; base: number }
export interface Call { pipe: Pipe; rings: Mesh[]; waves: Mesh[]; ringMat: MeshBasicMaterial; waveMat: MeshBasicMaterial[]; a: Vector3; b: Vector3 }
export interface Packet { group: Group; body: Mesh; face: Mesh; mat: MeshStandardMaterial }

const flatRing = new RingGeometry(0.1, 0.13, 28);
const unitBox = new BoxGeometry(1, 1, 1);

export function buildWorld(scene: Scene, imgs: Record<string, HTMLImageElement | null>) {
  const bill: Object3D[] = [];
  /* ---- lights and ground ---- */
  scene.background = new Color(BG);
  scene.fog = new Fog(BG, 60, 150);
  const hemi = new HemisphereLight('#FFFFFF', '#EEF5F1', 1.9); scene.add(hemi);
  const sun = new DirectionalLight('#FFF3E4', 2.2);
  sun.position.set(-10, 18, 14); sun.target.position.set(1.0, 0, 1);
  sun.castShadow = true; sun.shadow.mapSize.set(1536, 1536);
  const sc = sun.shadow.camera; sc.left = -19; sc.right = 19; sc.top = 19; sc.bottom = -19; sc.near = 1; sc.far = 60;
  sun.shadow.bias = -0.0006; sun.shadow.normalBias = 0.03; sun.shadow.radius = 4;
  scene.add(sun, sun.target);
  const floor = new Mesh(new PlaneGeometry(900, 900), new MeshStandardMaterial({ color: '#E4EDE8', roughness: 1 }));
  floor.rotation.x = -Math.PI / 2; floor.position.y = -0.52; floor.receiveShadow = true; scene.add(floor);

  /* ---- static clay ---- */
  const mat = clayMat();
  const clay = buildStatic();
  const clayMesh = clay.mesh(mat); scene.add(clayMesh);

  /* ---- tile copies for the pull-back ---- */
  const TILES: [number, number][] = [];
  for (let r = -1; r <= 1; r++) for (let c = -1; c <= 1; c++) if (r || c) TILES.push([c * TILE_DX, r * TILE_DZ]);
  const tiles = new InstancedMesh(clayMesh.geometry, mat, TILES.length);
  tiles.frustumCulled = false; tiles.visible = false; scene.add(tiles);
  const ringI = new InstancedMesh(new TorusGeometry(1.05, 0.05, 6, 40), new MeshBasicMaterial({ color: '#FFFFFF', toneMapped: false }), TILES.length * 4);
  ringI.frustumCulled = false; ringI.visible = false; scene.add(ringI);
  const tilePk = new InstancedMesh(new RoundedBoxGeometry(0.5, 0.34, 0.1, 1, 0.04), new MeshBasicMaterial({ color: C.coral, toneMapped: false }), (TILES.length + 1) * 4);
  tilePk.frustumCulled = false; tilePk.visible = false; scene.add(tilePk);
  const TILE_NAMES = ['Pet care', 'Beauty', 'Electronics', 'Home & kitchen', 'Grocery', 'Fashion', 'Toys', 'Sports', 'Books'];
  const tileLabels: Mesh[] = [];
  const labelOf = (name: string, big: boolean) => {
    const w = big ? 1200 : 1000;
    const tex = labelTex(w, 220, [[name, C.ink, 110, '700']], { bg: C.white, border: C.line, r: 100 });
    const m = new Mesh(new PlaneGeometry(13, 13 * 220 / w), new MeshBasicMaterial({ map: tex, transparent: true, toneMapped: false, fog: false }));
    m.rotation.x = -Math.PI / 2 + 0.0; m.visible = false; scene.add(m); return m;
  };
  /* index 0 = main (Pet care), then the 8 copies */
  const labelPos: [number, number][] = [[0, 0], ...TILES];
  labelPos.forEach((p, i) => { const m = labelOf(TILE_NAMES[i], i === 0); m.position.set(SLAB.cx + p[0], 1.7, SLAB.cz + SLAB.d / 2 - 1.2 + p[1]); tileLabels.push(m); });

  /* ---- station cards (billboards) ---- */
  const CW = 1.4, CH = 1.55;
  function makeCard(id: string, name: string, col: string, x: number, y: number, z: number, avatar: HTMLImageElement | null, monogram?: string): Card {
    const cv = makeCanvas(280, 310);
    const group = new Group(); group.position.set(x, y, z);
    const m = new Mesh(new PlaneGeometry(CW, CH), new MeshBasicMaterial({ map: cv.tex, transparent: true, toneMapped: false, depthWrite: false }));
    m.renderOrder = 5; group.add(m); scene.add(group); bill.push(group);
    const card: Card = { group, cv, key: '', base: y, draw: () => {} };
    card.draw = (status, calling, t) => {
      const g = cv.g, w = 280, h = 310;
      g.clearRect(0, 0, w, h);
      g.fillStyle = 'rgba(31,42,46,.10)'; rr(g, 8, 12, w - 16, h - 14, 34); g.fill();
      g.fillStyle = '#FFFFFF'; rr(g, 6, 6, w - 12, h - 18, 34); g.fill();
      g.strokeStyle = '#DCE3DF'; g.lineWidth = 3; g.stroke();
      g.fillStyle = col; rr(g, 6, 6, w - 12, 16, 8); g.save(); g.clip(); g.fillRect(6, 6, w - 12, 14); g.restore();
      const cx = w / 2, cy = 100, r = 62;
      g.save(); g.beginPath(); g.arc(cx, cy, r, 0, Math.PI * 2); g.clip();
      if (avatar && avatar.complete && avatar.naturalWidth) g.drawImage(avatar, cx - r, cy - r, r * 2, r * 2);
      else { g.fillStyle = mix(col, '#FFFFFF', 0.7); g.fillRect(cx - r, cy - r, r * 2, r * 2); g.fillStyle = C.ink; g.font = `700 64px ${FONT}`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(monogram ?? name[0], cx, cy + 4); }
      g.restore();
      g.beginPath(); g.arc(cx, cy, r + 3, 0, Math.PI * 2); g.strokeStyle = col; g.lineWidth = 6; g.stroke();
      g.fillStyle = C.ink; g.font = `700 36px ${FONT}`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(name, cx, 195);
      /* status line */
      g.font = `600 21px ${FONT}`; g.fillStyle = C.ink2;
      g.fillText(status, cx, 232);
      /* voice bars */
      const n = 9, bw = 8, gap = 6, x0 = cx - (n * bw + (n - 1) * gap) / 2;
      for (let i = 0; i < n; i++) {
        const amp = calling ? 0.25 + 0.75 * Math.abs(Math.sin(t * 7 + i * 1.3) * Math.sin(t * 3.1 + i * 0.7)) : 0.12;
        const bh = 6 + amp * 34;
        g.fillStyle = calling ? col : '#CBD5D0'; rr(g, x0 + i * (bw + gap), 280 - bh / 2 - 8, bw, bh, 4); g.fill();
      }
      cv.tex.needsUpdate = true;
    };
    card.draw('', false, 0);
    return card;
  }
  const cards: Record<string, Card> = {};
  AGENTS.forEach((a) => { cards[a.id] = makeCard(a.id, a.name, a.col, a.x, 2.85, a.z, imgs[a.id]); });
  const meeraCard = makeCard('meera', 'Meera', '#55636A', MEERA.x, MEERA.top + 2.8, MEERA.z - 0.5, null, 'M');
  cards.meera = meeraCard;

  /* glow rings on the floor */
  const rings: Mesh[] = AGENTS.map((a) => {
    const m = new Mesh(new TorusGeometry(1.2, 0.07, 8, 56), new MeshStandardMaterial({ color: a.col, emissive: a.col, emissiveIntensity: 0.25, roughness: 0.6 }));
    m.rotation.x = -Math.PI / 2; m.position.set(a.x, 0.12, a.z); scene.add(m); return m;
  });

  /* ---- signs and tags ---- */
  STORES.forEach((s) => {
    const t = labelTex(880, 210, [[s.name, C.ink, s.name.length > 16 ? 72 : 90, '700']], { bg: null });
    const m = new Mesh(new PlaneGeometry(2.2, 0.525), new MeshBasicMaterial({ map: t, transparent: true, toneMapped: false }));
    m.position.set(s.x, 2.62, s.z + 0.77); scene.add(m);
  });
  const tag = (txt: string, x: number, y: number, z: number, w = 1.9, face = true, sub?: string) => {
    const tw = 520, th = sub ? 150 : 100;
    const t = labelTex(tw, th, sub ? [[txt, C.ink, 44, '700'], [sub, C.ink2, 28, '500']] : [[txt, C.ink, 44, '700']], { bg: '#FFFFFF', border: C.line, r: 40 });
    const g = new Group(); g.position.set(x, y, z);
    g.add(new Mesh(new PlaneGeometry(w, w * th / tw), new MeshBasicMaterial({ map: t, transparent: true, toneMapped: false })));
    scene.add(g); if (face) bill.push(g); return g;
  };
  const tagVault = tag('Data & rules', VAULT.x, 2.75, VAULT.z, 1.7);
  const tagWh = tag('Warehouse', WH.x - 1.0, 3.4, WH.z, 1.7);
  tag('Shoppers', 3.0, 2.3, 10.0, 1.5);
  const floorBadge = (() => {
    const cv = makeCanvas(400, 400), g = cv.g;
    g.fillStyle = '#FFFFFF'; g.beginPath(); g.arc(200, 200, 196, 0, 7); g.fill();
    g.lineWidth = 12; g.strokeStyle = C.teal; g.stroke();
    g.fillStyle = C.teal; rr(g, 150, 150, 100, 78, 14); g.fill();
    g.beginPath(); g.arc(200, 150, 38, Math.PI, 0); g.lineWidth = 14; g.strokeStyle = C.teal; g.stroke();
    g.fillStyle = '#FFFFFF'; g.beginPath(); g.arc(200, 186, 11, 0, 7); g.fill();
    g.fillStyle = C.ink; g.font = `700 52px ${FONT}`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText('25% floor', 200, 292);
    cv.tex.needsUpdate = true;
    const m = new Mesh(new CircleGeometry(0.95, 40), new MeshBasicMaterial({ map: cv.tex, toneMapped: false }));
    m.rotation.x = -Math.PI / 2; m.position.set(VAULT.x, 0.1, VAULT.z + 1.9); m.scale.setScalar(0.9); scene.add(m); return m;
  })();

  /* ---- the team's wiring: permanent lanes between every pair, plus calls to the outside ---- */
  const P = (x: number, y: number, z: number) => new Vector3(x, y, z);
  const wire = '#B9C8C1';
  const AGD = Object.fromEntries(AGENTS.map((a) => [a.id, a]));
  const N: Record<string, Vector3> = {};
  AGENTS.forEach((a) => { N[a.id] = P(a.x, 1.5, a.z); });
  N.meera = P(MEERA.x, MEERA.top + 1.45, MEERA.z + 0.45);
  N.vault = P(VAULT.x, 2.0, VAULT.z + 0.6);
  STORES.forEach((s) => { N[s.id] = P(s.x, 1.5, s.z + 1.5); });
  N.dock = P(DOCK.x + 0.4, 1.7, DOCK.z);
  N.truck = P(TRUCK_STOP + 1.05, 1.9, TRUCK_Z - 0.4);
  const hp = (id: string) => { const h = loc(AGD[id], 0.5, 1.25, 0.12); return P(h[0], h[1], h[2]); };

  interface Lane { key: string; from: string; to: string; curve: Curve<Vector3>; idle: Pipe; hot: Pipe; drawn: number; op: number }
  const laneList: Lane[] = []; const laneBy: Record<string, Lane> = {};
  const addLane = (from: string, to: string, h: number) => {
    const curve = arc(N[from], N[to], h);
    const idle = new Pipe(curve, 0.022, wire, 36, 4); idle.mat.opacity = 0.7; scene.add(idle.mesh);
    const hot = new Pipe(curve, 0.055, C.coral, 40, 6); hot.mat.opacity = 0; hot.set(0); scene.add(hot.mesh);
    const l: Lane = { key: from + '>' + to, from, to, curve, idle, hot, drawn: 0, op: 0 }; laneList.push(l); laneBy[l.key] = l;
  };
  /* every pair of agents (6) */
  addLane('beacon', 'anchor', 0.9); addLane('anchor', 'harbor', 0.9); addLane('harbor', 'compass', 0.9); addLane('compass', 'beacon', 0.9);
  addLane('beacon', 'harbor', 2.4); addLane('anchor', 'compass', 2.4);
  /* each agent to Meera at the hub */
  addLane('beacon', 'meera', 1.0); addLane('anchor', 'meera', 1.0); addLane('harbor', 'meera', 1.0); addLane('meera', 'compass', 1.0);
  /* rules vault */
  addLane('beacon', 'vault', 0.8); addLane('anchor', 'vault', 0.8); addLane('vault', 'compass', 1.0);
  /* outside world */
  addLane('beacon', 'munchkin', 1.1); addLane('anchor', 'whiskerly', 1.1); addLane('compass', 'pawpure', 1.1); addLane('harbor', 'dock', 0.9);

  /* phone calls (coral tubes with travelling rings) */
  const calls: Record<string, Call> = {};
  const ringGeo = new TorusGeometry(0.15, 0.03, 8, 24);
  const callDefs: [string, THREEV, THREEV, number][] = [
    ['munIn', N.munchkin, hp('beacon'), 1.2], ['munOut', hp('beacon'), N.munchkin, 1.2],
    ['whIn', N.whiskerly, hp('anchor'), 1.2], ['whOut', hp('anchor'), N.whiskerly, 1.2],
    ['harOut', hp('harbor'), N.truck, 1.4], ['pawOut', hp('compass'), N.pawpure, 1.2],
  ];
  callDefs.forEach(([id, a, b, h]) => {
    const curve = arc(a, b, h);
    const pipe = new Pipe(curve, 0.07, C.coral, 56, 8); pipe.mat.opacity = 0.0; pipe.set(0); scene.add(pipe.mesh);
    const ringMat = new MeshBasicMaterial({ color: '#FFB5A3', transparent: true, toneMapped: false, depthWrite: false });
    const rs = [0, 1, 2].map(() => { const m = new Mesh(ringGeo, ringMat); m.visible = false; m.renderOrder = 3; scene.add(m); return m; });
    const waveMat = [0, 1].map(() => new MeshBasicMaterial({ color: C.coral, transparent: true, toneMapped: false, depthWrite: false, side: DoubleSide }));
    const ws: Mesh[] = [];
    [a, b].forEach((end) => waveMat.forEach((wm) => { const m = new Mesh(flatRing, wm); m.position.copy(end); m.visible = false; m.renderOrder = 3; scene.add(m); bill.push(m); ws.push(m); }));
    calls[id] = { pipe, rings: rs, waves: ws, ringMat, waveMat, a, b };
  });
  /* approval lane and crate path */
  const crateCurve = arc(P(PAD.x, 1.9, PAD.z), P(AGENTS[3].x, 1.7, AGENTS[3].z + 0.2), 2.4);
  /* small floating chips for what is being said on a call */
  const chip = (txt: string, pos: Vector3, w = 1.7) => {
    const t = labelTex(560, 110, [[txt, C.ink, 46, '700']], { bg: '#FFFFFF', border: C.coral, r: 50 });
    const g = new Group(); g.position.copy(pos); g.visible = false;
    g.add(new Mesh(new PlaneGeometry(w, w * 110 / 560), new MeshBasicMaterial({ map: t, transparent: true, toneMapped: false, depthWrite: false })));
    g.children[0].renderOrder = 6; scene.add(g); bill.push(g); return g;
  };
  const chips = {
    apply: chip('applying to sell', N.munchkin.clone().setY(3.45), 1.9),
    fssai: chip('FSSAI receipt, 20 Dec', N.munchkin.clone().setY(3.45), 2.3),
    pm: chip('price match ask', N.whiskerly.clone().setY(3.45), 1.9),
    fund: chip('vendor-funding ask', N.whiskerly.clone().setY(3.45), 2.1),
    rest: chip('confirm the rest', N.truck.clone().setY(3.1), 1.9),
  };
  const idleN = laneList.length * 2;
  const idleDots = new InstancedMesh(new RoundedBoxGeometry(0.2, 0.14, 0.05, 1, 0.02), new MeshBasicMaterial({ color: '#6FBFB2', toneMapped: false }), idleN);
  idleDots.frustumCulled = false; scene.add(idleDots);

  /* ---- big labelled packets ---- */
  function makePacket(label: string, sub: string | null, w = 1.15, h = 0.62): Packet {
    const group = new Group();
    const pm = new MeshStandardMaterial({ color: C.coral, roughness: 0.8 });
    const body = new Mesh(new RoundedBoxGeometry(w, h, 0.14, 2, 0.06), pm); body.castShadow = false;
    const t = labelTex(512, Math.round(512 * h / w), sub ? [[label, '#FFFFFF', 62, '700'], [sub, '#FFE3DC', 34, '500']] : [[label, '#FFFFFF', 66, '700']], { bg: null });
    const face = new Mesh(new PlaneGeometry(w * 0.94, h * 0.9), new MeshBasicMaterial({ map: t, transparent: true, toneMapped: false }));
    face.position.z = 0.075; group.add(body, face); group.visible = false; scene.add(group); bill.push(group);
    return { group, body, face, mat: pm };
  }
  const pk = {
    docs: makePacket('documents', null, 1.2, 0.5), live: makePacket('brand live', null),
    mcC: makePacket('margin check', null, 1.3, 0.5), mcV: makePacket('margin check', null, 1.3, 0.5),
    ask: makePacket('plan ₹5 lakh', null, 1.3, 0.5), rules: makePacket('25% floor', null, 1.2, 0.5),
    short: makePacket('short 14', 'replan', 1.2, 0.7), apr: makePacket('APR-66327D', '20 of 34', 1.5, 0.78),
  };
  const pkApr = pk.apr;
  /* approval stamp (green) on the APR card */
  const stamp = new Mesh(new CircleGeometry(0.3, 28), new MeshBasicMaterial({ map: (() => { const cv = makeCanvas(128, 128), g = cv.g; g.fillStyle = C.ok; g.beginPath(); g.arc(64, 64, 62, 0, 7); g.fill(); g.strokeStyle = '#fff'; g.lineWidth = 14; g.lineCap = 'round'; g.lineJoin = 'round'; g.beginPath(); g.moveTo(34, 66); g.lineTo(56, 88); g.lineTo(96, 42); g.stroke(); cv.tex.needsUpdate = true; return cv.tex; })(), transparent: true, toneMapped: false }));
  stamp.position.set(0.55, -0.28, 0.1); stamp.visible = false; pkApr.group.add(stamp);

  /* ---- Meera's hand ---- */
  const hand = new Mesh(new SphereGeometry(0.1, 12, 10), new MeshStandardMaterial({ color: '#F2D3BE', roughness: 0.9 }));
  const arm = new Mesh(new CylinderGeometry(0.06, 0.06, 1, 8), new MeshStandardMaterial({ color: mix(C.teal, '#FFFFFF', 0.25), roughness: 0.9 }));
  scene.add(hand, arm);

  /* ---- shot 2: onboarding checklist ---- */
  const checklist = new Group(); checklist.position.set(-9.9, 4.2, -6.4); scene.add(checklist); bill.push(checklist);
  {
    const w = 2.5, h = 2.15; // rows at 150+68i px of 430
    const slab = new Mesh(new RoundedBoxGeometry(w, h, 0.12, 2, 0.1), new MeshStandardMaterial({ color: '#FFFFFF', roughness: 0.9 }));
    checklist.add(slab);
    const cv = makeCanvas(500, 430), g = cv.g;
    g.clearRect(0, 0, 500, 430);
    g.fillStyle = C.ink; g.font = `700 36px ${FONT}`; g.textBaseline = 'middle'; g.textAlign = 'left'; g.fillText('Munchkin Naturals', 34, 44);
    g.fillStyle = C.ink2; g.font = `500 24px ${MONO}`; g.fillText('documents', 34, 84);
    const rows: [string, string?][] = [['GST'], ['NOC'], ['Lab report'], ['FSSAI receipt', 'promised 20 Dec']];
    rows.forEach((r, i) => {
      const y = 150 + i * 68;
      g.fillStyle = r[1] ? '#FFF3DC' : '#F1F6F3'; rr(g, 24, y - 29, 452, 62, 16); g.fill();
      g.fillStyle = C.ink; g.font = `600 30px ${FONT}`; g.fillText(r[0], 128, y + (r[1] ? -8 : 2));
      if (r[1]) { g.fillStyle = '#A8501F'; g.font = `600 22px ${FONT}`; g.fillText(r[1], 128, y + 20); }
    });
    cv.tex.needsUpdate = true;
    const f = new Mesh(new PlaneGeometry(w, h * 430 / 500 * (w / h) * 0 + h), new MeshBasicMaterial({ map: cv.tex, transparent: true, toneMapped: false }));
    f.position.z = 0.07; checklist.add(f);
  }
  const ticks: Group[] = [];
  const tickMat = new MeshBasicMaterial({ color: C.ok, toneMapped: false });
  for (let i = 0; i < 3; i++) {
    const t = new Group();
    const a = new Mesh(new RoundedBoxGeometry(0.1, 0.26, 0.05, 1, 0.02), tickMat), b = new Mesh(new RoundedBoxGeometry(0.1, 0.5, 0.05, 1, 0.02), tickMat);
    a.rotation.z = 0.78; a.position.set(-0.1, -0.06, 0); b.rotation.z = -0.78; b.position.set(0.07, 0, 0);
    t.add(a, b); t.position.set(-0.86, 0.17 - i * 0.34, 0.12); t.userData.s = 0.7; t.visible = false; checklist.add(t); ticks.push(t);
  }
  const pending = new Mesh(new RingGeometry(0.11, 0.17, 24), new MeshBasicMaterial({ color: '#E3A21A', toneMapped: false }));
  pending.position.set(-0.86, 0.17 - 3 * 0.34, 0.12); pending.visible = false; checklist.add(pending);
  const pendDot = new Mesh(new CircleGeometry(0.06, 14), new MeshBasicMaterial({ color: '#E3A21A', toneMapped: false })); pendDot.position.copy(pending.position); pendDot.visible = false; checklist.add(pendDot);

  /* ---- shot 3: vendor memory card with gauge and margin bar ---- */
  const memory = new Group(); memory.position.set(-3.6, 4.6, -8.4); scene.add(memory); bill.push(memory);
  const mem = (() => {
    const w = 4.4, h = 2.0;
    memory.add(new Mesh(new RoundedBoxGeometry(w, h, 0.12, 2, 0.12), new MeshStandardMaterial({ color: '#FFFFFF', roughness: 0.9 })));
    const cv = makeCanvas(880, 400), g = cv.g;
    g.fillStyle = C.ink; g.font = `700 38px ${FONT}`; g.textBaseline = 'middle'; g.textAlign = 'left'; g.fillText('Whiskerly Foods', 44, 46);
    g.fillStyle = C.ink2; g.font = `500 26px ${MONO}`; g.fillText('vendor memory · margin check', 44, 90);
    g.fillStyle = C.ink2; g.font = `600 26px ${FONT}`; g.textAlign = 'center'; g.fillText('relationship health', 200, 372);
    g.textAlign = 'left'; g.fillText('price match asked', 420, 372);
    cv.tex.needsUpdate = true;
    const f = new Mesh(new PlaneGeometry(w, h), new MeshBasicMaterial({ map: cv.tex, transparent: true, toneMapped: false })); f.position.z = 0.07; memory.add(f);
    /* gauge: track + fill */
    const gc = P(-1.45, -0.12, 0.1);
    const pts = (frac: number) => { const a: Vector3[] = []; const n = Math.max(2, Math.round(60 * frac)); for (let i = 0; i <= n; i++) { const th = Math.PI / 2 - (i / 60) * Math.PI * 2; a.push(P(gc.x + Math.cos(th) * 0.55, gc.y + Math.sin(th) * 0.55, gc.z)); } return a; };
    const track = new Mesh(new TubeGeometry(new CatmullRomCurve3(pts(0.999)), 60, 0.085, 8, false), new MeshBasicMaterial({ color: '#E3EAE6', toneMapped: false }));
    const fillCurve = new CatmullRomCurve3(pts(0.89));
    const fillPipe = new Pipe(fillCurve, 0.1, C.ok, 60, 8); fillPipe.mat.opacity = 1; fillPipe.mat.depthWrite = true;
    memory.add(track, fillPipe.mesh);
    const num = labelTex(300, 160, [['89/100', C.ink, 68, '700'], ['strong', C.okInk, 32, '600']], { bg: null });
    const nm = new Mesh(new PlaneGeometry(0.95, 0.5), new MeshBasicMaterial({ map: num, transparent: true, toneMapped: false })); nm.position.set(gc.x, gc.y, 0.14); memory.add(nm);
    /* margin bar: 0..30% over 2.4 units */
    const bx0 = 0.55, bw = 2.4, by = -0.12, sx = bw / 30;
    const track2 = new Mesh(new RoundedBoxGeometry(bw, 0.32, 0.1, 2, 0.1), new MeshBasicMaterial({ color: '#E3EAE6', toneMapped: false })); track2.position.set(bx0 + bw / 2, by, 0.1); memory.add(track2);
    const fillMat = new MeshBasicMaterial({ color: C.teal, toneMapped: false });
    const fill = new Mesh(unitBox, fillMat); fill.position.set(bx0, by, 0.17); fill.scale.set(0.001, 0.26, 0.1); memory.add(fill);
    const floorX = bx0 + 25 * sx;
    const floorLine = new Mesh(unitBox, new MeshBasicMaterial({ color: C.ink2, toneMapped: false })); floorLine.scale.set(0.05, 0.7, 0.14); floorLine.position.set(floorX, by + 0.05, 0.16); memory.add(floorLine);
    const ft = labelTex(300, 90, [['25% floor', C.ink, 44, '700']], { bg: null });
    const flab = new Mesh(new PlaneGeometry(1.0, 0.3), new MeshBasicMaterial({ map: ft, transparent: true, toneMapped: false })); flab.position.set(floorX - 0.15, by + 0.55, 0.14); memory.add(flab);
    const mt = labelTex(420, 120, [['18.9%', C.ink, 80, '700']], { bg: null });
    const mlab = new Mesh(new PlaneGeometry(1.1, 0.31), new MeshBasicMaterial({ map: mt, transparent: true, toneMapped: false })); mlab.position.set(bx0 + 0.6, by - 0.5, 0.14); memory.add(mlab);
    return { fill, fillMat, fillPipe, sx, bx0, by, track, nm, track2, flab, floorLine, mlab };
  })();

  /* ---- shot 4: Compass plan bars on the holo pad ---- */
  const plan = new Group(); plan.position.set(PAD.x, 0.12, PAD.z); scene.add(plan);
  const BAR_K = 0.31;
  const barDefs = [{ v: 1.73, col: C.teal, t: '₹1.73 lakh', s: 'to work', x: -1.0 }, { v: 3.27, col: '#8FB7AB', t: '₹3.27 lakh', s: 'held back', x: 0 }, { v: 6.45, col: C.ok, t: '₹6.45 lakh', s: 'extra revenue', x: 1.0 }];
  const bars = barDefs.map((d) => {
    const m = new Mesh(new RoundedBoxGeometry(0.5, 1, 0.5, 2, 0.07), new MeshStandardMaterial({ color: d.col, roughness: 0.85 }));
    m.scale.y = 0.001; m.position.set(d.x, 0, 0); m.castShadow = true; plan.add(m);
    const g = new Group(); const t = labelTex(380, 150, [[d.t, C.ink, 62, '700'], [d.s, C.ink2, 38, '500']], { bg: '#FFFFFF', border: C.line, r: 34 });
    g.add(new Mesh(new PlaneGeometry(0.95, 0.375), new MeshBasicMaterial({ map: t, transparent: true, toneMapped: false })));
    g.visible = false; scene.add(g); bill.push(g);
    return { mesh: m, label: g, h: d.v * BAR_K, x: d.x };
  });
  const planCap = (() => { const g = new Group(); const t = labelTex(700, 90, [['plan forecast, computed by Python', C.ink2, 38, '600']], { bg: '#FFFFFF', border: C.line, r: 40 }); g.add(new Mesh(new PlaneGeometry(2.7, 0.35), new MeshBasicMaterial({ map: t, transparent: true, toneMapped: false }))); g.visible = false; scene.add(g); bill.push(g); return g; })();

  /* ---- shot 5: PO crate ---- */
  const crate = new Group(); scene.add(crate); crate.visible = false;
  {
    crate.add(new Mesh(new RoundedBoxGeometry(1.3, 0.8, 0.8, 2, 0.07), new MeshStandardMaterial({ color: '#E9D3A8', roughness: 0.9 })));
    const t = labelTex(512, 250, [['PO-2042', C.ink, 92, '700'], ['34 cartons', C.ink2, 58, '600']], { bg: '#FFFFFF', border: C.line, r: 36 });
    const f = new Mesh(new PlaneGeometry(1.05, 0.5), new MeshBasicMaterial({ map: t, transparent: true, toneMapped: false })); f.position.z = 0.405; crate.add(f);
    const f2 = f.clone(); f2.rotation.x = -Math.PI / 2; f2.position.set(0, 0.405, 0); f2.scale.set(0.9, 1.2, 1); crate.add(f2);
  }

  /* ---- shot 6: truck, cartons, ghosts ---- */
  const truck = new Group(); scene.add(truck);
  const wheels: Mesh[] = [];
  {
    const c = new Clay();
    c.box(-0.35, 0.58, 0, 2.2, 0.16, 1.25, '#EEF1F4', 0.05);
    c.box(-0.35, 0.76, 0.62, 2.2, 0.28, 0.05, '#E6ECF0', 0.02); c.box(-0.35, 0.76, -0.62, 2.2, 0.28, 0.05, '#E6ECF0', 0.02);
    c.box(-1.45, 0.76, 0, 0.05, 0.28, 1.25, '#E6ECF0', 0.02);
    c.box(1.05, 0.72, 0, 0.95, 0.9, 1.2, C.harbor, 0.12);
    c.box(1.28, 0.95, 0, 0.5, 0.36, 1.1, '#E4F0F8', 0.06);
    c.box(-0.35, 0.5, 0, 2.2, 0.06, 0.08, mix(C.harbor, '#FFFFFF', 0.4), 0.01);
    const m = c.mesh(clayMat()); truck.add(m);
    const wg = new CylinderGeometry(0.27, 0.27, 0.22, 20), wm = new MeshStandardMaterial({ color: '#A9B8B1', roughness: 0.9 });
    [[-1.0, 0.7], [-1.0, -0.7], [1.0, 0.7], [1.0, -0.7]].forEach(([x, z]) => { const w = new Mesh(wg, wm); w.rotation.x = Math.PI / 2; w.position.set(x, 0.27, z); w.castShadow = true; truck.add(w); wheels.push(w); });
  }
  truck.position.set(-30, 0.05, TRUCK_Z);

  const NC = 20;
  const cartonMat = new MeshStandardMaterial({ color: '#E9D3A8', roughness: 0.9 });
  const cartons = new InstancedMesh(new RoundedBoxGeometry(CARTON, CARTON, CARTON, 1, 0.03), cartonMat, NC);
  cartons.castShadow = true; cartons.frustumCulled = false; scene.add(cartons);
  const tape = new InstancedMesh(new BoxGeometry(CARTON * 0.22, 0.012, CARTON * 1.01), new MeshBasicMaterial({ color: '#D6B87F', toneMapped: false }), NC);
  tape.frustumCulled = false; scene.add(tape);
  const flaps = new InstancedMesh(new BoxGeometry(CARTON, 0.02, CARTON * 0.5), new MeshStandardMaterial({ color: '#DCC391', roughness: 0.9 }), NC * 2);
  flaps.frustumCulled = false; flaps.visible = false; scene.add(flaps);
  const ghosts = new LineSegments(buildGhostGeo(), new LineBasicMaterial({ color: '#6F8A80', transparent: true, opacity: 0.0 }));
  ghosts.frustumCulled = false; scene.add(ghosts);
  const apr = pkApr;

  /* ---- shot 7: parcels, houses' phones ---- */
  const parcels = new InstancedMesh(new RoundedBoxGeometry(0.3, 0.22, 0.26, 1, 0.03), new MeshStandardMaterial({ color: '#EBD8B0', roughness: 0.9 }), 10);
  parcels.frustumCulled = false; parcels.castShadow = true; parcels.visible = false; scene.add(parcels);
  const phones = new InstancedMesh(new RoundedBoxGeometry(0.2, 0.34, 0.035, 1, 0.015), new MeshBasicMaterial({ color: '#FFFFFF', toneMapped: false }), HOUSES.length);
  phones.frustumCulled = false; scene.add(phones);
  const phoneGlow = new InstancedMesh(new CircleGeometry(0.34, 20), new MeshBasicMaterial({ color: '#FFFFFF', transparent: true, opacity: 0.55, toneMapped: false, depthWrite: false }), HOUSES.length);
  phoneGlow.frustumCulled = false; scene.add(phoneGlow);
  const adBadge = (() => {
    const g = new Group(); const t = labelTex(460, 130, [['ad slot booked', '#FFFFFF', 54, '700']], { bg: C.ok, r: 60 });
    g.add(new Mesh(new PlaneGeometry(1.6, 0.45), new MeshBasicMaterial({ map: t, transparent: true, toneMapped: false })));
    g.position.set(STORES[3].x, 3.7, STORES[3].z + 1.0); g.visible = false; scene.add(g); bill.push(g); return g;
  })();

  function buildGhostGeo() {
    const base = new EdgesGeometry(new BoxGeometry(CARTON, CARTON, CARTON)).attributes.position; const pos: number[] = [];
    for (let k = 0; k < 14; k++) { const s = padSlot(20 + k); for (let i = 0; i < base.count; i++) pos.push(base.getX(i) + s[0], base.getY(i) + s[1], base.getZ(i) + s[2]); }
    const g = new BufferGeometry(); g.setAttribute('position', new BufferAttribute(new Float32Array(pos), 3)); return g;
  }

  return {
    scene, bill, hemi, sun, floor, clayMesh, tiles, ringI, tilePk, TILES, tileLabels, cards, rings, calls, laneList, laneBy, crateCurve, chips, idleDots, pk, pkApr, stamp, hand, arm, checklist, ticks, pending, pendDot, memory, mem, plan, bars, planCap, crate, truck, wheels, cartons, tape, flaps, ghosts,
    parcels, phones, phoneGlow, adBadge, floorBadge, apr, tagWh, tagVault, N,
  };
}
export type World = ReturnType<typeof buildWorld>;

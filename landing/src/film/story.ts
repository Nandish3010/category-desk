import { Fog, Vector3, Object3D, Color, Matrix4, Quaternion, Euler, PerspectiveCamera } from 'three';
import type { World, Call } from './world';
import { AGENTS, MEERA, DOCK, TRUCK_Z, TRUCK_STOP, HOUSES, PAD, SLAB, CARTON, padSlot } from './layout';
import { C } from './tex';

export const SUBS = [
  'Four AI agents that run an e-commerce category, on the phone.',
  'Beacon onboards the brand and chases what’s missing.',
  'Anchor remembers the vendor and holds the margin floor.',
  'Compass turns ₹5 lakh into a plan.',
  'The plan becomes a purchase order.',
  'Harbor catches the shortfall. Meera decides in one tap.',
  'Stock lands. Compass sells it.',
  'Categories grow each other. Compass finds the links.',
];
export const SHOTS = SUBS.length;

const cl = (x: number) => (x < 0 ? 0 : x > 1 ? 1 : x);
const ss = (a: number, b: number, x: number) => { const t = cl((x - a) / (b - a)); return t * t * (3 - 2 * t); };
const lin = (a: number, b: number, x: number) => cl((x - a) / (b - a));
const ease = (t: number) => t * t * t * (t * (t * 6 - 15) + 10);
const back = (t: number) => { const c1 = 1.8, c3 = c1 + 1; const x = cl(t) - 1; return 1 + c3 * x * x * x + c1 * x * x; };
const win = (g: number, a: number, b: number, c: number, d: number) => ss(a, b, g) * (1 - ss(c, d, g));

/* ---------- camera ---------- */
type V3 = [number, number, number];
interface Pose { p: V3; t: V3 }
const at = (t: V3, off: V3): Pose => ({ t, p: [t[0] + off[0], t[1] + off[1], t[2] + off[2]] });
const POSES: { a: Pose; b: Pose }[] = [
  { a: at([-6.1, 2.3, -1.1], [5.3, 17.7, 22.1]), b: at([-5.4, 2.3, -1.0], [4.8, 15.9, 19.9]) },
  { a: at([-4.2, 1.7, -5.6], [3.7, 12.3, 15.3]), b: at([-3.9, 1.7, -5.2], [3.4, 11.4, 14.3]) },
  { a: at([-1.4, 2.3, -6.4], [3.5, 11.6, 14.6]), b: at([-1.0, 2.3, -6.1], [3.3, 10.8, 13.6]) },
  { a: at([0.5, 1.5, 1.8], [3.4, 11.4, 14.3]), b: at([0.8, 1.5, 2.1], [3.2, 10.6, 13.3]) },
  { a: at([4.7, 1.3, 3.4], [3.9, 13.0, 16.2]), b: at([5.0, 1.3, 3.8], [3.6, 12.1, 15.0]) },
  { a: at([4.8, 1.6, 3.7], [3.8, 12.7, 15.9]), b: at([5.1, 1.6, 4.0], [3.5, 11.8, 14.8]) },
  { a: at([1.9, 1.8, 7.5], [3.6, 12.1, 15.0]), b: at([2.2, 1.8, 7.8], [3.4, 11.2, 14.0]) },
  { a: at([1.0, 0, 17], [0, 140, 98]), b: at([1.0, 0, 17], [0, 140, 98]) },
];
/* how much of the frame width each shot's labelled subjects fill at 16:10 (drives the narrow-window pull-back) */
const FILL = [0.97, 0.78, 0.56, 0.68, 0.92, 0.92, 0.95, 1.0];
const lerp3 = (a: V3, b: V3, k: number, o: Vector3) => o.set(a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k);
const _p = new Vector3(), _t = new Vector3(), _p2 = new Vector3(), _t2 = new Vector3();
const ARRIVE = 0.4;
function poseAt(g: number, pos: Vector3, tgt: Vector3) {
  const i = Math.min(SHOTS - 1, Math.floor(g)), u = g - i, P = POSES[i];
  if (i === 0) { const k = ease(u); lerp3(P.a.p, P.b.p, k, pos); lerp3(P.a.t, P.b.t, k, tgt); return; }
  const prev = POSES[i - 1].b;
  if (u < ARRIVE) {
    const k = ease(u / ARRIVE);
    lerp3(prev.p, P.a.p, k, pos); lerp3(prev.t, P.a.t, k, tgt);
  } else {
    const k = ss(0, 1, (u - ARRIVE) / (1 - ARRIVE));
    lerp3(P.a.p, P.b.p, k, pos); lerp3(P.a.t, P.b.t, k, tgt);
  }
  if (i === SHOTS - 1) { /* pull back: one long smooth crane, no stop */
    const k = ease(lin(0, 0.62, u));
    lerp3(prev.p, P.a.p, k, pos); lerp3(prev.t, P.a.t, k, tgt);
  }
}

/* ---------- scratch ---------- */
const dummy = new Object3D();
const _c = new Color();
const v = new Vector3(), v2 = new Vector3();
const QX = new Quaternion().setFromAxisAngle(new Vector3(1, 0, 0), Math.PI / 2), _qs = new Quaternion(), AY = new Vector3(0, 1, 0);

function placeAlong(o: Object3D, curve: { getPoint(t: number, t2: Vector3): Vector3 }, k: number, lift = 0) {
  curve.getPoint(cl(k), v); o.position.set(v.x, v.y + lift, v.z);
}

function driveCall(c: Call, g: number, a: number, b: number, c2: number, d: number, t: number, cam: PerspectiveCamera) {
  const draw = ss(a, b, g), on = draw * (1 - ss(c2, d, g));
  c.pipe.set(draw);
  c.pipe.mat.opacity = on > 0 ? 0.35 + 0.65 * on : 0;
  const act = on > 0.02 && draw >= 0.999 || (on > 0.02 && draw > 0.3);
  c.rings.forEach((r, k) => {
    r.visible = act;
    if (!act) return;
    const f = (t * 0.45 + k / 3) % 1; const p = f * Math.max(0.02, draw);
    c.pipe.curve.getPoint(p, v); r.position.copy(v);
    c.pipe.curve.getTangent(p, v2); dummy.position.copy(v); dummy.lookAt(v.x + v2.x, v.y + v2.y, v.z + v2.z); r.quaternion.copy(dummy.quaternion);
    const s = 0.8 + 0.5 * Math.sin(f * Math.PI); r.scale.setScalar(s);
  });
  c.ringMat.opacity = on * 0.9;
  c.waves.forEach((w, k) => {
    const endIdx = k < 2 ? 0 : 1; const vis = on > 0.02 && (endIdx === 0 || draw > 0.95);
    w.visible = vis; if (!vis) return;
    const f = (t * 0.9 + (k % 2) * 0.5) % 1; w.scale.setScalar(1 + f * 3.2); w.quaternion.copy(cam.quaternion);
    c.waveMat[k % 2].opacity = 0.9 * (1 - f) * on;
  });
}

const BED = (k: number): [number, number, number] => {
  const layer = 1 - Math.floor(k / 10), j = k % 10;
  return [-1.2 + (j % 5) * 0.42, 0.66 + CARTON / 2 + layer * (CARTON + 0.005), ((Math.floor(j / 5)) - 0.5) * 0.44];
};

const HT = [2, 1, 3];
/* a card is only on screen while its agent matters to the beat (keeps every label inside the frame) */
const CARD_WIN: Record<string, [number, number][]> = {
  beacon: [[0, 4.1]], anchor: [[0, 4.1]], compass: [[0, 6.98]], harbor: [[0, 6.98]], meera: [[0, 1.0], [3.0, 6.1]],
};
const lastDraw: Record<string, number> = {}; const lastKey: Record<string, string> = {};

export function update(W: World, g: number, t: number, cam: PerspectiveCamera) {
  const i = Math.min(SHOTS - 1, Math.floor(g)), u = g - i;

  /* camera */
  poseAt(g, _p, _t);
  const aspect = cam.aspect; const fa = i === 0 ? FILL[0] : FILL[i - 1] + (FILL[i] - FILL[i - 1]) * ease(Math.min(1, u / ARRIVE));
  const wide = Math.min(3.2, Math.max(1, (fa * 1.02 * 1.72) / aspect));
  if (wide > 1) { _p.sub(_t).multiplyScalar(wide); _p.add(_t); }
  cam.position.copy(_p); cam.lookAt(_t);
  cam.updateMatrixWorld();

  /* light: dusk to morning in shot 1 */
  const m = 1;
  W.hemi.intensity = 2.0 + 0.1 * m;
  W.hemi.color.set('#FFFFFF').lerp(_c.set('#FFF6F0'), 1 - m);
  W.sun.intensity = 1.9 + 0.3 * m;
  W.sun.color.set('#FFEBD8').lerp(_c.set('#FFF3E4'), m);
  W.sun.position.set(-10 - 8 * (1 - m), 12 + 6 * m, 14 - 2 * (1 - m));
  const bg = _c.set('#FBFAF6');
  (W.scene.background as Color).copy(bg); (W.scene.fog as Fog).color.copy(bg);
  const pull = ss(6.9, 7.8, g);
  (W.scene.fog as Fog).near = (60 + 140 * pull) * wide; (W.scene.fog as Fog).far = (150 + 600 * pull) * wide;

  /* ---- status lines per agent ---- */
  const sched: Record<string, [number, string, number?][]> = {
    beacon: [[0, 'ready'], [1.03, 'on call · English', 1], [1.26, 'checking vault'], [1.46, 'checked'], [1.72, 'brand live sent'], [1.8, 'calling back', 1], [1.98, 'ready']],
    anchor: [[0, 'ready'], [1.9, 'got brand live'], [2.03, 'on call · Hinglish', 1], [2.14, 'margin check'], [2.62, 'holding the floor'], [2.66, 'calling back', 1], [2.98, 'ready']],
    compass: [[0, 'ready'], [2.2, 'margin check'], [3.04, 'asked for a plan'], [3.2, 'planning'], [4.0, 'PO-2042 sent'], [4.7, 'ready'], [5.62, 'replanning'], [5.9, 'ready'], [6.14, 'on call · English', 1], [6.92, 'ready']],
    harbor: [[0, 'ready'], [4.6, 'received PO'], [4.9, 'truck arriving'], [5.3, 'counting inward'], [5.56, 'short 14'], [5.7, '1 approval'], [5.9, 'on call · Hinglish', 1], [6.12, 'read-back done']],
    meera: [[0, 'approves'], [3.04, 'asks for the plan'], [3.4, 'approves'], [5.7, '1 approval'], [5.86, 'approved']],
  };
  const ids = ['beacon', 'anchor', 'compass', 'harbor', 'meera'];
  const calling: Record<string, boolean> = {};
  ids.forEach((id, k) => {
    let cur = sched[id][0];
    for (const e of sched[id]) if (g >= e[0]) cur = e;
    const s = cur[1], call = !!cur[2]; calling[id] = call; const key = s + call;
    const card = W.cards[id];
    card.group.position.y = card.base + Math.sin(t * 1.5 + k * 1.3) * 0.05;
    let cw = 0;
    for (const [a, b] of CARD_WIN[id]) cw = Math.max(cw, (a <= 0 ? 1 : ss(a, a + 0.08, g)) * (1 - ss(b - 0.08, b, g)));
    card.group.visible = cw > 0.01;
    card.group.scale.setScalar(Math.max(0.001, cw) * (1 + 0.3 * (1 - ss(0.5, 1.3, g))));
    if (key !== lastKey[id] || (call && t - (lastDraw[id] ?? 0) > 0.07)) { card.draw(s, call, t); lastKey[id] = key; lastDraw[id] = t; }
  });
  W.rings.forEach((r, k) => {
    const active = calling[ids[k]]; const mat = r.material as any;
    mat.emissiveIntensity = active ? 0.7 + 0.35 * Math.sin(t * 6) : 0.22;
    r.scale.setScalar(active ? 1 + 0.03 * Math.sin(t * 6) : 1);
  });

  /* ---- lanes: the current beat glows coral, everything else stays soft ---- */
  for (const l of W.laneList) { l.drawn = 0; l.op = 0; }
  const hotL = (key: string, a: number, b: number, hold: number, off: number) => {
    const l = W.laneBy[key]; const d = ss(a, b, g); if (d <= 0) return;
    l.drawn = Math.max(l.drawn, d); l.op = Math.max(l.op, 1 - ss(hold, off, g));
  };
  const fly = (pkt: typeof W.pk.docs, key: string, a: number, b: number, lift = 0.5) => {
    const l = W.laneBy[key]; const k = ss(a, b, g);
    hotL(key, a, b, b + 0.05, b + 0.16);
    pkt.group.visible = k > 0.001 && k < 0.999;
    if (!pkt.group.visible) return;
    placeAlong(pkt.group, l.curve, k, lift); pkt.group.scale.setScalar(0.62 + 0.38 * Math.sin(k * Math.PI) + 0.15);
  };
  const chipAt = (c: Object3D, a: number, b: number) => { const k = back(lin(a, b, g)) * (1 - ss(b, b + 0.03, g) * 0); c.visible = k > 0.01; c.scale.setScalar(Math.max(0.001, k)); };
  const chipWin = (c: Object3D, a: number, b: number, c2: number, d: number) => { const k = back(lin(a, b, g)) * (1 - ss(c2, d, g)); c.visible = k > 0.01; c.scale.setScalar(Math.max(0.001, k)); };
  void chipAt;

  /* ---- calls ---- */
  driveCall(W.calls.munIn, g, 1.03, 1.11, 1.4, 1.48, t, cam);
  driveCall(W.calls.munOut, g, 1.8, 1.9, 1.97, 2.05, t, cam);
  driveCall(W.calls.whIn, g, 2.03, 2.11, 2.45, 2.53, t, cam);
  driveCall(W.calls.whOut, g, 2.68, 2.78, 2.96, 3.04, t, cam);
  driveCall(W.calls.harOut, g, 5.9, 5.98, 6.08, 6.16, t, cam);
  driveCall(W.calls.pawOut, g, 6.14, 6.26, 6.92, 7.02, t, cam);
  chipWin(W.chips.apply, 1.08, 1.16, 1.36, 1.44);
  chipWin(W.chips.fssai, 1.86, 1.94, 1.97, 2.05);
  chipWin(W.chips.pm, 2.08, 2.16, 2.42, 2.5);
  chipWin(W.chips.fund, 2.74, 2.82, 2.96, 3.04);
  chipWin(W.chips.rest, 5.95, 6.02, 6.08, 6.16);

  /* ---- beat 1: onboard (checklist, vault, brand live) ---- */
  fly(W.pk.docs, 'beacon>vault', 1.26, 1.44);
  fly(W.pk.live, 'beacon>anchor', 1.72, 1.9);
  {
    const k = back(lin(1.12, 1.26, g)) * (1 - ss(1.93, 2.0, g));
    W.checklist.visible = k > 0.01; W.checklist.scale.setScalar(Math.max(0.001, k));
    W.ticks.forEach((tk, n) => { const a = 1.46 + n * 0.08; const s = back(lin(a, a + 0.07, g)); tk.visible = s > 0.01; tk.scale.setScalar(Math.max(0.001, s) * 0.62); });
    const pd = back(lin(1.7, 1.78, g)); W.pending.visible = W.pendDot.visible = pd > 0.01;
    const pulse = 1 + 0.18 * Math.sin(t * 5); W.pending.scale.setScalar(Math.max(0.001, pd) * pulse); W.pendDot.scale.setScalar(Math.max(0.001, pd));
  }

  /* ---- beat 2: price match (margin check to Compass and the vault) ---- */
  fly(W.pk.mcC, 'anchor>compass', 2.14, 2.34, 0.4);
  fly(W.pk.mcV, 'anchor>vault', 2.14, 2.3);
  {
    const k = back(lin(2.22, 2.32, g)) * (1 - ss(2.62, 2.7, g));
    W.memory.visible = k > 0.01; W.memory.scale.setScalar(Math.max(0.001, k) * 0.85);
    W.mem.fillPipe.set(ease(lin(2.28, 2.4, g)));
    const bk = ease(lin(2.36, 2.5, g));
    W.mem.fill.scale.x = Math.max(0.001, 18.9 * W.mem.sx * bk); W.mem.fill.position.x = W.mem.bx0 + W.mem.fill.scale.x / 2;
    const flash = ss(2.5, 2.54, g) * (0.5 + 0.5 * Math.sin(t * 9));
    W.mem.fillMat.color.set(C.teal).lerp(_c.set(C.coral), ss(2.48, 2.52, g) * (0.45 + 0.55 * flash));
    W.mem.mlab.visible = bk > 0.9; W.mem.flab.visible = k > 0.5;
  }

  /* ---- beat 3: plan ---- */
  fly(W.pk.ask, 'meera>compass', 3.04, 3.2, 0.45);
  fly(W.pk.rules, 'vault>compass', 3.2, 3.36, 0.45);
  {
    const rise = ease(lin(3.34, 3.7, g)), fold = ease(lin(4.04, 4.2, g));
    W.bars.forEach((b, n) => {
      const r = ease(lin(3.34 + n * 0.07, 3.6 + n * 0.07, g));
      const h = Math.max(0.001, b.h * r * (1 - fold)); b.mesh.scale.y = h; b.mesh.position.y = h / 2;
      b.label.visible = r > 0.05 && fold < 0.5;
      b.label.position.set(PAD.x + b.x, 0.12 + h + 0.55, PAD.z);
    });
    W.planCap.visible = rise > 0.6 && fold < 0.5; W.planCap.position.set(PAD.x, 0.12 + 0.1, PAD.z + 1.5);
  }

  /* ---- beat 4: PO crate flies Compass to Harbor ---- */
  {
    const born = back(lin(4.16, 4.26, g)), fl = ease(lin(4.3, 4.66, g)), eat = ss(4.66, 4.74, g);
    W.crate.visible = born > 0.01 && eat < 0.99;
    W.crate.scale.setScalar(Math.max(0.001, born) * (1 - eat) * 0.9);
    W.crateCurve.getPoint(fl, v); W.crate.position.copy(v);
    W.crate.quaternion.copy(cam.quaternion);
  }

  /* ---- beat 5: truck, cartons, ghosts, short packet, approval ---- */
  {
    const drive = ease(lin(4.82, 5.2, g));
    const x = -14 + (TRUCK_STOP + 14) * drive;
    W.truck.visible = g > 4.8 && g < 7.7; W.truck.position.x = x;
    W.wheels.forEach((w) => { w.quaternion.copy(QX).multiply(_qs.setFromAxisAngle(AY, -x / 0.27)); });
    W.cartons.visible = W.tape.visible = g > 4.8;
    for (let k = 0; k < 20; k++) {
      const t0 = 5.28 + k * 0.012, t1 = t0 + 0.07, h = lin(t0, t1, g);
      const [bx, by, bz] = BED(k), ps = padSlot(k);
      const sx = x + bx, sy = 0.05 + by, sz = TRUCK_Z + bz;
      const e = ease(h);
      const px = sx + (ps[0] - sx) * e, py = sy + (ps[1] - sy) * e + Math.sin(h * Math.PI) * 1.1, pz = sz + (ps[2] - sz) * e;
      dummy.position.set(px, py, pz); dummy.rotation.set(0, 0, 0); dummy.scale.setScalar(1); dummy.updateMatrix();
      W.cartons.setMatrixAt(k, dummy.matrix);
      dummy.position.y += CARTON / 2 + 0.006; dummy.updateMatrix(); W.tape.setMatrixAt(k, dummy.matrix);
    }
    W.cartons.instanceMatrix.needsUpdate = true; W.tape.instanceMatrix.needsUpdate = true;
    const gh = ss(5.24, 5.36, g) * (1 - ss(6.1, 6.3, g));
    (W.ghosts.material as any).opacity = gh * (0.55 + 0.25 * Math.sin(t * 3)); W.ghosts.visible = gh > 0.01;

    fly(W.pk.short, 'harbor>compass', 5.56, 5.72, 0.45);
    /* approval card Harbor to Meera */
    const apr = W.pkApr; const lane = W.laneBy['harbor>meera'];
    const fk = ss(5.68, 5.84, g);
    hotL('harbor>meera', 5.68, 5.84, 5.92, 6.06);
    apr.group.visible = g > 5.675 && g < 6.5;
    if (apr.group.visible) {
      if (fk < 0.999) placeAlong(apr.group, lane.curve, fk, 0.0);
      else apr.group.position.set(MEERA.x - 0.65, MEERA.top + 1.45, MEERA.z + 0.5);
      const rest = ss(6.3, 6.5, g);
      apr.group.scale.setScalar((0.55 + 0.45 * Math.min(1, fk * 1.2)) * (1 - rest));
      const sk = back(lin(5.9, 5.96, g)); W.stamp.visible = sk > 0.01; W.stamp.scale.setScalar(Math.max(0.001, sk));
      apr.mat.color.set(C.coral).lerp(_c.set(C.ok), ss(5.9, 5.93, g));
    }
    /* Meera taps */
    const tap = Math.sin(Math.PI * lin(5.84, 5.94, g));
    const sh = v.set(MEERA.x + 0.2, MEERA.top + 1.15, MEERA.z - 0.5);
    const rest = new Vector3(MEERA.x - 0.15, MEERA.top + 0.85, MEERA.z - 0.05);
    const hit = new Vector3(MEERA.x - 0.25, MEERA.top + 1.12, MEERA.z + 0.62);
    const hp = rest.lerp(hit, tap);
    W.hand.position.copy(hp);
    const mid = v2.copy(sh).add(hp).multiplyScalar(0.5); const len = sh.distanceTo(hp);
    W.arm.position.copy(mid); W.arm.scale.set(1, len, 1); W.arm.lookAt(hp); W.arm.rotateX(Math.PI / 2);
  }

  /* ---- beat 6: cartons open, parcels hop to nearby houses, phones light ---- */
  {
    const open = ease(lin(6.06, 6.28, g)), seen = g > 6.0;
    W.flaps.visible = open > 0.001 && seen;
    for (let k = 0; k < 20; k++) {
      const ps = padSlot(k);
      for (let f = 0; f < 2; f++) {
        const sg = f ? -1 : 1, a = open * 1.9 * sg;
        dummy.rotation.set(a, 0, 0);
        dummy.position.set(ps[0], ps[1] + CARTON / 2 + (sg * Math.sin(Math.abs(a)) * CARTON * 0.25), ps[2] + sg * CARTON / 2 - sg * Math.cos(Math.abs(a)) * CARTON * 0.25);
        dummy.updateMatrix(); W.flaps.setMatrixAt(k * 2 + f, dummy.matrix);
      }
    }
    W.flaps.instanceMatrix.needsUpdate = true;
    const lit = new Array(HOUSES.length).fill(0);
    W.parcels.visible = g > 6.2;
    for (let k = 0; k < 10; k++) {
      const t0 = 6.3 + k * 0.045, t1 = t0 + 0.16, h = lin(t0, t1, g);
      const ps = padSlot(k), hi = HT[k % 3], hs = HOUSES[hi];
      const sx = ps[0], sy = ps[1] + 0.3, sz = ps[2], tx = hs[0], ty = 0.3, tz = hs[1] + 0.7;
      const e = ease(h);
      const px = sx + (tx - sx) * e, pz = sz + (tz - sz) * e, py = sy + (ty - sy) * e + Math.sin(h * Math.PI) * 2.6;
      dummy.position.set(px, py, pz); dummy.rotation.set(h * 6, h * 3, 0);
      const vis = h > 0 ? (1 - ss(6.85, 6.95, g)) : 0;
      dummy.scale.setScalar(Math.max(0.0001, vis)); dummy.updateMatrix(); W.parcels.setMatrixAt(k, dummy.matrix);
      if (h >= 1) lit[hi] = 1;
    }
    W.parcels.instanceMatrix.needsUpdate = true;
    HOUSES.forEach((hs, k) => {
      const l = lit[k] ? 1 : 0;
      dummy.position.set(hs[0], 1.35 + (l ? Math.sin(t * 2 + k) * 0.03 : 0), hs[1] + 0.7); dummy.rotation.set(0, 0, 0);
      dummy.scale.setScalar(l ? 1.25 : 1); dummy.updateMatrix(); W.phones.setMatrixAt(k, dummy.matrix);
      W.phones.setColorAt(k, _c.set(l ? '#C4F2E8' : '#D3DCE2'));
      dummy.position.z -= 0.03; dummy.scale.setScalar(l ? 1.0 + 0.1 * Math.sin(t * 4 + k) : 0.0001); dummy.updateMatrix(); W.phoneGlow.setMatrixAt(k, dummy.matrix);
      W.phoneGlow.setColorAt(k, _c.set(C.teal));
    });
    W.phones.instanceMatrix.needsUpdate = true; if (W.phones.instanceColor) W.phones.instanceColor.needsUpdate = true;
    W.phoneGlow.instanceMatrix.needsUpdate = true; if (W.phoneGlow.instanceColor) W.phoneGlow.instanceColor.needsUpdate = true;
    const bk = back(lin(6.42, 6.54, g)) * (1 - ss(7.0, 7.12, g));
    W.adBadge.visible = bk > 0.01; W.adBadge.scale.setScalar(Math.max(0.001, bk));
  }

  /* apply lane glow, vault pulse */
  for (const l of W.laneList) { l.hot.set(l.drawn); l.hot.mat.opacity = l.op; }
  const vp = Math.max(W.laneBy['beacon>vault'].op, W.laneBy['anchor>vault'].op, W.laneBy['vault>compass'].op);
  W.floorBadge.scale.setScalar(0.9 * (1 + 0.1 * vp * Math.sin(t * 8)));

  /* ---- ambient: the team is always busy (soft, unlabelled packets on every lane) ---- */
  {
    let n = 0;
    W.laneList.forEach((l, li) => {
      for (let q = 0; q < 2; q++) {
        if (q === 1 && li % 2) { dummy.scale.setScalar(0); dummy.updateMatrix(); W.idleDots.setMatrixAt(n++, dummy.matrix); continue; }
        const sp = 0.05 + 0.035 * ((li * 7 + q * 3) % 5) / 4, f0 = (t * sp + li * 0.37 + q * 0.5) % 1;
        const f = (li + q) % 2 ? 1 - f0 : f0;
        l.curve.getPoint(f, v);
        const hide = l.op > 0.05 ? 0 : 1;
        dummy.position.copy(v); dummy.scale.setScalar(hide * (g > 7.6 ? 0 : 1) * 0.75 * Math.sin(f0 * Math.PI)); dummy.quaternion.copy(cam.quaternion); dummy.updateMatrix();
        W.idleDots.setMatrixAt(n++, dummy.matrix);
      }
    });
    W.idleDots.instanceMatrix.needsUpdate = true;
  }

  /* ---- shot 8: tiles ---- */
  {
    const show = g > 6.9;
    W.tiles.visible = W.ringI.visible = W.tilePk.visible = show;
    W.tileLabels.forEach((l, k) => { l.visible = g > 7.2; const s = back(lin(7.2 + (k ? 0.03 * k : 0), 7.45 + 0.03 * k, g)); l.scale.setScalar(Math.max(0.001, s)); });
    if (show) {
      W.TILES.forEach(([dx, dz], k) => {
        const r = back(lin(7.0 + k * 0.03, 7.35 + k * 0.03, g)); const s = Math.max(0.001, r);
        dummy.position.set(dx + (SLAB.cx) * (1 - s), -(1 - s) * 8, dz + SLAB.cz * (1 - s)); dummy.scale.setScalar(s); dummy.rotation.set(0, 0, 0); dummy.updateMatrix();
        W.tiles.setMatrixAt(k, dummy.matrix);
        AGENTS.forEach((a, q) => {
          dummy.position.set(dx + a.x * s + SLAB.cx * (1 - s), 0.12 * s, dz + a.z * s + SLAB.cz * (1 - s)); dummy.rotation.set(-Math.PI / 2, 0, 0); dummy.scale.setScalar(s); dummy.updateMatrix();
          W.ringI.setMatrixAt(k * 4 + q, dummy.matrix); W.ringI.setColorAt(k * 4 + q, _c.set(a.col));
        });
      });
      W.tiles.instanceMatrix.needsUpdate = true; W.ringI.instanceMatrix.needsUpdate = true; if (W.ringI.instanceColor) W.ringI.instanceColor.needsUpdate = true;
      const all = [[0, 0], ...W.TILES];
      all.forEach(([dx, dz], j) => {
        const r = j === 0 ? 1 : Math.max(0.001, back(lin(7.0 + (j - 1) * 0.03, 7.35 + (j - 1) * 0.03, g)));
        for (let p = 0; p < 4; p++) {
          const f = (t * 0.2 + j * 0.37 + p * 0.25) % 1;
          const A = AGENTS[p], B = AGENTS[(p + 1) % 4];
          dummy.position.set(dx + A.x + (B.x - A.x) * f, 1.0 + Math.sin(f * Math.PI) * 0.8, dz + A.z + (B.z - A.z) * f); dummy.rotation.set(0, 0, 0);
          dummy.scale.setScalar(r * 1.4); dummy.updateMatrix(); W.tilePk.setMatrixAt(j * 4 + p, dummy.matrix);
        }
      });
      W.tilePk.instanceMatrix.needsUpdate = true;
    }
  }

  /* ---- billboards face the camera ---- */
  for (const b of W.bill) b.quaternion.copy(cam.quaternion);
  W.tagWh.visible = g < 1 || g > 4.2;
  W.tagVault.visible = g < 4.4;
}

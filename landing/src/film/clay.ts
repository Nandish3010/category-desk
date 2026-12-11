import { BufferGeometry, BufferAttribute, Color, Euler, Matrix4, Mesh, MeshStandardMaterial, Quaternion, Vector3, CylinderGeometry, TorusGeometry, SphereGeometry, ConeGeometry } from 'three';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';

const _m = new Matrix4(), _q = new Quaternion(), _e = new Euler(), _s = new Vector3(1, 1, 1);

/* Collects coloured primitives and merges them into one geometry (one draw call). */
export class Clay {
  list: BufferGeometry[] = [];
  put(g0: BufferGeometry, color: string, x: number, y: number, z: number, rx = 0, ry = 0, rz = 0) {
    const g = g0.index ? g0.toNonIndexed() : g0;
    g.deleteAttribute('uv');
    _q.setFromEuler(_e.set(rx, ry, rz));
    g.applyMatrix4(_m.compose(new Vector3(x, y, z), _q, _s));
    const n = g.attributes.position.count, c = new Color(color), a = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) { a[i * 3] = c.r; a[i * 3 + 1] = c.g; a[i * 3 + 2] = c.b; }
    g.setAttribute('color', new BufferAttribute(a, 3));
    this.list.push(g);
  }
  box(x: number, y: number, z: number, w: number, h: number, d: number, color: string, r = 0.05, ry = 0, rx = 0, rz = 0) {
    const rad = Math.max(0.005, Math.min(r, Math.min(w, h, d) / 2 - 0.002));
    this.put(new RoundedBoxGeometry(w, h, d, 2, rad), color, x, y, z, rx, ry, rz);
  }
  cyl(x: number, y: number, z: number, rTop: number, rBot: number, h: number, color: string, seg = 20, rx = 0, ry = 0, rz = 0) {
    this.put(new CylinderGeometry(rTop, rBot, h, seg), color, x, y, z, rx, ry, rz);
  }
  ball(x: number, y: number, z: number, r: number, color: string, sx = 1) {
    const g = new SphereGeometry(r, 16, 12); if (sx !== 1) g.scale(sx, 1, sx); this.put(g, color, x, y, z);
  }
  cone(x: number, y: number, z: number, r: number, h: number, color: string, seg = 4, ry = 0) {
    this.put(new ConeGeometry(r, h, seg), color, x, y, z, 0, ry, 0);
  }
  torus(x: number, y: number, z: number, r: number, tube: number, color: string, arc = Math.PI * 2, rx = 0, ry = 0, rz = 0) {
    this.put(new TorusGeometry(r, tube, 8, 24, arc), color, x, y, z, rx, ry, rz);
  }
  append(o: Clay, x: number, y: number, z: number, ry: number) {
    const m = new Matrix4().compose(new Vector3(x, y, z), _q.setFromEuler(_e.set(0, ry, 0)), _s);
    for (const g of o.list) { g.applyMatrix4(m); this.list.push(g); }
  }
  geometry() { return mergeGeometries(this.list, false)!; }
  mesh(mat: MeshStandardMaterial) {
    const m = new Mesh(this.geometry(), mat); m.castShadow = true; m.receiveShadow = true; return m;
  }
}
export const clayMat = () => new MeshStandardMaterial({ vertexColors: true, roughness: 0.9, metalness: 0 });

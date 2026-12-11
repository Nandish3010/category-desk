import { WebGLRenderer, Scene, PerspectiveCamera, PCFSoftShadowMap, SRGBColorSpace, NoToneMapping } from 'three';
import { buildWorld } from './world';
import { update, SUBS, SHOTS } from './story';

export interface FilmUI { track: HTMLElement; pin: HTMLElement; host: HTMLElement; sub: HTMLElement; num: HTMLElement; bar: HTMLElement; end: HTMLElement; root: HTMLElement }

const cl = (x: number) => (x < 0 ? 0 : x > 1 ? 1 : x);
const ss = (a: number, b: number, x: number) => { const t = cl((x - a) / (b - a)); return t * t * (3 - 2 * t); };
const pad = (n: number) => String(n).padStart(2, '0');

const loadImg = (src: string) => new Promise<HTMLImageElement | null>((res) => { const im = new Image(); im.onload = () => res(im); im.onerror = () => res(null); im.src = src; });

export async function startFilm(ui: FilmUI) {
  const [beacon, anchor, compass, harbor] = await Promise.all(['beacon', 'anchor', 'compass', 'harbor'].map((n) => loadImg(`/img/${n}.webp`)));
  try { await Promise.race([Promise.all([document.fonts.load("700 36px Inter"), document.fonts.load("600 26px Inter"), document.fonts.load("500 24px 'JetBrains Mono'")]), new Promise((r) => setTimeout(r, 1500))]); } catch { /* fonts are best effort */ }

  const heroEl = document.getElementById('film-hero') as HTMLElement;
  const canvas = document.createElement('canvas');
  canvas.className = 'film-canvas'; canvas.setAttribute('aria-hidden', 'true');
  const renderer = new WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
  renderer.outputColorSpace = SRGBColorSpace; renderer.toneMapping = NoToneMapping;
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = PCFSoftShadowMap;
  let dpr = Math.min(devicePixelRatio || 1, 1.75);
  const scene = new Scene();
  const camera = new PerspectiveCamera(30, 1.6, 0.5, 900);
  const W = buildWorld(scene, { beacon, anchor, compass, harbor });
  ui.host.appendChild(canvas);

  let vw = 0, vh = 0, trackTop = 0, range = 1;
  const navH = () => (document.querySelector('.nav') as HTMLElement | null)?.offsetHeight ?? 64;
  const measure = () => {
    const r = ui.pin.getBoundingClientRect(); vw = Math.max(2, Math.round(r.width)); vh = Math.max(2, Math.round(r.height));
    renderer.setPixelRatio(dpr); renderer.setSize(vw, vh, false);
    camera.aspect = vw / vh; camera.fov = 30; camera.updateProjectionMatrix();
    trackTop = ui.track.getBoundingClientRect().top + scrollY; range = Math.max(1, ui.track.offsetHeight - ui.pin.offsetHeight);
  };
  measure();
  new ResizeObserver(measure).observe(ui.pin);
  addEventListener('resize', measure);

  let visible = true;
  new IntersectionObserver((e) => { visible = e[0].isIntersecting; }, { rootMargin: '80px' }).observe(ui.track);
  let lost = false;
  canvas.addEventListener('webglcontextlost', (e) => { e.preventDefault(); lost = true; ui.root.classList.add('film-lost'); document.documentElement.classList.add('nofilm'); });

  let g = -1, shown = -1, last = performance.now(), acc = 0, frames = 0, first = true;
  const params = new URLSearchParams(location.search); const fixed = params.get('g');
  const targetG = () => {
    if (fixed !== null) return Math.min(SHOTS, Math.max(0, +fixed));
    const p = (scrollY + navH() - trackTop) / range; return cl(p) * SHOTS;
  };
  function frame(now: number) {
    requestAnimationFrame(frame);
    const dt = Math.min(0.1, (now - last) / 1000); last = now;
    if (lost || !visible || document.hidden) return;
    const tg = targetG();
    if (g < 0) g = tg; else { g += (tg - g) * (1 - Math.exp(-dt * 11)); if (Math.abs(tg - g) < 0.0008) g = tg; }
    update(W, Math.min(g, SHOTS - 0.0001), now / 1000, camera);
    renderer.render(scene, camera);
    /* chrome */
    const i = Math.min(SHOTS - 1, Math.floor(g)), u = g - i;
    if (i !== shown) { shown = i; ui.sub.textContent = SUBS[i]; ui.num.textContent = `${pad(i + 1)} / ${pad(SHOTS)}`; }
    const o = (i === 0 ? 0 : ss(0, 0.1, u)) * (i === SHOTS - 1 ? 1 : 1 - ss(0.9, 0.99, u));
    ui.sub.style.opacity = o.toFixed(3); ui.sub.style.transform = `translate(-50%, ${((1 - o) * 8).toFixed(1)}px)`;
    const ho = 1 - ss(0.8, 1.06, g); heroEl.style.opacity = ho.toFixed(3); heroEl.style.transform = `translateY(${((1 - ho) * -14).toFixed(1)}px)`; heroEl.style.visibility = ho < 0.01 ? 'hidden' : 'visible';
    ui.bar.style.transform = `scaleX(${(g / SHOTS).toFixed(4)})`;
    const e = ss(7.55, 7.8, g); ui.end.style.opacity = e.toFixed(3); ui.end.style.pointerEvents = e > 0.6 ? 'auto' : 'none'; ui.end.toggleAttribute('inert', e < 0.6);
    if (first) { first = false; ui.root.classList.add('film-ready'); }
    /* adaptive resolution */
    acc += dt; frames++;
    if (frames === 90) { if (acc / frames > 0.022 && dpr > 1) { dpr = 1; measure(); } acc = 0; frames = 0; }
  }
  requestAnimationFrame(frame);
  (window as any).__film = { info: () => renderer.info.render, get g() { return g; } };
}

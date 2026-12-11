import './style.css';
import { initPlayer } from './call';
import { makeVoice } from './audio';
import { reduced, isMobile } from './state';
import { createDiagram } from './diagram';
import { initHow } from './how';
import { initProblems } from './problems';

const $ = <T extends HTMLElement = HTMLElement>(s: string, r: ParentNode = document) => r.querySelector(s) as T;
const $$ = <T extends HTMLElement = HTMLElement>(s: string, r: ParentNode = document) => Array.from(r.querySelectorAll(s)) as T[];

/* ---------- Hero diagram: idle but alive ---------- */
$('#play-film')?.addEventListener('click', () => { try { localStorage.setItem('cd-film', '1'); } catch { /* storage blocked */ } location.reload(); });
const FILM = document.documentElement.classList.contains('film-on');
if (!FILM) {
  const hero = createDiagram($('#hero-diagram'), { fit: 'width', variant: 'hero' });
  let heroVisible = true;
  new IntersectionObserver((e) => { heroVisible = e[0].isIntersecting; }, { threshold: 0.1 }).observe($('#hero-diagram'));
  if (!reduced()) {
    setTimeout(() => { if (heroVisible && !isMobile()) hero.flash(); }, 900);
    setInterval(() => { if (heroVisible && !isMobile() && !document.hidden) hero.flash(); }, 3600);
  }
}

/* ---------- The 3D film (desktop only, lazy chunk) or the static how-it-works ---------- */
const how = FILM ? null : initHow();
initProblems();
if (FILM) {
  $$<HTMLAnchorElement>('.nav-links a[href="#how"]').forEach((a) => a.setAttribute('href', '#film'));
  const boot = () => import('./film/index').then((m) => m.startFilm({
    root: $('#film'), track: $('#film-track'), pin: $('#film-pin'), host: $('#film-stage'),
    sub: $('#film-sub'), num: $('#film-num'), bar: $('#film-bar'), end: $('#film-end'),
  })).catch(() => { document.documentElement.classList.replace('film-on', 'nofilm'); initHow(); });
  setTimeout(boot, 30);
  $('#film-watch').addEventListener('click', () => {
    const tr = $('#film-track'), pin = $('#film-pin');
    const top = tr.getBoundingClientRect().top + scrollY, range = tr.offsetHeight - pin.offsetHeight;
    scrollTo({ top: top - 64 + (1.5 / 8) * range, behavior: reduced() ? 'auto' : 'smooth' });
  });
}

/* ---------- The four agents, once, small ---------- */
const AGENTS = [
  { id: 'beacon', name: 'Beacon', role: 'Brand onboarding', voice: 'Kore', clips: [['Play voice', '/audio/beacon.mp3']] },
  { id: 'anchor', name: 'Anchor', role: 'Key accounts', voice: 'Puck', clips: [['Play voice', '/audio/anchor.mp3'], ['Play Hinglish', '/audio/anchor-hinglish.mp3']] },
  { id: 'compass', name: 'Compass', role: 'Growth & ads', voice: 'Sulafat', clips: [['Play voice', '/audio/compass.mp3']] },
  { id: 'harbor', name: 'Harbor', role: 'Inward & stock', voice: 'Charon', clips: [['Play voice', '/audio/harbor.mp3'], ['Play Hinglish', '/audio/harbor-hinglish.mp3']] },
];
const cards = $('#agent-cards');
const cssVar = (n: string) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
AGENTS.forEach((a) => {
  const li = document.createElement('li');
  li.className = 'acard-agent';
  li.innerHTML = `<img src="/img/${a.id}.webp" width="56" height="56" loading="lazy" alt="">
    <div class="ag-meta"><p class="ag-name"><i class="dot dot-${a.id}"></i>${a.name}</p><p class="ag-role">${a.role}</p><p class="mono ag-voice">Gemini voice ${a.voice}</p></div>
    <div class="ag-play">${a.clips.map((c) => `<span class="vp"><button class="vbtn" type="button" aria-pressed="false" aria-label="${c[0]} sample, ${a.name}"><span>${c[0]}</span></button><canvas width="96" height="20" aria-hidden="true"></canvas></span>`).join('')}</div>`;
  cards.appendChild(li);
  const canv = $$<HTMLCanvasElement>('canvas', li);
  $$<HTMLButtonElement>('.vbtn', li).forEach((b, i) => makeVoice(a.clips[i][1], b, canv[i], cssVar('--' + a.id), a.clips[i][0]));
});

/* ---------- Cross-category network ---------- */
import('./network').then((m) => m.initNetwork($('#net')));

/* ---------- Counters ---------- */
if (!reduced()) {
  const io = new IntersectionObserver((es) => {
    es.forEach((e) => {
      if (!e.isIntersecting) return; io.unobserve(e.target);
      const el = e.target as HTMLElement, end = +el.dataset.count!, t0 = performance.now();
      const tick = (t: number) => { const f = Math.min(1, (t - t0) / 1400), v = 1 - Math.pow(1 - f, 3); el.textContent = String(Math.round(end * v)); if (f < 1) requestAnimationFrame(tick); };
      el.textContent = '0'; requestAnimationFrame(tick);
    });
  }, { threshold: 0.6 });
  $$('[data-count]').forEach((c) => io.observe(c));
}

/* ---------- Demo video slot ---------- */
(() => {
  const box = $('#demo-video'), raw = (box.dataset.youtube || '').trim();
  if (!raw) return;
  const m = raw.match(/(?:youtu\.be\/|v=|embed\/|shorts\/)([\w-]{11})/) || raw.match(/^([\w-]{11})$/);
  if (!m) return;
  const id = m[1];
  $('#demo').hidden = false;
  box.innerHTML = `<button class="thumb" type="button" aria-label="Play the demo video"><img src="https://i.ytimg.com/vi/${id}/hqdefault.jpg" alt="" loading="lazy"><span class="play" aria-hidden="true"></span></button>`;
  $('.thumb', box).addEventListener('click', () => {
    box.innerHTML = `<iframe src="https://www.youtube-nocookie.com/embed/${id}?autoplay=1&rel=0" title="Category Desk demo video" allow="autoplay; encrypted-media; picture-in-picture" allowfullscreen></iframe>`;
  });
})();

/* ---------- One rAF-driven scroll handler ---------- */
const navLinks = $$<HTMLAnchorElement>('.nav-links a');
const secs = navLinks.map((a) => document.getElementById(a.hash.slice(1))!).filter(Boolean);
let ticking = false;
function onScroll() {
  ticking = false;
  const vh = innerHeight;
  how?.update();
  let cur: Element | null = null;
  for (const s of secs) { const r = s.getBoundingClientRect(); if (r.top < vh * 0.45 && r.bottom > vh * 0.45) cur = s; }
  navLinks.forEach((a) => { if (cur && a.hash === '#' + cur.id) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current'); });
}
const req = () => { if (!ticking) { ticking = true; requestAnimationFrame(onScroll); } };
addEventListener('scroll', req, { passive: true });
addEventListener('resize', req);

initPlayer();
onScroll();

/* Cross-category network: Compass links categories; shoppers flow along the links.
   Plain SVG + HTML buttons + one rAF loop, so it is also the flat fallback (no WebGL needed).
   All percentages are illustrative examples, never measured data. */
import { reduced } from './state';

type Play = 'Bundle slot' | 'Cross-sell ad slot' | 'Co-marketing' | 'Joint negotiation';
interface Cat { id: string; name: string; w: [number, number]; t: [number, number] }
interface Link { a: string; b: string; trigger: string; pct: number; days: number; play: Play; move: string; k: number; bow: number }

/* Positions in two virtual canvases: wide (desktop) 1000x600, tall (phones) 420x700. */
const CATS: Cat[] = [
  { id: 'phones', name: 'Phones', w: [120, 150], t: [85, 55] },
  { id: 'audio', name: 'Audio', w: [370, 80], t: [320, 105] },
  { id: 'fashion', name: 'Fashion', w: [650, 105], t: [95, 225] },
  { id: 'baby', name: 'Baby', w: [885, 190], t: [335, 245] },
  { id: 'home', name: 'Home', w: [380, 290], t: [205, 350] },
  { id: 'beauty', name: 'Beauty', w: [700, 320], t: [340, 435] },
  { id: 'pet', name: 'Pet care', w: [130, 440], t: [85, 495] },
  { id: 'grocery', name: 'Grocery', w: [520, 485], t: [225, 570] },
];

const LINKS: Link[] = [
  { a: 'phones', b: 'audio', k: 1, bow: 0.12, pct: 38, days: 14, trigger: 'Bought a phone → adds earphones', play: 'Bundle slot', move: 'Compass pitches a phone-plus-earphones bundle slot to the audio brand, shown at the phone checkout.' },
  { a: 'phones', b: 'fashion', k: 0.5, bow: 0.16, pct: 17, days: 10, trigger: 'Bought a phone → adds a case and strap', play: 'Cross-sell ad slot', move: 'Compass sells a post-purchase ad slot to the accessory brand, placed on the phone order page.' },
  { a: 'phones', b: 'home', k: 0.45, bow: 0.1, pct: 14, days: 21, trigger: 'Bought a phone → adds a smart plug or speaker', play: 'Co-marketing', move: 'Compass proposes a joint smart-home week to both brands, each paying for its share of the placement.' },
  { a: 'audio', b: 'home', k: 0.6, bow: -0.1, pct: 22, days: 30, trigger: 'Bought a speaker → adds smart-home gear', play: 'Co-marketing', move: 'Compass runs a shared campaign for the audio and smart-home brands, split by who brought the shopper.' },
  { a: 'audio', b: 'fashion', k: 0.4, bow: 0.12, pct: 12, days: 14, trigger: 'Bought earphones → adds gym or travel wear', play: 'Cross-sell ad slot', move: 'Compass books an ad slot for the activewear brand on the earphone order page.' },
  { a: 'baby', b: 'beauty', k: 0.85, bow: 0.1, pct: 41, days: 7, trigger: 'Bought diapers → adds wipes and rash cream', play: 'Bundle slot', move: 'Compass builds a diaper, wipes and rash-cream bundle and invites the skincare brand into the slot.' },
  { a: 'baby', b: 'grocery', k: 0.55, bow: -0.1, pct: 27, days: 14, trigger: 'Bought baby food → adds pantry staples', play: 'Joint negotiation', move: 'Compass brings Anchor in to negotiate one shared monthly-reorder deal with both vendors.' },
  { a: 'baby', b: 'fashion', k: 0.5, bow: 0.1, pct: 19, days: 30, trigger: 'Bought baby care → adds kids wear', play: 'Cross-sell ad slot', move: 'Compass sells a kids-wear ad slot on the baby reorder page.' },
  { a: 'beauty', b: 'fashion', k: 0.65, bow: 0.1, pct: 24, days: 14, trigger: 'Bought skincare → adds accessories', play: 'Co-marketing', move: 'Compass proposes a joint festive-look edit to both brands and splits the ad cost.' },
  { a: 'beauty', b: 'grocery', k: 0.4, bow: -0.1, pct: 13, days: 21, trigger: 'Bought skincare → adds health foods', play: 'Cross-sell ad slot', move: 'Compass sells a wellness-foods slot to the grocery brand on the beauty order page.' },
  { a: 'beauty', b: 'pet', k: 0.35, bow: 0.15, pct: 9, days: 30, trigger: 'Bought grooming → adds pet shampoo', play: 'Co-marketing', move: 'Compass pairs a grooming brand with a pet-care brand for one shared offer.' },
  { a: 'pet', b: 'home', k: 0.7, bow: 0.1, pct: 29, days: 21, trigger: 'Bought pet food → adds stain cleaner and lint rollers', play: 'Bundle slot', move: 'Compass builds a pet-home bundle with the cleaning brand and gives it a slot on the pet food page.' },
  { a: 'pet', b: 'grocery', k: 0.9, bow: -0.1, pct: 36, days: 30, trigger: 'Bought dog food → adds treats, tick care and pantry top-up', play: 'Joint negotiation', move: 'Compass brings Anchor in to negotiate a shared monthly reorder with the pet and grocery vendors.' },
  { a: 'home', b: 'grocery', k: 0.5, bow: 0.1, pct: 18, days: 14, trigger: 'Bought kitchenware → adds pantry staples', play: 'Bundle slot', move: 'Compass bundles a starter kitchen set with a pantry hamper from the grocery brand.' },
];

const SVGNS = 'http://www.w3.org/2000/svg';
const cat = (id: string) => CATS.find((c) => c.id === id)!;

export function initNetwork(root: HTMLElement) {
  const stage = root.querySelector<HTMLElement>('.net-stage')!;
  const svg = root.querySelector<SVGSVGElement>('.net-svg')!;
  const nodesEl = root.querySelector<HTMLElement>('.net-nodes')!;
  const panel = root.querySelector<HTMLElement>('.net-panel')!;
  const mq = matchMedia('(max-width: 767px)');
  const still = reduced();

  let tall = mq.matches, W = 1000, H = 600;
  const pos = (c: Cat) => (tall ? c.t : c.w);
  const mid = (l: Link) => {
    const A = pos(cat(l.a)), B = pos(cat(l.b));
    const mx = (A[0] + B[0]) / 2, my = (A[1] + B[1]) / 2, dx = B[0] - A[0], dy = B[1] - A[1];
    return { A, B, c: [mx - dy * l.bow, my + dx * l.bow] as [number, number] };
  };
  const bez = (l: Link, f: number): [number, number] => {
    const { A, B, c } = mid(l), u = 1 - f;
    return [u * u * A[0] + 2 * u * f * c[0] + f * f * B[0], u * u * A[1] + 2 * u * f * c[1] + f * f * B[1]];
  };

  /* ---- build DOM ---- */
  const nodeBtn: Record<string, HTMLButtonElement> = {};
  const linkPath: SVGPathElement[] = [];
  const badge: HTMLButtonElement[] = [];
  const gLinks = document.createElementNS(SVGNS, 'g');
  const gDots = document.createElementNS(SVGNS, 'g');
  svg.append(gLinks, gDots);

  const degree = (id: string) => LINKS.filter((l) => l.a === id || l.b === id).length;
  CATS.forEach((c) => {
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'net-node'; b.dataset.id = c.id;
    b.setAttribute('aria-pressed', 'false');
    b.innerHTML = `<span class="nn-name">${c.name}</span><span class="nn-team" aria-hidden="true"><i class="dot dot-beacon"></i><i class="dot dot-anchor"></i><i class="dot dot-compass"></i><i class="dot dot-harbor"></i></span><span class="nn-links mono">${degree(c.id)} links</span>`;
    b.setAttribute('aria-label', `${c.name}: ${degree(c.id)} links to other categories`);
    nodesEl.appendChild(b); nodeBtn[c.id] = b;
  });
  LINKS.forEach((l, i) => {
    const p = document.createElementNS(SVGNS, 'path');
    p.setAttribute('class', 'net-link'); p.setAttribute('fill', 'none'); p.dataset.i = String(i);
    gLinks.appendChild(p); linkPath.push(p);
    const g = document.createElement('button');
    g.type = 'button'; g.className = 'net-badge'; g.dataset.i = String(i);
    g.setAttribute('aria-label', `${cat(l.a).name} to ${cat(l.b).name}: ${l.play}`);
    g.innerHTML = '<i></i>';
    nodesEl.appendChild(g); badge.push(g);
  });

  /* shopper particles: count follows link strength */
  interface P { l: number; t: number; v: number; el: SVGCircleElement }
  const parts: P[] = [];
  LINKS.forEach((l, i) => {
    const n = still ? 0 : Math.max(1, Math.round(l.k * 3));
    for (let j = 0; j < n; j++) {
      const el = document.createElementNS(SVGNS, 'circle');
      el.setAttribute('r', '3.2'); el.setAttribute('class', 'net-dot');
      gDots.appendChild(el);
      parts.push({ l: i, t: (j + Math.random() * 0.5) / n, v: 0.05 + l.k * 0.07 + Math.random() * 0.02, el });
    }
  });

  /* ---- layout ---- */
  function layout() {
    tall = mq.matches; W = tall ? 420 : 1000; H = tall ? 630 : 600;
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    stage.style.aspectRatio = `${W} / ${H}`;
    CATS.forEach((c) => { const [x, y] = pos(c); const s = nodeBtn[c.id].style; s.left = (x / W) * 100 + '%'; s.top = (y / H) * 100 + '%'; });
    LINKS.forEach((l, i) => {
      const { A, B, c } = mid(l);
      linkPath[i].setAttribute('d', `M${A[0]} ${A[1]} Q${c[0].toFixed(1)} ${c[1].toFixed(1)} ${B[0]} ${B[1]}`);
      const m = bez(l, 0.5); const s = badge[i].style; s.left = (m[0] / W) * 100 + '%'; s.top = (m[1] / H) * 100 + '%';
    });
    frame(0);
  }

  /* ---- selection state ---- */
  let pinnedNode: string | null = null, pinnedLink = -1, hoverNode: string | null = null, hoverLink = -1;
  let autoLink = 0, autoOn = !still, lastUser = 0;
  const linksOf = (id: string) => LINKS.map((l, i) => [l, i] as const).filter(([l]) => l.a === id || l.b === id).sort((x, y) => y[0].k - x[0].k);

  function current(): { node: string | null; link: number; auto: boolean } {
    const node = hoverNode ?? pinnedNode;
    let link = hoverLink >= 0 ? hoverLink : pinnedLink;
    if (link < 0 && node) link = linksOf(node)[0][1];
    if (link < 0 && !node) return { node: null, link: autoOn ? autoLink : 0, auto: true };
    return { node, link, auto: false };
  }

  const other = (l: Link, id: string | null) => (id === l.a ? l.b : id === l.b ? l.a : null);
  const nm = (id: string) => cat(id).name;

  function render() {
    const { node, link, auto } = current();
    const L = LINKS[link];
    const lit = new Set<number>();
    if (node) linksOf(node).forEach(([, i]) => lit.add(i)); else if (link >= 0) lit.add(link);
    stage.classList.toggle('has-focus', !!node || !auto);
    linkPath.forEach((p, i) => {
      p.classList.toggle('lit', lit.has(i));
      p.classList.toggle('active', i === link);
      p.style.strokeWidth = String(1.6 + LINKS[i].k * 2.2 + (i === link ? 1.6 : 0));
    });
    badge.forEach((b, i) => { b.classList.toggle('lit', lit.has(i)); b.classList.toggle('active', i === link); });
    CATS.forEach((c) => {
      const b = nodeBtn[c.id];
      const on = c.id === node || (!node && (c.id === L.a || c.id === L.b));
      const nb = node ? linksOf(node).some(([l]) => l.a === c.id || l.b === c.id) : false;
      b.classList.toggle('on', on); b.classList.toggle('nb', nb && c.id !== node);
      b.setAttribute('aria-pressed', String(c.id === pinnedNode));
    });
    /* panel */
    const ranked = node ? linksOf(node) : [];
    const from = nm(L.a), to = nm(L.b);
    panel.innerHTML = `
      <div class="np-head"><span class="mono np-kick">${node ? nm(node) + ' · strongest links' : auto ? 'Compass is reading the baskets' : 'Selected link'}</span>${node ? `<span class="np-hint mono">${ranked.length} links</span>` : ''}</div>
      ${node ? `<ul class="np-list">${ranked.map(([l, i]) => `<li><button type="button" class="np-item${i === link ? ' on' : ''}" data-i="${i}"><span class="np-bar" style="--k:${l.k}"></span><span class="np-to">${nm(other(l, node)!)}</span><span class="mono np-p">${l.play}</span></button></li>`).join('')}</ul>` : ''}
      <div class="np-play">
        <p class="np-route mono"><span>${from}</span> ↔ <span>${to}</span><span class="np-type">${L.play}</span></p>
        <p class="np-trig">${L.trigger}</p>
        <p class="np-stat"><b>${L.pct}%</b> within ${L.days} days <span class="np-ill mono">illustrative</span></p>
        <p class="np-move"><i class="dot dot-compass"></i><span>${L.move}</span></p>
      </div>`;
  }

  /* ---- events (pointer works for mouse and touch; click pins) ---- */
  const mouseOnly = (e: PointerEvent) => e.pointerType === 'mouse';
  Object.values(nodeBtn).forEach((b) => {
    const id = b.dataset.id!;
    b.addEventListener('pointerenter', (e) => { if (!mouseOnly(e)) return; hoverNode = id; hoverLink = -1; user(); });
    b.addEventListener('pointerleave', (e) => { if (!mouseOnly(e)) return; hoverNode = null; user(); });
    b.addEventListener('focus', () => { hoverNode = id; hoverLink = -1; user(); });
    b.addEventListener('blur', () => { hoverNode = null; user(); });
    b.addEventListener('click', () => { pinnedNode = pinnedNode === id && pinnedLink < 0 ? null : id; pinnedLink = -1; hoverNode = null; user(); });
  });
  badge.forEach((b, i) => {
    b.addEventListener('pointerenter', (e) => { if (!mouseOnly(e)) return; hoverLink = i; hoverNode = null; user(); });
    b.addEventListener('pointerleave', (e) => { if (!mouseOnly(e)) return; hoverLink = -1; user(); });
    b.addEventListener('focus', () => { hoverLink = i; user(); });
    b.addEventListener('blur', () => { hoverLink = -1; user(); });
    b.addEventListener('click', () => { pinnedLink = i; pinnedNode = null; hoverLink = -1; user(); });
  });
  panel.addEventListener('click', (e) => {
    const t = (e.target as HTMLElement).closest<HTMLElement>('.np-item'); if (!t) return;
    pinnedLink = +t.dataset.i!; user();
  });
  /* tap outside nodes clears the pin */
  document.addEventListener('pointerdown', (e) => {
    if ((e.target as HTMLElement).closest('.net-node,.net-badge,.net-panel')) return;
    if (!root.contains(e.target as Node)) return;
    pinnedNode = null; pinnedLink = -1; hoverNode = null; hoverLink = -1; user();
  });
  root.addEventListener('keydown', (e) => { if (e.key === 'Escape') { pinnedNode = null; pinnedLink = -1; hoverNode = null; hoverLink = -1; user(); } });

  function user() { lastUser = performance.now(); render(); }

  /* ---- animation ---- */
  let visible = false, raf = 0, last = 0, autoT = 0;
  function frame(dt: number) {
    const { node, link } = current();
    parts.forEach((p) => {
      p.t += p.v * dt; if (p.t > 1) p.t -= 1;
      const l = LINKS[p.l]; const q = bez(l, p.t);
      p.el.setAttribute('cx', q[0].toFixed(1)); p.el.setAttribute('cy', q[1].toFixed(1));
      const hot = (node && (l.a === node || l.b === node)) || (!node && p.l === link);
      const f = Math.sin(p.t * Math.PI);
      p.el.setAttribute('opacity', String((hot ? 1 : node ? 0.12 : 0.55) * f));
      p.el.setAttribute('r', hot ? '4.2' : '3');
    });
  }
  function loop(ts: number) {
    raf = 0; if (!visible || document.hidden) return;
    const dt = Math.min(0.05, (ts - last) / 1000 || 0); last = ts;
    frame(dt);
    if (autoOn && !pinnedNode && pinnedLink < 0 && !hoverNode && hoverLink < 0 && ts - lastUser > 2500) {
      autoT += dt;
      if (autoT > 3.6) { autoT = 0; autoLink = (autoLink + 1) % LINKS.length; render(); }
    }
    raf = requestAnimationFrame(loop);
  }
  function kick() { if (!still && visible && !raf) { last = performance.now(); raf = requestAnimationFrame(loop); } }
  new IntersectionObserver((e) => { visible = e[0].isIntersecting; kick(); }, { threshold: 0.05 }).observe(stage);
  document.addEventListener('visibilitychange', kick);
  mq.addEventListener('change', layout);

  layout(); render();
}

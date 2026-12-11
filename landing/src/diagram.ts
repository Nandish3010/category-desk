import { NODES, EDGES, EDGE_LABELS, type EdgeId, type NodeId } from './data';

const W = 900, H = 640;
const SVGNS = 'http://www.w3.org/2000/svg';

export interface DiagramState {
  flow: [EdgeId, string][];
  who: NodeId[];
  ext: NodeId[];
  status: Partial<Record<NodeId, string>>;
}

export interface Diagram {
  set(s: DiagramState | null): void;
  /* light one random wire for a moment (hero idle) */
  flash(): void;
  root: HTMLElement;
}

const AGENT_IDS: NodeId[] = ['beacon', 'anchor', 'compass', 'harbor'];

/* Builds the one system diagram: an SVG (wires) plus absolutely positioned HTML nodes and packets,
   all inside a 900x640 box that is scaled with a CSS transform to fit its container. */
export function createDiagram(host: HTMLElement, opts: { fit?: 'box' | 'width'; idleStatus?: boolean; variant?: 'compact' | 'hero' } = {}): Diagram {
  const fit = opts.fit ?? 'box';
  host.classList.add('dfit');
  if (opts.variant === 'compact') host.classList.add('compact');
  if (opts.variant === 'hero') host.classList.add('hero-d');
  const wrap = document.createElement('div');
  wrap.className = 'dwrap';
  const box = document.createElement('div');
  box.className = 'dbox';
  box.setAttribute('aria-hidden', 'true');

  // wires
  const svg = document.createElementNS(SVGNS, 'svg');
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  svg.setAttribute('width', String(W));
  svg.setAttribute('height', String(H));
  svg.classList.add('dwires');
  const paths = {} as Record<EdgeId, SVGPathElement>;
  (Object.keys(EDGES) as EdgeId[]).forEach((k) => {
    const p = document.createElementNS(SVGNS, 'path');
    p.setAttribute('d', EDGES[k].d);
    p.setAttribute('class', `wire ${EDGES[k].kind}`);
    svg.appendChild(p);
    paths[k] = p;
  });
  box.appendChild(svg);

  // edge labels
  const elabels = EDGE_LABELS.map((l) => {
    const s = document.createElement('span');
    s.className = 'elabel';
    s.style.left = l.x + 'px';
    s.style.top = l.y + 'px';
    s.textContent = l.t;
    box.appendChild(s);
    return { el: s, e: l.e };
  });

  // packets: per edge one drifting dot, one labelled lead packet and one tail dot
  const pending: HTMLElement[] = [];
  const sets = {} as Record<EdgeId, { set: HTMLElement; lead: HTMLElement; idx: number }>;
  (Object.keys(EDGES) as EdgeId[]).forEach((k, i) => {
    const set = document.createElement('span');
    set.className = 'pkset';
    const path = `path('${EDGES[k].d}')`;
    const dr = document.createElement('span');
    dr.className = 'pk dr';
    dr.style.offsetPath = path;
    dr.style.animationDuration = `${4.6 + (i % 4) * 0.7}s`;
    dr.style.animationDelay = `${-(i * 0.83) % 5}s`;
    const lead = document.createElement('span');
    lead.className = 'pk lead';
    lead.style.offsetPath = path;
    const tail = document.createElement('span');
    tail.className = 'pk tail';
    tail.style.offsetPath = path;
    set.append(dr, lead, tail);
    if (opts.variant === 'hero') {
      const d2 = dr.cloneNode() as HTMLElement;
      d2.style.animationDuration = `${5.4 + (i % 3) * 0.6}s`;
      d2.style.animationDelay = `${-(i * 1.37 + 2) % 6}s`;
      set.append(d2);
    }
    pending.push(set);
    sets[k] = { set, lead, idx: i };
  });

  // nodes
  const nodeEls = {} as Record<NodeId, { el: HTMLElement; st: HTMLElement }>;
  (Object.keys(NODES) as NodeId[]).forEach((k) => {
    const n = NODES[k];
    const el = document.createElement('div');
    el.className = 'dnode';
    el.dataset.node = k;
    el.style.cssText = `left:${n.x}px;top:${n.y}px;width:${n.w}px;height:${n.h}px`;
    el.innerHTML = `<span class="dn-row"><i class="dot dot-${n.dot}"></i><b>${n.name}</b></span><span class="dn-role">${n.role}</span><span class="dn-st"></span>`;
    const st = el.querySelector('.dn-st') as HTMLElement;
    st.textContent = n.agent && opts.idleStatus !== false ? 'idle' : '';
    box.appendChild(el);
    nodeEls[k] = { el, st };
  });

  pending.forEach((e) => box.appendChild(e)); // packets sit above the nodes
  wrap.appendChild(box);
  host.appendChild(wrap);

  /* ---- fit: scale the whole box with transform ---- */
  const apply = (cw: number, ch: number) => {
    let s = fit === 'width' ? cw / W : Math.min(cw / W, ch / H);
    s = Math.max(0.3, Math.min(s, 1.3));
    wrap.style.width = `${(W * s).toFixed(1)}px`;
    wrap.style.height = `${(H * s).toFixed(1)}px`;
    box.style.transform = `scale(${s.toFixed(4)})`;
  };
  new ResizeObserver((es) => {
    const r = es[0].contentRect;
    if (r.width > 0) apply(r.width, r.height || H);
  }).observe(host);

  /* ---- pause all packet animations when off screen ---- */
  new IntersectionObserver((es) => host.classList.toggle('paused', !es[0].isIntersecting), { rootMargin: '80px' }).observe(host);

  /* ---- state ---- */
  let flashTimer = 0;
  const set = (s: DiagramState | null) => {
    const flow = s?.flow ?? [];
    const on = new Set(flow.map((f) => f[0]));
    (Object.keys(EDGES) as EdgeId[]).forEach((k) => {
      const lit = on.has(k);
      paths[k].classList.toggle('on', lit);
      sets[k].set.classList.toggle('on', lit);
    });
    flow.forEach(([k, label], i) => {
      const { lead, set: st } = sets[k];
      lead.textContent = label;
      lead.classList.toggle('empty', !label);
      const dur = 2.4;
      const delay = i * 0.5;
      st.style.setProperty('--dur', `${dur}s`);
      st.style.setProperty('--delay', `${delay}s`);
    });
    elabels.forEach((l) => l.el.classList.toggle('on', on.has(l.e)));
    const who = new Set(s?.who ?? []), ext = new Set(s?.ext ?? []);
    const lead = s?.who[0];
    (Object.keys(NODES) as NodeId[]).forEach((k) => {
      const { el, st } = nodeEls[k];
      el.classList.toggle('is-lead', lead === k);
      el.classList.toggle('active', (who.has(k) || ext.has(k)) && lead !== k);
      const text = s?.status[k] ?? (AGENT_IDS.includes(k) && opts.idleStatus !== false ? 'idle' : '');
      if (st.textContent !== text) st.textContent = text;
    });
  };

  const flash = () => {
    const keys = Object.keys(EDGES) as EdgeId[];
    const k = keys[Math.floor(Math.random() * keys.length)];
    set({ flow: [[k, EDGES[k].idle]], who: [], ext: [], status: {} });
    window.clearTimeout(flashTimer);
    flashTimer = window.setTimeout(() => set(null), 2900);
  };

  set(null);
  return { set, flash, root: host };
}

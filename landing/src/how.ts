import { STEPS, type Step } from './data';
import { createDiagram } from './diagram';
import { reduced, isMobile } from './state';

const esc = (s: string) => s.replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]!));
const tone = (t: string) => (t === 'good' ? 'good' : t === 'bad' ? 'bad' : '');

export function cardHtml(s: Step) {
  return `<div class="a-head"><span class="mono a-h">${esc(s.head)}</span><span class="mono a-tag t-${s.tagC}">${esc(s.tag)}</span></div>
${s.rows.map((r) => `<div class="a-row"><span>${esc(r[0])}</span><b class="${tone(r[2])}">${esc(r[1])}</b></div>`).join('')}
<span class="mono a-foot">${esc(s.foot)}</span>`;
}

const DOT: Record<string, string> = { Beacon: 'beacon', Anchor: 'anchor', Compass: 'compass', Harbor: 'harbor', Meera: 'meera' };
const chip = (n: string) => `<span class="chip-n"><i class="dot dot-${DOT[n] ?? 'ext'}"></i>${esc(n)}</span>`;

const pad = (n: number) => String(n).padStart(2, '0');

export function initHow() {
  const track = document.getElementById('how-track')!;
  const pin = document.getElementById('how-pin')!;
  const num = document.getElementById('how-num')!;
  const kick = document.getElementById('how-kicker')!;
  const title = document.getElementById('how-title')!;
  const line = document.getElementById('how-line')!;
  const card = document.getElementById('how-card')!;
  const dots = document.getElementById('how-dots')!;
  const copy = document.getElementById('how-copy')!;
  const diag = createDiagram(document.getElementById('how-diagram')!, { fit: 'box' });
  let cur = -1;

  /* clickable step dots */
  const dotEls = STEPS.map((s, i) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'sdot';
    b.setAttribute('aria-label', `Step ${i + 1} of ${STEPS.length}: ${s.kicker}`);
    b.addEventListener('click', () => {
      const r = track.getBoundingClientRect();
      const top = r.top + scrollY;
      const range = track.offsetHeight - pin.offsetHeight;
      const y = top - navH() + ((i + 0.5) / STEPS.length) * range;
      scrollTo({ top: y, behavior: reduced() ? 'auto' : 'smooth' });
    });
    dots.appendChild(b);
    return b;
  });
  const navH = () => (document.querySelector('.nav') as HTMLElement).offsetHeight;

  function render(i: number, animate: boolean) {
    const s = STEPS[i];
    num.textContent = `${pad(i + 1)} / ${pad(STEPS.length)}`;
    kick.textContent = s.kicker;
    title.textContent = s.title;
    line.textContent = s.line;
    card.innerHTML = cardHtml(s);
    dotEls.forEach((d, k) => {
      d.classList.toggle('done', k < i);
      d.classList.toggle('now', k === i);
      if (k === i) d.setAttribute('aria-current', 'step'); else d.removeAttribute('aria-current');
    });
    diag.set({ flow: s.flow, who: s.who, ext: s.ext, status: s.status });
    if (animate && !reduced() && copy.animate) {
      copy.animate([{ opacity: 0, transform: 'translateY(8px)' }, { opacity: 1, transform: 'none' }], { duration: 420, easing: 'cubic-bezier(.2,.7,.2,1)' });
    }
  }

  /* called once per animation frame by the page's single scroll handler */
  function update() {
    if (isMobile()) return;
    const r = track.getBoundingClientRect();
    const range = track.offsetHeight - pin.offsetHeight;
    if (range <= 0) return;
    const p = Math.min(1, Math.max(0, (navH() - r.top) / range));
    const i = Math.min(STEPS.length - 1, Math.floor(p * STEPS.length));
    if (i !== cur) { render(i, cur !== -1); cur = i; }
  }
  render(0, false); cur = 0;

  /* mobile list: from -> to chip pair with a short animated wire, then headline, line, card */
  const list = document.getElementById('how-list')!;
  list.innerHTML = STEPS.map((s, i) => `<li class="m-step">
    <p class="mono m-num"><b>${pad(i + 1)} / ${pad(STEPS.length)}</b> ${esc(s.kicker)}</p>
    <div class="m-pair">${chip(s.pair[0])}<span class="m-wire"><em class="mono">${esc(s.pair[2])}</em><i aria-hidden="true"></i></span>${chip(s.pair[1])}</div>
    <h3>${esc(s.title)}</h3><p class="m-line">${esc(s.line)}</p>
    <div class="acard">${cardHtml(s)}</div></li>`).join('');

  return { update };
}

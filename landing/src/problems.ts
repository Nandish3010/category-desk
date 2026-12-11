import { PROBLEMS } from './data';
import { createDiagram } from './diagram';

const esc = (s: string) => s.replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]!));

export function initProblems() {
  const list = document.getElementById('prob-list')!;
  const route = document.getElementById('prob-route')!;
  const out = document.getElementById('prob-out')!;
  const diag = createDiagram(document.getElementById('prob-diagram')!, { fit: 'box', variant: 'compact' });
  const btns: HTMLButtonElement[] = [];
  let sel = -1;

  PROBLEMS.forEach((p, i) => {
    const li = document.createElement('li');
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'pchip';
    b.setAttribute('aria-pressed', 'false');
    b.textContent = p.p;
    b.addEventListener('click', () => select(i));
    li.appendChild(b);
    list.appendChild(li);
    btns.push(b);
  });

  function select(i: number) {
    if (i === sel) return;
    sel = i;
    const p = PROBLEMS[i];
    btns.forEach((b, k) => b.setAttribute('aria-pressed', String(k === i)));
    route.innerHTML = p.route.split('→').map((s) => `<span class="rchip mono">${esc(s.trim())}</span>`).join('<span class="rarrow" aria-hidden="true">→</span>');
    out.textContent = p.out;
    diag.set({ flow: p.flow, who: p.who, ext: p.ext, status: p.status });
    out.parentElement!.animate?.([{ opacity: 0, transform: 'translateY(6px)' }, { opacity: 1, transform: 'none' }], { duration: 300, easing: 'ease-out' });
  }
  select(4); // default: the short shipment
}

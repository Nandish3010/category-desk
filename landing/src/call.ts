import { reduced } from './state';

type Who = 'harbor' | 'karan' | 'anchor' | 'sunil';
type Ev =
  | { k: 'line'; who: Who; text: string; gloss?: string; rb?: boolean }
  | { k: 'tool'; name: string; args: string; res: string; warn?: boolean }
  | { k: 'guard'; text: string }
  | { k: 'rb'; text: string }
  | { k: 'approval' }
  | { k: 'status'; text: string };

const PEOPLE: Record<Who, { name: string; img?: string; color: string; init?: string }> = {
  harbor: { name: 'Harbor', img: '/img/harbor.webp', color: 'var(--harbor)' },
  anchor: { name: 'Anchor', img: '/img/anchor.webp', color: 'var(--anchor)' },
  karan: { name: 'Karan (vendor, PawPure)', color: 'var(--ink-2)', init: 'K' },
  sunil: { name: 'Sunil (vendor, Whiskerly)', color: 'var(--ink-2)', init: 'S' },
};

const HARBOR: Ev[] = [
  { k: 'status', text: 'call connects, the agent speaks first. PO-2042 and Karan ji’s relationship notes are preloaded.' },
  { k: 'line', who: 'harbor', text: 'Haan ji, namaste Karan ji! Main Category Desk se Harbor bol raha hoon. Aapki beti ke school annual day ki preparations kaisi chal rahi hain? Aur humne jo naya order raise kiya hai na, Salmon Bites wala, uske cartons aur dispatch date confirm karni thi.', gloss: 'Hello Karan ji, Harbor from Category Desk. How are the school annual day preparations going? And for the new Salmon Bites order I need to confirm cartons and dispatch date.' },
  { k: 'line', who: 'karan', text: 'Haan ji, Karan here. Boliye.', gloss: 'Yes, Karan here. Go ahead.' },
  { k: 'line', who: 'harbor', text: 'Karan ji, jo naya order Salmon Bites ka hai, uske liye aap kitne cartons bhej rahe hain aur kab dispatch karenge?', gloss: 'How many cartons will you send, and when will you dispatch?' },
  { k: 'line', who: 'karan', text: 'Humare paas abhi sirf 20 cartons ready hain, baaki next week. Hum Saturday tak dispatch kar sakte hain.', gloss: 'Only 20 cartons are ready now, the rest next week. We can dispatch by Saturday.' },
  { k: 'line', who: 'harbor', rb: true, text: 'Theek hai Karan ji. Toh aap 20 cartons Saturday tak dispatch kar rahe hain, sahi?', gloss: 'So you are dispatching 20 cartons by Saturday, correct?' },
  { k: 'rb', text: 'READ-BACK before write: 20 cartons · Saturday' },
  { k: 'line', who: 'karan', text: 'Haan, 20 cartons aur Saturday, bilkul sahi.', gloss: 'Yes, 20 cartons and Saturday, exactly right.' },
  { k: 'tool', name: 'confirm_po_with_vendor', args: '{po_id: PO-2042, qty_cartons: 20, dispatch_date: 2026-12-12, confirmed: true}', res: 'matches_order: false · ordered 34 · "needs the category manager’s OK (shortage limit 10%)"', warn: true },
  { k: 'guard', text: 'Guardrail: vendor quantity differs from the PO. The PO is unchanged and the agent may not accept the gap.' },
  { k: 'line', who: 'harbor', text: 'Thank you, Karan ji. Abhi quantity kam hai toh main ise manager ke approval ke liye bhej raha hoon.', gloss: 'Thank you. Since the quantity is lower, I am sending this to the manager for approval.' },
  { k: 'line', who: 'karan', text: 'Ji, aap manager se baat kar lo. Thank you, bye.', gloss: 'Yes, please speak to your manager. Thank you, bye.' },
  { k: 'tool', name: 'log_promise', args: '{direction: theirs, counterparty: PAWPURE, text: "Dispatch 20 cartons on Saturday."}', res: 'promise_id PRM-506A3A' },
  { k: 'tool', name: 'log_promise', args: '{direction: ours, due: 2026-12-14, text: "Share the Bangalore grain-free treats search trend."}', res: 'promise_id PRM-A46C63' },
  { k: 'tool', name: 'end_call', args: '{summary_hint: "Confirmed 20 cartons dispatch for Saturday, pending manager approval for shortage."}', res: 'Call will end after your goodbye.' },
  { k: 'line', who: 'harbor', text: 'Theek hai Karan ji. Manager se approval hum le lenge. … Theek hai, thank you. Bye!', gloss: 'Okay Karan ji, we will get the manager’s approval. Thank you, bye!' },
  { k: 'status', text: 'after the call' },
  { k: 'approval' },
];

const ANCHOR: Ev[] = [
  { k: 'status', text: 'call connects, Whiskerly Foods (V-WHI), contact prefers Hinglish.' },
  { k: 'line', who: 'anchor', text: 'Haan ji, namaste Sunil ji! Main category team se bol raha hoon. Last time aapne Hosur wale new warehouse ke baare mein bataya tha, waisa sab set ho gaya?', gloss: 'Hello Sunil ji. Last time you told me about the new Hosur warehouse; did that all get set up?' },
  { k: 'line', who: 'sunil', text: 'Hi, yes go ahead. Let’s talk in English please.' },
  { k: 'line', who: 'anchor', text: 'Great to hear from you. I wanted to discuss our margin terms for the upcoming period. We are looking at a 28 percent margin while keeping the 30-day payment terms as they are currently. How does that sound?' },
  { k: 'line', who: 'sunil', text: 'Look, on margin the best I can do is 27.5 percent. That is already generous.' },
  { k: 'tool', name: 'evaluate_offer', args: '{vendor: V-WHI, by: vendor, margin_pct: 27.5, credit_days: 30, moq_units: 300}', res: 'within_limits: true · round 1 · action: counter at 28%' },
  { k: 'line', who: 'sunil', text: 'We also need faster payment. Make it 21 days, otherwise it does not work for us.' },
  { k: 'tool', name: 'get_trade_levers', args: '{vendor: V-WHI, margin_pct: 27.5}', res: 'faster_payment: pay in 21 days instead of 30 · worth 1.0 margin pts' },
  { k: 'line', who: 'sunil', text: 'Hmm. Okay, if you give me the homepage banner I can stay at 27.5 percent, with 25 day payment.' },
  { k: 'tool', name: 'evaluate_offer', args: '{vendor: V-WHI, margin_pct: 27.5, credit_days: 25}', res: 'round 4 · action: accept_with_trade' },
  { k: 'tool', name: 'log_concession', args: '{vendor: V-WHI, direction: given, what: "homepage banner slot for one week"}', res: 'concession_id REL-487DAA' },
  { k: 'line', who: 'anchor', rb: true, text: 'Theek hai, toh 27.5 percent margin, 25 days payment term, aur homepage banner slot, agreed?', gloss: 'So 27.5 percent margin, 25 days payment and the homepage banner slot, agreed?' },
  { k: 'rb', text: 'READ-BACK before write: 27.5% · 25 days · banner slot' },
  { k: 'line', who: 'sunil', text: 'Yes, that is agreed.' },
  { k: 'tool', name: 'record_agreement', args: '{vendor: V-WHI, margin_pct: 27.5, credit_days: 25, confirmed: true}', res: '"Agreed: margin 27.5%, payment 25 days."' },
  { k: 'guard', text: 'Guardrail: within limits (floor 25%), so no manager approval is needed.' },
  { k: 'line', who: 'sunil', text: 'By the way, am I talking to a bot?' },
  { k: 'line', who: 'anchor', text: 'I’m an AI assistant from Category Desk, and I’m handling your work myself.' },
];

const SCRIPTS = { harbor: HARBOR, anchor: ANCHOR } as const;
type Key = keyof typeof SCRIPTS;

export function initPlayer() {
  const root = document.getElementById('player')!;
  const lines = document.getElementById('tx-lines')!;
  const sys = document.getElementById('sys-items')!;
  const inbox = document.getElementById('inbox')!;
  const empty = document.getElementById('inbox-empty')!;
  const playBtn = document.getElementById('pl-play') as HTMLButtonElement;
  const restartBtn = document.getElementById('pl-restart') as HTMLButtonElement;
  const meta = document.getElementById('tx-meta')!;
  const wave = document.getElementById('wave') as HTMLCanvasElement;
  const tabs = Array.from(root.querySelectorAll<HTMLButtonElement>('[role=tab]'));
  const wctx = wave.getContext('2d')!;
  let key: Key = 'harbor', token = 0, paused = false, finished = false, started = false;
  let speaker: string | null = null, visible = false, raf = 0;
  const instant = () => reduced();

  const esc = (s: string) => s.replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]!));

  function drawWave(t: number) {
    raf = 0;
    if (!visible) return;
    const w = wave.width, h = wave.height;
    wctx.clearRect(0, 0, w, h);
    const color = speaker ? getComputedStyle(root).getPropertyValue('--wc') || '#1F2A2E' : '#DCE3DF';
    wctx.fillStyle = color;
    const n = 28;
    for (let i = 0; i < n; i++) {
      const a = speaker && !paused ? 0.25 + 0.75 * Math.abs(Math.sin(t / 130 + i * 0.7) * Math.sin(t / 370 + i * 1.3)) : 0.08;
      const bh = Math.max(2, a * h);
      wctx.fillRect(i * (w / n) + 1, (h - bh) / 2, w / n - 3, bh);
    }
    raf = requestAnimationFrame(drawWave);
  }
  const kick = () => { if (!raf && visible) raf = requestAnimationFrame(drawWave); };
  new IntersectionObserver((e) => { visible = e[0].isIntersecting; kick(); }, { threshold: 0.05 }).observe(root);

  const wait = async (ms: number, my: number) => {
    let left = ms;
    while (left > 0) {
      if (my !== token) return false;
      await new Promise((r) => setTimeout(r, 40));
      if (!paused) left -= 40;
    }
    return my === token;
  };
  const gate = async (my: number) => { while (paused && my === token) await new Promise((r) => setTimeout(r, 80)); return my === token; };

  function addSys(html: string, cls = '') {
    const d = document.createElement('div');
    d.className = 'sc ' + cls;
    d.innerHTML = html;
    sys.appendChild(d);
    return d;
  }
  function addApproval() {
    empty.hidden = true;
    const d = document.createElement('div');
    d.className = 'approval';
    d.innerHTML = `<p class="card-h mono" style="color:var(--warn);margin:0 0 6px">APR-66327D · po_vendor_qty</p><p>Accept vendor quantity on PO-2042: 20 cartons against 34 ordered</p><p class="meta mono">rule inward.short_shipment_tolerance_pct</p><div class="ap-row"><span class="pill pending mono" data-status>Pending</span><span class="ap-btns"><button class="btn btn-sm btn-ok" data-act="approve" type="button">Approve</button><button class="btn btn-sm btn-line" data-act="reject" type="button">Reject</button></span></div><p class="meta mono">demo buttons, client-side only</p>`;
    inbox.appendChild(d);
  }

  async function run() {
    const my = ++token;
    paused = false; finished = false; started = true;
    playBtn.textContent = 'Pause';
    lines.innerHTML = ''; sys.innerHTML = ''; inbox.querySelectorAll('.approval').forEach((n) => n.remove()); empty.hidden = false;
    meta.textContent = key === 'harbor' ? 'demo replay of a real test call, 11 Dec 2026' : 'demo replay of a real test call, Anchor with Whiskerly Foods';
    const fast = instant();
    for (const ev of SCRIPTS[key]) {
      if (!(await gate(my))) return;
      if (ev.k === 'line') {
        const p = PEOPLE[ev.who];
        const li = document.createElement('li');
        li.className = 'ln';
        li.style.setProperty('--c', p.color);
        const av = p.img ? `<img class="av" src="${p.img}" width="36" height="36" alt="">` : `<span class="av human" aria-hidden="true">${p.init}</span>`;
        li.innerHTML = `${av}<div><span class="who">${esc(p.name)}</span><p class="tx-t"></p></div>`;
        lines.appendChild(li);
        const t = li.querySelector('.tx-t') as HTMLElement;
        speaker = ev.who; root.style.setProperty('--wc', p.img ? (ev.who === 'harbor' ? '#3B82C4' : '#E5674F') : '#55636A'); kick();
        if (fast) t.textContent = ev.text;
        else {
          for (let i = 0; i < ev.text.length; i += 2) {
            if (!(await gate(my))) return;
            t.textContent = ev.text.slice(0, i + 2);
            lines.scrollTop = lines.scrollHeight;
            await wait(14, my);
          }
          t.textContent = ev.text;
        }
        if (ev.rb) t.insertAdjacentHTML('beforeend', ' <span class="rb mono">READ-BACK</span>');
        if (ev.gloss) t.insertAdjacentHTML('beforeend', `<span class="gloss">${esc(ev.gloss)}</span>`);
        lines.scrollTop = lines.scrollHeight;
        speaker = null;
        if (!fast && !(await wait(450, my))) return;
      } else if (ev.k === 'status') {
        const li = document.createElement('li');
        li.className = 'mono'; li.style.cssText = 'color:var(--ink-2);font-size:.72rem;text-align:center';
        li.textContent = '— ' + ev.text + ' —';
        lines.appendChild(li);
      } else if (ev.k === 'tool') {
        addSys(`<span class="k">${ev.name}</span> ${esc(ev.args)}<span class="r ${ev.warn ? 'warn' : ''}">→ ${esc(ev.res)}</span>`);
        if (!fast && !(await wait(900, my))) return;
      } else if (ev.k === 'rb') {
        addSys(`<b>${esc(ev.text)}</b>`, 'rbk');
        if (!fast && !(await wait(500, my))) return;
      } else if (ev.k === 'guard') {
        addSys(esc(ev.text), 'guard');
        if (!fast && !(await wait(900, my))) return;
      } else if (ev.k === 'approval') {
        if (!fast && !(await wait(500, my))) return;
        addApproval();
      }
    }
    finished = true; playBtn.textContent = 'Replay';
  }

  playBtn.addEventListener('click', () => {
    if (finished || !started) { run(); return; }
    paused = !paused; playBtn.textContent = paused ? 'Play' : 'Pause'; kick();
  });
  restartBtn.addEventListener('click', () => run());
  tabs.forEach((t, i) => {
    t.addEventListener('click', () => select(t.dataset.call as Key));
    t.addEventListener('keydown', (e) => {
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
      const n = tabs[(i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length];
      n.focus(); select(n.dataset.call as Key);
    });
  });
  function select(k: Key) {
    key = k;
    tabs.forEach((t) => { const on = t.dataset.call === k; t.setAttribute('aria-selected', String(on)); t.tabIndex = on ? 0 : -1; });
    run();
  }
  root.addEventListener('click', (e) => {
    const b = (e.target as HTMLElement).closest<HTMLButtonElement>('[data-act]');
    if (!b) return;
    const card = b.closest('.approval')!;
    const pill = card.querySelector<HTMLElement>('[data-status]')!;
    const ok = b.dataset.act === 'approve';
    pill.className = 'pill mono ' + (ok ? 'ok' : 'no');
    pill.textContent = ok ? 'Approved (demo)' : 'Rejected (demo)';
    card.querySelectorAll('button').forEach((x) => ((x as HTMLButtonElement).disabled = true));
  });
  new IntersectionObserver((e) => { if (e[0].isIntersecting && !started) { run(); } }, { threshold: 0.35 }).observe(root);
}

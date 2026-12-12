'use strict';
/* Category Desk console. Static, no deps. Contract: /Users/NS/build-with-gemini/BUILD.md */

const $ = (id) => document.getElementById(id);
const WS_BASE = (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host;
const AGENT_FALLBACK = [
  { id: 'compass', name: 'Compass', role: 'Category Lead' },
  { id: 'beacon', name: 'Beacon', role: 'Onboarding' },
  { id: 'anchor', name: 'Anchor', role: 'Negotiation' },
  { id: 'harbor', name: 'Harbor', role: 'Inward' },
];

const S = {
  mode: '', events: [], live: [], approvals: [], pos: [], slots: [], terms: [], applications: [], tasks: [], memories: [],
  agents: [], agent: 'harbor', cp: '', tab: 'pos',
  expanded: new Set(), flashed: new Set(),
};
const C = { // call state
  phase: 'idle', // idle | connecting | live | ending
  ws: null, callId: null, agent: null, muted: false, lat: [],
  open: { caller: null, agent: null }, localTyped: [],
  claimed: new Set(), micCtx: null, micNode: null, micStream: null, playCtx: null, playNode: null, speaking: false,
};

/* ---------- helpers ---------- */
function h(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? '' : v);
  }
  for (const k of kids.flat()) if (k != null && k !== false) e.append(k.nodeType ? k : document.createTextNode(String(k)));
  return e;
}
const clear = (e) => { while (e.firstChild) e.removeChild(e.firstChild); return e; };
function parse(v) { if (typeof v === 'string') { try { return JSON.parse(v); } catch (_) { return v; } } return v; }
function asList(v) { v = parse(v); if (Array.isArray(v)) return v; if (v && typeof v === 'object') return Object.entries(v).map(([k, x]) => (x && typeof x === 'object' ? { id: k, ...x } : { id: k, value: x })); return []; }
function fmt(v) { v = parse(v); if (v == null) return ''; if (typeof v === 'object') return JSON.stringify(v); return String(v); }
function pretty(v) { try { return JSON.stringify(parse(v), null, 2); } catch (_) { return String(v); } }
function tsMs(ts) { if (ts == null) return null; if (typeof ts === 'number') return ts < 1e12 ? ts * 1000 : ts; const d = Date.parse(ts); return isNaN(d) ? null : d; }
/* dates: "13 Dec, 8:35 AM IST"; plain dates "13 Dec"; rupees "₹1,23,456"; snake_case keys humanised */
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
function ist(ts) {
  const m = tsMs(ts); if (m == null) return null;
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: 'Asia/Kolkata', year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: '2-digit', hour12: true }).formatToParts(new Date(m)).map((x) => [x.type, x.value]));
  return { y: +p.year, mo: +p.month, d: +p.day, time: `${p.hour}:${p.minute} ${p.dayPeriod}` };
}
function dtStr(ts) { const t = ist(ts); return t ? `${t.d} ${MONTHS[t.mo - 1]}, ${t.time} IST` : ''; }
function timeStr(ts) { return dtStr(ts); }
function dateStr(v) { // 2026-12-13 -> "13 Dec" (with the year when it is not this year)
  const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(String(v == null ? '' : v)); if (!m) return v == null ? '' : String(v);
  return `${+m[3]} ${MONTHS[+m[2] - 1]}` + (+m[1] !== new Date().getFullYear() ? ' ' + m[1] : '');
}
function localDt(v) { // "2026-12-12T10:00" (already local, no zone) -> "12 Dec, 10:00 AM IST"
  const m = /^(\d{4}-\d\d-\d\d)[T ](\d\d):(\d\d)/.exec(String(v == null ? '' : v)); if (!m) return dateStr(v);
  const hr = +m[2]; return `${dateStr(m[1])}, ${hr % 12 || 12}:${m[3]} ${hr < 12 ? 'AM' : 'PM'} IST`;
}
const inr = (n) => '₹' + Number(n).toLocaleString('en-IN', { maximumFractionDigits: 2 });
function rs(text) { return typeof text !== 'string' ? text : text.replace(/\b(?:Rs\.?|INR)\s?(\d[\d,]*(?:\.\d+)?)/g, (_, n) => '₹' + n).replace(/(\d)\s?rupees\b/g, '₹$1').replace(/₹\s+/g, '₹').replace(/\b(\d{4}-\d\d-\d\d)\b/g, (d) => dateStr(d)); }
const ACRONYMS = { gst: 'GST', fssai: 'FSSAI', pan: 'PAN', msme: 'MSME', iec: 'IEC', po: 'PO', grn: 'GRN', moq: 'MOQ', fda: 'FDA', iso: 'ISO', cin: 'CIN', tds: 'TDS' };
function humanKey(k) {
  const w = String(k == null ? '' : k).replace(/[_-]+/g, ' ').trim().split(/\s+/).filter(Boolean).map((x) => ACRONYMS[x.toLowerCase()] || x.toLowerCase());
  const t = w.join(' '); return t.charAt(0).toUpperCase() + t.slice(1);
}
function humanStatus(v) { return String(v == null ? '' : v).replace(/\d{4}-\d\d-\d\d/g, (d) => dateStr(d)); }
/* seeded demo history is tagged so it never passes for a real call */
const isSampleId = (id) => /SEED|^CALL-ACT/.test(String(id || ''));
function isSample(o) { const p = parse(o && o.payload); return !!((p && typeof p === 'object' && p.seeded) || (o && (o.seeded || isSampleId(o.id) || isSampleId(o.call_id)))); }
const sampleTag = () => h('span', { class: 'tag sample', title: 'Seeded demo history, not a call anyone placed' }, 'Sample history');
/* strip speech markers the transcription leaves behind and collapse a repeated opening sentence */
function cleanSpeech(text) {
  let t = String(text == null ? '' : text)
    .replace(/<\/?[a-z_ -]{1,24}>/gi, ' ').replace(/\{[a-z_ -]{1,24}\}/gi, ' ').replace(/\[(?:no[ _-]?speech|noise|pause|silence|inaudible)\]/gi, ' ')
    .replace(/[ \t]{2,}/g, ' ').trim();
  const parts = t.match(/[^.!?।]+[.!?।]*\s*/g) || [t];
  if (parts.length > 1) {
    const norm = (x) => x.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
    const first = norm(parts[0]);
    const out = [];
    parts.forEach((x, i) => { const n = norm(x); if (n && i > 0 && n.length > 8 && (n === first || n === norm(parts[i - 1]))) return; out.push(x); });
    t = out.join('').trim();
  }
  return t;
}
function toast(msg, kind) {
  const t = h('div', { class: 'toast ' + (kind || '') }, msg);
  $('toasts').append(t);
  setTimeout(() => t.remove(), 6000);
}
/* demo passcode: asked once, kept in localStorage; without it the console stays read-only */
let passRequired = false;
let openDemo = false;  // server OPEN_DEMO: no passcode for calls / writes (learned from /api/config and /api/state)
function setOpenDemo(v) { openDemo = !!v; if (openDemo) passRequired = false; }
const getPass = () => localStorage.getItem('cd_passcode') || '';
function modal(kids, onEsc) {
  const wrap = h('div', { class: 'pm-back', role: 'dialog', 'aria-modal': 'true' }, h('div', { class: 'pm' }, kids));
  const key = (e) => { if (e.key === 'Escape') { e.preventDefault(); onEsc(); } };
  document.addEventListener('keydown', key);
  document.body.append(wrap);
  wrap.close = () => { document.removeEventListener('keydown', key); wrap.remove(); };
  return wrap;
}
/* Plain-English call problems, shown under the Call button (not a vanishing toast). kind: bad | info */
function showCallNote(title, body, kind) {
  const n = $('callNote'); if (!n) return;
  n.hidden = false; n.className = 'callnote ' + (kind || 'bad');
  clear(n).append(h('b', {}, title), h('span', { class: 'cn-do' }, body),
    h('button', { class: 'cn-x', type: 'button', 'aria-label': 'Dismiss', onclick: () => { n.hidden = true; } }, '×'));
  n.setAttribute('role', kind === 'info' ? 'status' : 'alert');
}
/* Map the server's call-start errors (gate.MESSAGES, ws_call) to what the judge should do next */
function explainCallError(msg) {
  const m = String(msg || '');
  if (/too many wrong passcodes/i.test(m)) return ['Too many wrong passcodes', 'Wait about 10 minutes, then enter the passcode from the submission form again. Copy it exactly.'];
  if (/passcode/i.test(m) && !/configured/i.test(m)) return ['That passcode was not accepted', 'Use Enter passcode in the Start here bar (or press Call again) and type the judge passcode from the submission form.'];
  if (/no demo passcode configured/i.test(m)) return ['Calls are switched off on this deployment', 'The demo passcode is not set on the server, so live calls are disabled. Please contact the team that submitted this project.'];
  if (/line is busy|too many calls/i.test(m)) return ['All call lines are busy', 'Other visitors are on calls right now. Wait a minute or two and press Call again. A line frees up as soon as someone hangs up.'];
  if (/daily call budget/i.test(m)) return ["Today's live call budget is used up", 'To keep costs under control the demo allows a fixed number of call minutes per day, shared by everyone. It resets tomorrow (UTC). You can still read the dashboard, approvals and past call memories.'];
  if (/unknown agent or counterparty/i.test(m)) return ['That agent or contact is not available', 'Reload the page, pick an agent and a counterparty again, then press Call.'];
  if (/no start message/i.test(m)) return ['The call did not start', 'The connection was too slow to begin. Check your network and press Call again.'];
  return ['The call could not start', (m || 'Something went wrong on the server.') + ' Wait a few seconds and press Call again; if it keeps failing, reload the page.'];
}
function askPasscode(err) {
  return new Promise((resolve) => {
    let wrap;
    const done = (v) => { wrap.close(); resolve(v); };
    const input = h('input', { type: 'password', placeholder: 'Passcode', autocomplete: 'off', 'aria-label': 'Demo passcode', 'aria-describedby': 'pmErr' });
    wrap = modal([
      h('h3', { id: 'pmT' }, 'Enter the judge passcode'),
      h('p', {}, h('b', {}, 'The passcode is in the submission form.'), ' Paste it below to place live calls with the agents.'),
      h('p', { class: 'pm-sub' }, 'Live calls use Google Cloud credits, so they are passcode-protected. Reading the dashboard never needs it.'),
      h('form', { class: 'pm-form', onsubmit: (e) => { e.preventDefault(); done(input.value.trim()); } }, input,
        h('div', { id: 'pmErr', class: 'pm-err', role: 'alert' }, err || ''),
        h('div', { class: 'pm-acts' },
          h('button', { class: 'btn primary', type: 'submit' }, 'Unlock'),
          h('button', { class: 'btn', type: 'button', onclick: () => done('') }, 'Not now'))),
    ], () => done(''));
    wrap.firstChild.setAttribute('aria-labelledby', 'pmT');
    setTimeout(() => input.focus(), 30);
  });
}
function confirmModal(title, body, okLabel) {
  return new Promise((resolve) => {
    let wrap;
    const done = (v) => { wrap.close(); resolve(v); };
    const ok = h('button', { class: 'btn danger', type: 'button', onclick: () => done(true) }, okLabel || 'Confirm');
    wrap = modal([h('h3', { id: 'pmT' }, title), h('p', {}, body),
      h('div', { class: 'pm-acts' }, ok, h('button', { class: 'btn', type: 'button', onclick: () => done(false) }, 'Cancel'))], () => done(false));
    wrap.firstChild.setAttribute('aria-labelledby', 'pmT');
    setTimeout(() => ok.focus(), 30);
  });
}
async function ensurePasscode(force) {  // force: an explicit "Enter passcode" click, also in open demo (unlocks the private numbers)
  if (!passRequired && !(force && openDemo)) return '';
  let p = getPass(), err = '';
  for (let i = 0; i < 4; i++) {
    if (p) {
      const resp = await fetch('/api/auth', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ passcode: p }) }).catch(() => null);
      const r = resp ? await resp.json().catch(() => ({})) : {};
      if (r.ok) { localStorage.setItem('cd_passcode', p); return p; }
      localStorage.removeItem('cd_passcode');
      if (resp && resp.status === 429) { C.issue = true; showCallNote(...explainCallError('Too many wrong passcodes')); toast('Too many wrong passcodes. Try again in a few minutes.'); throw new Error('Passcode locked out'); }
      if (!resp) err = 'Could not reach the server to check the passcode. Check your connection and try again.';
      else err = 'That passcode was not accepted. Check the one on the submission form and try again.';
    }
    p = await askPasscode(err);
    if (!p) break;
  }
  toast(openDemo ? 'No passcode saved. You can keep using the demo: calls and approvals are open. The passcode only unlocks the private policy numbers.' : 'Passcode needed: the console is read-only without it. The passcode is in the submission form.', openDemo ? '' : 'error');
  throw new Error('Demo passcode required');
}
async function api(method, path, body) {
  const headers = body ? { 'Content-Type': 'application/json' } : {};
  if (method !== 'GET') { const p = await ensurePasscode(); if (p) headers['X-Demo-Passcode'] = p; }
  const res = await fetch(path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  if (!res.ok) { let d = ''; try { d = (await res.json()).detail || ''; } catch (_) {} throw new Error(`${method} ${path} failed (${res.status}) ${typeof d === 'string' ? d : JSON.stringify(d)}`); }
  try { return await res.json(); } catch (_) { return null; }
}
/* avatar: round image from /avatars/<id>.webp; falls back to a coloured initial if the file is missing */
function avatar(id, size, extra) {
  const m = agentMeta(id); const cls = 'av av-' + size + (extra ? ' ' + extra : '') + ' ' + (id || '');
  return h('img', { class: cls, src: `/avatars/${id}.webp`, alt: m.name || id || '', title: m.name || id || '', loading: 'lazy',
    onerror: (e) => { const t = e.target; const f = h('span', { class: cls + ' av-fallback', title: t.title }, (m.name || id || '?').charAt(0)); t.replaceWith(f); } });
}
const agentMeta = (id) => S.agents.find((a) => a.id === id) || AGENT_FALLBACK.find((a) => a.id === id) || { id, name: id, role: '' };

/* ---------- state ---------- */
let stateTimer = null;
function scheduleState() { clearTimeout(stateTimer); stateTimer = setTimeout(loadState, 150); }
async function loadState() {
  try {
    const s = await api('GET', '/api/state');
    S.mode = s.mode || S.mode;
    openDemo = !!s.open_demo; passRequired = !!s.passcode_required && !openDemo;
    S.events = asList(s.events).map(normEvent);
    reconcileLive();
    S.approvals = asList(s.approvals);
    S.pos = asList(s.pos); S.slots = asList(s.slots); S.terms = asList(s.terms);
    S.applications = asList(s.applications); S.tasks = asList(s.tasks); S.memories = asList(s.memories);
    renderAll();
  } catch (e) { toast('Could not load state: ' + e.message); }
}
function reconcileLive() {
  for (let i = S.live.length - 1; i >= 0; i--) {
    const l = S.live[i];
    const ev = S.events.find((e) => e.type === 'tool' && !C.claimed.has(e.id) && String(e.call_id) === String(C.callId) && String(e.title || '').split(' ')[0] === l.name);
    if (ev) { C.claimed.add(ev.id); S.live.splice(i, 1); }
  }
}
function normEvent(e) { return { ...e, payload: parse(e.payload), undo: parse(e.undo) }; }
function sortedEvents() { return [...S.events].sort((a, b) => (tsMs(b.ts) || 0) - (tsMs(a.ts) || 0) || (b.id > a.id ? 1 : -1)); }

async function loadAgents() {
  try {
    const r = await api('GET', '/api/agents');
    const list = Array.isArray(r) ? r : (r.agents || asList(r));
    S.agents = list.length ? list : AGENT_FALLBACK;
  } catch (e) { S.agents = AGENT_FALLBACK; toast('Could not load agents: ' + e.message); }
  if (!S.agents.some((a) => a.id === S.agent)) S.agent = S.agents[0].id;
  renderPills(); renderCp();
}

/* ---------- events websocket ---------- */
let evWs = null, evDelay = 1000;
function connectEvents() {
  const ws = new WebSocket(WS_BASE + '/ws/events'); evWs = ws;
  ws.onopen = () => { evDelay = 1000; $('evStatus').classList.add('ok'); loadState(); };
  ws.onmessage = (m) => {
    let d; try { d = JSON.parse(m.data); } catch (_) { return; }
    // BUILD.md says {"type":"event", ...row} but the row has its own "type" column, which can overwrite the
    // message type; so accept {type:"event", event:{...}} and also a bare row (has title + agent/call_id).
    if (d.type === 'state_changed') scheduleState();
    else if (d.type === 'approval') onApproval(d.approval && typeof d.approval === 'object' ? d.approval : d);
    else if (d.event && typeof d.event === 'object') onEvent(d.event);
    else if (d.type === 'event' || (d.title !== undefined && d.id !== undefined)) onEvent(d);
  };
  ws.onclose = () => { $('evStatus').classList.remove('ok'); setTimeout(connectEvents, evDelay); evDelay = Math.min(evDelay * 1.7, 10000); };
  ws.onerror = () => { try { ws.close(); } catch (_) {} };
}
function onEvent(d) {
  const ev = normEvent(d);
  const i = S.events.findIndex((x) => x.id === ev.id);
  if (i >= 0) S.events[i] = ev; else S.events.push(ev);
  reconcileLive();
  renderTimeline();
}
function onApproval(d) {
  const i = S.approvals.findIndex((x) => x.id === d.id);
  if (i >= 0) S.approvals[i] = d; else S.approvals.push(d);
  renderApprovals();
}

/* ---------- rendering: top bar, pills, cp ---------- */
function renderMode() { const b = $('modeBadge'); b.textContent = 'mode: ' + (S.mode || '?'); b.className = 'badge ' + (S.mode || ''); }
function renderPills() {
  const box = clear($('agentPills'));
  for (const a of S.agents) {
    box.append(h('button', { class: 'pill' + (a.id === S.agent ? ' sel' : ''), disabled: C.phase !== 'idle', onclick: () => { S.agent = a.id; renderPills(); renderCp(); } },
      avatar(a.id, 'sm'), h('span', { class: 'ptxt' }, h('b', {}, a.name), h('small', {}, a.role || agentMeta(a.id).role))));
  }
  const m = agentMeta(S.agent); $('callTitle').textContent = `${m.name} (${m.role || ''})`.replace(' ()', '');
  renderCallAvatar();
}
function renderCallAvatar() { clear($('callAvatar')).append(avatar(C.phase === 'idle' ? S.agent : (C.agent || S.agent), 'lg', C.phase === 'live' ? 'active' : '')); }
function renderCp() {
  const a = S.agents.find((x) => x.id === S.agent) || {};
  const cps = asList(a.counterparties).map((c) => (typeof c === 'string' ? { id: c, name: c } : c));
  const sel = clear($('cpSelect'));
  for (const c of cps) { const nm = c.name || c.id; sel.append(h('option', { value: c.id }, c.kind && !nm.includes('(') ? `${nm} (${c.kind})` : nm)); }
  if (!cps.length) sel.append(h('option', { value: '' }, 'no counterparties'));
  const bc = (S.pack && S.pack.default_brand_cp) || 'PAWPURE', dc = (S.pack && S.pack.default_driver_cp) || 'DRV-07';
  const DEF = { compass: 'MGR-01', beacon: bc, anchor: bc, harbor: dc };
  const want = (S.cpByAgent && S.cpByAgent[S.agent]) || DEF[S.agent];
  S.cp = cps.some((c) => c.id === want) ? want : (cps[0] ? cps[0].id : '');
  sel.value = S.cp;
  sel.disabled = C.phase !== 'idle';
  if (C.phase === 'idle') renderMemory();
}
$('cpSelect').addEventListener('change', (e) => { S.cp = e.target.value; (S.cpByAgent = S.cpByAgent || {})[S.agent] = S.cp; renderMemory(); });

/* ---------- memory card ---------- */
function memBlock(entry, title, cls) {
  entry = parse(entry) || {};
  const box = h('div', { class: cls || '' }, h('h3', {}, title));
  if (typeof entry === 'string') { box.append(h('p', {}, entry)); return box; }
  if (entry.summary) box.append(h('p', {}, entry.summary));
  const cm = asList(entry.commitments);
  if (cm.length) box.append(h('div', { class: 'k' }, 'Open commitments'), h('ul', {}, cm.map((c) => h('li', {}, (c.text || fmt(c)) + (c.due ? ` (due ${dateStr(c.due)})` : '') + (c.status && c.status !== 'open' ? ` [${c.status}]` : '')))));
  const pr = parse(entry.preferences);
  if (pr && (Array.isArray(pr) ? pr.length : Object.keys(pr).length || typeof pr === 'string')) {
    const txt = typeof pr === 'string' ? pr : Array.isArray(pr) ? pr.map(fmt).join(', ') : Object.entries(pr).map(([k, v]) => `${k}: ${fmt(v)}`).join(', ');
    box.append(h('p', {}, h('span', { class: 'k' }, 'Preferences: '), txt));
  }
  const oi = asList(entry.open_issues);
  if (oi.length) box.append(h('p', {}, h('span', { class: 'k' }, 'Open issues: '), oi.map((x) => fmt(x.value ?? x.text ?? x)).join('; ')));
  if (entry.terms && Object.keys(parse(entry.terms) || {}).length) box.append(h('p', {}, h('span', { class: 'k' }, 'Terms: '), fmt(entry.terms)));
  if (entry.tone) box.append(h('p', {}, h('span', { class: 'k' }, 'Tone: '), fmt(entry.tone)));
  return box;
}
let callMem = { start: null, end: null, name: '' };
function cpName(id) { for (const a of S.agents) for (const c of asList(a.counterparties)) if (c.id === id) return c.name || id; return id; }
function renderMemory() {
  const box = clear($('memoryCard'));
  if (C.phase === 'idle' && !callMem.end) {
    const rows = S.memories.filter((m) => m.counterparty_id === S.cp).sort((a, b) => (tsMs(b.ts) || 0) - (tsMs(a.ts) || 0));
    if (rows[0]) box.append(memBlock(rows[0].entry, 'Memory: ' + cpName(S.cp) + ' (last call)'));
    return;
  }
  if (callMem.start) box.append(memBlock(callMem.start, 'Memory: ' + callMem.name));
  else if (C.phase !== 'idle') box.append(h('h3', {}, 'Memory: ' + callMem.name), h('p', { class: 'none' }, 'No earlier memory for this counterparty.'));
  if (callMem.end) box.append(memBlock(callMem.end, 'New entry from this call', 'newentry'));
}

/* ---------- transcript ---------- */
function tScroll() { const t = $('transcript'); t.scrollTop = t.scrollHeight; }
function tClearEmpty() { const e = $('transcript').querySelector('.empty'); if (e) e.remove(); }
function addSys(text) { tClearEmpty(); $('transcript').append(h('div', { class: 'bubble sys' }, text)); tScroll(); }
function onTranscript(role, text, fin) {
  role = role === 'caller' ? 'caller' : 'agent';
  text = cleanSpeech(text);
  if (!text) { if (fin && C.open[role]) { C.open[role].remove(); C.open[role] = null; } return; }
  tClearEmpty();
  let b = C.open[role];
  if (!b && role === 'caller') { // adopt a locally typed bubble the server echoes back
    const i = C.localTyped.findIndex((x) => x.text.trim().toLowerCase() === String(text).trim().toLowerCase());
    if (i >= 0) { b = C.localTyped[i].el; C.localTyped.splice(i, 1); }
  }
  if (!b) { b = h('div', { class: 'bubble ' + role }, role === 'caller' ? null : avatar(C.agent || S.agent, 'xs'), h('div', { class: 'bbody' }, h('b', {}, role === 'caller' ? 'Caller' : agentMeta(C.agent || S.agent).name), h('span', { class: 't' }))); $('transcript').append(b); }
  b.querySelector('.t').textContent = text;
  b.classList.toggle('partial', !fin);
  C.open[role] = fin ? null : b;
  tScroll();
}

/* ---------- timeline ---------- */
function toolTitle(name, args, result) { return `${name}${args && Object.keys(args).length ? ' ' + Object.values(args).map(fmt).join(' ') : ''}`; }
function renderTimeline() {
  const box = clear($('timeline'));
  const items = [];
  for (const l of S.live) items.push(h('div', { class: 'ev live' }, h('div', { class: 'head' }, (l.agent ? avatar(l.agent, 'xs') : h('i', { class: 'dot' })), h('div', { class: 't' }, 'tool: ' + l.title)),
    h('div', { class: 'meta' }, h('span', {}, timeStr(l.at)), h('span', { class: 'tag' }, 'live call'),
      h('button', { class: 'linkbtn', onclick: () => { toggle('l' + l.at); renderTimeline(); } }, S.expanded.has('l' + l.at) ? 'hide payload' : 'payload')),
    S.expanded.has('l' + l.at) ? h('pre', {}, pretty({ args: l.args, result: l.result })) : null));
  for (const ev of sortedEvents()) {
    const isAp = /approval/i.test(ev.type || '');
    const open = S.expanded.has('e' + ev.id);
    const canUndo = ev.undo && !ev.undone;
    items.push(h('div', { class: 'ev' + (ev.undone ? ' undone' : '') + (isAp ? ' is-approval' : '') },
      h('div', { class: 'head' }, (!isAp && ev.agent ? avatar(ev.agent, 'xs') : h('i', { class: 'dot ' + (isAp ? 'approval' : '') })), h('div', { class: 't' }, ev.title || ev.type)),
      h('div', { class: 'meta' }, h('span', {}, timeStr(ev.ts)), ev.agent ? h('span', { class: 'tag' }, ev.agent) : null, ev.type ? h('span', { class: 'tag' + (isAp ? ' maroon' : '') }, ev.type) : null,
        ev.undone ? h('span', { class: 'tag maroon' }, 'undone') : null,
        isSample(ev) ? sampleTag() : null,
        h('button', { class: 'linkbtn', onclick: () => { toggle('e' + ev.id); renderTimeline(); } }, open ? 'hide payload' : 'payload'),
        canUndo ? h('button', { class: 'btn small danger', onclick: (e) => undo(ev, e.target) }, 'Undo') : null),
      ev.type === 'document' && window.CDDocs ? window.CDDocs.timelineExtra(ev) : null,
      open ? h('pre', {}, pretty(ev.payload)) : null));
  }
  if (!items.length) items.push(h('div', { class: 'empty' }, 'No actions yet.'));
  box.append(...items);
  $('tlCount').textContent = `(${S.events.length})`;
}
function toggle(k) { if (S.expanded.has(k)) S.expanded.delete(k); else S.expanded.add(k); }
async function undo(ev, btn) {
  btn.disabled = true;
  try { await api('POST', `/api/events/${encodeURIComponent(ev.id)}/undo`); await loadState(); }
  catch (e) { toast('Undo failed: ' + e.message); btn.disabled = false; }
}

/* ---------- approvals ---------- */
function approvalInfo(a) {
  const p = parse(a.payload); const pobj = p && typeof p === 'object' ? p : {};
  let rule = parse(a.rule); let chk = pobj.check || pobj.rule_result || pobj.rule_check || (rule && typeof rule === 'object' ? rule : null) || pobj;
  chk = parse(chk) || {};
  const ruleName = typeof rule === 'string' ? rule : chk.rule || pobj.rule || '';
  const title = chk.message || pobj.message || pobj.title || pobj.summary || a.kind || 'Approval';
  const what = pobj.summary || pobj.what || pobj.description || (pobj.message && chk.message && pobj.message !== chk.message ? pobj.message : '');
  const ctx = [pobj.vendor || pobj.vendor_id || pobj.brand, pobj.po_id || pobj.po].filter(Boolean).join('  ·  ');
  return { title: rs(title), what: rs(what), ruleName, label: chk.label || '', limit: chk.limit ?? pobj.limit, value: chk.value ?? pobj.value, ctx, payload: p, sample: isSample(a) };
}
function renderApprovals() {
  const box = clear($('approvals'));
  const pending = S.approvals.filter((a) => a.status === 'pending').sort((a, b) => (tsMs(b.ts) || 0) - (tsMs(a.ts) || 0));
  const done = S.approvals.filter((a) => a.status !== 'pending').sort((a, b) => (tsMs(b.ts) || 0) - (tsMs(a.ts) || 0));
  $('apCount').textContent = `(${pending.length})`;
  if (!pending.length) box.append(h('div', { class: 'empty' }, 'Nothing waiting for approval.'));
  for (const a of pending) {
    const i = approvalInfo(a); const note = h('input', { type: 'text', placeholder: 'note (optional)' });
    const open = S.expanded.has('a' + a.id);
    const decide = async (d, btns) => { btns.forEach((b) => (b.disabled = true)); try { await api('POST', `/api/approvals/${encodeURIComponent(a.id)}`, { decision: d, note: note.value }); await loadState(); } catch (e) { toast('Decision failed: ' + e.message); btns.forEach((b) => (b.disabled = false)); } };
    const ok = h('button', { class: 'btn small primary' }, 'Approve'); const no = h('button', { class: 'btn small reject' }, 'Reject');
    ok.onclick = () => decide('approve', [ok, no]); no.onclick = () => decide('reject', [ok, no]);
    box.append(h('div', { class: 'ap' },
      h('h4', {}, i.what || i.title, i.sample ? sampleTag() : null),
      i.what && i.title && i.title !== i.what ? h('p', {}, i.title) : null,
      i.ruleName || i.label ? h('p', { class: 'rule' }, i.label ? 'Rule: ' + i.label + ' ' : 'Rule ', i.ruleName ? h('span', { class: 'ruletag', title: 'Playbook rule id' }, i.ruleName) : null) : null,
      (i.limit != null || i.value != null) ? h('div', { class: 'lv' }, h('span', {}, 'limit ', h('b', {}, fmt(i.limit))), h('span', {}, 'value ', h('b', {}, fmt(i.value)))) : null,
      h('div', { class: 'acts' }, ok, no, note),
      h('div', { class: 'foot' }, [agentMeta(a.agent).name, i.ctx, timeStr(a.ts)].filter(Boolean).join('  ·  '), ' ',
        h('button', { class: 'linkbtn', onclick: () => { toggle('a' + a.id); renderApprovals(); } }, open ? 'hide payload' : 'payload')),
      open ? h('pre', { class: 'payload' }, pretty(a.payload)) : null));
  }
  if (done.length) box.append(h('details', { class: 'decided', open: S.expanded.has('adone') ? true : null, ontoggle: (e) => { if (e.target.open) S.expanded.add('adone'); else S.expanded.delete('adone'); } },
    h('summary', {}, `Decided (${done.length})`),
    done.map((a) => { const i = approvalInfo(a); return h('div', { class: 'ap done' }, h('b', {}, i.what || i.title), ' ', h('span', { class: 'tag ' + (a.status === 'approved' ? 'green' : 'maroon') }, a.status), a.note ? h('div', { class: 'foot' }, a.note) : null); })));
}

/* ---------- bottom strip ---------- */
function kv(k, v) { return h('div', { class: 'kv' }, h('span', {}, k), h('span', {}, fmt(v))); }
function slotText(id) { const s = S.slots.find((x) => x.id === id); return s ? `${dateStr(s.date || '')} ${s.start || ''}${s.end ? '-' + s.end : ''}`.trim() : (id || '-'); }
function vendorName(id) { const a = S.terms.find((t) => t.vendor_id === id); return (a && a.vendor_name) || id; }
function renderBottom() {
  const box = clear($('bottomBody'));
  document.querySelectorAll('#tabs button').forEach((b) => b.classList.toggle('active', b.dataset.tab === S.tab));
  let cards = [];
  if (S.tab === 'pos') cards = S.pos.map((p) => card('po' + p.id, [h('h4', {}, p.id, h('span', { class: 'tag' }, p.status)), kv('Vendor', p.vendor_name || p.vendor_id), kv('Items', p.items), kv('Slot', slotText(p.slot_id)),
    kv('Qty ordered', p.qty_ordered), kv('Qty dispatched', p.qty_dispatched), kv('Qty received', p.qty_received), p.eta ? kv('ETA', localDt(p.eta)) : null, p.vehicle_no ? kv('Vehicle', p.vehicle_no) : null]));
  else if (S.tab === 'terms') cards = S.terms.map((t) => card('tm' + t.vendor_id + fmt(t.updated_at), [h('h4', {}, vendorName(t.vendor_id), t.status ? h('span', { class: 'tag' }, t.status) : null),
    kv('Margin', t.margin_pct == null ? '' : t.margin_pct + '%'), kv('Credit days', t.credit_days), kv('MOQ units', t.moq_units), kv('Promo funding', t.promo_funding_pct == null ? '' : t.promo_funding_pct + '%'), t.updated_at ? kv('Updated', timeStr(t.updated_at) || t.updated_at) : null]));
  else if (S.tab === 'apps') cards = S.applications.map((a) => { const docs = asList(a.docs); return card('ap' + a.id, [h('h4', {}, a.brand, h('span', { class: 'tag' }, a.status), h('span', { class: 'tag' }, humanKey(a.category))),
    h('ul', { class: 'docs' }, docs.map((d) => { const st = String(d.value ?? ''); const k = st.startsWith('promised') ? 'promised' : st === 'received' ? 'received' : 'missing'; return h('li', { class: k }, `${humanKey(d.id)}: ${humanStatus(st)}`); }))]); });
  else if (S.tab === 'rel' && window.RelUI) { RelUI.render(box); return; }
  else if (S.tab === 'slots') cards = S.slots.map((s) => card('sl' + s.id, [h('h4', {}, `${dateStr(s.date || '')} ${s.start || ''}-${s.end || ''}`), kv('Slot', s.id), kv('PO', s.po_id || 'free')]));
  else cards = S.tasks.map((t) => card('tk' + t.id, [h('h4', {}, t.id, h('span', { class: 'tag' }, t.status)), kv('Agent', t.agent), kv('For', t.counterparty_id), h('div', {}, t.goal)]));
  if (!cards.length) box.append(h('div', { class: 'empty' }, 'Nothing here yet.')); else box.append(...cards);
}
const lastSeen = {};
function card(key, kids) { // flash when content changes
  const sig = kids.map((k) => (k && k.textContent) || '').join('|');
  const c = h('div', { class: 'card' }, kids);
  if (lastSeen[key] !== undefined && lastSeen[key] !== sig) c.classList.add('flash');
  lastSeen[key] = sig; return c;
}
$('tabs').addEventListener('click', (e) => { const t = e.target.dataset && e.target.dataset.tab; if (t) { S.tab = t; renderBottom(); } });
function renderAll() { renderMode(); renderTimeline(); renderApprovals(); renderBottom(); if (C.phase === 'idle') renderMemory(); }

/* ---------- call controls ---------- */
function renderCallUi() {
  const p = C.phase;
  const btn = $('callBtn');
  btn.textContent = p === 'idle' ? 'Call' : p === 'connecting' ? 'Connecting...' : p === 'live' ? 'Hang up' : 'Ending...';
  btn.className = 'btn wide ' + (p === 'live' ? 'danger' : 'primary');
  btn.disabled = p === 'connecting' || p === 'ending';
  $('textInput').disabled = $('textSend').disabled = p !== 'live';
  $('cpSelect').disabled = p !== 'idle';
  document.querySelectorAll('.pill').forEach((b) => (b.disabled = p !== 'idle'));
  renderCallAvatar();
  const mic = $('micBtn'); const hasMic = !!C.micNode;
  mic.disabled = !hasMic; mic.className = 'mic' + (hasMic ? (C.muted ? ' muted' : ' on') : '');
  $('micState').textContent = p === 'idle' ? 'idle' : p === 'connecting' ? 'connecting' : !hasMic ? (S.mode === 'mock' ? 'text only (mock mode)' : 'no mic') : C.muted ? 'muted' : (C.speaking ? 'agent speaking' : 'listening');
}
function renderLatency() {
  if (!C.lat.length) { $('latChip').textContent = 'latency: - ms'; return; }
  const last = C.lat[C.lat.length - 1]; const avg = Math.round(C.lat.reduce((a, b) => a + b, 0) / C.lat.length);
  $('latChip').textContent = `latency ${Math.round(last)} ms (avg ${avg})`;
}
$('callBtn').addEventListener('click', () => (C.phase === 'idle' ? startCall() : C.phase === 'live' ? endCall() : null));
$('micBtn').addEventListener('click', () => { C.muted = !C.muted; renderCallUi(); });
$('textForm').addEventListener('submit', (e) => {
  e.preventDefault();
  const v = $('textInput').value.trim();
  if (!v || C.phase !== 'live' || !C.ws) return;
  C.ws.send(JSON.stringify({ type: 'text', text: v }));
  tClearEmpty();
  const el = h('div', { class: 'bubble caller' }, h('b', {}, 'Caller (typed)'), h('span', { class: 't' }, v));
  $('transcript').append(el); C.localTyped.push({ text: v, el }); tScroll();
  $('textInput').value = '';
});
$('moreBtn').addEventListener('click', (e) => { e.stopPropagation(); const m = $('moreMenu'); m.hidden = !m.hidden; $('moreBtn').setAttribute('aria-expanded', String(!m.hidden)); });
document.addEventListener('click', () => { $('moreMenu').hidden = true; $('moreBtn').setAttribute('aria-expanded', 'false'); });
$('resetBtn').addEventListener('click', async () => {
  $('moreMenu').hidden = true;
  if (C.phase !== 'idle') { toast('Hang up before resetting.'); return; }
  if (!(await confirmModal('Reset demo data?', 'This wipes every call, approval, task and edit and restores the starting demo data. It cannot be undone.', 'Reset demo'))) return;
  try { await api('POST', '/api/reset'); S.live = []; callMem = { start: null, end: null, name: '' }; clear($('transcript')).append(h('div', { class: 'empty' }, 'Transcript appears here once the call starts.')); C.lat = []; renderLatency(); await loadState(); toast('Demo reset.', 'info'); }
  catch (e) { toast('Reset failed: ' + e.message); }
});

async function setupAudio() {
  const AC = window.AudioContext || window.webkitAudioContext;
  C.playCtx = new AC({ sampleRate: 24000 });
  await C.playCtx.audioWorklet.addModule('audio/player-worklet.js');
  C.playNode = new AudioWorkletNode(C.playCtx, 'player-processor', { numberOfInputs: 0, outputChannelCount: [1] });
  C.playNode.port.onmessage = (e) => { if ('speaking' in e.data) { C.speaking = e.data.speaking; renderCallUi(); } };
  applyPhoneLine();
  await C.playCtx.resume();
}
// Phone-line playback effect: 300-3400 Hz band-limit + light compression (as on a Twilio call). Default on for the vendor agents.
function applyPhoneLine() {
  const ctx = C.playCtx, node = C.playNode;
  if (!ctx || !node) return;
  node.disconnect();
  if (C.phoneChain) { C.phoneChain.forEach((n) => n.disconnect()); C.phoneChain = null; }
  if (!$('phoneLine').checked) { node.connect(ctx.destination); return; }
  const hp = ctx.createBiquadFilter(); hp.type = 'highpass'; hp.frequency.value = 300; hp.Q.value = 0.9;
  const lp = ctx.createBiquadFilter(); lp.type = 'lowpass'; lp.frequency.value = 3400; lp.Q.value = 0.9;
  const comp = ctx.createDynamicsCompressor();
  comp.threshold.value = -26; comp.knee.value = 12; comp.ratio.value = 4; comp.attack.value = 0.005; comp.release.value = 0.15;
  const gain = ctx.createGain(); gain.gain.value = 1.4; // make up the level lost to the band-limit
  node.connect(hp); hp.connect(lp); lp.connect(comp); comp.connect(gain); gain.connect(ctx.destination);
  C.phoneChain = [hp, lp, comp, gain];
}
$('phoneLine').addEventListener('change', applyPhoneLine);
async function startMic() {
  if (C.micNode) return;
  if (!navigator.mediaDevices) { showCallNote('Microphone unavailable', 'This page needs a secure (https) connection and a modern browser such as Chrome or Edge to use the microphone. You can still type messages below.'); return; }
  try {
    C.micStream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    const AC = window.AudioContext || window.webkitAudioContext;
    C.micCtx = new AC();
    await C.micCtx.audioWorklet.addModule('audio/mic-worklet.js');
    const src = C.micCtx.createMediaStreamSource(C.micStream);
    C.micNode = new AudioWorkletNode(C.micCtx, 'mic-processor', { numberOfInputs: 1, numberOfOutputs: 0 });
    C.micNode.port.onmessage = (e) => {
      const { pcm, rms } = e.data;
      if (!C.muted && C.ws && C.ws.readyState === 1 && C.phase === 'live' && C.ws.bufferedAmount < 1e6) C.ws.send(pcm);
      const m = $('micBtn'); m.style.boxShadow = C.muted ? 'none' : `0 0 0 ${Math.min(9, Math.round(rms * 60))}px #8b1a2b33`;
    };
    src.connect(C.micNode);
    await C.micCtx.resume();
  } catch (e) {
    const denied = e && (e.name === 'NotAllowedError' || e.name === 'SecurityError'), none = e && e.name === 'NotFoundError';
    showCallNote(denied ? 'Microphone is blocked' : none ? 'No microphone found' : 'Microphone unavailable',
      denied ? 'Click the lock or camera icon in the address bar, set Microphone to Allow, then hang up and press Call again. You can still type messages below.'
        : none ? 'Plug in or enable a microphone, then hang up and press Call again. You can still type messages below.'
          : 'Another app may be using it. Close it, then hang up and press Call again. You can still type messages below. (' + (e.message || e.name) + ')');
    stopMic();
  }
  renderCallUi();
}
function stopMic() {
  try { if (C.micNode) C.micNode.disconnect(); } catch (_) {}
  if (C.micStream) C.micStream.getTracks().forEach((t) => t.stop());
  if (C.micCtx) C.micCtx.close().catch(() => {});
  C.micNode = C.micStream = C.micCtx = null; $('micBtn').style.boxShadow = 'none';
}
function stopAudio() {
  stopMic();
  if (C.playNode) { try { C.playNode.disconnect(); } catch (_) {} }
  if (C.playCtx) C.playCtx.close().catch(() => {});
  C.playNode = C.playCtx = null; C.speaking = false;
}

async function startCall() {
  if (!S.cp) { toast('Pick a counterparty first.'); return; }
  C.issue = false; { const n = $('callNote'); if (n) n.hidden = true; }
  try { await ensurePasscode(); } catch (_) { if (!C.issue) { C.issue = true; showCallNote('Passcode needed to place a call', 'Press Call again and enter the judge passcode from the submission form. Reading the dashboard works without it.'); } return; }
  C.phase = 'connecting'; renderCallUi();
  C.claimed = new Set(); C.agent = S.agent; C.muted = false; C.open = { caller: null, agent: null }; C.localTyped = []; C.lat = []; renderLatency();
  callMem = { start: null, end: null, name: cpName(S.cp) };
  clear($('transcript'));
  $('phoneLine').checked = S.agent !== 'compass';
  try { await setupAudio(); } catch (e) { showCallNote('Audio could not start', 'Your browser could not open audio playback (' + (e.message || e) + '). Try Chrome or Edge, close other tabs using audio, and press Call again. Typed messages still work.'); stopAudio(); }
  const ws = new WebSocket(WS_BASE + '/ws/call'); ws.binaryType = 'arraybuffer'; C.ws = ws;
  let started = false;
  ws.onopen = () => ws.send(JSON.stringify({ type: 'start', agent: S.agent, counterparty_id: S.cp, task_id: null, passcode: getPass() }));
  ws.onmessage = (m) => (typeof m.data === 'string' ? onCallMsg(JSON.parse(m.data), () => (started = true)) : onAudio(m.data));
  ws.onerror = () => { if (!started && !C.issue) { C.issue = true; showCallNote('Could not reach the call server', 'Check your internet connection, then reload the page and press Call again.'); } };
  ws.onclose = () => {
    if (C.ws !== ws) return;
    if (C.phase !== 'idle' && !started) { if (!C.issue) showCallNote('The call did not start', 'The connection closed before the agent picked up. Press Call again; if it keeps happening, reload the page.'); }
    else if (C.phase === 'live') showCallNote('The call connection dropped', 'Your network may have blinked. Press Call to start a new call; the earlier part of this one is saved in the timeline.');
    finishCall();
  };
}
function onCallMsg(d, markStarted) {
  window.dispatchEvent(new CustomEvent('cd:call', { detail: d })); // docs.js: document photo panel for Beacon / Harbor calls
  switch (d.type) {
    case 'call_started':
      markStarted(); C.phase = 'live'; C.callId = d.call_id;
      if (d.mode) { S.mode = d.mode; renderMode(); }
      callMem.start = d.memory || null; callMem.end = null;
      if (d.counterparty) callMem.name = (typeof d.counterparty === 'object' ? d.counterparty.name : d.counterparty) || callMem.name;
      addSys(`Call started with ${agentMeta(d.agent || C.agent).name} (${callMem.name})`);
      renderMemory(); renderCallUi();
      if (S.mode !== 'mock') startMic();
      break;
    case 'transcript': onTranscript(d.role, d.text || '', !!d.final); break;
    case 'interrupted': if (C.playNode) C.playNode.port.postMessage({ type: 'flush' }); if (C.open.agent) { C.open.agent.classList.remove('partial'); C.open.agent = null; } break;
    case 'latency': C.lat.push(Number(d.ms)); renderLatency(); break;
    case 'tool': {
      S.live.unshift({ name: d.name, title: toolTitle(d.name, d.args, d.result), agent: C.agent, args: d.args, result: d.result, at: Date.now() });
      reconcileLive(); renderTimeline(); break;
    }
    case 'call_ended':
      callMem.end = d.memory || null; renderMemory(); addSys('Call ended.');
      scheduleState(); // events/memories now persisted
      { const w = C.ws; setTimeout(() => { if (C.ws === w && w) { try { w.close(); } catch (_) {} } }, 400); }
      break;
    case 'error': { C.issue = true; if (/passcode/i.test(d.message || '')) localStorage.removeItem('cd_passcode'); showCallNote(...explainCallError(d.message)); if (window.CDJudge) window.CDJudge.refresh(); break; }
  }
}
function onAudio(buf) {
  if (!C.playNode) return;
  const n = buf.byteLength & ~1; if (!n) return;
  C.playNode.port.postMessage({ type: 'pcm', buffer: n === buf.byteLength ? buf : buf.slice(0, n) }, [n === buf.byteLength ? buf : undefined].filter(Boolean));
}
function endCall() {
  if (C.phase !== 'live' || !C.ws) return;
  C.phase = 'ending'; stopMic(); renderCallUi();
  try { C.ws.send(JSON.stringify({ type: 'stop' })); } catch (_) {}
  const ws = C.ws; setTimeout(() => { if (C.ws === ws) { try { ws.close(); } catch (_) {} } }, 8000); // server normally closes after call_ended
}
function finishCall() {
  const ws = C.ws; C.ws = null; try { if (ws && ws.readyState < 2) ws.close(); } catch (_) {}
  stopAudio(); C.phase = 'idle'; C.callId = null;
  window.dispatchEvent(new CustomEvent('cd:call', { detail: { type: 'call_finished' } }));
  S.live = []; renderTimeline(); renderCallUi(); renderPills(); loadState();
}

/* ---------- init ---------- */
async function loadPack() { // category pack (CATEGORY_PACK): label in the top bar, default contacts
  try { S.pack = await api('GET', '/api/pack'); const b = $('packBadge'); b.textContent = 'category: ' + S.pack.name; b.title = 'Subcategories: ' + Object.values(S.pack.subcategories).join(', '); } catch (e) { /* optional */ }
}
(async function init() {
  renderCallUi(); renderLatency();
  await Promise.all([loadAgents(), loadState(), loadPack()]);
  connectEvents();
  renderAll(); renderPills(); renderCp();
})();

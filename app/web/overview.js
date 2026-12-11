/* Command center (landing view). Reads GET /api/overview; reuses globals from app.js (h, clear, $, api, toast, avatar, S, ...). */
(function () {
  const root = $('overviewView');
  let visible = false, data = null, loading = false, error = null, showAll = false, timer = null, poll = null, busy = new Set();
  const LIMIT = 6;
  const KIND = { approval: 'Approval', held_booking: 'Held booking', overdue_promise: 'Overdue promise', call_issue: 'Call issue', dispute: 'Dispute', stockout: 'Stock-out', price_gap: 'Price gap' };
  const FKIND = { relationship: 'Relationship', po: 'PO', growth: 'Growth', stockout: 'Stock-out', pricegap: 'Price gap' };
  const STATUS = { ok: 'On track', watch: 'Watch', alert: 'Needs attention' };
  const num = (v) => (v == null ? '—' : Number(v).toLocaleString('en-IN'));

  function managerName() {
    try {
      const comp = (S.agents || []).find((a) => a.id === 'compass');
      const list = comp ? asList(comp.counterparties) : [];
      const m = list.find((c) => c && (c.id === 'MGR-01' || /manager/i.test(c.kind || ''))) || null;
      const nm = m && (m.name || '');
      if (nm) return nm.split(' (')[0].split(' ')[0].trim();
    } catch (_) {}
    return '';
  }
  function greeting() {
    const hr = new Date().getHours();
    const g = hr < 12 ? 'Good morning' : hr < 17 ? 'Good afternoon' : 'Good evening';
    const n = managerName();
    const day = new Date().toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' });
    return (n ? `${g}, ${n}` : g) + ' · ' + day;
  }
  function ageText(a) {
    if (a.due) return 'Due ' + dateStr(a.due);
    const m = tsMs(a.ts); if (m == null) return '';
    const mins = Math.max(0, Math.round((Date.now() - m) / 60000));
    if (mins < 1) return 'Just now';
    if (mins < 60) return mins + ' min ago';
    if (mins < 1440) return Math.round(mins / 60) + ' h ago';
    return Math.round(mins / 1440) + ' d ago';
  }

  /* ---------- actions ---------- */
  function openCall(agent, cpId) {
    const tab = document.querySelector('#viewTabs button[data-view="console"]'); if (tab) tab.click();
    if (agent) { S.agent = agent; renderPills(); renderCp(); }
    const sel = $('cpSelect');
    if (cpId && sel) {
      if (![...sel.options].some((o) => o.value === cpId)) sel.append(h('option', { value: cpId }, cpId));
      sel.value = cpId; sel.dispatchEvent(new Event('change'));
    }
    const b = $('callBtn'); if (b) { b.scrollIntoView({ block: 'center', behavior: 'smooth' }); b.focus(); }
  }
  async function runButton(btn, el) {
    const key = JSON.stringify(btn);
    if (busy.has(key)) return;
    const mutating = ['approve', 'reject', 'undo'].includes(btn.op);
    try {
      if (btn.op === 'open_call') return openCall(btn.agent, btn.counterparty_id);
      if (btn.op === 'open_view') { const t = document.querySelector(`#viewTabs button[data-view="${btn.view}"]`); if (t) t.click(); return; }
      if (btn.op === 'link') { if (/^\/(?!\/)/.test(String(btn.href || ''))) window.open(btn.href, '_blank', 'noopener'); return; } /* same-site paths only */
      if (!mutating) return;
      busy.add(key); if (el) el.disabled = true;
      if (btn.op === 'undo') await api('POST', `/api/events/${btn.event_id}/undo`);
      else await api('POST', `/api/approvals/${btn.approval_id}`, { decision: btn.op, note: '' });
      toast(btn.op === 'approve' ? 'Approved.' : btn.op === 'reject' ? 'Rejected.' : 'Undone.');
      await refresh(true);
      if (typeof loadState === 'function') loadState();
    } catch (e) { toast(e.message || String(e), 'error'); }
    finally { busy.delete(key); if (el && el.isConnected) el.disabled = false; }
  }
  /* ---------- rendering ---------- */
  const SEV_RANK = { high: 0, medium: 1, low: 2 };
  const sevOf = (a) => (SEV_RANK[a.severity] != null ? a.severity : 'low');
  const sevColor = (s) => (s === 'high' ? 'var(--maroon)' : s === 'medium' ? 'var(--amber)' : 'var(--muted)');
  function tile(label, value, color, sub) {
    return h('div', { class: 'cc-tile' }, h('div', { class: 'cc-tile-n', style: 'color:' + color }, value), h('div', { class: 'cc-tile-l' }, label),
      sub ? h('div', { class: 'cc-tile-sub', title: 'Seeded demo history, not calls anyone placed' }, sub) : null);
  }
  /* the design's "ads booked" tile: Compass's booked value (its scorecard headline), so the tile never reads "no data" */
  function adsBooked(d) {
    const c = (d.agents || []).find((x) => x.id === 'compass');
    return rs((c && c.value && c.value.display) || '—');
  }
  function renderBrief(d) {
    const hd = d.headline || {};
    const n = Number(hd.actions) || 0;
    const title = n ? `${n} decision${n === 1 ? '' : 's'} need${n === 1 ? 's' : ''} you today` : 'Nothing needs you today';
    return h('section', { class: 'cc-brief', 'aria-labelledby': 'ccHello' },
      h('div', { class: 'cc-brief-text' }, h('div', { class: 'cc-hello' }, greeting()), h('h1', { id: 'ccHello' }, title)),
      h('div', { class: 'cc-tiles' },
        tile('need you', num(hd.actions), 'var(--maroon)'),
        tile('calls today', num(hd.calls_today), 'var(--navy)', hd.calls_sample ? `+ ${num(hd.calls_sample)} earlier (sample)` : null),
        tile('ads booked', adsBooked(d), 'var(--navy)'),
        tile('relationships at risk', num(hd.at_risk), 'var(--amber)')));
  }
  function secHead(id, label, sub, color) {
    return h('div', { class: 'cc-sec-head' }, h('h2', { id, style: color ? 'color:' + color : null }, label), h('span', {}, sub));
  }
  function btnEl(b, style) {
    const el = h('button', { class: 'cc-b cc-b-' + (style || 'link'), type: 'button' }, b.label || b.op);
    el.addEventListener('click', () => runButton(b, el));
    return el;
  }
  function hero(a) {
    const sev = sevOf(a);
    const name = agentMeta(a.agent).name || a.agent || '';
    const meta = [KIND[a.kind] || a.kind, name && ('raised by ' + name), a.counterparty_name && ('re ' + a.counterparty_name), ageText(a)].filter(Boolean).join(' · ');
    const btns = a.buttons || [];
    const hasApprove = btns.some((b) => b.op === 'approve');
    let primarySet = false;
    const bEls = btns.map((b) => {
      let st = 'link';
      if (b.op === 'reject') st = 'reject';
      else if (!primarySet && (b.op === 'approve' || !hasApprove)) { st = 'primary'; primarySet = true; }
      return btnEl(b, st);
    });
    return h('article', { class: 'cc-hero' },
      h('div', { class: 'cc-hero-main' },
        h('div', { class: 'cc-hero-meta' }, h('span', { class: 'cc-top' }, 'Top priority'), h('span', {}, meta), a.sample ? sampleTag() : null),
        h('h3', {}, rs(a.title || '')),
        a.why || a.rule ? h('p', { class: 'cc-hero-why' }, rs(a.why || ''), a.why && a.rule ? ' ' : '', a.rule ? ['Rule ', h('span', { class: 'ruletag', title: 'Playbook rule id' }, a.rule)] : null) : null,
        a.recommendation ? h('div', { class: 'cc-rec' }, a.agent ? avatar(a.agent, 'sm') : null,
          h('div', {}, h('div', { class: 'cc-rec-h', style: `color: var(--c-${a.agent}, var(--navy))` }, `${name} recommends`), h('div', {}, rs(a.recommendation)))) : null),
      h('div', { class: 'cc-hero-btns' }, bEls));
    // sev kept for future styling
  }
  function queueRow(a, rank) {
    const sev = sevOf(a);
    const btns = a.buttons || [];
    return h('li', { class: 'cc-qrow' },
      h('div', { class: 'cc-rank' }, String(rank)),
      a.agent ? avatar(a.agent, 'sm', 'cc-av32') : null,
      h('div', { class: 'cc-qmain' },
        h('div', { class: 'cc-qhead' }, h('span', { class: 'cc-qkind', style: 'color:' + sevColor(sev) }, KIND[a.kind] || a.kind || 'Action'), h('b', {}, rs(a.title || '')), a.sample ? sampleTag() : null),
        a.why ? h('div', { class: 'cc-qwhy' }, rs(a.why)) : null),
      h('div', { class: 'cc-qdue', style: 'color:' + sevColor(sev) }, ageText(a)),
      h('div', { class: 'cc-qbtns' }, btns.map((b, i) => btnEl(b, i === 0 ? 'outline' : 'link'))));
  }
  function renderActions(d) {
    const list = (d.actions || []).map((a, i) => [a, i]).sort((x, y) => (SEV_RANK[sevOf(x[0])] - SEV_RANK[sevOf(y[0])]) || (x[1] - y[1])).map((x) => x[0]);
    const sec = h('section', { class: 'cc-sec', 'aria-labelledby': 'ccActH' }, secHead('ccActH', '1 · Decide now', 'Highest severity first', 'var(--maroon)'));
    if (!list.length) { sec.append(h('div', { class: 'cc-empty' }, h('i', { class: 'cc-dot' }), 'Nothing needs you right now')); return sec; }
    sec.append(hero(list[0]));
    const rest = list.slice(1);
    if (rest.length) {
      const QL = 5;
      const shown = showAll ? rest : rest.slice(0, QL);
      sec.append(h('ul', { class: 'cc-queue' }, shown.map((a, i) => queueRow(a, i + 2))));
      if (rest.length > QL) sec.append(h('button', { class: 'cc-more', type: 'button', onclick: () => { showAll = !showAll; render(); } }, showAll ? 'Show fewer' : `Show all ${list.length}`));
    }
    return sec;
  }
  function stat(label, value, title, color) {
    return h('div', { title: title || null }, h('div', { class: 'cc-sn', style: color ? 'color:' + color : null }, value), h('div', { class: 'cc-sl' }, label));
  }
  const pctText = (v) => (typeof v === 'number' ? Math.round(v) + '%' : '—');
  function inwardParts(inw) {
    const t = typeof inw.target_otif_pct === 'number' ? inw.target_otif_pct : null;
    const low = typeof inw.otif_pct === 'number' && t != null && inw.otif_pct < t;
    const o = inw.orders || {};
    const noDrv = Number(o.no_driver) || 0;
    const orders = h('div', { class: 'cc-inw-orders' }, 'Orders: ',
      `${num(o.open)} open · ${num(o.in_transit)} in transit · ${num(o.due_24h)} due in 24 h · `,
      h('span', { style: noDrv > 0 ? 'color:var(--maroon);font-weight:600' : null }, `${num(o.no_driver)} without driver`));
    return { t, low, o, orders };
  }
  function inwardPanel(a) {
    const inw = a.inward;
    const { t, low, o } = inwardParts(inw);
    const tile = (n, l, bad) => h('div', { class: 'cc-ip-tile' + (bad ? ' cc-ip-bad' : '') }, h('div', { class: 'cc-ip-n' }, n), h('div', { class: 'cc-ip-l' }, l));
    const days = typeof inw.grn_delay_days === 'number' ? inw.grn_delay_days.toFixed(1) + ' d' : '—';
    const rows = inw.vendors || [];
    const noDrv = Number(o.no_driver) || 0;
    return h('article', { class: 'cc-ip', 'aria-labelledby': 'ccIpH' },
      h('div', { class: 'cc-ip-head' }, avatar(a.id, 'sm', 'cc-av36'),
        h('div', { class: 'cc-ip-id' }, h('h3', { id: 'ccIpH' }, 'Inward performance by vendor'),
          h('span', {}, `Harbor · last 90 days · ${num(inw.deliveries)} vendor deliveries · in full = ${num(inw.in_full_pct)}% fill or more`)),
        h('button', { class: 'btn small', type: 'button', onclick: () => openCall(a.id, a.default_counterparty_id) }, 'Call with Harbor')),
      h('div', { class: 'cc-ip-tiles' },
        tile(pctText(inw.otif_pct), 'OTIF' + (t != null ? (low ? ' · below ' : ' · target ') + Math.round(t) + '%' : ''), low),
        tile(pctText(inw.fill_pct), 'avg fill rate'),
        tile(pctText(inw.on_time_pct), 'on time'),
        typeof inw.grn_delay_days === 'number' ? tile(days, 'avg GRN delay') : null,
        tile(pctText(o.order_fill_pct), 'of open PO units dispatched')),
      h('div', { class: 'cc-ip-orders' },
        h('span', {}, h('b', {}, num(o.open)), ' open POs'), h('span', {}, h('b', {}, num(o.in_transit)), ' in transit'),
        h('span', {}, h('b', {}, num(o.due_24h)), ' due in 24 h'),
        h('span', { class: noDrv > 0 ? 'cc-ip-warn' : null }, h('b', {}, num(o.no_driver)), ' without a driver')),
      rows.length ? h('div', { class: 'cc-inw-wrap', tabindex: 0, role: 'region', 'aria-label': 'Vendor OTIF table' },
        h('table', { class: 'cc-inw-t cc-ip-t' },
          h('thead', {}, h('tr', {}, ['Vendor', 'OTIF', 'Fill', 'On time', 'Deliveries'].map((x) => h('th', { scope: 'col' }, x)))),
          h('tbody', {}, rows.map((v) => h('tr', {},
            h('th', { scope: 'row', class: 'cc-inw-v' }, v.name || v.vendor_id || ''),
            h('td', v.below_target ? { class: 'cc-inw-low' } : {}, pctText(v.otif_pct) + (v.below_target ? ' · below' : '')),
            h('td', {}, pctText(v.fill_pct)), h('td', {}, pctText(v.on_time_pct)), h('td', {}, num(v.deliveries))))))) : h('div', { class: 'cc-empty' }, 'No vendor deliveries in the last 90 days.'));
  }
  const SMAP = { ok: ['On track', 'cc-s-ok'], watch: ['Needs you', 'cc-s-watch'], alert: ['At risk', 'cc-s-alert'] };
  function scorecard(a) {
    const v = a.value || {};
    const col = `var(--c-${a.id}, var(--c-system))`;
    const prog = typeof v.progress === 'number' ? Math.round(Math.max(0, Math.min(1, v.progress)) * 100) : null;
    const lc = a.last_call;
    const st = SMAP[a.status] ? a.status : 'ok';
    const lat = a.avg_latency_ms;
    return h('article', { class: 'cc-card', style: 'border-top-color:' + col, 'aria-label': a.name },
      h('div', { class: 'cc-card-head' }, avatar(a.id, 'lg', 'cc-av48'),
        h('div', { class: 'cc-card-id' }, h('b', {}, a.name), h('span', {}, a.role || '')),
        h('span', { class: 'cc-pill ' + SMAP[st][1] }, SMAP[st][0])),
      h('div', {},
        h('div', { class: 'cc-value-l' }, v.label || ''),
        h('div', { class: 'cc-value-n' }, v.display == null ? '—' : rs(String(v.display))),
        v.sub ? h('div', { class: 'cc-value-s' }, rs(v.sub)) : null,
        prog != null ? h('div', { class: 'cc-bar', role: 'progressbar', 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': prog }, h('i', { style: `width:${prog}%;background:${col}` })) : null),
      h('div', { class: 'cc-minis' },
        stat('calls today', num(a.calls_today), a.calls_sample ? `${num(a.calls_today)} real calls today. ${num(a.calls_sample)} earlier calls are sample history.` : 'Real calls today'),
        stat('done', num(a.actions_done), `${num(a.actions_done)} actions, ${num(a.tasks_done)} tasks done`),
        stat('success', a.success_rate == null ? '—' : a.success_rate + '%', a.success_basis || 'No ended calls yet'),
        stat('reply', lat == null ? '—' : (lat / 1000).toFixed(1) + ' s', lat == null ? 'No latency data yet' : `${num(lat)} ms average over ${a.latency_calls || 0} calls`, lat != null && lat > 1500 ? 'var(--maroon)' : null)),
      h('div', { class: 'cc-last' },
        lc ? [h('div', { class: 'cc-last-h' }, 'Last call · ' + [timeStr(lc.ts), lc.counterparty_name].filter(Boolean).join(' · '), lc.sample ? [' ', sampleTag()] : null), h('div', { class: 'cc-clamp2' }, rs(lc.summary || ''))]
           : h('div', { class: 'cc-last-h' }, 'No calls yet')),
      a.focus ? h('div', { class: 'cc-focusbox cc-f-' + st }, rs(a.focus)) : null,
      h('button', { class: 'cc-callbtn', type: 'button', onclick: () => openCall(a.id, a.default_counterparty_id) }, 'Call with ' + a.name));
  }
  function renderAgents(d) {
    return h('section', { class: 'cc-sec', 'aria-labelledby': 'ccAgH' },
      secHead('ccAgH', '2 · How your agents are doing', 'Today, with the one thing to watch for each', 'var(--navy)'),
      h('div', { class: 'cc-cards' }, (d.agents || []).map(scorecard)),
      (d.agents || []).filter((a) => a.inward).map(inwardPanel));
  }
  const GROUPS = [['relationship', 'Relationships', 'risk'], ['po', 'Purchase orders', 'watch'], ['growth', 'Growth plan', 'not started'],
    ['stockout', 'Stock-out risks', 'low stock'], ['pricegap', 'Price gaps', 'gap']];
  function focusItem(f, word) {
    const sc = typeof f.score === 'number' ? f.score : null;
    const tone = sc == null ? 'none' : sc < 50 ? 'bad' : sc < 70 ? 'mid' : 'good';
    const why = Array.isArray(f.why) ? f.why : (f.why ? [f.why] : []);
    return h('div', { class: 'cc-fitem' },
      h('div', { class: 'cc-fmain' },
        h('b', {}, rs(f.title || '')),
        why.length ? h('div', { class: 'cc-fwhy' }, rs(why.join(' · '))) : null,
        f.button ? btnEl(f.button, 'link') : null),
      h('span', { class: 'cc-score cc-sc-' + tone, title: sc == null ? null : 'Score ' + sc + ' of 100' }, sc == null ? word : String(sc)));
  }
  function renderFocus(d) {
    const list = (d.focus || []).slice().sort((x, y) => (x.rank || 0) - (y.rank || 0));
    const sec = h('section', { class: 'cc-sec', 'aria-labelledby': 'ccFoH' }, secHead('ccFoH', '3 · Keep an eye on', 'Not urgent yet. Worst first.', 'var(--navy)'));
    const cards = GROUPS.map(([k, label, word]) => {
      const items = list.filter((f) => f.kind === k);
      return items.length ? h('div', { class: 'cc-gcard' }, h('h3', {}, label), items.map((f) => focusItem(f, word))) : null;
    }).filter(Boolean);
    const other = list.filter((f) => !GROUPS.some((g) => g[0] === f.kind));
    if (other.length) cards.push(h('div', { class: 'cc-gcard' }, h('h3', {}, 'Other'), other.map((f) => focusItem(f, 'watch'))));
    sec.append(cards.length ? h('div', { class: 'cc-groups' }, cards) : h('div', { class: 'cc-empty' }, h('i', { class: 'cc-dot' }), 'Nothing else flagged'));
    return sec;
  }
  function skeleton() {
    const bar = (w) => h('div', { class: 'cc-skel', style: `width:${w}` });
    return h('div', { class: 'cc-wrap', 'aria-busy': 'true' },
      h('div', { class: 'cc-brief' }, h('div', { class: 'cc-brief-text' }, bar('180px'), bar('420px')), h('div', { class: 'cc-tiles' }, [1, 2, 3, 4].map(() => h('div', { class: 'cc-tile' }, bar('50%'), bar('70%'))))),
      h('div', { class: 'cc-hero' }, bar('60%'), bar('90%'), bar('80%')),
      h('div', { class: 'cc-cards' }, [1, 2, 3, 4].map(() => h('div', { class: 'cc-card' }, bar('60%'), bar('90%'), bar('80%')))));
  }
  function render() {
    clear(root);
    if (!data && error) {
      root.append(h('div', { class: 'cc-wrap' }, h('div', { class: 'cc-error', role: 'alert' }, h('p', {}, 'Could not load the command center: ' + error), h('button', { class: 'cc-b cc-b-primary', type: 'button', onclick: () => refresh() }, 'Retry'))));
      return;
    }
    if (!data) { root.append(skeleton()); return; }
    root.append(h('div', { class: 'cc-wrap' }, renderBrief(data), renderActions(data), renderAgents(data), renderFocus(data)));
  }

  /* ---------- data ---------- */
  async function refresh(quiet) {
    if (loading) return;
    loading = true;
    if (!data && !quiet) { error = null; render(); }
    try { data = await api('GET', '/api/overview'); error = null; }
    catch (e) { error = e.message || String(e); if (data && quiet !== true) toast('Command center refresh failed: ' + error, 'error'); }
    loading = false;
    if (visible) render();
  }
  function schedule() { if (!visible) return; clearTimeout(timer); timer = setTimeout(() => refresh(true), 500); }

  function setView(v) {
    visible = v === 'overview';
    root.hidden = !visible;
    document.body.classList.toggle('cc-active', visible);
    if (visible) {
      document.querySelector('main.cols').style.display = 'none';
      document.querySelector('footer.bottom').style.display = 'none';
      render(); refresh(true);
    }
    clearInterval(poll);
    if (visible) poll = setInterval(() => refresh(true), 30000);
    try { history.replaceState(null, '', '#' + v); } catch (_) {}
  }
  $('viewTabs').addEventListener('click', (e) => { const b = e.target.closest && e.target.closest('button[data-view]'); if (b) setView(b.dataset.view); });

  (function connect(delay) {
    const ws = new WebSocket(WS_BASE + '/ws/events');
    ws.onopen = () => { delay = 1000; };
    ws.onmessage = schedule;
    ws.onclose = () => setTimeout(() => connect(Math.min(delay * 1.7, 10000)), delay);
    ws.onerror = () => { try { ws.close(); } catch (_) {} };
  })(1000);

  // landing view: honour #console / #growth deep links, else overview
  const want = (location.hash || '').replace('#', '');
  const start = ['console', 'growth'].includes(want) ? want : 'overview';
  const tab = document.querySelector(`#viewTabs button[data-view="${start}"]`);
  if (tab) tab.click(); else setView('overview');
  window.commandCenter = { refresh, setView };
})();

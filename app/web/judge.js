/* Judge onboarding: "Start here" bar on the Command center, and a no-cost replay of real recorded calls in the console's call panel.
   Replays are static JSON under /replays/ (transcripts, tool calls and latencies from app/reports); nothing here touches the live store. */
(function () {
  const DISMISS = 'cd_start_dismissed';
  const bar = $('startBar');
  const R = { active: false, data: null, pos: 0, i: 0, speed: 1, paused: false, timer: null, last: 0, done: false, apCard: null };

  const tab = (v) => { const b = document.querySelector(`#viewTabs button[data-view="${v}"]`); if (b) b.click(); };

  /* ---------- Start here bar ---------- */
  function renderBar() {
    clear(bar);
    if (localStorage.getItem(DISMISS)) { bar.classList.remove('on'); return; }
    bar.classList.add('on');
    bar.append(h('div', { class: 'sb-in' },
      h('div', { class: 'sb-what' }, h('b', {}, 'Start here. '), 'Category Desk is a team of four voice AI agents that phone vendors, drivers and brands for a retail category manager, and stop to ask you before anything risky.'),
      h('div', { class: 'sb-acts' },
        h('button', { class: 'btn small primary', type: 'button', onclick: () => replay() }, '▶ Replay a real call'),
        h('button', { class: 'btn small', type: 'button', onclick: placeLive, title: 'Needs the judges passcode' }, 'Place a live call'),
        h('button', { class: 'btn small', type: 'button', onclick: approve }, 'Approve something')),
      h('div', { class: 'sb-tip' }, 'Replay is free and needs no passcode. Live calls use Google Cloud credits, so they need the passcode from the submission form.'),
      h('button', { class: 'sb-x', type: 'button', 'aria-label': 'Dismiss the start bar', title: 'Dismiss', onclick: () => { localStorage.setItem(DISMISS, '1'); renderBar(); } }, '×')));
  }
  function syncBar() { bar.hidden = !document.body.classList.contains('cc-active'); }
  new MutationObserver(syncBar).observe(document.body, { attributes: true, attributeFilter: ['class'] });
  syncBar(); renderBar();

  function placeLive() {
    tab('console');
    const panel = $('callPanel');
    const note = $('callNote');
    note.hidden = false;
    clear(note).append(h('b', {}, 'Placing a live call: '), "calls use Google Cloud credits, so they need the judges' passcode (from the submission form). Pick an agent and a counterparty, then press Call and you will be asked for it. Prefer not to? ",
      h('button', { class: 'linkbtn', type: 'button', onclick: () => replay() }, '▶ Replay a real call'), ' instead.');
    panel.scrollIntoView({ block: 'start', behavior: 'smooth' });
    panel.classList.add('pulse'); setTimeout(() => panel.classList.remove('pulse'), 2400);
    const b = $('callBtn'); if (b) b.focus({ preventScroll: true });
  }
  function approve() {
    tab('overview');
    const go = (n) => { const t = $('ccActH'); if (t) t.scrollIntoView({ block: 'start', behavior: 'smooth' }); else if (n < 8) setTimeout(() => go(n + 1), 250); };
    go(0);
  }

  /* ---------- Replay ---------- */
  function bubble(role, text) {
    const who = R.data.agent;
    return h('div', { class: 'bubble ' + role }, role === 'caller' ? null : avatar(who, 'xs'),
      h('div', { class: 'bbody' }, h('b', {}, role === 'caller' ? 'Caller' : R.data.agent_name), h('span', { class: 't' }, cleanSpeech(text))));
  }
  const tx = () => $('transcript');
  function put(el) { tClearEmpty(); tx().append(el); tScroll(); }
  let latSeen = [];
  function fire(ev) {
    switch (ev.kind) {
      case 'sys': put(h('div', { class: 'bubble sys' }, ev.text)); break;
      case 'caller': case 'agent': put(bubble(ev.kind, ev.text)); break;
      case 'latency':
        latSeen.push(ev.ms);
        put(h('div', { class: 'rchip lat', title: 'Time from the caller finishing to the first agent audio' }, `⏱ ${ev.ms.toLocaleString('en-IN')} ms`));
        $('latChip').textContent = `latency ${ev.ms} ms (avg ${Math.round(latSeen.reduce((a, b) => a + b, 0) / latSeen.length)})`;
        break;
      case 'tool':
        put(h('div', { class: 'rchip tool' + (ev.held ? ' held' : ev.ok === false ? ' bad' : '') }, h('b', {}, '⚙ ' + ev.name), h('span', {}, ' ' + (ev.args || '')), h('span', { class: 'rres' }, ' → ' + (ev.result || ''))));
        break;
      case 'approval': {
        const card = h('div', { class: 'rapproval' }, h('div', { class: 'ra-h' }, 'Needs your OK: ', h('b', {}, ev.summary)),
          h('div', { class: 'ra-r' }, `Rule: ${ev.label} `, h('span', { class: 'ruletag' }, ev.rule)),
          h('div', { class: 'ra-n' }, `Raised by ${ev.raised_by}. This is a replay, so nothing was added to your real approvals inbox.`));
        put(card);
        R.apCard = h('div', { class: 'ap replay-ap' }, h('h4', {}, ev.summary, h('span', { class: 'tag replay' }, 'Replay')),
          h('p', { class: 'rule' }, `Rule: ${ev.label} `, h('span', { class: 'ruletag' }, ev.rule)),
          h('div', { class: 'foot' }, 'Appears here the way it did on the real call. Not a real approval.'));
        mountAp();
        break;
      }
    }
  }
  function mountAp() { const box = $('approvals'); if (box && R.apCard && !R.apCard.isConnected) box.prepend(R.apCard); }
  const _ra = window.renderApprovals;
  if (typeof _ra === 'function') window.renderApprovals = function () { _ra.apply(this, arguments); mountAp(); };

  function barUi() {
    const b = clear($('replayBar')); b.hidden = !R.data;
    $('callPanel').classList.toggle('replaying', !!R.data);
    if (!R.data) return;
    const d = R.data;
    b.append(h('div', { class: 'rb-label' }, h('b', {}, 'Replay of a real Gemini Live call on ' + d.recorded_label), ` · ${d.agent_name} with ${d.counterparty} · ${d.language}`),
      h('details', { class: 'rb-note' }, h('summary', {}, 'How this was recorded'), d.note),
      h('div', { class: 'rb-ctl' },
        R.done
          ? [h('button', { class: 'btn small primary', type: 'button', onclick: () => replay(d.id) }, '↻ Replay again'), h('button', { class: 'btn small', type: 'button', onclick: other }, '▶ ' + (d.id === 'harbor' ? 'Anchor' : 'Harbor') + ' call'), h('button', { class: 'btn small', type: 'button', onclick: stop }, 'Close')]
          : [h('button', { class: 'btn small', type: 'button', onclick: () => { R.paused = !R.paused; barUi(); } }, R.paused ? '▶ Resume' : '❚❚ Pause'),
             ...[1, 2, 4].map((x) => h('button', { class: 'btn small' + (R.speed === x ? ' primary' : ''), type: 'button', onclick: () => { R.speed = x; barUi(); } }, x + '×')),
             h('button', { class: 'btn small reject', type: 'button', onclick: stop }, 'Stop')]));
  }
  function tick() {
    const now = performance.now(); const dt = now - R.last; R.last = now;
    if (R.paused) return;
    R.pos += dt * R.speed;
    const evs = R.data.events;
    while (R.i < evs.length && evs[R.i].t <= R.pos) fire(evs[R.i++]);
    if (R.i >= evs.length) { clearInterval(R.timer); R.timer = null; R.done = true; R.active = false; barUi(); renderPlayButtons(); }
  }
  function other() { replay(R.data && R.data.id === 'harbor' ? 'anchor' : 'harbor'); }
  function stop() {
    clearInterval(R.timer); R.timer = null; R.active = false; R.done = false; R.data = null;
    if (R.apCard) { R.apCard.remove(); R.apCard = null; }
    barUi(); renderPlayButtons();
    clear(tx()).append(h('div', { class: 'empty' }, 'Transcript appears here once the call starts.'));
    $('latChip').textContent = 'latency: - ms';
  }
  async function replay(id) {
    if (C.phase !== 'idle') { toast('Hang up the live call first.'); return; }
    id = id || (['harbor', 'anchor'].includes(S.agent) ? S.agent : 'harbor');
    let data;
    try { data = await fetch(`replays/${id}.json`).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); }); }
    catch (e) { toast('Could not load the replay: ' + e.message); return; }
    if (R.timer) clearInterval(R.timer);
    if (R.apCard) { R.apCard.remove(); R.apCard = null; }
    tab('console');
    Object.assign(R, { active: true, data, pos: 0, i: 0, paused: false, done: false, speed: id === 'anchor' ? 2 : 1, last: performance.now() });
    latSeen = [];
    S.agent = data.agent; renderPills(); renderCp();
    clear(tx()); $('latChip').textContent = 'latency: - ms';
    barUi(); renderPlayButtons();
    $('callPanel').scrollIntoView({ block: 'start', behavior: 'smooth' });
    R.timer = setInterval(tick, 100);
  }
  function renderPlayButtons() {
    const row = clear($('replayRow'));
    row.append(h('button', { class: 'btn small replaybtn', type: 'button', disabled: R.active ? true : null, onclick: () => replay() }, '▶ Replay a real call'),
      h('span', { class: 'rnote' }, 'Free, no passcode. Recorded Gemini Live calls.'));
  }
  renderPlayButtons();
  window.CDJudge = { replay, stop, active: () => R.active, placeLive };
})();

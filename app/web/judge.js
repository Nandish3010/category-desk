/* Judge onboarding: "Start here" bar on the Command center. The primary path is a LIVE call. Open demo (server OPEN_DEMO=1, learned from /api/config): no passcode, capped. Otherwise it sits behind the demo passcode. */
(function () {
  const DISMISS = 'cd_start_dismissed';
  const bar = $('startBar');
  let open = false, caps = null;  // from /api/health: never hardcoded

  const tab = (v) => { const b = document.querySelector(`#viewTabs button[data-view="${v}"]`); if (b) b.click(); };

  /* ---------- Start here bar ---------- */
  function unlock() {
    ensurePasscode(true).then(() => renderBar()).catch(() => {});
  }
  const SAY = h('ul', { class: 'sb-say' },
    h('li', {}, '"Hi, give me a quick update on my open orders and what is delayed."'),
    h('li', {}, '"Haan, delivery kal tak ho jayegi? Price thoda kam kar sakte ho?" (Hindi / Hinglish works)'),
    h('li', {}, 'Interrupt mid-sentence: "Wait, stop. Hold on." The agent should stop talking and listen.'));
  const mins = (n) => (Number.isFinite(n) ? (Number.isInteger(n) ? n : n.toFixed(1)) : '?');
  function capsLine() {
    const c = caps || {};
    return 'Live calls use Google Cloud credits, so the demo is capped: ' + mins(c.call_minutes) + ' minutes per call, ' + mins(c.concurrent_calls) +
      ' calls at a time, and ' + mins(c.call_minutes_per_day) + ' call minutes a day for everyone. If a call cannot start, a note under the Call button says why. Policy floors and walk-away prices are hidden here (shown as within / outside policy).';
  }
  function renderOpenBar() {
    const team = getPass();
    bar.append(h('div', { class: 'sb-in' },
      h('div', { class: 'sb-what' }, h('b', {}, 'Talk to them live: '),
        'Category Desk is a team of four voice AI agents that phone vendors, drivers and brands for a retail category manager, and stop to ask you before anything risky.'),
      h('ol', { class: 'sb-steps' },
        h('li', {}, h('b', {}, 'Pick an agent and who to call '), 'on the Console tab (Compass, Beacon, Anchor or Harbor, then a counterparty).'),
        h('li', {}, h('b', {}, 'Press Call '), 'and allow the microphone when your browser asks.'),
        h('li', {}, h('b', {}, 'Try saying:'), SAY.cloneNode(true))),
      h('div', { class: 'sb-acts' },
        h('button', { class: 'btn small primary', type: 'button', onclick: placeLive }, 'Start a live call'),
        h('button', { class: 'btn small', type: 'button', onclick: approve }, 'Approve something')),
      h('div', { class: 'sb-tip' }, capsLine(), ' ',
        h('button', { class: 'btn small', type: 'button', onclick: unlock }, team ? 'Team passcode saved (change)' : 'Team member? Enter passcode')),
      h('button', { class: 'sb-x', type: 'button', 'aria-label': 'Dismiss the start bar', title: 'Dismiss', onclick: () => { localStorage.setItem(DISMISS, '1'); renderBar(); } }, '×')));
  }
  function renderBar() {
    clear(bar);
    if (localStorage.getItem(DISMISS)) { bar.classList.remove('on'); return; }
    bar.classList.add('on');
    if (open) { renderOpenBar(); return; }
    const saved = !!getPass();
    bar.append(h('div', { class: 'sb-in' },
      h('div', { class: 'sb-what' }, h('b', {}, 'Start here. '), 'Category Desk is a team of four voice AI agents that phone vendors, drivers and brands for a retail category manager, and stop to ask you before anything risky. ', h('b', {}, 'Talk to them live in three steps:')),
      h('ol', { class: 'sb-steps' },
        h('li', {}, h('b', {}, 'Enter the judge passcode. '), saved ? h('span', { class: 'sb-ok' }, '✓ Passcode saved. ') : 'It is in the submission form. ',
          h('button', { class: 'btn small' + (saved ? '' : ' primary'), type: 'button', onclick: unlock }, saved ? 'Change passcode' : 'Enter passcode')),
        h('li', {}, h('b', {}, 'Pick an agent and a person to call. '), 'Compass, Beacon, Anchor or Harbor, then a counterparty on the Console tab.'),
        h('li', {}, h('b', {}, 'Press Call and talk. '), 'Allow the microphone when your browser asks. Try saying:',
          h('ul', { class: 'sb-say' },
            h('li', {}, '"Hi, give me a quick update on my open orders and what is delayed."'),
            h('li', {}, '"Haan, delivery kal tak ho jayegi? Price thoda kam kar sakte ho?" (Hindi / Hinglish works)'),
            h('li', {}, 'Interrupt mid-sentence: "Wait, stop. Hold on." The agent should stop talking and listen.')))),
      h('div', { class: 'sb-acts' },
        h('button', { class: 'btn small primary', type: 'button', onclick: placeLive }, 'Start a live call'),
        h('button', { class: 'btn small', type: 'button', onclick: approve }, 'Approve something')),
      h('div', { class: 'sb-tip' }, 'Live calls use Google Cloud credits, so they are limited: 10 minutes per call, 3 calls at a time, and a daily total. If a call cannot start, a note under the Call button says why and what to do.'),
      h('button', { class: 'sb-x', type: 'button', 'aria-label': 'Dismiss the start bar', title: 'Dismiss', onclick: () => { localStorage.setItem(DISMISS, '1'); renderBar(); } }, '×')));
  }
  function syncBar() { bar.hidden = !document.body.classList.contains('cc-active'); }
  new MutationObserver(syncBar).observe(document.body, { attributes: true, attributeFilter: ['class'] });
  syncBar(); renderBar();
  fetch('/api/config').then((r) => r.json()).then((d) => { open = !!d.open_demo; caps = d.caps || null; if (typeof setOpenDemo === 'function') setOpenDemo(open); renderBar(); }).catch(() => {});

  async function placeLive() {
    tab('console');
    const panel = $('callPanel');
    const note = $('callNote');
    if (!open && !getPass()) {
      try { await ensurePasscode(); renderBar(); } catch (_) { /* cancelled: explain below */ }
    }
    if (typeof showCallNote === 'function') {
      showCallNote('Ready when you are', 'Pick an agent and a counterparty, then press Call and allow your microphone. Speak naturally and interrupt whenever you like.', 'info');
    } else { note.hidden = true; }
    panel.scrollIntoView({ block: 'start', behavior: 'smooth' });
    panel.classList.add('pulse'); setTimeout(() => panel.classList.remove('pulse'), 2400);
    const b = $('callBtn'); if (b) b.focus({ preventScroll: true });
  }
  function approve() {
    tab('overview');
    const go = (n) => { const t = $('ccActH'); if (t) t.scrollIntoView({ block: 'start', behavior: 'smooth' }); else if (n < 8) setTimeout(() => go(n + 1), 250); };
    go(0);
  }
  window.CDJudge = { placeLive, refresh: renderBar };
})();

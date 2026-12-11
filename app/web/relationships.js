'use strict';
/* Relationship cards (SPEC section 10): health score with drivers, open promises both ways, last 3 interactions,
   insights shared / received, next leadership meeting with a link to its brief. Rendered into the bottom panel
   when the "Relationships" tab is selected; app.js calls RelUI.render(box). */

window.RelUI = (() => {
  let rows = [];
  let loading = false;
  let lastLoad = 0;
  let openBrief = null;

  const band = (score) => (score == null ? 'none' : score >= 75 ? 'good' : score < 50 ? 'bad' : 'mid');
  const short = (s, n) => (s && s.length > n ? s.slice(0, n - 1) + '…' : s || '');

  async function load() {
    if (loading) return;
    loading = true;
    try {
      rows = await api('GET', '/api/relationships');
      lastLoad = Date.now();
    } catch (e) { toast('Could not load relationships: ' + e.message); }
    loading = false;
    if (S.tab === 'rel') renderBottom();
  }

  async function showBrief(meeting) {
    openBrief = { meeting, loading: true };
    renderBottom();
    try {
      const r = await api('GET', `/api/meetings/${encodeURIComponent(meeting.id)}/brief`);
      openBrief = { meeting, data: r };
    } catch (e) { openBrief = { meeting, error: e.message }; }
    renderBottom();
  }

  // Presentation prep: slide outline (numbers from Python), the story, likely questions, the closing ask.
  function presentation(p) {
    if (!p) return [];
    return [h('div', { class: 'sec' }, 'Presentation prep'),
      h('p', {}, h('span', { class: 'k' }, 'Story to tell: '), p.story || ''),
      h('div', { class: 'k' }, 'Slide by slide'),
      h('ol', { class: 'slides' }, (p.slides || []).map((s) => h('li', {}, h('b', {}, s.title), ': ' + (s.key_point || ''),
        (s.numbers || []).length ? h('ul', {}, s.numbers.map((n) => h('li', { class: 'num' }, n))) : null))),
      h('div', { class: 'k' }, 'Likely questions'),
      h('ul', { class: 'qa' }, (p.likely_questions || []).map((q) => h('li', {}, h('b', {}, q.question), h('div', {}, q.answer)))),
      h('p', {}, h('span', { class: 'k' }, 'Close on this ask: '), h('b', {}, p.the_ask || ''))];
  }

  function briefView() {
    const b = openBrief;
    const box = h('div', { class: 'relbrief' }, h('div', { class: 'relbrief-head' }, h('b', {}, 'Meeting brief: ' + (b.meeting.slot || '')),
      h('button', { class: 'btn small', onclick: () => { openBrief = null; renderBottom(); } }, 'Close')));
    if (b.loading) return box.append(h('p', { class: 'none' }, 'Preparing the brief…')) || box;
    if (b.error) return box.append(h('p', {}, b.error)) || box;
    const br = b.data.brief || {};
    const list = (title, items) => (items && items.length ? [h('div', { class: 'k' }, title), h('ul', {}, items.map((x) => h('li', {}, x)))] : []);
    const hi = br.how_to_impress || {};
    box.append(h('p', {}, h('b', {}, br.headline || '')),
      ...list('Business with us', br.business_with_us), ...list('What they told us', br.what_they_told_us),
      ...list('Our asks', br.our_asks), ...list('Their asks', br.their_asks),
      h('div', { class: 'k' }, 'How to impress them'), ...list('3 numbers that show it works for them', hi.three_numbers),
      h('p', {}, h('span', { class: 'k' }, 'Joint growth proposal: '), hi.joint_growth_proposal || ''),
      ...list('Recognise', hi.recognition), ...list('Pitfalls', hi.pitfalls),
      ...presentation(br.presentation),
      h('p', { class: 'k' }, 'Source: ' + (br.source || '')));
    return box;
  }

  function relCard(p) {
    const hl = p.health || {};
    const cp = p.counterparty || {};
    const kids = [
      h('h4', {}, short(cp.name || cp.id, 34), h('span', { class: 'tag' }, cp.kind || ''),
        h('span', { class: 'health ' + band(hl.score), title: hl.band || '' }, hl.score == null ? 'n/a' : String(hl.score))),
      h('div', { class: 'k' }, `Address as ${p.address_as || '-'} · ${p.language || '-'}${p.best_time ? ' · best: ' + p.best_time : ''}`),
    ];
    if ((p.notes || []).length) kids.push(h('div', { class: 'k' }, 'Notes: ' + p.notes.slice(0, 2).join('; ')));
    kids.push(h('div', { class: 'sec' }, 'Health drivers'));
    for (const d of hl.drivers || []) {
      kids.push(h('div', { class: 'drv', title: `${d.points} of ${d.weight} points` },
        h('span', {}, d.label), h('span', { class: 'bar' }, h('i', { class: band(d.score), style: `width:${d.score}%` })), h('span', { class: 'dv' }, d.display)));
    }
    const po = p.promises_open || { ours: [], theirs: [] };
    const pl = (items) => items.map((x) => h('li', { class: x.overdue ? 'overdue' : '' }, short(x.text, 52) + (x.due ? ` (${dateStr(x.due)})` : ''), isSampleId(x.id) ? [' ', sampleTag()] : null));
    kids.push(h('div', { class: 'sec' }, 'Open promises'),
      po.ours.length ? h('div', { class: 'k' }, 'We promised') : null, po.ours.length ? h('ul', {}, pl(po.ours)) : null,
      po.theirs.length ? h('div', { class: 'k' }, 'They promised') : null, po.theirs.length ? h('ul', {}, pl(po.theirs)) : null,
      !po.ours.length && !po.theirs.length ? h('div', { class: 'none' }, 'None open') : null);
    kids.push(h('div', { class: 'sec' }, 'Last interactions'),
      (p.interactions || []).length ? h('ul', {}, p.interactions.map((i) => h('li', {}, `${dateStr((i.ts || '').slice(0, 10))}${i.agent ? ' ' + i.agent : ''}: ${short(i.summary, 70)}`, isSampleId(i.id || i.call_id) ? [' ', sampleTag()] : null))) : h('div', { class: 'none' }, 'No calls yet'));
    const ins = p.insights || { shared: [], received: [] };
    if (cp.kind === 'brand' || cp.kind === 'vendor') {
      kids.push(h('div', { class: 'sec' }, 'Insights'),
        h('div', { class: 'k' }, `Shared (${ins.shared.length}) / received (${ins.received.length})`),
        ins.received.length || ins.shared.length ? h('ul', {}, [...ins.received.slice(-2).map((i) => h('li', {}, h('span', { class: 'tag green' }, 'got ' + i.tag), ' ' + short(i.text, 60))),
          ...ins.shared.slice(-1).map((i) => h('li', {}, h('span', { class: 'tag' }, 'gave'), ' ' + short(i.text, 60)))]) : null);
      const m = p.next_meeting;
      kids.push(h('div', { class: 'sec' }, 'Leadership meeting'),
        m ? h('div', {}, m.status === 'proposed' ? h('span', { class: 'tag' }, 'waiting for vendor') : null, ` ${m.slot}: ${short(m.purpose, 50)} `, h('button', { class: 'linkbtn', onclick: () => showBrief(m) }, 'View brief')) : h('div', { class: 'none' }, 'None planned'));
    }
    return h('div', { class: 'card relcard' }, kids);
  }

  function render(box) {
    document.querySelector('.bottom').classList.add('tall');
    if (Date.now() - lastLoad > 1500) load();
    if (openBrief) { box.append(briefView()); return; }
    if (!rows.length) { box.append(h('div', { class: 'empty' }, loading ? 'Loading…' : 'No relationship data yet.')); return; }
    box.append(...rows.map(relCard));
  }

  document.getElementById('tabs').addEventListener('click', (e) => {
    const t = e.target.dataset && e.target.dataset.tab;
    if (t) document.querySelector('.bottom').classList.toggle('tall', t === 'rel');
  });
  return { render };
})();

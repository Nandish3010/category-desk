'use strict';
/* Document photos during a live call (Beacon: compliance documents, Harbor: delivery challans).
   The brand or driver uploads a photo/PDF (or picks a bundled sample); the server has Gemini read it, Python checks it, and the live agent
   says the result. Everything shown here is built with text nodes (h() from app.js): extracted text is never parsed as HTML. */
(function () {
  const MAX_BYTES = 5 * 1024 * 1024;
  const OK_TYPES = ['image/jpeg', 'image/png', 'image/webp', 'application/pdf'];
  const AGENTS = {
    beacon: 'Upload a photo or PDF of a compliance document (FSSAI licence, GST certificate, trademark certificate). Beacon reads it, checks it against the application and tells you the result on the call.',
    harbor: 'Upload a photo of the delivery challan or invoice. Harbor reads the cartons, compares them with the purchase order and, if short, asks you to confirm a short shipment.',
  };
  const S2 = { active: false, agent: '', callId: '', busy: false, cards: [], thumbs: {}, samples: null };
  const panel = document.getElementById('docPanel');
  if (!panel) return;

  const fieldLabels = [['doc_type', 'Document'], ['number_last4', 'Number ends'], ['legal_name', 'Legal name'], ['state', 'State'], ['issue_date', 'Issued'], ['expiry_date', 'Valid till'],
    ['po_number', 'PO number'], ['vendor_name', 'Vendor'], ['invoice_no', 'Challan / invoice no.'], ['invoice_date', 'Date']];
  const nice = (k, v) => (k === 'doc_type' ? String(v).replace(/_/g, ' ') : String(v));

  function fieldRows(ex) {
    const rows = [];
    for (const [k, label] of fieldLabels) if (ex && ex[k]) rows.push(h('div', { class: 'dc-kv' }, h('span', {}, label), h('b', {}, nice(k, ex[k]))));
    for (const it of (ex && ex.line_items) || []) rows.push(h('div', { class: 'dc-kv' }, h('span', {}, 'Line'), h('b', {}, `${it.description || 'item'}: ${it.quantity} ${it.unit || ''}`.trim())));
    for (const f of (ex && ex.flags) || []) rows.push(h('div', { class: 'dc-kv dc-flag' }, h('span', {}, 'Note'), h('b', {}, f)));
    return rows;
  }
  function checkRows(checks) {
    return (checks || []).map((c) => h('div', { class: 'dc-chk ' + (c.ok ? 'ok' : 'bad') }, h('span', { class: 'dc-mark' }, c.ok ? '✓' : '✗'), h('span', {}, `${c.name}: ${c.detail}`)));
  }
  const STATUS = { verified: ['Accepted', 'ok'], short: ['Short shipment', 'warn'], failed: ['Not accepted', 'bad'], over: ['More than ordered', 'warn'], unreadable: ['Could not read', 'bad'], needs_review: ['Needs review', 'warn'] };

  function thumbFor(card) {
    if (card.thumb) return h('img', { class: 'dc-thumb', src: card.thumb, alt: 'Uploaded document' });
    return h('div', { class: 'dc-thumb dc-pdf' }, card.isPdf ? 'PDF' : 'DOC');
  }
  function renderCards() {
    const list = document.getElementById('docList'); if (!list) return;
    clear(list);
    for (const c of S2.cards) {
      const [txt, cls] = STATUS[c.status] || [c.status, 'warn'];
      list.append(h('div', { class: 'dc-card' }, thumbFor(c),
        h('div', { class: 'dc-body' },
          h('div', { class: 'dc-head' }, h('b', {}, c.label || 'Document'), h('span', { class: 'dc-tag ' + cls }, txt)),
          h('div', { class: 'dc-sum' }, c.summary),
          c.say ? h('div', { class: 'dc-say' }, (agentMeta(S2.agent).name || 'Agent') + ' says: ', c.say) : null,
          h('div', { class: 'dc-fields' }, fieldRows(c.extracted)),
          h('div', { class: 'dc-checks' }, checkRows(c.checks)))));
    }
  }
  function setBusy(b, msg) {
    S2.busy = b;
    panel.querySelectorAll('button, select').forEach((e) => { e.disabled = b || !S2.active; });
    const st = document.getElementById('docState'); if (st) { st.textContent = msg || ''; st.className = 'dc-state' + (b ? ' busy' : ''); }
  }

  /* big phone photos are shrunk before upload (the server cap is 5 MB); PDFs and small images go as they are */
  async function prepare(file) {
    if (!file.type.startsWith('image/') || file.size < 1.5 * 1024 * 1024 || typeof createImageBitmap !== 'function') return file;
    try {
      const bmp = await createImageBitmap(file);
      const k = Math.min(1, 2000 / Math.max(bmp.width, bmp.height));
      const cv = document.createElement('canvas'); cv.width = Math.round(bmp.width * k); cv.height = Math.round(bmp.height * k);
      cv.getContext('2d').drawImage(bmp, 0, 0, cv.width, cv.height);
      const blob = await new Promise((res) => cv.toBlob(res, 'image/jpeg', 0.85));
      return blob && blob.size < file.size ? blob : file;
    } catch (_) { return file; }
  }

  async function send(file, name) {
    if (!S2.active || S2.busy) return;
    if (!OK_TYPES.includes(file.type)) { toast('Only JPEG, PNG, WebP or PDF files can be uploaded.', 'error'); return; }
    if (file.size > MAX_BYTES * 3) { toast('That file is too large. Send a photo or PDF under 5 MB.', 'error'); return; }
    setBusy(true, 'Reading the document with Gemini...');
    try {
      try { if (passRequired && !getPass()) await ensurePasscode(); } catch (_) { setBusy(false); return; }
      const body = await prepare(file);
      if (body.size > MAX_BYTES) { toast('That file is larger than 5 MB. Send a smaller photo or PDF.', 'error'); setBusy(false); return; }
      const r = await fetch(`/api/calls/${encodeURIComponent(S2.callId)}/document`, { method: 'POST',
        headers: { 'Content-Type': body.type || file.type, 'X-Demo-Passcode': getPass(), 'X-Counterparty': S.cp || '' }, body });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) {
        if (r.status === 401) localStorage.removeItem('cd_passcode');
        toast(typeof d.detail === 'string' ? d.detail : 'The document could not be read (' + r.status + ').', 'error');
        setBusy(false); return;
      }
      const isPdf = (body.type || file.type) === 'application/pdf';
      const thumb = isPdf ? null : URL.createObjectURL(body);
      const card = { ...d, thumb, isPdf, name };
      S2.cards.unshift(card);
      if (d.evidence_id && thumb) S2.thumbs[d.evidence_id] = thumb;
      renderCards(); if (typeof renderTimeline === 'function') renderTimeline();
      setBusy(false, d.uploads_left === 0 ? 'Upload limit reached for this call.' : `${d.uploads_left} upload${d.uploads_left === 1 ? '' : 's'} left on this call.`);
    } catch (e) { toast('Upload failed: ' + (e.message || e), 'error'); setBusy(false); }
  }

  async function loadSamples() {
    if (S2.samples) return S2.samples;
    try { S2.samples = (await (await fetch('samples/index.json')).json()).samples || []; } catch (_) { S2.samples = []; }
    return S2.samples;
  }
  async function renderSamples() {
    const box = document.getElementById('docSamples'); if (!box) return;
    clear(box);
    const mine = (await loadSamples()).filter((s) => (s.for || []).includes(S2.agent));
    if (!mine.length) return;
    const sel = h('select', { id: 'docSampleSel', 'aria-label': 'Sample document' }, mine.map((s) => h('option', { value: s.file }, s.label)));
    const hint = h('div', { class: 'dc-hint' }, mine[0].hint || '');
    sel.addEventListener('change', () => { const s = mine.find((x) => x.file === sel.value); hint.textContent = (s && s.hint) || ''; });
    const go = h('button', { class: 'btn small', type: 'button', onclick: async () => {
      const s = mine.find((x) => x.file === sel.value); if (!s) return;
      try { const resp = await fetch('samples/' + encodeURIComponent(s.file)); const blob = await resp.blob(); await send(new File([blob], s.file, { type: blob.type || 'image/jpeg' }), s.file); }
      catch (e) { toast('Could not load the sample: ' + (e.message || e), 'error'); }
    } }, 'Use a sample document');
    box.append(h('div', { class: 'dc-row' }, sel, go), hint);
    setBusy(S2.busy);
  }

  function build() {
    clear(panel);
    const pick = h('input', { type: 'file', id: 'docFile', accept: 'image/jpeg,image/png,image/webp,application/pdf', hidden: true });
    const cam = h('input', { type: 'file', id: 'docCam', accept: 'image/*', capture: 'environment', hidden: true });
    for (const inp of [pick, cam]) inp.addEventListener('change', () => { const f = inp.files && inp.files[0]; inp.value = ''; if (f) send(f, f.name); });
    panel.append(
      h('div', { class: 'dc-title' }, h('b', {}, 'Document photo'), h('span', { class: 'dc-sub' }, ' read by Gemini during the call')),
      h('div', { class: 'dc-intro' }, AGENTS[S2.agent] || ''),
      h('div', { class: 'dc-row' },
        h('button', { class: 'btn small primary', type: 'button', id: 'docUp', onclick: () => pick.click() }, 'Upload document photo'),
        h('button', { class: 'btn small', type: 'button', id: 'docCamBtn', onclick: () => cam.click() }, 'Take photo'), pick, cam),
      h('div', { id: 'docSamples' }),
      h('div', { id: 'docState', class: 'dc-state', role: 'status' }),
      h('div', { id: 'docList', class: 'dc-list' }));
    renderSamples(); renderCards(); setBusy(false);
  }

  window.addEventListener('cd:call', (e) => {
    const d = e.detail || {};
    if (d.type === 'call_started' && (d.agent === 'beacon' || d.agent === 'harbor')) {
      Object.assign(S2, { active: true, agent: d.agent, callId: d.call_id, busy: false, cards: [] });
      panel.hidden = false; build();
    } else if (d.type === 'call_started') {
      S2.active = false; panel.hidden = true; // Compass / Anchor calls have no document step
    } else if (d.type === 'call_ended' || d.type === 'call_finished') {
      S2.active = false; setBusy(false, S2.cards.length ? 'Call ended. The results stay here until the next call.' : ''); // results stay visible after hang-up
    }
  });

  /* the action timeline shows what was read, from the stored event (the image itself is never stored) */
  window.CDDocs = {
    timelineExtra(ev) {
      const p = ev.payload || {};
      const ex = p.extracted || {};
      const thumb = S2.thumbs[p.evidence_id];
      return h('div', { class: 'dc-tl' }, thumb ? h('img', { class: 'dc-thumb sm', src: thumb, alt: 'Uploaded document' }) : null,
        h('div', { class: 'dc-fields' }, fieldRows(ex)), h('div', { class: 'dc-checks' }, checkRows(p.checks)));
    },
  };
})();

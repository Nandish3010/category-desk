'use strict';
/* Growth tab: Compass's plan, asset ROI per brand, ad sales and customer campaigns.
   Read-only; data from /api/growth/*. Uses h(), clear(), $ and WS_BASE from app.js. */
(function () {
  const inr = (n) => {
    if (n == null) return '-';
    const v = Math.abs(n), sg = n < 0 ? '-' : '';
    const t = (x) => String(+x.toFixed(2));
    if (v >= 1e7) return `${sg}₹${t(v / 1e7)} cr`;
    if (v >= 1e5) return `${sg}₹${t(v / 1e5)} lakh`;
    return sg + '₹' + Math.round(v).toLocaleString('en-IN');
  };
  const pct = (v) => (v == null ? '-' : (v > 0 ? '+' : '') + v.toFixed(1) + '%');
  const x2 = (v) => (v == null ? '-' : v.toFixed(2) + 'x');
  const heat = (v) => (v == null ? 'none' : v >= 3 ? 'hi' : v >= 1.5 ? 'mid' : 'lo');
  const tag = (txt, cls) => h('span', { class: 'gtag ' + (cls || '') }, txt);
  const stageCls = { booked: 'green', held: 'amber', quoted: 'amber', 'package built': 'amber', 'not pitched': '' };
  const view = $('growthView');
  const G = { plan: null, roi: null, ads: null, camp: null, selBrand: null };
  let timer = null, visible = false;

  const panel = (id, title, sub) => h('section', { class: 'panel', id }, h('h2', {}, title, sub ? h('small', {}, sub) : null), h('div', { class: 'gbody', id: id + 'Body' }));
  view.append(
    panel('gPlan', 'Growth plan', 'Python computes the numbers; Compass explains and sells'),
    panel('gRoi', 'Asset ROI per brand', 'incremental ROAS, last six months'),
    panel('gAds', 'Ad sales to brands', 'inventory, pitch pipeline, booked revenue'),
    panel('gCamp', 'Customer campaigns', 'segments, message previews, forecast vs actual'),
    panel('gSupply', 'Stock-outs and price gaps', 'replenishment forecast and competitor watch; Python computes, Compass explains'),
  );
  const body = (id) => clear($(id + 'Body'));

  /* ---------- plan ---------- */
  function renderPlan() {
    const b = body('gPlan'), p = G.plan;
    if (!p || p.ok === false) { b.append(h('div', { class: 'empty' }, p && p.error ? p.error : 'No plan yet. Ask Compass for a growth plan: name a subcategory and a budget.')); return; }
    const s = p.situation || {}, e = p.expected || {};
    b.append(h('div', { class: 'gkpis' },
      h('div', { class: 'gkpi' }, h('b', {}, p.subcategory), h('span', {}, `${p.default ? 'default plan' : 'plan saved by Compass'} · ${p.horizon_weeks} weeks`)),
      h('div', { class: 'gkpi' }, h('b', {}, pct(s.mom_pct)), h('span', {}, 'month on month')),
      h('div', { class: 'gkpi' }, h('b', {}, inr(p.recommended_spend_inr)), h('span', {}, `to put to work, of ${inr(p.budget_inr)} budget`)),
      h('div', { class: 'gkpi' }, h('b', {}, inr(e.incremental_revenue_inr)), h('span', {}, `expected incremental revenue (${e.covers_target_pct ?? '-'}% of target)`)),
      h('div', { class: 'gkpi' }, h('b', {}, inr(e.net_incremental_margin_after_spend_inr)), h('span', {}, 'net incremental margin after spend')),
      h('div', { class: 'gkpi' }, h('b', {}, '+' + inr((p.vendor_cofunding || {}).upside_inr)), h('span', {}, 'vendor co-funding upside (separate, not counted)')),
    ));
    if (p.advice) b.append(h('div', { class: 'gnote' }, p.advice));
    if (p.target) b.append(h('div', { class: 'gnote' }, p.target.text + `; incremental revenue needed ${inr(p.target.incremental_revenue_needed_inr)}.`));
    const max = Math.max(1, ...(p.budget_split || []).map((x) => x.budget_inr));
    b.append(h('div', { class: 'gcard' }, h('h3', {}, 'Budget split by incremental ROAS'),
      (p.budget_split || []).map((x) => h('div', { class: 'gbar', title: x.skus.join(', ') },
        h('span', { class: 'lab' }, `${x.brand} · ${x.asset}`),
        h('span', { class: 'track' }, h('span', { class: 'fill ' + (x.incremental_roas >= 3 ? 'green' : 'amber'), style: `width:${(x.budget_inr / max) * 100}%` })),
        h('span', { class: 'val' }, `${inr(x.budget_inr)} · ${x2(x.incremental_roas)}`))),
      p.unallocated_inr ? h('div', { class: 'gnote' }, `${inr(p.unallocated_inr)} held back: it would not pay back.`) : null));
    b.append(h('div', { class: 'gcard' }, h('h3', {}, 'Push list with marketability'),
      h('table', { class: 'gt' }, h('tr', {}, h('th', {}, 'SKU'), h('th', {}, 'Marketability'), h('th', {}, 'Why'), h('th', {}, 'Risk')),
        (p.push_list || []).map((r) => h('tr', {}, h('td', {}, h('b', {}, r.name), h('div', { class: 'gnote' }, r.brand + ` · sales ${pct(r.sales_mom_pct)}`)),
          h('td', {}, h('span', { class: 'score' }, h('b', {}, r.marketability), h('i', { style: `width:${Math.round(r.marketability * 0.6)}px` }), r.grade ? tag(r.grade) : null)),
          h('td', {}, h('ul', { class: 'glist' }, (r.reasons || []).slice(0, 3).map((x) => h('li', {}, x)))),
          h('td', {}, (r.risks || []).join('; ') || '-'))))));
    b.append(h('div', { class: 'gcols' },
      h('div', { class: 'gcard' }, h('h3', {}, 'Risks'), (p.risks || []).length ? h('ul', { class: 'glist' }, p.risks.map((x) => h('li', {}, x))) : h('div', { class: 'gnote' }, 'None flagged')),
      h('div', { class: 'gcard' }, h('h3', {}, 'Vendor asks (to Anchor / Harbor)'), (p.vendor_asks || []).length ? h('ul', { class: 'glist' }, p.vendor_asks.map((x) => h('li', {}, tag(x.agent), ' ', x.ask))) : h('div', { class: 'gnote' }, 'None'))));
  }

  /* ---------- asset ROI ---------- */
  function renderRoi() {
    const b = body('gRoi'), r = G.roi;
    if (!r) return;
    const cell = (brand, asset) => r.rows.find((x) => x.brand_id === brand.id && x.asset_id === asset.id);
    const t = h('table', { class: 'gt' }, h('tr', {}, h('th', {}, 'Brand'), h('th', { class: 'n' }, 'Mktb.'), r.assets.map((a) => h('th', { class: 'n', title: a.name }, a.name.replace(/ \(.*/, '').split(' ').slice(0, 2).join(' ')))),
      r.brands.map((br) => h('tr', { class: G.selBrand === br.id ? 'sel' : '', onclick: () => { G.selBrand = G.selBrand === br.id ? null : br.id; renderRoi(); }, style: 'cursor:pointer' },
        h('td', {}, h('b', {}, br.name), h('div', { class: 'gnote' }, `${inr(br.spend_inr)} · blended ${x2(br.incremental_roas)}`)),
        h('td', { class: 'n' }, br.marketability),
        r.assets.map((a) => { const c = cell(br, a); return h('td', { class: 'n' }, c ? h('span', { class: 'heat ' + heat(c.incremental_roas), title: `ROAS ${x2(c.roas)} · CAC ₹${c.cac_inr} · payback ${c.payback_days}d · spend ${inr(c.spend_inr)}` }, x2(c.incremental_roas)) : h('span', { class: 'heat none' }, '-')); }))),
      h('tr', {}, h('td', {}, h('b', {}, 'Category benchmark')), h('td', {}), r.assets.map((a) => h('td', { class: 'n' }, h('span', { class: 'heat ' + heat(r.benchmarks[a.id].incremental_roas) }, x2(r.benchmarks[a.id].incremental_roas))))));
    b.append(h('div', { class: 'gnote' }, 'Cell = incremental ROAS (revenue that would not have happened anyway / spend). Hover for raw ROAS, CAC and payback. Click a brand for detail.'), t);
    if (G.selBrand) {
      const rows = r.rows.filter((x) => x.brand_id === G.selBrand);
      b.append(h('div', { class: 'gcard' }, h('h3', {}, 'Detail: ' + (r.brands.find((x) => x.id === G.selBrand) || {}).name),
        h('table', { class: 'gt' }, h('tr', {}, ['Asset', 'Spend', 'Raw ROAS', 'Incr. ROAS', 'CAC', 'Payback (days)', 'Orders'].map((x, i) => h('th', { class: i ? 'n' : '' }, x))),
          rows.map((x) => h('tr', {}, h('td', {}, x.asset), h('td', { class: 'n' }, inr(x.spend_inr)), h('td', { class: 'n' }, x2(x.roas)), h('td', { class: 'n' }, h('span', { class: 'heat ' + heat(x.incremental_roas) }, x2(x.incremental_roas))), h('td', { class: 'n' }, '₹' + x.cac_inr), h('td', { class: 'n' }, x.payback_days), h('td', { class: 'n' }, x.orders))))));
    }
  }

  /* ---------- ad sales ---------- */
  function renderAds() {
    const b = body('gAds'), a = G.ads;
    if (!a) return;
    const inv = a.inventory;
    b.append(h('div', { class: 'gkpis' },
      h('div', { class: 'gkpi' }, h('b', {}, `${inv.sold} / ${inv.total_slots}`), h('span', {}, `slots sold, ${a.month}`)),
      h('div', { class: 'gkpi' }, h('b', {}, inr(a.total_sold_inr)), h('span', {}, 'booked revenue')),
      h('div', { class: 'gkpi' }, h('b', {}, inr(a.booked_via_compass_inr)), h('span', {}, 'booked by Compass (brand confirmed)')),
      h('div', { class: 'gkpi' }, h('b', {}, inr(a.held_value_inr || 0)), h('span', {}, 'held, awaiting brand email confirmation')),
      h('div', { class: 'gkpi' }, h('b', {}, inr(a.unsold_value_inr)), h('span', {}, 'unsold at rate card'))));
    b.append(h('div', { class: 'gcard' }, h('h3', {}, 'Inventory: sold vs unsold'),
      inv.assets.map((x) => h('div', { class: 'gbar', title: `rate ${inr(x.rate_card_inr)} · floor ${inr(x.floor_inr)} · reach ${x.reach_per_slot.toLocaleString('en-IN')} ${x.reach_unit}` },
        h('span', { class: 'lab' }, x.asset),
        h('span', { class: 'track' }, h('span', { class: 'fill green', style: `width:${(x.sold / x.slots) * 100}%` }), h('span', { class: 'fill grey', style: `width:${(x.unsold / x.slots) * 100}%` })),
        h('span', { class: 'val' }, `${x.sold} sold · ${x.unsold} open · ${inr(x.rate_card_inr)}`)))));
    const typeCls = { premium: 'maroon', standard: '', strategic: 'green' };
    b.append(h('div', { class: 'gcard' }, h('h3', {}, 'Pitch pipeline (who to call, from Python)'),
      h('div', { class: 'gnote' }, 'Price points are % of the rate card: open / aim to close / walk-away. The agent is told open and target only; below walk-away needs your approval.'),
      h('table', { class: 'gt' }, h('tr', {}, ['Brand', 'Type and price points', 'Score', 'Stage', 'Package', 'Why'].map((x) => h('th', {}, x))),
        a.pipeline.map((r) => h('tr', {}, h('td', {}, h('b', {}, r.brand), h('div', { class: 'gnote' }, r.contact ? 'contact on file' : 'no marketing contact yet')),
          h('td', {}, tag(r.brand_type, typeCls[r.brand_type]), ' ', `${r.price_points_pct.open} / ${r.price_points_pct.target} / ${r.price_points_pct.walk_away}`,
            h('ul', { class: 'glist' }, (r.type_reasons || []).map((x) => h('li', {}, x)))),
          h('td', {}, r.pitch_score), h('td', {}, tag(r.stage, stageCls[r.stage])),
          h('td', {}, r.package_id ? [tag(r.package_status, r.package_status === 'booked' ? 'green' : r.package_status === 'pending_approval' ? 'maroon' : 'amber'), ' ', inr(r.package_net_inr || r.package_list_inr),
            r.hold_expires_ts && r.package_status === 'verbal_yes' ? h('div', { class: 'gnote' }, 'hold expires ' + new Date(r.hold_expires_ts).toLocaleString('en-IN')) : null] : (r.suggested_budget_inr ? `suggest ${inr(r.suggested_budget_inr)}` : '-')),
          h('td', { class: 'gnote' }, (r.why || []).join('; ')))))));
    b.append(h('div', { class: 'gcard' }, h('h3', {}, `Outbox: deal-summary emails (${(a.outbox || []).length})`),
      (a.outbox || []).length ? (a.outbox || []).map((m) => h('div', { class: 'gmsg' },
        h('b', {}, m.subject), h('div', { class: 'gnote' }, `to ${m.to_name} · ${new Date(m.created_ts).toLocaleString('en-IN')} · ${m.minutes_after_call_end} min after the call ended · `, tag(m.status, m.status === 'confirmed' ? 'green' : m.status === 'expired' ? 'maroon' : 'amber')),
        h('pre', { class: 'gnote', style: 'white-space:pre-wrap;margin:6px 0' }, m.body),
        m.confirm_path && /^\/(?!\/)/.test(String(m.confirm_path)) && m.status === 'sent' ?  /* same-site path only: never a javascript: or external URL */ h('a', { href: m.confirm_path, target: '_blank', rel: 'noopener' }, 'Open the confirm link (as the brand would)') : null))
        : h('div', { class: 'gnote' }, 'No emails yet. After a spoken yes the slots are held, and the deal summary lands here within minutes of the call ending. The brand confirms with the link to book them (48 hour hold).')));
    const names = Object.entries(a.sold_by_brand || {});
    if (names.length) b.append(h('div', { class: 'gnote' }, 'Sold so far: ' + names.map(([k, v]) => `${k} ${inr(v)}`).join(' · ')));
  }

  /* ---------- customer campaigns ---------- */
  const fcLine = (f, rs) => `${f.reachable} reachable · ${f.expected_conversion_pct}% · ~${f.expected_orders} orders · ${inr(f.expected_revenue_inr)}` + (rs ? '' : '');
  function msgPreview(copy) { return [copy.title ? h('b', {}, copy.title) : null, copy.subject ? h('b', {}, copy.subject) : null, h('div', {}, copy.body)]; }
  function renderCamp() {
    const b = body('gCamp'), c = G.camp;
    if (!c) return;
    b.append(h('div', { class: 'gcard' }, h('h3', {}, 'Segments (synthetic customer base)'),
      h('table', { class: 'gt' }, h('tr', {}, ['Segment', 'Size', 'Best channel', 'Language'].map((x, i) => h('th', { class: i === 1 ? 'n' : '' }, x))),
        c.segments.map((s) => h('tr', { title: s.criteria }, h('td', {}, s.name, h('div', { class: 'gnote' }, s.criteria)), h('td', { class: 'n' }, s.size),
          h('td', {}, `${s.best_channel.channel} (${s.best_channel.conv_rate_pct}%)`), h('td', {}, s.language))))));
    const sg = c.suggestion;
    if (sg) b.append(h('div', { class: 'gcard' }, h('h3', {}, 'Message previews per channel'),
      h('div', { class: 'gnote' }, `${sg.segment} (${sg.size}) · ${sg.product} · offer ${sg.offer.pct}% (max ${sg.offer.max_allowed_pct}% by margin rule) · ${sg.language}`),
      sg.previews.map((p) => h('div', { class: 'gmsg' }, h('b', {}, `${p.channel} · ${fcLine(p.forecast)}`), msgPreview(p.copy)))));
    const launched = c.campaigns;
    b.append(h('div', { class: 'gcard' }, h('h3', {}, `Campaigns by Compass (${launched.length})`),
      launched.length ? launched.map((x) => {
        const f = x.forecast, r = x.results;
        const mx = Math.max(f.expected_orders, r ? r.orders : 0, 1);
        return h('div', { class: 'gmsg' }, h('b', {}, `${x.id} · ${x.channel} · ${x.status}`), `${x.segment} → ${x.product} (${x.offer_pct}% off)`,
          h('div', { class: 'gbar' }, h('span', { class: 'lab' }, 'Forecast orders'), h('span', { class: 'track' }, h('span', { class: 'fill', style: `width:${(f.expected_orders / mx) * 100}%` })), h('span', { class: 'val' }, `${f.expected_orders} · ${inr(f.expected_revenue_inr)}`)),
          r ? h('div', { class: 'gbar' }, h('span', { class: 'lab' }, 'Actual orders (simulated)'), h('span', { class: 'track' }, h('span', { class: 'fill green', style: `width:${(r.orders / mx) * 100}%` })), h('span', { class: 'val' }, `${r.orders} · ${inr(r.revenue_inr)} (${pct(r.vs_forecast_orders_pct)})`)) : h('div', { class: 'gnote' }, 'Not launched yet; results appear after launch.'));
      }) : h('div', { class: 'gnote' }, 'No campaigns drafted yet. Ask Compass to find customers for a product.')));
  }

  /* ---------- stock-outs and price gaps (compact) ---------- */
  const sevCls = { critical: 'maroon', high: 'amber', watch: '' };
  const actLabel = { match: 'match', hold: 'hold', promo: 'promo', raise: 'raise', ask_vendor_funding: 'ask vendor to fund' };
  function renderSupply(s) {
    const b = body('gSupply');
    if (!s || !s.loaded) { b.append(h('div', { class: 'empty' }, (s && s.message) || 'No replenishment data.')); return; }
    b.append(h('div', { class: 'gcard' }, h('h3', {}, 'Stock-out risks (ranked)'),
      s.risks.length ? h('table', { class: 'gt' }, h('tr', {}, ['SKU', 'Risk', 'On hand + on order', 'Runs out', 'Suggested order'].map((x) => h('th', {}, x))),
        s.risks.map((r) => h('tr', { title: r.why }, h('td', {}, h('b', {}, r.name), h('div', { class: 'gnote' }, `${r.vendor} · ${r.avg_daily_units}/day · lead ${r.lead_time_days}d`)),
          h('td', {}, tag(r.severity, sevCls[r.severity])), h('td', {}, `${r.on_hand_units} + ${r.inbound_units}`),
          h('td', {}, r.stockout_date ? `${r.stockout_date} (~${Math.round(r.stockout_in_days)}d)` : '-'),
          h('td', {}, r.draft_po ? `draft ${r.draft_po}` : `${r.suggested_cartons} cartons · ${inr(r.suggested_order_value_inr)}`)))) : h('div', { class: 'gnote' }, 'Nothing at its reorder point.')));
    b.append(h('div', { class: 'gcard' }, h('h3', {}, `Price gaps (more than ${s.threshold_pct}% from the lowest competitor; margin floor ${s.margin_floor_pct}%)`),
      s.gaps.length ? h('table', { class: 'gt' }, h('tr', {}, ['SKU', 'Our price', 'Lowest competitor', 'Gap', 'Action', 'Why'].map((x) => h('th', {}, x))),
        s.gaps.map((g) => h('tr', {}, h('td', {}, h('b', {}, g.name), h('div', { class: 'gnote' }, `${g.vendor} · margin ${g.our_margin_pct}%`)),
          h('td', {}, '₹' + g.our_price_inr), h('td', {}, `${g.lowest_competitor.name} ₹${g.lowest_competitor.price_inr}`),
          h('td', {}, tag(pct(g.gap_pct), g.urgent ? 'maroon' : g.gap_pct > 0 ? 'amber' : 'green')),
          h('td', {}, actLabel[g.action] || g.action, g.suggested_price_inr !== g.our_price_inr ? ` → ₹${g.suggested_price_inr}` : ''),
          h('td', { class: 'gnote' }, (g.reasoning || []).slice(-1)[0])))) : h('div', { class: 'gnote' }, 'No gap above the threshold.'),
      h('div', { class: 'gnote' }, s.note)));
  }

  /* ---------- load / refresh ---------- */
  async function get(path) { const r = await fetch(path); if (!r.ok) throw new Error(path + ' ' + r.status); return r.json(); }
  async function refresh() {
    try { const s = await get('/api/supply'); body('gSupply'); renderSupply(s); } catch (e) { /* the panel is optional */ }
    try {
      [G.plan, G.roi, G.ads, G.camp] = await Promise.all([get('/api/growth/plan'), get('/api/growth/roi'), get('/api/growth/adsales'), get('/api/growth/campaigns')]);
      if (G.plan && G.plan.growth_data_loaded === false) {
        ['gPlan', 'gRoi', 'gAds', 'gCamp'].forEach((id) => body(id).append(h('div', { class: 'empty' }, 'Growth data is not loaded for this category pack.')));
        return;
      }
      renderPlan(); renderRoi(); renderAds(); renderCamp();
    } catch (e) { toast('Could not load growth data: ' + e.message); }
  }
  function schedule() { if (!visible) return; clearTimeout(timer); timer = setTimeout(refresh, 400); }
  function setView(v) {
    visible = v === 'growth';
    view.hidden = !visible;
    document.querySelector('main.cols').style.display = visible ? 'none' : '';
    document.querySelector('footer.bottom').style.display = visible ? 'none' : '';
    document.querySelectorAll('#viewTabs button').forEach((b) => b.classList.toggle('active', b.dataset.view === v));
    if (visible) refresh();
  }
  $('viewTabs').addEventListener('click', (e) => { const v = e.target.dataset && e.target.dataset.view; if (v) setView(v); });
  // refresh when anything changes (own /ws/events connection; the console keeps its own)
  (function connect(delay) {
    const ws = new WebSocket(WS_BASE + '/ws/events');
    ws.onmessage = schedule;
    ws.onclose = () => setTimeout(() => connect(Math.min(delay * 1.7, 10000)), delay);
    ws.onerror = () => { try { ws.close(); } catch (_) {} };
  })(1000);
  window.growthTab = { refresh, setView };
})();

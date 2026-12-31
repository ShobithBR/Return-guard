// returnguard examiner page. All scoring happens in the Python backend; this file only asks and draws.
// The one thing computed here is the live threshold replay, which uses the backend's own gain rule.
{
  const $ = s => document.querySelector(s);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 });
  const rs = p => inr.format(Math.round(p / 100));
  const short = p => {
    const r = Math.abs(p) / 100, s = p < 0 ? '-' : '';
    if (r >= 1e7) return s + '₹' + (r / 1e7).toFixed(2) + ' Cr';
    if (r >= 1e5) return s + '₹' + (r / 1e5).toFixed(2) + ' L';
    return s + '₹' + Math.round(r).toLocaleString('en-IN');
  };
  const N = n => Number(n).toLocaleString('en-IN');
  const pct = (x, d = 1) => (100 * x).toFixed(d) + '%';
  const ACT = { ship: 'Ship as usual', confirm: 'Confirm by call or WhatsApp', prepay: 'Ask for prepayment', review: 'Check by hand' };
  const DOT = { confirm: 'decision', prepay: 'risk', review: 'risk', ship: 'routine' };
  const TIER = { metro: 'Metro', tier2: 'Tier 2', tier3: 'Tier 3' };
  const PAY = { cod: 'Cash on delivery', upi: 'UPI', card: 'Card', wallet: 'Wallet' };
  const KIND = { 0: 'kept', 1: 'rto', 2: 'return' };
  const TRUTH = { kept: 'Kept: false alarm', rto: 'Came back as RTO', return: 'Returned after delivery' };

  let D = null, thr = 0.3, qfilter = 'all', active = 0, bench = null, profile = 'normal', files = {};

  // ---- backend
  const OFFLINE = 'Cannot reach the returnguard server. Start it with "python -m returnguard serve" and open the address it prints.';
  async function call(path, body) {
    if (location.protocol === 'file:') { $('#offline').hidden = false; throw new Error(OFFLINE); }
    let res;
    try {
      res = await fetch(path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
    } catch { $('#offline').hidden = false; throw new Error(OFFLINE); }
    $('#offline').hidden = true;
    const data = await res.json().catch(() => ({ error: 'The server sent something unreadable.' }));
    if (!res.ok) throw new Error(data.error || res.statusText);
    return data;
  }
  function status(text, kind = '') {
    $('#status').textContent = text;
    $('#status').className = 'status ' + kind;
    $('.controls').classList.toggle('busy', kind === 'busy');
  }
  async function go(path, body, label) {
    status(label, 'busy');
    $('#run').disabled = $('#upload').disabled = true;
    try {
      const t0 = performance.now();
      D = await call(path, body);
      thr = D.thresholds.confirm; qfilter = 'all'; active = 0;
      draw();
      status(`Done in ${((performance.now() - t0) / 1000).toFixed(1)} s: generated or read, trained, tuned and scored in Python.`);
    } catch (e) { status(e.message, 'err'); }
    finally { $('#run').disabled = false; $('#upload').disabled = !ready(); }
  }

  // ---- the threshold replay: the same gain rule as policy.py
  function gain(a, kind, loss, value) {
    if (a === 'ship') return 0;
    const x = D.actions[a];
    if (kind === 0) return -x.cost - Math.floor(x.drop * D.margin * value);
    return Math.floor((kind === 1 ? x.stops_rto : x.stops_return) * loss) - x.cost;
  }
  function act(p, cod, ring, t) {
    const strong = cod ? 'prepay' : 'review';
    if (ring) return strong;
    if (p >= Math.max(t, D.thresholds.strong)) return strong;
    return p >= t ? 'confirm' : 'ship';
  }
  function replay(t) {
    const m = { tp: 0, fp: 0, fn: 0, tn: 0, prevented: 0, fpCost: 0, missed: 0, net: 0, lostKept: 0 };
    for (const [p, cod, kind, loss, value, ring] of D.replay) {
      const a = act(p, cod, ring, t), g = gain(a, kind, loss, value), bad = kind !== 0;
      if (a !== 'ship') {
        if (bad) { m.tp++; m.prevented += g + D.actions[a].cost; m.missed += loss - (g + D.actions[a].cost); }
        else { m.fp++; m.fpCost -= g; }
      } else if (bad) { m.fn++; m.missed += loss; } else m.tn++;
      m.net += g;
    }
    m.precision = m.tp + m.fp ? m.tp / (m.tp + m.fp) : 0;
    m.recall = m.tp + m.fn ? m.tp / (m.tp + m.fn) : 0;
    m.flag = (m.tp + m.fp) / D.replay.length;
    m.fpr = m.fp + m.tn ? m.fp / (m.fp + m.tn) : 0;
    return m;
  }

  // ---- hero
  function drawHero() {
    const T = D.test, src = D.source;
    $('#eyebrow').textContent = src.kind === 'upload'
      ? `Your files · ${N(src.orders)} orders${T ? ' · scored with your answer key' : ' · no answer key, so no score'}`
      : `Synthetic D2C merchant · ${N(src.per_day)} orders a day · ${src.drift ? 'drift in the test fortnight' : 'steady'} · seed ${src.seed}`;
    if (!T) {
      $('#headline').innerHTML = `<span class="hl">${N(D.queue_size - D.counts.ship)}</span> of ${N(D.queue_size)} new orders need a step before shipping.`;
      $('#lede').textContent = 'Without an answer key there is nothing to score against. The queue, reasons and abuse rings below are what the merchant would act on.';
      $('#kpis').innerHTML = [['lead', N(D.queue_size), 'Orders in the queue', ''], ['', N(D.counts.prepay), 'Ask for prepayment', ''],
        ['', N(D.counts.confirm), 'Confirm first', ''], ['', N(D.rings_total.flagged), 'Abuse groups flagged', '']]
        .map(([c, v, l]) => `<div class="kpi glass ${c}"><span>${esc(l)}</span><b>${esc(v)}</b></div>`).join('');
      return;
    }
    const P = T.policy;
    $('#headline').innerHTML = `Catches <span class="hl">${pct(P.recall, 0)}</span> of losses, and is right <span class="hl">${pct(P.precision, 0)}</span> of the time it acts.`;
    $('#lede').textContent = `On ${N(T.orders)} orders from ${D.windows.queue.from} to ${D.windows.queue.to} that the model never saw, ` +
      `${N(T.lost)} came back as RTO or a return, costing ${short(T.loss_total)}. Its steps save ${short(P.net)} after paying ${short(P.fp_cost)} for false alarms.`;
    const ci = ([a, b]) => `95% CI ${pct(a, 1)} to ${pct(b, 1)}`;
    $('#kpis').innerHTML = [
      ['lead', pct(P.precision), 'Precision', `<small class="ci">${ci(T.ci.precision)}</small>`],
      ['', pct(P.recall), 'Recall', `<small class="ci">${ci(T.ci.recall)}</small>`],
      ['', short(P.net), 'Net saved, after false alarms', `<small class="ci">${short(P.net / T.orders * 1000)} per 1,000 orders</small>`],
      ['warn', short(P.fp_cost), 'Cost of false positives', `<small class="ci">${N(P.fp)} genuine customers asked to do more</small>`],
    ].map(([c, v, l, x]) => `<div class="kpi glass ${c}"><span>${esc(l)}</span><b>${esc(v)}</b>${x}</div>`).join('');
  }
  function drawTimeline() {
    const W = D.windows, parts = [['fit', 'Learns', W.fit], ['val', 'Tunes thresholds', W.val],
      ['wait', 'Not settled yet', W.wait], ['test', D.test ? 'Sealed test' : 'New orders to decide', W.queue]].filter(x => x[2]);
    const total = parts.reduce((s, x) => s + x[2].orders, 0);
    $('#timeline').innerHTML = parts.map(([k, l, w]) => `<div class="${k}" style="flex:${Math.max(w.orders / total, .16)}"><b>${l} · ${N(w.orders)} orders</b><small>${w.from} to ${w.to}</small></div>`).join('');
    const m = D.monitor, tone = m.psi_label === 'stable' ? 'ok' : 'warn';
    $('#health').innerHTML = `<span><b>Go-live ${esc(D.as_of)}.</b> The model only learns from orders at least ${D.mature_by} days old, because
      that is how long outcomes take to settle. Newer orders would make the recent past look worse than it was, since RTOs come back before returns.</span>
      <span class="pill ${tone}">Score drift ${m.psi.toFixed(2)} · ${esc(m.psi_label)}</span>
      <span class="pill">Flagged ${pct(m.queue_flag, 0)} now · ${pct(m.val_flag, 0)} in validation</span>
      ${m.warnings.map(w => `<span class="pill warn">${esc(w)}</span>`).join('')}`;
  }
  // ---- trade-off
  const X0 = 64, X1 = 540, Y0 = 24, Y1 = 344;
  const sx = r => X0 + r * (X1 - X0), sy = p => Y1 - p * (Y1 - Y0);
  let curve = [];
  function buildCurve() {
    curve = [];
    for (let t = 0.995; t >= 0; t -= 0.005) { const m = replay(t); curve.push({ t, r: m.recall, p: m.precision }); }
  }
  function drawPR() {
    if (!D.test) { $('#pr').innerHTML = `<text class="svg-note" x="280" y="200" text-anchor="middle">Upload the answer key to see the trade-off.</text>`; return; }
    const grid = [0, .25, .5, .75, 1];
    const path = curve.map((c, i) => `${i ? 'L' : 'M'}${sx(c.r).toFixed(1)},${sy(c.p).toFixed(1)}`).join('');
    const base = D.test.base_rate, m = replay(thr), v = replay(D.thresholds.confirm);
    $('#pr').innerHTML = `<defs><linearGradient id="prfill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#3fd2bc" stop-opacity=".28"/><stop offset="1" stop-color="#3fd2bc" stop-opacity="0"/></linearGradient></defs>
      ${grid.map(g => `<line class="grid-line" x1="${X0}" x2="${X1}" y1="${sy(g)}" y2="${sy(g)}"/><text class="tick" x="${X0 - 10}" y="${sy(g) + 4}" text-anchor="end">${g * 100}%</text>
        <text class="tick" x="${sx(g)}" y="${Y1 + 22}" text-anchor="middle">${g * 100}%</text>`).join('')}
      <line class="axis" x1="${X0}" x2="${X1}" y1="${Y1}" y2="${Y1}"/>
      <path class="curve-area" d="${path}L${sx(curve.at(-1).r)},${Y1}L${sx(curve[0].r)},${Y1}Z"/>
      <line class="base-line" x1="${X0}" x2="${X1}" y1="${sy(base)}" y2="${sy(base)}"/>
      <text class="svg-note" x="${X0 + 12}" y="${sy(base) + 20}">Guessing: ${pct(base, 0)} precision</text>
      <path class="curve" d="${path}"/>
      <circle class="dot-val" cx="${sx(v.recall)}" cy="${sy(v.precision)}" r="11"/>
      <circle class="dot-now" cx="${sx(m.recall)}" cy="${sy(m.precision)}" r="7"/>
      <text class="ax-label" x="${(X0 + X1) / 2}" y="${Y1 + 50}" text-anchor="middle">Recall: share of losses caught</text>
      <text class="ax-label" transform="translate(16 ${(Y0 + Y1) / 2}) rotate(-90)" text-anchor="middle">Precision: share of flags that were right</text>`;
  }
  function drawLive() {
    $('#thr').value = thr; $('#thr-out').textContent = thr.toFixed(3);
    if (!D.test) { $('#live').innerHTML = ''; $('#confusion').innerHTML = ''; return; }
    const m = replay(thr);
    $('#live').innerHTML = [['', 'Precision', pct(m.precision)], ['', 'Recall', pct(m.recall)], ['', 'Orders flagged', pct(m.flag)],
      ['good', 'Losses prevented', short(m.prevented)], ['bad', 'False-positive cost', short(m.fpCost)], [m.net >= 0 ? 'good' : 'bad', 'Net saved', short(m.net)]]
      .map(([c, l, v]) => `<div class="fig ${c}"><span>${l}</span><b>${v}</b></div>`).join('');
    $('#confusion').innerHTML = `<div class="h"></div><div class="h">Really sent back</div><div class="h">Really kept</div>
      <div class="h">Flagged</div><div class="tp"><b>${N(m.tp)}</b><small>caught · ${short(m.prevented)} saved</small></div>
      <div class="fp"><b>${N(m.fp)}</b><small>false alarms · ${short(m.fpCost)} cost</small></div>
      <div class="h">Shipped</div><div class="fn"><b>${N(m.fn)}</b><small>missed</small></div>
      <div class="tn"><b>${N(m.tn)}</b><small>left alone, rightly</small></div>`;
    $('#reset-thr').hidden = Math.abs(thr - D.thresholds.confirm) < 1e-6;
    drawPR();
  }

  // ---- money, rules, fairness
  function drawMoney() {
    const T = D.test, A = D.actions;
    $('#assume').innerHTML = Object.entries(A).map(([k, a]) => `<tr><td>${esc(ACT[k])}</td><td class="n">${a.cost ? rs(a.cost) : '—'}</td>
      <td class="n">${k === 'ship' ? '—' : pct(a.stops_rto, 0)}</td><td class="n">${k === 'ship' ? '—' : pct(a.stops_return, 0)}</td><td class="n">${k === 'ship' ? '—' : pct(a.drop, 0)}</td></tr>`).join('');
    $('#assume-note').textContent = `A genuine customer who walks away costs the margin on the order, taken as ${pct(D.margin, 0)} of its value. ` +
      'An RTO costs two-way shipping, handling and the COD fee. A return costs two-way shipping, inspection, a refund fee and sometimes a write-off. Prepayment is only asked of COD orders; prepaid orders get a manual check instead.';
    if (!T) { $('#flow').innerHTML = $('#kinds').innerHTML = '<p class="empty">Needs the answer key.</p>'; return; }
    const P = T.policy, top = T.loss_total;
    $('#money-title').textContent = `${short(P.net)} saved on ${short(top)} of losses`;
    $('#flow').innerHTML = [['neutral', 'All losses in the test fortnight', top], ['good', 'Prevented by the steps', P.prevented],
      ['bad', 'Paid for false alarms: the step itself', P.fp_action], ['bad', 'Paid for false alarms: customers who walked away', P.fp_margin],
      ['bad', 'Paid for steps on orders that were caught', P.tp_cost], ['neutral', 'Still lost', P.missed], ['total good', 'Net saved', P.net]]
      .map(([c, l, v]) => `<div class="b ${c}"><div><span>${l}</span><b>${rs(v)}</b></div><div class="track"><i style="width:${Math.max(0, 100 * v / top)}%"></i></div></div>`).join('');
    const K = T.by_kind;
    $('#kinds').innerHTML = `<div class="kind"><div><b>RTO: refused or undelivered</b><b>${N(K.rto.caught)} of ${N(K.rto.n)} caught</b></div>
      <p>Mostly COD. Signals at checkout are strong: unverified phone, first order, short address, a late-night social-media click. AUC against kept orders ${K.rto.auc.toFixed(2)}.</p></div>
      <div class="kind"><div><b>Returns after delivery</b><b>${N(K.return.n ? K.return.caught : 0)} of ${N(K.return.n)} caught</b></div>
      <p>Harder to see coming. Several sizes of one garment and a history of returns are the clearest signs. AUC against kept orders ${K.return.auc.toFixed(2)}.</p></div>
      <div class="kind"><div><b>Orders from flagged groups</b><b>${N(T.ring_orders.lost)} of ${N(T.ring_orders.flagged)} sent back</b></div>
      <p>Orders from accounts tied to a flagged group go straight to the strong step.</p></div>`;
  }
  function drawRules() {
    const T = D.test;
    if (!T) { $('#rule-net').innerHTML = $('#rule-pr').innerHTML = '<p class="empty">Needs the answer key.</p>'; return; }
    const rows = Object.entries(T.rules).map(([k, v]) => ({ k, label: k === 'model' ? 'returnguard' : v.label, ...v })).sort((a, b) => b.net - a.net);
    const top = Math.max(...rows.map(r => Math.abs(r.net)), 1), best = rows.find(r => r.k !== 'model');
    $('#rules-title').textContent = `${(T.policy.net / Math.max(best.net, 1)).toFixed(1)}× the net of the best rule`;
    if (best.net <= 0) $('#rules-title').textContent = 'Every simple rule loses money here';
    $('#rule-net').innerHTML = rows.map(r => `<div class="b ${r.k === 'model' ? 'us' : r.net < 0 ? 'warnbar' : ''}"><div><span>${esc(r.label)}</span><b>${r.net < 0 ? '−' : ''}${rs(Math.abs(r.net))}</b></div>
      <div class="track"><i style="width:${100 * Math.abs(r.net) / top}%"></i></div></div>`).join('');
    $('#rule-pr').innerHTML = '<div class="pr-row head-row"><span>Who gets the step</span><b>Precision</b><b>Recall</b></div>' +
      rows.map(r => `<div class="pr-row ${r.k === 'model' ? 'us' : ''}"><span>${esc(r.label)} <small class="ci">· flags ${pct(r.flag_rate, 0)}</small></span><b>${pct(r.precision)}</b><b>${pct(r.recall)}</b></div>`).join('');
  }
  function drawFair() {
    const T = D.test;
    if (!T) { $('#tiers').innerHTML = $('#pays').innerHTML = '<tr><td colspan="7" class="empty">Needs the answer key.</td></tr>'; $('#calib').innerHTML = ''; return; }
    const G = T.groups, sent = g => (g.tp + g.fn) / g.orders;
    $('#tiers').innerHTML = ['metro', 'tier2', 'tier3'].filter(k => G.tier[k]).map(k => { const g = G.tier[k]; return `<tr><td>${TIER[k]}</td><td class="n">${N(g.orders)}</td><td class="n">${pct(sent(g))}</td>
      <td class="n">${pct(g.flag_rate)}</td><td class="n">${pct(g.fpr)}</td><td class="n">${pct(g.precision)}</td></tr>`; }).join('');
    $('#pays').innerHTML = Object.entries(G.payment).sort((a, b) => b[1].orders - a[1].orders).map(([k, g]) => `<tr><td>${PAY[k] || k}</td><td class="n">${N(g.orders)}</td><td class="n">${pct(sent(g))}</td>
      <td class="n">${pct(g.flag_rate)}</td><td class="n">${pct(g.fpr)}</td><td class="n">${pct(g.precision)}</td><td class="n">${pct(g.recall)}</td></tr>`).join('');
    const c = T.calibration.filter(b => b.n), X = v => 48 + v * 296, Y = v => 260 - v * 236, R = n => 4 + 8 * Math.sqrt(n / Math.max(...c.map(b => b.n)));
    $('#calib').innerHTML = [0, .5, 1].map(g => `<line class="grid-line" x1="48" x2="344" y1="${Y(g)}" y2="${Y(g)}"/><text class="tick" x="40" y="${Y(g) + 4}" text-anchor="end">${g * 100}%</text><text class="tick" x="${X(g)}" y="282" text-anchor="middle">${g * 100}%</text>`).join('') +
      `<line class="diag" x1="${X(0)}" y1="${Y(0)}" x2="${X(1)}" y2="${Y(1)}"/>` +
      c.map(b => `<circle class="calib-dot" cx="${X(b.predicted)}" cy="${Y(b.actual)}" r="${R(b.n)}"><title>${N(b.n)} orders: predicted ${pct(b.predicted)}, actually ${pct(b.actual)}</title></circle>`).join('') +
      `<text class="svg-note" x="${X(.04)}" y="${Y(.92)}">Actual rate</text><text class="svg-note" x="${X(1)}" y="${Y(.04)}" text-anchor="end">Predicted risk</text>`;
    $('#brier').textContent = `Dots near the dashed line mean a 40% score really is sent back about 40% of the time. Brier score ${T.brier.toFixed(3)}; dot size shows how many orders sit in each band.`;
    $('#blind-box').innerHTML = '<button class="ghost" id="blind" type="button">Compare a region-blind model</button><p class="hint">Retrains without tier and pincode features and scores the same test orders (about 5 seconds).</p>';
  }
  async function blind() {
    const box = $('#blind-box');
    box.innerHTML = '<p class="hint">Retraining without tier and pincode…</p>';
    try {
      const r = await call('/api/blind', {});
      const row = (l, f, g) => `<div class="cmp-row"><span>${l}</span><b>${f(r.full)}</b><b>${f(r.blind)}</b></div>`;
      const fpr = t => x => x.tiers[t] ? pct(x.tiers[t].fpr) : '—';
      box.innerHTML = `<div class="blind-cmp"><div class="cmp-row head-row"><span></span><b>With region</b><b>Region-blind</b></div>
        ${row('Precision', x => pct(x.precision))}${row('Recall', x => pct(x.recall))}${row('Net saved', x => short(x.net))}
        ${row('False alarms, metro', fpr('metro'))}${row('False alarms, tier 3', fpr('tier3'))}</div>
        <p class="hint">Dropping region narrows the gap in false alarms between tier-3 and metro customers. Across 40 benchmark merchants it costs almost nothing in precision or recall.</p>`;
    } catch (e) { box.innerHTML = `<p class="status err">${esc(e.message)}</p>`; }
  }

  // ---- queue
  function drawQueue() {
    const F = D.flagged, counts = { all: F.length };
    for (const f of F) counts[f.action] = (counts[f.action] || 0) + 1;
    counts.ring = F.filter(f => f.ring).length;
    if (D.test) counts.wrong = F.filter(f => f.truth === 'kept').length;
    const keys = ['all', 'prepay', 'confirm', 'review', 'ring', ...(D.test ? ['wrong'] : [])];
    const L = { all: 'All flagged', prepay: 'Prepay', confirm: 'Confirm', review: 'Check by hand', ring: 'Linked group', wrong: 'False alarms' };
    $('#q-filters').innerHTML = keys.map(k => `<button type="button" data-q="${k}" aria-pressed="${qfilter === k}">${L[k]} <b>${N(counts[k] || 0)}</b></button>`).join('');
    const total = D.queue_size - D.counts.ship;
    $('#q-title').textContent = `${N(total)} orders to act on, out of ${N(D.queue_size)}`;
    const list = F.filter(f => qfilter === 'all' || f.action === qfilter || (qfilter === 'ring' && f.ring) || (qfilter === 'wrong' && f.truth === 'kept')).slice(0, 200);
    if (!list.includes(F[active])) active = list.length ? F.indexOf(list[0]) : -1;
    $('#q-list').innerHTML = list.length ? list.map(f => { const i = F.indexOf(f); return `<button class="case" role="option" data-i="${i}" aria-selected="${i === active}"><i class="dot ${DOT[f.action]}"></i>
      <span><strong>${esc(f.id)} · ${esc(ACT[f.action])}</strong><small>${esc(f.reasons[0]?.text || '')}</small></span>
      <span class="amt">${pct(f.p, 0)}<small>${rs(f.value)}</small></span></button>`; }).join('') : '<p class="empty">Nothing here.</p>';
    drawOrder();
  }
  function drawOrder() {
    const f = D.flagged[active];
    if (!f) { $('#q-detail').innerHTML = '<p class="empty">No order selected.</p>'; return; }
    const truth = f.truth ? `<span class="truth ${f.truth === 'kept' ? 'kept' : 'lost'}">${esc(TRUTH[f.truth])}</span>` : '';
    const facts = [['Placed', `${f.date}, ${String(f.hour).padStart(2, '0')}:00`], ['Value', rs(f.value)], ['Payment', PAY[f.payment]], ['Category', f.category],
      ['Pincode', `${f.pincode} · ${TIER[f.tier]}`], ['Came from', f.channel], ['Items, sizes', `${f.items}, ${f.sizes}`], ['Discount', f.discount + '%'],
      ['Phone verified', f.otp ? 'Yes' : 'No'], ['Address', `${f.address_len} chars${f.landmark ? ', landmark' : ', no landmark'}`]];
    $('#q-detail').innerHTML = `<span class="tag"><i class="dot ${DOT[f.action]}"></i>${esc(ACT[f.action])} · ${esc(f.customer)}</span>
      <div class="risk"><span class="big">${pct(f.p, 0)}</span><span>risk of RTO or return</span>${truth}</div>
      <div class="meter big-meter"><i style="width:${(100 * f.p).toFixed(1)}%"></i></div>
      <div class="next"><span>Why</span><ul class="why">${f.reasons.map(r => `<li>${esc(r.text)}</li>`).join('')}</ul></div>
      <dl class="facts">${facts.map(([k, v]) => `<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl>`;
    document.querySelectorAll('#q-list .case').forEach(b => b.setAttribute('aria-selected', String(+b.dataset.i === active)));
  }

  // ---- rings
  function drawRings() {
    const R = D.rings, T = D.test && D.test.rings;
    $('#r-title').textContent = `${N(D.rings_total.flagged)} linked groups flagged`;
    $('#r-stats').innerHTML = (T ? [['Planted rings caught', `${N(T.caught)} of ${N(T.planted)}`], ['Flagged groups that were real rings', pct(T.precision, 0)],
      ['New rings, seen only in the test fortnight', `${N(T.test_only_caught)} of ${N(T.test_only)} caught`]]
      : [['Groups of four or more', N(D.rings_total.groups)], ['Flagged', N(D.rings_total.flagged)], ['Answer key', 'not uploaded']])
      .map(([l, v]) => `<div><span>${l}</span><b>${v}</b></div>`).join('');
    $('#r-rows').innerHTML = R.length ? R.slice(0, 30).map(g => `<tr class="${g.flagged ? 'mark' : ''}"><td>${esc(g.id)}<br><small class="ci">since ${g.first}</small></td><td class="n">${g.size}</td><td class="n">${g.orders}</td>
      <td>${esc(g.why)}</td><td class="n">${g.known ? `${g.lost} of ${g.known}` : 'none known'}</td>
      <td>${g.flagged ? 'Flagged' : 'Watched'}${g.true === true ? ' · <span class="truth lost">real ring</span>' : g.true === false ? ' · <span class="truth kept">not a ring</span>' : ''}</td></tr>`).join('')
      : '<tr><td colspan="6" class="empty">No linked groups of four or more.</td></tr>';
  }

  // ---- try an order
  async function tryOrder(e) {
    e.preventDefault();
    const v = id => $(id).value, on = id => $(id).checked;
    const body = { payment: document.querySelector('[name=pay]:checked').value, tier: document.querySelector('[name=tier]:checked').value,
      category: v('#f-cat'), value: +v('#f-val'), items: +v('#f-items'), sizes: +v('#f-sizes'), discount: +v('#f-disc'), hour: +v('#f-hour'),
      channel: v('#f-chan'), customer: v('#f-cust'), otp: on('#f-otp'), landmark: on('#f-land'), address_len: on('#f-short') ? 24 : 64, shared_device: on('#f-ring') };
    const out = $('#try-out');
    out.innerHTML = '<p class="empty">Scoring against this merchant’s history…</p>';
    try {
      const r = await call('/api/score', body);
      out.innerHTML = `<span class="tag"><i class="dot ${DOT[r.action]}"></i>${esc(ACT[r.action])}</span>
        <div class="risk"><span class="big">${pct(r.p, 0)}</span><span>risk of RTO or return</span></div>
        <div class="meter big-meter"><i style="width:${(100 * r.p).toFixed(1)}%"></i></div>
        <p class="hint">Confirm from ${pct(r.thresholds.confirm, 0)}, strong step from ${pct(Math.min(r.thresholds.strong, 1), 0)}: thresholds chosen on validation.${r.ring ? ' This device belongs to a flagged group, so it goes straight to the strong step.' : ''}</p>
        <div class="next"><span>Pushes risk up</span><ul class="why">${r.why.map(w => `<li>${esc(w.text)}</li>`).join('') || '<li>Nothing stands out.</li>'}</ul></div>
        ${r.calm.length ? `<div class="next"><span>Pulls risk down</span><ul class="why calm">${r.calm.map(w => `<li>${esc(w.text)}</li>`).join('')}</ul></div>` : ''}`;
    } catch (err) { out.innerHTML = `<p class="status err">${esc(err.message)}</p>`; }
  }

  // ---- robustness
  function drawBench() {
    const r = bench && bench.result;
    $('#b-run').disabled = !!(bench && bench.running);
    $('#b-run').textContent = bench && bench.running ? 'Running 16 merchants…' : 'Run 16 merchants';
    if (!r) { $('#b-lede').textContent = 'No benchmark yet. Run one to repeat the test on merchants never used in development.'; return; }
    const p = r[profile], runs = r.runs.filter(x => x.drift === (profile === 'drift'));
    $('#b-profile').innerHTML = ['normal', 'drift'].map(k => `<input type="radio" name="bp" id="bp-${k}" value="${k}" ${profile === k ? 'checked' : ''}><label for="bp-${k}">${k === 'normal' ? 'Steady' : 'Drift'}</label>`).join('');
    $('#b-title').textContent = `Beats the best rule on ${p.beats_best_rule} of ${p.merchants} merchants`;
    $('#b-lede').textContent = `${N(p.merchants)} unseen merchants, ${N(p.orders)} held-out orders${profile === 'drift' ? ', each with a courier outage and new rings in the test fortnight' : ''}. Each bar below is the mean, with the worst and best merchant.`;
    const band = (b, f) => `<small>${f(b.min)} to ${f(b.max)}</small>`;
    $('#b-cards').innerHTML = [['Precision', p.precision, pct], ['Recall', p.recall, pct], ['AUC', p.auc, x => x.toFixed(3)], ['Net per 1,000 orders', p.net_per_1000, short]]
      .map(([l, b, f]) => `<div class="fig"><span>${l}</span><b>${f(b.mean)}</b>${band(b, f)}</div>`).join('') +
      [['Best rule, precision', p.rule.precision, pct], ['Best rule, recall', p.rule.recall, pct],
        ['False alarms tier 3 / metro', null, null], ['Region-blind, tier 3 / metro', null, null]].map(([l, b, f], i) => {
        const v = i === 2 ? `${pct(p.fpr_tier3.mean, 0)} / ${pct(p.fpr_metro.mean, 0)}` : i === 3 ? `${pct(p.blind.fpr_tier3.mean, 0)} / ${pct(p.blind.fpr_metro.mean, 0)}` : f(b.mean);
        return `<div class="fig"><span>${l}</span><b>${v}</b>${b ? band(b, f) : `<small>${i === 3 ? `precision ${pct(p.blind.precision.mean)}, recall ${pct(p.blind.recall.mean)}` : 'with region features'}</small>`}</div>`; }).join('');
    const w = 900 / runs.length, y = v => 160 - v * 140;
    $('#strip').innerHTML = [0, .5, 1].map(g => `<line class="grid-line" x1="0" x2="900" y1="${y(g)}" y2="${y(g)}"/><text class="tick" x="0" y="${y(g) - 4}">${g * 100}%</text>`).join('') +
      runs.map((x, i) => `<g><title>Seed ${x.seed}: precision ${pct(x.precision)}, recall ${pct(x.recall)}, net ${short(x.net)}, best rule ${short(x.rule.net)}</title>
        <rect class="strip-p" x="${i * w + w * .18}" y="${y(x.precision)}" width="${w * .3}" height="${x.precision * 140}" rx="3"/>
        <rect class="strip-r" x="${i * w + w * .52}" y="${y(x.recall)}" width="${w * .3}" height="${x.recall * 140}" rx="3"/></g>`).join('') +
      `<g class="legend-svg"><rect class="strip-p" x="640" y="172" width="12" height="12" rx="3"/><text class="tick" x="658" y="183">Precision</text><rect class="strip-r" x="752" y="172" width="12" height="12" rx="3"/><text class="tick" x="770" y="183">Recall</text></g>`;
    $('#b-note').textContent = `${bench.merchants === 'saved' ? `Saved run from out/benchmark.json: ${r.runs.length} merchants at ${r.per_day} orders a day in ${r.seconds.toFixed(0)} s.` : `Run just now: ${r.runs.length} merchants at ${r.per_day} orders a day in ${r.seconds.toFixed(0)} s.`} Rings across these merchants: ${N(p.rings.caught)} of ${N(p.rings.planted)} caught, ${pct(p.rings.precision, 0)} of flagged groups real.`;
  }
  async function pollBench() {
    try { bench = await call('/api/benchmark'); } catch (e) { $('#b-note').textContent = e.message; return; }
    drawBench();
    if (bench.running) setTimeout(pollBench, 1500);
    else if (bench.error) $('#b-note').textContent = 'Benchmark failed: ' + bench.error;
  }

  function draw() {
    if (D.test) buildCurve();
    drawHero(); drawTimeline(); drawLive(); drawMoney(); drawRules(); drawFair(); drawQueue(); drawRings();
    $('#try-out').innerHTML = '<p class="empty">The result appears here.</p>';
  }

  // ---- events
  const synth = () => ({ seed: +$('#seed').value, per_day: +$('#perday').value, drift: $('#d-drift').checked });
  $('#pane-syn').addEventListener('submit', e => { e.preventDefault(); go('/api/run', synth(), 'Generating 90 days of orders, training and scoring…'); });
  $('#shuffle').addEventListener('click', () => { $('#seed').value = Math.floor(Math.random() * 1e6); go('/api/run', synth(), 'Scoring a new merchant…'); });
  $('#perday').addEventListener('input', e => $('#perday-out').textContent = N(e.target.value));
  for (const [tab, pane] of [['#tab-syn', '#pane-syn'], ['#tab-up', '#pane-up']]) {
    $(tab).addEventListener('click', () => {
      document.querySelectorAll('[role=tab]').forEach(t => t.setAttribute('aria-selected', String('#' + t.id === tab)));
      $('#pane-syn').hidden = pane !== '#pane-syn'; $('#pane-up').hidden = pane !== '#pane-up';
    });
  }
  const NEED = ['orders', 'outcomes'];
  const ready = () => !!files.zip || NEED.every(k => files[k]);
  async function pick(list) {
    for (const f of list) {
      const name = f.name.toLowerCase();
      if (name.endsWith('.zip')) {
        const bytes = new Uint8Array(await f.arrayBuffer());
        let bin = '';
        for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
        files = { zip: btoa(bin), zipName: f.name };
        continue;
      }
      delete files.zip; delete files.zipName;
      if (name.endsWith('.json')) { files.answer_key = await f.text(); continue; }
      const key = name.includes('outcome') ? 'outcomes' : name.includes('order') ? 'orders' : null;
      if (key) files[key] = await f.text();
    }
    $('#picked').innerHTML = files.zip ? `<li class="ok">${esc(files.zipName)} ✓</li>` :
      NEED.map(k => `<li class="${files[k] ? 'ok' : ''}">${k}.csv${files[k] ? ' ✓' : ''}</li>`).join('') + (files.answer_key ? '<li class="ok">answer_key.json ✓</li>' : '');
    $('#upload').disabled = !ready();
    status(ready() ? 'Ready to score.' : 'Pick a sample zip, or both orders.csv and outcomes.csv.');
  }
  $('#files').addEventListener('change', e => pick(e.target.files));
  const drop = $('#drop');
  drop.addEventListener('dragover', e => { e.preventDefault(); drop.classList.add('over'); });
  drop.addEventListener('dragleave', () => drop.classList.remove('over'));
  drop.addEventListener('drop', e => { e.preventDefault(); drop.classList.remove('over'); pick(e.dataTransfer.files); });
  $('#pane-up').addEventListener('submit', e => { e.preventDefault(); const { zipName, ...body } = files; go('/api/upload', body, 'Reading your files, training and scoring…'); });
  $('#retry').addEventListener('click', () => location.protocol === 'file:' ? location.assign('http://127.0.0.1:8000/') : location.reload());
  call('/api/samples').then(list => {
    $('#sample-list').innerHTML = list.map(x => `<li><a href="/api/samples/${encodeURIComponent(x.name)}.zip" download>
      <b>${esc(x.name)}.zip</b><small>${esc(x.about)}</small><span>Download</span></a></li>`).join('');
  }).catch(() => {});
  $('#thr').addEventListener('input', e => { thr = +e.target.value; drawLive(); });
  $('#reset-thr').addEventListener('click', () => { thr = D.thresholds.confirm; drawLive(); });
  const prPick = e => {
    if (!D?.test) return;
    const svg = $('#pr'), b = svg.getBoundingClientRect(), x = (e.clientX - b.left) / b.width * 560, y = (e.clientY - b.top) / b.height * 400;
    let best = curve[0], bd = Infinity;
    for (const c of curve) { const d = (sx(c.r) - x) ** 2 + (sy(c.p) - y) ** 2; if (d < bd) { bd = d; best = c; } }
    thr = Math.round(best.t * 200) / 200; drawLive();
  };
  $('#pr').addEventListener('click', prPick);
  $('#pr').addEventListener('pointermove', e => { if (e.buttons) prPick(e); });
  $('#fairness').addEventListener('click', e => { if (e.target.closest('#blind')) blind(); });
  $('#q-filters').addEventListener('click', e => { const b = e.target.closest('button'); if (b) { qfilter = b.dataset.q; active = -1; drawQueue(); } });
  $('#q-list').addEventListener('click', e => { const b = e.target.closest('.case'); if (b) { active = +b.dataset.i; drawOrder(); } });
  $('#q-list').addEventListener('keydown', e => {
    if (!['ArrowDown', 'ArrowUp'].includes(e.key)) return;
    e.preventDefault();
    const all = [...document.querySelectorAll('#q-list .case')], i = all.findIndex(b => +b.dataset.i === active);
    const next = all[Math.max(0, Math.min(all.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1)))];
    if (next) { active = +next.dataset.i; drawOrder(); next.focus(); }
  });
  $('#try-form').addEventListener('submit', tryOrder);
  $('#b-profile').addEventListener('change', e => { profile = e.target.value; drawBench(); });
  $('#b-run').addEventListener('click', async () => {
    try { bench = await call('/api/benchmark', {}); drawBench(); setTimeout(pollBench, 1500); } catch (e) { $('#b-note').textContent = e.message; }
  });
  const hero = $('.hero');
  if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
    hero.addEventListener('pointermove', e => {
      const r = hero.getBoundingClientRect();
      hero.style.setProperty('--mx', ((e.clientX - r.left) / r.width * 100).toFixed(1) + '%');
      hero.style.setProperty('--my', ((e.clientY - r.top) / r.height * 100).toFixed(1) + '%');
    });
  }
  go('/api/run', synth(), 'Scoring the demo merchant…').then(() => {
    const target = location.hash.length > 1 && document.getElementById(location.hash.slice(1));
    if (target) target.scrollIntoView({ behavior: 'instant' });
  });
  pollBench();
}

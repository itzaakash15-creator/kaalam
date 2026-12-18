'use strict';
/* Overview: the live control room with the time view (replay the past, live now, estimate ahead). */
(() => {
  const esc = K.esc;
  const MIN = -1440, MAX = 720, STEP = 15;
  const JUMPS = [[-360, '6 h ago'], [-180, '3 h ago'], [-60, '1 h ago'], [0, 'Now'], [60, 'In 1 h'], [180, 'In 3 h'], [360, 'In 6 h'], [720, 'In 12 h']];

  const labelFor = (min) => {
    const t = new Date(Date.now() + min * 60000);
    if (!min) return { mode: 'live', text: 'Now (live)', sub: K.timeS(new Date()) };
    if (min < 0) return { mode: 'past', text: 'Looking back · ' + K.when(t), sub: K.dur(-min * 60000) + ' ago' };
    return { mode: 'future', text: 'Looking ahead · ' + K.when(t), sub: 'in ' + K.dur(min * 60000) };
  };

  const alertLink = (a) => {
    if (a.record_type === 'product') return `#/item/${a.record_id}`;
    if (a.record_type === 'order') return `#/supply/${a.record_id}`;
    if (a.record_type === 'customer') return `#/customer/${a.record_id}`;
    if (a.record_type === 'employee') return '#/employees';
    return null;
  };
  const REVIEW = ['no_movement', 'unusual_movement'];

  const alertItem = (a, mode) => {
    const link = alertLink(a);
    const p = a.record_type === 'product' ? K.idx.products[a.record_id] : null;
    let btns = '';
    if (mode === 'live' && a.id) {
      if (link) btns += `<a class="btn sm" href="${link}">View</a>`;
      if (K.isMgr()) {
        if (a.type === 'low_stock' && p && K.mod('supply_chain')) btns += `<button class="btn sm" data-act="newOrder" data-type="purchase" data-product="${p.id}">Order more</button>`;
        if (a.status === 'open') btns += `<button class="btn sm" data-act="ackAlert" data-id="${a.id}" title="Tell the team you are handling this">I'll handle it</button>`;
        if (REVIEW.includes(a.type)) btns += `<button class="btn sm" data-act="resolveAlert" data-id="${a.id}">Checked, close</button>`;
      }
    }
    const status = a.expected ? K.chip('Expected', 'info') : a.status === 'acknowledged' ? K.chip('Being handled', 'outline') : '';
    const owner = a.owner_user_id ? `Handled by ${esc(K.userName(a.owner_user_id))}` : '';
    const since = a.expected ? `Around ${K.when(a.created_at)}` : `Since ${K.when(a.created_at)}`;
    return `<li class="alert-item"><div>${K.prioChip(a.priority)}</div><div>
      <div class="title">${esc(a.title)} ${status}</div>
      ${a.detail ? `<div class="detail">${esc(a.detail)}</div>` : ''}
      ${a.suggestion && !a.expected ? `<div class="detail"><span class="strong">Next step:</span> ${esc(a.suggestion)}</div>` : ''}
      <div class="meta">${since}${owner ? ' · ' + owner : ''}${a.type === 'low_stock' || a.expected ? '' : ''}</div>
      ${btns ? `<div class="btn-row">${btns}</div>` : ''}</div></li>`;
  };

  const kpi = (label, value, sub, cls, href) => `<button class="kpi ${cls || ''}" data-act="goKpi" data-href="${href}"><div class="eyebrow">${esc(label)}</div><div class="v">${value}</div><div class="s">${sub}</div></button>`;

  const STAGES = ['Placed', 'Processing', 'Dispatched', 'In Transit', 'Delivered'];
  K.steps = (status, late) => {
    const i = STAGES.indexOf(status);
    return `<span class="steps" aria-hidden="true">${STAGES.map((s, j) => `<i class="${j <= i ? (late && j === i ? 'late' : 'on') : ''}"></i>`).join('')}</span>`;
  };

  const peopleState = {
    on_duty: ['On duty', 'ok'], expected: ['Starts later', ''], left: ['Shift over', ''], absent: ['Absent', 'bad'],
    leave: ['On leave', ''], not_in: ['Not checked in', 'warn'], off_shift: ['Off shift', ''],
  };

  K.views.overview = {
    needsSnap: true,
    title: () => 'Overview',
    render() {
      const s = K.state.snap, k = s.kpis, mode = s.mode;
      const lab = labelFor(K.state.timeMin);
      const now = new Date();
      const pastSt = K.state.timeMin < 0;

      /* --- time view --- */
      const pos = (m) => ((m - MIN) / (MAX - MIN)) * 100;
      const scale = [[-1440, '24 h ago'], [-720, '12 h ago'], [0, 'Now'], [360, 'In 6 h'], [720, 'In 12 h']]
        .map(([m, l]) => `<span style="position:absolute;left:${pos(m)}%;transform:translateX(${m === MIN ? '0' : m === MAX ? '-100%' : '-50%'})" class="${m === 0 ? 'now' : ''}">${l}</span>`).join('');
      let banner = '';
      if (mode === 'past') banner = `<div class="mode-banner past" role="status"><span><strong>This is how things were at ${esc(K.when(s.at))}.</strong> Rebuilt from every recorded change. You can only look, not edit.</span><button class="btn sm" data-act="timeJump" data-min="0">Back to live</button></div>`;
      if (mode === 'future') banner = `<div class="mode-banner future" role="status"><span><strong>What is likely at ${esc(K.when(s.at))}.</strong> An estimate from the last 14 days, booked orders and expected deliveries. Not a promise.</span><button class="btn sm" data-act="timeJump" data-min="0">Back to live</button></div>`;
      const timeview = `<section class="card timeview" aria-label="Time view">
        <div class="tv-top"><div><div class="eyebrow">Time bar</div><div class="tv-label" id="tvLabel">${esc(lab.text)}</div></div>
          <span class="muted small" id="tvSub">${esc(lab.sub)}</span><span class="spacer"></span>
          <div class="tv-jumps" role="group" aria-label="Jump to time">${JUMPS.map(([m, l]) => `<button class="btn" data-act="timeJump" data-min="${m}" aria-pressed="${K.state.timeMin === m}">${l}</button>`).join('')}</div></div>
        <div class="tv-range"><label class="sr-only" for="tvRange">Time: move left to look back, right to look ahead</label>
          <input id="tvRange" type="range" min="${MIN}" max="${MAX}" step="${STEP}" value="${K.state.timeMin}" data-input="timeSlide" data-change="timeSet" aria-valuetext="${esc(lab.text)}">
          <div class="tv-scale" style="height:16px">${scale}</div>
          ${mode === 'live' ? '<p class="tv-help">Drag left to see how things were earlier today. Drag right to see what is likely to happen.</p>' : ''}</div>
        ${banner}</section>`;

      /* --- KPIs --- */
      const kpis = `<div class="kpis mt">
        ${kpi('Items running low', `${k.below_reorder}<span class="muted" style="font-size:16px"> / ${k.items}</span>`, k.out_of_stock ? `${k.out_of_stock} out of stock` : 'None out of stock', k.out_of_stock ? 'bad' : k.below_reorder ? 'warn' : '', '#/inventory')}
        ${kpi('Problems to check', k.open_alerts, k.high_alerts ? `${k.high_alerts} urgent` : 'None urgent', k.high_alerts ? 'bad' : '', '#/overview')}
        ${kpi('Staff at work', `${k.on_duty}<span class="muted" style="font-size:16px"> / ${k.staff_total}</span>`, k.not_in ? `${k.not_in} not checked in` : (k.absent ? `${k.absent} absent or on leave` : 'Everyone accounted for'), k.not_in ? 'warn' : '', '#/employees')}
        ${kpi('Late orders', k.late_orders, `${k.open_orders} open orders`, k.late_orders ? 'bad' : '', '#/supply')}
        ${kpi('Customers to call', k.followups_due, k.followups_overdue ? `${k.followups_overdue} overdue` : 'None overdue', k.followups_overdue ? 'warn' : '', '#/customers')}
      </div>`;

      /* --- needs attention --- */
      const alerts = s.alerts;
      const attention = `<section class="card"><div class="card-head"><div><h2>${mode === 'future' ? 'Problems likely by then' : mode === 'past' ? 'Problems open at that time' : 'Needs attention'}</h2><p class="card-sub">${mode === 'live' ? 'Things that need someone to act, most urgent first' : mode === 'future' ? 'What may go wrong if nothing changes' : 'What was waiting for action then'}</p></div><span class="muted small">${alerts.length}</span></div>
        ${alerts.length ? `<ul class="list">${alerts.map((a) => alertItem(a, mode)).join('')}</ul>` : K.empty('Nothing needs attention', mode === 'future' ? 'No problems expected by then.' : 'Everything looks fine.')}</section>`;

      /* --- coming up / what happened --- */
      let side;
      if (mode === 'past') {
        side = `<section class="card"><div class="card-head"><div><h2>What happened before this</h2><p class="card-sub">Latest recorded changes up to that time</p></div></div>
          ${s.activity.length ? `<ul class="list">${s.activity.map((a) => `<li class="timeline-item"><time>${K.time(a.timestamp)}</time><div>${esc(a.summary)}<div class="tiny muted">${esc(a.actor_label || '')}</div></div></li>`).join('')}</ul>` : K.empty('No activity recorded')}</section>`;
      } else {
        const up = s.upcoming.slice(0, 12);
        const icon = { high: 'sev-high', medium: 'sev-medium' };
        side = `<section class="card"><div class="card-head"><div><h2>Coming up</h2><p class="card-sub">Orders, deliveries and stock in the next 12 hours</p></div></div>
          ${up.length ? `<ul class="list">${up.map((e) => `<li class="timeline-item ${mode === 'future' && e.by_selected ? 'future-hit' : ''}"><time>${K.when(e.t)}</time><div class="${icon[e.severity] || ''}">${esc(e.text)}${e.severity === 'high' ? ' <span class="chip bad">May fall short</span>' : ''}</div></li>`).join('')}</ul>` : K.empty('Nothing expected', 'No orders, deliveries or stock crossings in the next 12 hours.')}
          ${mode === 'live' ? `<div class="card-body" style="border-top:1px solid var(--line)"><div class="eyebrow">Just happened</div><ul class="list" style="margin:6px -20px -10px">${s.activity.slice(0, 5).map((a) => `<li class="timeline-item"><time>${K.time(a.timestamp)}</time><div>${esc(a.summary)}<div class="tiny muted">${esc(a.actor_label || '')}</div></div></li>`).join('')}</ul></div>` : ''}</section>`;
      }

      /* --- stock watch --- */
      const prods = s.products.slice(0, 8);
      const stockRow = (p) => {
        const est = mode === 'future' ? `<span class="sub">likely ${K.n(p.low, 0)} to ${K.n(p.high, 0)}</span>` : '';
        let note = '';
        if (mode !== 'past') {
          if (p.at_risk && p.at_risk.length) note = `<span class="chip bad">Order ${esc(p.at_risk[0].order_no)} may be short</span>`;
          else if (p.runout_at) note = `Runs out around ${K.when(p.runout_at)}`;
          else if (p.reorder_at) note = `Runs low around ${K.when(p.reorder_at)}`;
          else note = '<span class="muted">Enough for 12 h</span>';
        }
        return `<tr class="click" data-href="#/item/${p.id}"><td><a href="#/item/${p.id}">${esc(p.name)}</a><span class="sub">${esc(p.sku)} · ${esc(p.branch)}</span></td>
          <td class="num"><strong>${K.n(p.qty, mode === 'future' ? 0 : null)}</strong> ${esc(p.unit)}${est}</td><td class="num">${K.n(p.reorder_level)}</td>
          <td>${K.stockChip(p.status)}</td>${mode !== 'past' ? `<td class="small">${note}</td>` : ''}</tr>`;
      };
      const stock = `<section class="card"><div class="card-head"><div><h2>Stock levels</h2><p class="card-sub">Items that need watching first. Click a row for details.</p></div><a class="btn sm ghost" href="#/inventory">All items</a></div>
        <div class="table-wrap"><table class="t"><thead><tr><th>Item</th><th class="num">${mode === 'future' ? 'Likely stock' : 'In stock'}</th><th class="num">Order more at</th><th>Status</th>${mode !== 'past' ? '<th>Next 12 hours</th>' : ''}</tr></thead>
        <tbody>${prods.map(stockRow).join('')}</tbody></table></div></section>`;

      /* --- people / orders / follow-ups --- */
      const notIn = s.people.filter((p) => ['not_in', 'absent', 'leave'].includes(p.state));
      const att = s.attendance;
      const people = `<section class="card"><div class="card-head"><h2>Staff today</h2><a class="btn sm ghost" href="#/employees">View all</a></div><div class="card-body">
        <div class="metrics" style="grid-template-columns:repeat(3,1fr)"><div class="metric"><div class="s">On duty</div><div class="v">${att.on_duty}</div></div>
        <div class="metric"><div class="s">Not checked in</div><div class="v ${att.not_in ? 'sev-medium' : ''}">${att.not_in}</div></div>
        <div class="metric"><div class="s">Late today</div><div class="v">${att.late}</div></div></div>
        ${notIn.length ? `<ul class="list mt-s" style="margin:8px -20px -16px">${notIn.map((p) => `<li class="row"><span>${esc(p.name)}<span class="tiny muted"> · ${esc(p.role_title || p.department)} · Shift ${p.shift}</span></span><span class="spacer"></span>${K.chip(peopleState[p.state][0], peopleState[p.state][1])}</li>`).join('')}</ul>` : ''}
      </div></section>`;

      const ords = s.orders.filter((o) => o.status !== 'Delivered').slice(0, 6);
      const orders = `<section class="card"><div class="card-head"><h2>Orders on the way</h2><a class="btn sm ghost" href="#/supply">View all</a></div>
        ${ords.length ? `<ul class="list">${ords.map((o) => `<li><div class="row"><a href="#/supply/${o.id}" class="strong">${esc(o.order_no)}</a><span class="small muted">${o.type === 'purchase' ? 'from' : 'for'} ${esc(o.party || '')}</span><span class="spacer"></span>${o.delayed ? K.chip('Late', 'bad') : ''}</div>
          <div class="small" style="margin-top:2px">${K.qty(o.quantity, o.unit)} ${esc(o.product)}</div>
          <div class="row" style="margin-top:6px">${K.steps(o.status, o.delayed)}<span class="tiny muted">${esc(o.status)} · ${o.delayed ? 'was due' : 'due'} ${K.when(o.expected)}</span></div></li>`).join('')}</ul>` : K.empty('No open orders')}</section>`;

      const fol = s.followups.slice(0, 6);
      const follow = `<section class="card"><div class="card-head"><h2>Customers to call</h2><a class="btn sm ghost" href="#/customers">View all</a></div>
        ${fol.length ? `<ul class="list">${fol.map((f) => `<li><div class="row"><a class="strong" href="#/customer/${f.customer_id}">${esc(f.customer)}</a><span class="spacer"></span>${f.state === 'overdue' ? K.chip('Overdue', 'warn') : K.chip('Due', 'info')}</div><div class="small muted">${f.state === 'overdue' ? 'Was due' : 'Due'} ${K.when(f.due)}</div><div class="small" style="margin-top:2px">${esc((f.note || '').slice(0, 90))}</div></li>`).join('')}</ul>` : K.empty('No follow-ups due')}</section>`;

      return `<div class="${mode === 'past' ? 'is-past' : mode === 'future' ? 'is-future' : ''}">${mode === 'live' && K.welcome ? K.welcome() : ''}${timeview}${kpis}
        <div class="grid g-7-5 mt">${attention}${side}</div>
        <div class="mt">${stock}</div>
        <div class="grid g3 mt">${people}${orders}${follow}</div></div>`;
    },
  };

  /* slider: update the label while dragging, load the snapshot when released */
  let slideTimer = null;
  K.actions.timeSlide = (el) => {
    const m = Number(el.value);
    const lab = labelFor(m);
    document.getElementById('tvLabel').textContent = lab.text;
    document.getElementById('tvSub').textContent = lab.sub;
    el.setAttribute('aria-valuetext', lab.text);
    clearTimeout(slideTimer);
    slideTimer = setTimeout(() => K.actions.timeSet(el), 450);
  };
  K.actions.timeSet = async (el) => {
    clearTimeout(slideTimer);
    const m = Number(el.value);
    if (m === K.state.timeMin && K.state.snap) return;
    K.state.timeMin = Math.abs(m) < STEP ? 0 : m;
    try { await K.loadSnap(); K.render(); } catch (e) { K.toast(e.message, 'bad'); }
  };
  K.actions.timeJump = async (el) => {
    K.state.timeMin = Number(el.dataset.min);
    try { await K.loadSnap(); K.render(); } catch (e) { K.toast(e.message, 'bad'); }
  };
  K.actions.goKpi = (el) => K.go(el.dataset.href);

  /* live clock in the label */
  setInterval(() => {
    if (K.parts()[0] !== 'overview' || K.state.timeMin) return;
    const sub = document.getElementById('tvSub');
    if (sub) sub.textContent = K.timeS(new Date());
  }, 1000);

  /* alert actions */
  K.actions.ackAlert = async (el) => {
    try { await K.api('POST', `/api/alerts/${el.dataset.id}/ack`, {}); K.toast('Done. The team can see you are handling it.', 'ok'); await K.refresh(); }
    catch (e) { K.toast(e.message, 'bad'); }
  };
  K.actions.resolveAlert = (el) => {
    const a = K.state.data.alerts.find((x) => String(x.id) === el.dataset.id) || {};
    K.modal('Close alert after checking', `<form data-form="resolveAlert"><input type="hidden" name="id" value="${esc(el.dataset.id)}">
      <p class="mb">${esc(a.title || '')}</p>
      ${K.field('What did you check?', '<textarea name="note" required placeholder="e.g. Counted the rack, stock is correct. Nobody used it this afternoon."></textarea>')}
      <div class="form-actions"><button type="button" class="btn" data-act="closeModal">Cancel</button><button class="btn primary" type="submit">Close alert</button></div></form>`);
  };
  K.forms.resolveAlert = async (fd) => {
    await K.api('POST', `/api/alerts/${fd.id}/resolve`, { note: fd.note });
    K.closeModal(); K.toast('Alert closed.', 'ok'); await K.refresh();
  };
})();

'use strict';
/* Sign-in, the phone "quick update" screens and the supplier status page. */
(() => {
  const esc = K.esc;
  const DEMO = [
    ['manager', '2222', 'Priya', 'Manager'],
    ['staff', '3333', 'Karthik', 'Store staff · Ganapathy'],
    ['admin', '1111', 'Anand', 'Owner · Admin'],
    ['counter', '4444', 'Vijay', 'Counter staff · Peelamedu'],
  ];
  const wordmark = '<a class="wordmark" href="#/overview" aria-label="Kaalam home"><span class="mark" aria-hidden="true"></span>Kaalam</a>';

  /* ---------------- sign in ---------------- */
  K.views.login = {
    public: true,
    show() {
      const phone = location.hash.startsWith('#/tap');
      const demo = phone ? [DEMO[1], DEMO[3], DEMO[0], DEMO[2]] : DEMO;
      document.getElementById('app').innerHTML = `<div class="public"><div>${wordmark}</div>
        <div class="card login-card"><div class="card-body" style="padding:24px">
          <h1 style="font-size:20px">${phone ? 'Quick stock update' : 'Sign in'}</h1>
          <p class="muted small mt-s">Velan Pump Spares, Coimbatore <span class="badge-sample" style="margin-left:6px">SAMPLE DATA</span></p>
          <form data-form="login" class="stack mt" style="gap:14px">
            ${K.field('Username', '<input type="text" name="username" autocomplete="username" autocapitalize="none" required>')}
            ${K.field('PIN', '<input type="password" name="pin" inputmode="numeric" autocomplete="current-password" maxlength="8" required>')}
            <button class="btn primary lg" type="submit">Sign in</button></form>
          <div class="mt"><div class="eyebrow mb" style="margin-bottom:8px">Demo accounts (sample)</div>
            <div class="demo-accounts">${demo.map(([u, p, n, r]) => `<button class="btn" data-act="demoLogin" data-u="${u}" data-p="${p}">${esc(n)}<span>${esc(r)}</span></button>`).join('')}</div></div>
        </div></div>
        <p class="small muted mt" style="max-width:420px;text-align:center">All names, numbers and records in this demo are sample data.</p></div>`;
      const first = document.querySelector('input[name=username]');
      if (first && !phone) first.focus();
    },
  };
  K.forms.login = async (fd) => {
    const r = await K.api('POST', '/api/login', { username: fd.username, pin: fd.pin }, { public: true });
    K.setSession(r.token, r.user);
    if (!location.hash || location.hash === '#/login') location.hash = '#/overview'; else K.route();
  };
  K.actions.demoLogin = async (el) => {
    try { await K.forms.login({ username: el.dataset.u, pin: el.dataset.p }); } catch (e) { K.toast(e.message, 'bad'); }
  };

  /* ---------------- phone quick update ---------------- */
  const tapHead = (back) => `<div class="tap-head">${back ? '<a class="btn" href="#/tap">Back</a>' : wordmark}<div class="row" style="gap:8px"><span class="badge-sample">SAMPLE</span><button class="btn sm ghost" data-act="signOut">Sign out</button></div></div>`;
  K.views.tap = {
    bare: true,
    title: () => 'Quick update',
    render(p) {
      const u = K.state.user;
      if (p[1] === 'done') return doneScreen();
      if (p[1] === 'people') return peopleScreen();
      if (p[1]) return itemScreen(Number(p[1]));
      const q = (K.F('tap', 'q', '') || '').toLowerCase();
      const list = K.state.data.products.filter((x) => (!u.branch_id || x.branch_id === u.branch_id || K.isMgr()) && (!q || (x.name + ' ' + x.sku + ' ' + (x.rack || '')).toLowerCase().includes(q)));
      return `<div class="public" style="padding-top:20px"><div class="tap">${tapHead(false)}
        <p class="small muted mb">${esc(u.display_name)}${u.branch_id ? ' · ' + esc(K.branchName(u.branch_id)) : ''}. Scan the QR label on a rack, or pick the item.</p>
        <div class="btn-row mb"><a class="btn" href="#/tap/people">Staff check-in</a><a class="btn ghost" href="#/overview">Full app</a></div>
        <label class="sr-only" for="tapSearch">Search items</label><input id="tapSearch" type="search" placeholder="Search item name, code or rack" value="${esc(K.F('tap', 'q', ''))}" data-input="filter" data-page="tap" data-key="q" style="height:48px;font-size:16px">
        <section class="card mt"><ul class="tap-list">${list.map((x) => `<li><a href="#/tap/${x.id}"><span><strong>${esc(x.name)}</strong><span class="sub small muted" style="display:block">${esc(x.sku)}${x.rack ? ' · Rack ' + esc(x.rack) : ''}</span></span><span class="num"><strong>${K.n(x.quantity)}</strong> ${esc(x.unit)} ${K.stockStatus(x) !== 'ok' ? K.stockChip(K.stockStatus(x)) : ''}</span></a></li>`).join('')}</ul>
        ${list.length ? '' : K.empty('No items found')}</section></div></div>`;
    },
  };
  const tapState = { type: 'out', qty: null };
  function itemScreen(id) {
    const x = K.idx.products[id];
    if (!x) return `<div class="public"><div class="tap">${tapHead(true)}${K.empty('Item not found', 'This label may be from another branch.')}</div></div>`;
    const step = x.unit === 'm' ? [5, 10, 25, 50, 100] : x.unit === 'kg' || x.unit === 'L' ? [0.5, 1, 2, 5, 10] : [1, 2, 5, 10, 20];
    const reasons = tapState.type === 'out' ? ['Sold at counter', 'Issued to service job', 'Dealer pickup', 'Damaged / scrap', 'Other'] : ['Received from supplier', 'Returned by customer', 'Other'];
    return `<div class="public" style="padding-top:20px"><div class="tap">${tapHead(true)}
      <section class="card"><div class="card-body" style="padding:20px">
        <div class="eyebrow">${esc(x.sku)}${x.rack ? ' · Rack ' + esc(x.rack) : ''} · ${esc(K.branchName(x.branch_id))}</div>
        <h1 style="font-size:22px;margin-top:4px">${esc(x.name)}</h1>
        <div class="row mt-s" style="align-items:baseline"><span class="tap-big">${K.n(x.quantity)}</span><span class="muted">${esc(x.unit)} in stock</span><span class="spacer"></span>${K.stockChip(K.stockStatus(x))}</div>
        <div class="small muted">Order more at ${K.qty(x.reorder_level, x.unit)}</div>
        <form data-form="tapStock" class="stack mt" style="gap:16px"><input type="hidden" name="product_id" value="${x.id}">
          <div class="tap-toggle" role="group" aria-label="Movement type"><button type="button" data-act="tapType" data-v="out" aria-pressed="${tapState.type === 'out'}">Stock out</button><button type="button" data-act="tapType" data-v="in" aria-pressed="${tapState.type === 'in'}">Stock in</button></div>
          <div><div class="label" style="margin-bottom:8px">Quantity</div><div class="qty-chips">${step.map((v) => `<button type="button" data-act="tapQty" data-v="${v}" aria-pressed="${tapState.qty === v}">${K.n(v)}</button>`).join('')}</div>
            <label class="sr-only" for="tapQty">Quantity</label><input id="tapQty" class="big mt-s" type="number" name="quantity" min="0" step="any" inputmode="decimal" placeholder="or type quantity" value="${tapState.qty != null ? tapState.qty : ''}" required></div>
          ${K.field('Reason', `<select name="reason" style="height:48px;font-size:16px">${K.opts(reasons)}</select>`)}
          <button class="btn primary lg" type="submit" style="height:56px;font-size:18px">Save ${tapState.type === 'out' ? 'stock out' : 'stock in'}</button></form>
      </div></section></div></div>`;
  }
  K.actions.tapType = (el) => { tapState.type = el.dataset.v; K.render(); };
  K.actions.tapQty = (el) => { tapState.qty = Number(el.dataset.v); K.render(); };
  K.forms.tapStock = async (fd) => {
    const r = await K.api('POST', '/api/stock', { product_id: Number(fd.product_id), type: tapState.type, quantity: fd.quantity, reason: fd.reason, source: 'qr' });
    K.state.tapResult = { ...r, type: tapState.type, qty: Number(fd.quantity), id: Number(fd.product_id) };
    tapState.qty = null;
    await K.load();
    location.hash = '#/tap/done';
  };
  function doneScreen() {
    const r = K.state.tapResult;
    if (!r) { location.hash = '#/tap'; return ''; }
    const below = r.quantity <= r.reorder_level;
    return `<div class="public" style="padding-top:20px"><div class="tap">${tapHead(false)}
      <section class="card"><div class="result" role="status">
        <div class="eyebrow">Saved · ${r.type === 'out' ? 'Stock out' : 'Stock in'} ${K.n(r.qty)} ${esc(r.unit)}</div>
        <h1 style="font-size:20px;margin-top:8px">${esc(r.name)}</h1>
        <div class="tap-big">${K.n(r.quantity)} <span style="font-size:18px;font-weight:500" class="muted">${esc(r.unit)} left</span></div>
        ${below ? `<p class="mt-s"><span class="chip warn">Running low (order more at ${K.n(r.reorder_level)})</span></p><p class="small muted mt-s">The manager has been alerted on the dashboard.</p>` : '<p class="small muted mt-s">The dashboard has been updated.</p>'}
        <div class="stack mt" style="gap:10px"><a class="btn primary lg" href="#/tap/${r.id}">Record another for this item</a><a class="btn lg" href="#/tap">Back to items</a></div>
      </div></section></div></div>`;
  }
  function peopleScreen() {
    const u = K.state.user;
    const emps = K.state.data.employees.filter((e) => e.active && (!u.branch_id || e.branch_id === u.branch_id));
    return `<div class="public" style="padding-top:20px"><div class="tap">${tapHead(true)}
      <h1 style="font-size:20px" class="mb">Staff check-in</h1>
      <section class="card"><ul class="tap-list">${emps.map((e) => {
        const r = K.idx.att[e.id];
        const btn = !r ? `<button class="btn" data-act="tapCheck" data-id="${e.id}" data-kind="checkin">Check in</button>`
          : r.check_in && !r.check_out ? `<button class="btn" data-act="tapCheck" data-id="${e.id}" data-kind="checkout">Check out</button>`
            : K.chip(r.status === 'absent' ? 'Absent' : r.status === 'leave' ? 'On leave' : 'Done', '');
        return `<li><div class="row" style="padding:12px 16px;border-bottom:1px solid var(--line)"><span><strong>${esc(e.name)}</strong><span class="small muted" style="display:block">Shift ${e.shift}${r && r.check_in ? ' · in ' + K.time(r.check_in) : ''}${r && r.check_out ? ' · out ' + K.time(r.check_out) : ''}</span></span><span class="spacer"></span>${btn}</div></li>`;
      }).join('')}</ul></section></div></div>`;
  }
  K.actions.tapCheck = async (el) => {
    try {
      const r = await K.api('POST', `/api/attendance/${el.dataset.kind}`, { employee_id: Number(el.dataset.id) });
      K.toast(el.dataset.kind === 'checkin' ? (r.status === 'late' ? 'Checked in (late).' : 'Checked in.') : 'Checked out.', 'ok');
      await K.load(); K.render();
    } catch (e) { K.toast(e.message, 'bad'); }
  };

  /* ---------------- supplier status page (no login) ---------------- */
  const SUP_STAGES = ['Placed', 'Processing', 'Dispatched', 'In Transit'];
  K.views.supplier = {
    public: true,
    async show(p) {
      const app = document.getElementById('app');
      app.innerHTML = '<div class="public"><p class="muted">Loading...</p></div>';
      let d;
      try { d = await K.api('GET', '/api/supplier/' + encodeURIComponent(p[1] || ''), undefined, { public: true }); }
      catch (e) { app.innerHTML = `<div class="public"><div class="card card-pad login-card"><h1 style="font-size:20px">Link not valid</h1><p class="muted mt-s">${esc(e.message)}</p></div></div>`; return; }
      K.state.sup = { token: p[1], d };
      app.innerHTML = supplierHtml(d);
    },
  };
  function supplierHtml(d) {
    const now = new Date();
    return `<div class="public" style="padding-top:24px"><div class="tap">
      <div class="tap-head"><div><div class="eyebrow">Order status for</div><h1 style="font-size:20px">${esc(d.supplier.name)}</h1></div><span class="badge-sample">SAMPLE</span></div>
      <p class="small muted mb">Orders from ${esc(d.business)}. Update the stage and expected date so the store can plan. Delivery is confirmed by the store when goods arrive.</p>
      ${d.orders.length ? d.orders.map((o) => {
        const late = o.status !== 'Delivered' && K.date(o.expected_delivery) < now;
        const idx = SUP_STAGES.indexOf(o.status);
        return `<section class="card mb"><div class="card-body">
          <div class="row"><strong>${esc(o.order_no)}</strong><span class="spacer"></span>${o.status === 'Delivered' ? K.chip('Delivered', 'ok') : late ? K.chip('Late', 'bad') : K.chip(o.status, 'outline')}</div>
          <p class="mt-s">${K.qty(o.quantity, o.unit)} ${esc(o.product)} <span class="muted small">(${esc(o.sku)})</span></p>
          <p class="small muted">Deliver to ${esc(o.branch)} · expected ${K.when(o.expected_delivery)}</p>
          <div class="row mt-s">${K.steps(o.status, late)}<span class="tiny muted">${esc(o.status)}</span></div>
          ${o.status === 'Delivered' ? '' : `<form data-form="supUpdate" class="stack mt" style="gap:12px"><input type="hidden" name="order_id" value="${o.id}">
            ${K.field('Stage', `<select name="status" style="height:46px">${K.opts(SUP_STAGES.slice(Math.max(idx, 0)).map((s) => [s, s === o.status ? s + ' (current)' : s]), SUP_STAGES[Math.min(idx + 1, 3)] || o.status)}</select>`)}
            ${K.field('Expected delivery', `<input type="datetime-local" name="expected_delivery" value="${K.inputDT(K.date(o.expected_delivery))}" style="height:46px">`)}
            ${K.field('Note for the store', '<input type="text" name="note" placeholder="e.g. Vehicle TN-37 left at 3 PM" style="height:46px">')}
            <button class="btn primary lg" type="submit">Send update</button></form>`}</div></section>`;
      }).join('') : K.empty('No open orders')}
      <p class="tiny muted" style="text-align:center">Powered by Kaalam · this link is private to your company</p></div></div>`;
  }
  K.forms.supUpdate = async (fd) => {
    const s = K.state.sup;
    const o = s.d.orders.find((x) => String(x.id) === fd.order_id);
    const body = { status: fd.status, note: fd.note || null };
    if (fd.expected_delivery && fd.expected_delivery !== K.inputDT(K.date(o.expected_delivery))) body.expected_delivery = fd.expected_delivery;
    await K.api('POST', `/api/supplier/${encodeURIComponent(s.token)}/orders/${fd.order_id}`, body, { public: true });
    K.toast('Update sent. Thank you.', 'ok');
    K.views.supplier.show(['supplier', s.token]);
  };
})();

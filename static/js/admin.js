'use strict';
/* Reports (managers) and Settings. */
(() => {
  const esc = K.esc;
  const TYPE_NAMES = { low_stock: 'Low stock', no_movement: 'No movement', unusual_movement: 'Unusual movement', delayed_order: 'Late order', overdue_followup: 'Overdue follow-up', missing_attendance: 'Missing attendance' };

  /* ---------------- reports ---------------- */
  K.views.reports = {
    mgr: true,
    title: () => 'Reports',
    async reload() {
      const P = 'rep';
      const q = new URLSearchParams();
      ['from', 'to', 'category', 'department'].forEach((k) => { const v = K.F(P, k, ''); if (v) q.set(k, v); });
      if (K.state.branch) q.set('branch', K.state.branch);
      K.state.rep = await K.api('GET', '/api/reports?' + q.toString());
    },
    render() {
      const r = K.state.rep, s = r.summary, P = 'rep';
      const exportQ = `token=${encodeURIComponent(K.state.token)}&from=${r.from}&to=${r.to}${K.state.branch ? '&branch=' + K.state.branch : ''}`;
      const m = (label, v, sub) => `<div class="metric"><div class="s">${esc(label)}</div><div class="v">${v}</div>${sub ? `<div class="s">${esc(sub)}</div>` : ''}</div>`;
      const pipeOrder = ['lead', 'enquiry', 'follow_up', 'won', 'lost'];
      const acc = r.forecast_accuracy;
      return `<div class="page-head no-print"><div><h2>${K.day(r.from)} to ${K.day(r.to)}</h2><p>Generated from live records at ${K.when(r.generated_at)}. No manual report needed.</p></div>
        <div class="btn-row"><button class="btn primary" data-act="print">Print / save PDF</button></div></div>
        <div class="filters no-print">
          <label class="field"><span>From</span><input type="date" value="${r.from}" data-change="filter" data-page="${P}" data-key="from" data-reload="1"></label>
          <label class="field"><span>To</span><input type="date" value="${r.to}" data-change="filter" data-page="${P}" data-key="to" data-reload="1"></label>
          <label class="field"><span>Category</span><select data-change="filter" data-page="${P}" data-key="category" data-reload="1">${K.opts(r.categories, K.F(P, 'category', ''), 'All categories')}</select></label>
          <label class="field"><span>Department</span><select data-change="filter" data-page="${P}" data-key="department" data-reload="1">${K.opts(r.departments, K.F(P, 'department', ''), 'All departments')}</select></label>
        </div>
        <div class="print-only" hidden><h1>${esc(K.state.data.business.name)} · Operations report</h1><p>${K.day(r.from)} to ${K.day(r.to)} · SAMPLE DATA</p></div>
        <div class="metrics">${m('Stock value now', K.money(s.stock_value), 'before GST')}${m('Items running low', s.items_below_reorder)}${m('Average attendance', K.pct(s.avg_attendance))}
          ${m('Open orders', s.open_orders, s.late_orders ? `${s.late_orders} late now` : 'none late')}${m('Supplier on-time', K.pct(s.supplier_on_time), 'delivered orders')}
          ${m('Stock count accuracy', K.pct(s.count_accuracy), 'shift counts that matched')}${m('Forecast accuracy', K.pct(s.forecast_accuracy), 'yesterday, estimate vs actual')}</div>
        <div class="grid g2 mt">
          <section class="card"><div class="card-head"><h2>Stock movement by value</h2><span class="small muted">₹ per day</span></div><div class="card-body">${K.charts.bars(r.movement, [{ key: 'in', label: 'Stock in', color: '#2E7D5B' }, { key: 'out', label: 'Stock out', color: '#39414D' }], { fmt: (v) => (v >= 1000 ? '₹' + K.n(v / 1000, 0) + 'k' : '₹' + K.n(v, 0)), label: 'Stock in and out value per day', w: 480, h: 240 })}</div></section>
          <section class="card"><div class="card-head"><h2>Most used items</h2><span class="small muted">by value</span></div><div class="card-body">${r.top_items.length ? K.charts.hbars(r.top_items.slice(0, 6).map((t) => ({ label: `${t.name} · ${K.branchName(t.branch_id)}`, value: t.v, text: `${K.money(t.v)} · ${K.qty(t.q, t.unit)}` }))) : K.empty('No stock out in this period')}</div></section>
          <section class="card"><div class="card-head"><h2>Attendance rate</h2><span class="small muted">present or late</span></div><div class="card-body">${K.charts.rate(r.attendance, 'rate', { label: 'Attendance rate per day', w: 480, h: 220 })}</div></section>
          <section class="card"><div class="card-head"><h2>Customer pipeline</h2></div><div class="card-body">${K.charts.hbars(pipeOrder.map((k) => ({ label: K.statusLabel(k), value: r.pipeline[k] || 0, cls: k === 'won' ? 'ok' : '' })))}</div></section>
        </div>
        <div class="grid g2 mt">
          <section class="card"><div class="card-head"><h2>Supplier performance</h2></div><div class="table-wrap"><table class="t"><thead><tr><th>Supplier</th><th class="num">Delivered</th><th class="num">On time</th><th class="num">Avg delay when late</th></tr></thead><tbody>
            ${r.suppliers.map((x) => `<tr><td>${esc(x.supplier)}</td><td class="num">${x.delivered}</td><td class="num">${K.pct(x.on_time)}</td><td class="num">${x.avg_delay_h ? K.n(x.avg_delay_h, 1) + ' h' : '-'}</td></tr>`).join('')}</tbody></table></div></section>
          <section class="card"><div class="card-head"><h2>Orders by stage</h2></div><div class="table-wrap"><table class="t"><thead><tr><th>Stage</th><th class="num">Purchase</th><th class="num">Sales</th></tr></thead><tbody>
            ${Object.entries(r.stages).map(([k, v]) => `<tr><td>${esc(k)}</td><td class="num">${v.purchase}</td><td class="num">${v.sales}</td></tr>`).join('')}</tbody></table></div></section>
          <section class="card"><div class="card-head"><h2>Time to fix alerts</h2><span class="small muted">closed in this period</span></div><div class="table-wrap"><table class="t"><thead><tr><th>Alert type</th><th class="num">Closed</th><th class="num">Average time open</th></tr></thead><tbody>
            ${r.time_to_fix.length ? r.time_to_fix.map((x) => `<tr><td>${esc(TYPE_NAMES[x.type] || x.type)}</td><td class="num">${x.count}</td><td class="num">${K.dur(x.avg_hours * 36e5)}</td></tr>`).join('') : '<tr><td colspan="3">' + K.empty('No alerts closed') + '</td></tr>'}</tbody></table></div></section>
          <section class="card"><div class="card-head"><h2>Forecast check · ${K.day(acc.date)}</h2><span class="small muted">estimate made the day before vs what was used</span></div><div class="table-wrap"><table class="t"><thead><tr><th>Item</th><th class="num">Estimated</th><th class="num">Actual</th><th class="num">Accuracy</th></tr></thead><tbody>
            ${acc.items.slice(0, 10).map((x) => `<tr><td>${esc(x.name)}<span class="sub">${esc(K.branchName(x.branch_id))}</span></td><td class="num">${K.qty(x.forecast, x.unit)}</td><td class="num">${K.qty(x.actual, x.unit)}</td><td class="num">${K.pct(x.accuracy)}</td></tr>`).join('')}</tbody></table></div></section>
        </div>
        <section class="card mt no-print"><div class="card-head"><h2>Download data (CSV, opens in Excel)</h2></div><div class="card-body btn-row">
          ${[['inventory', 'Stock list'], ['transactions', 'Stock movements'], ['orders', 'Orders'], ['customers', 'Customers'], ['attendance', 'Attendance'], ['alerts', 'Alerts']].map(([k, l]) => `<a class="btn" href="/api/export/${k}.csv?${exportQ}">${l}</a>`).join('')}</div></section>`;
    },
  };

  /* ---------------- settings ---------------- */
  const PERMS = [
    ['See dashboards and records', 1], ['Stock in / out, QR updates', 1], ['Customer notes and follow-ups', 1], ['Check-in / check-out', 1],
    ['Update order stage', 1], ['Shift count check, close shift', 1], ['Adjust stock, add or edit items', 2], ['Add customers, change status', 2],
    ['Create orders (from suppliers, for customers)', 2], ['Correct attendance (saved in audit trail)', 2], ['Handle and close alerts', 2], ['Reports, export, costs', 2],
    ['Event calendar, CSV import', 2], ['Business profile, modules', 3], ['API key and webhook', 3], ['Reset sample data, simulated activity', 3],
  ];

  K.views.settings = {
    title: () => 'Settings',
    render() {
      const d = K.state.data, u = K.state.user, b = d.business;
      const net = K.state.net;
      const sec = (title, body, sub) => `<section class="card mt"><div class="card-head"><h2>${title}</h2>${sub ? `<span class="small muted">${sub}</span>` : ''}</div><div class="card-body">${body}</div></section>`;
      const mods = [['inventory', 'Inventory'], ['customers', 'Customers'], ['employees', 'Employees'], ['supply_chain', 'Supply Chain']];
      const out = [];
      out.push(sec('Your account', `<p><strong>${esc(u.display_name)}</strong> · ${K.roleName(u.role)}${u.branch_id ? ' · ' + esc(K.branchName(u.branch_id)) : ' · All branches'}</p>`));
      if (net) {
        const tapUrl = `${net.base_url}/#/tap`;
        out.push(sec('Open on a phone', `<div class="row wrap" style="align-items:flex-start;gap:20px">${net.qr ? `<img src="/api/qr?data=${encodeURIComponent(tapUrl)}" alt="QR code to open Kaalam on a phone" width="132" height="132" style="image-rendering:pixelated;border:1px solid var(--line);border-radius:6px;background:#fff;padding:10px">` : ''}
          <div><p>Connect the phone to the same Wi-Fi or hotspot as this laptop, then scan or type:</p><p class="mt-s"><code style="font-size:16px">${esc(tapUrl)}</code></p><p class="small muted mt-s">The phone screen is made for quick stock updates and check-ins.</p></div></div>`));
      }
      if (K.isAdmin()) {
        out.push(sec('Business profile', `<form data-form="business"><div class="form-grid">
          ${K.field('Business name', `<input type="text" name="name" required value="${esc(b.name)}">`)}${K.field('Industry type', `<input type="text" name="industry" required value="${esc(b.industry)}">`)}
          ${K.field('Location', `<input type="text" name="location" required value="${esc(b.location)}">`)}
          <div class="full"><span class="label">Modules turned on</span><div class="row wrap" style="gap:18px;margin-top:6px">${mods.map(([k, l]) => `<label class="check"><input type="checkbox" name="mod_${k}" ${d.modules.includes(k) ? 'checked' : ''}> ${l}</label>`).join('')}</div></div></div>
          <div class="form-actions"><button class="btn primary" type="submit">Save</button></div></form>`));
      } else {
        out.push(sec('Business profile', `<p>${esc(b.name)} · ${esc(b.industry)} · ${esc(b.location)}</p><p class="small muted mt-s">Branches: ${d.branches.map((x) => esc(x.name)).join(', ')}</p>`));
      }
      out.push(sec('Users and roles', `<div class="table-wrap"><table class="t"><thead><tr><th>Name</th><th>Username</th><th>Role</th><th>Branch</th></tr></thead><tbody>
        ${d.users.map((x) => `<tr><td>${esc(x.display_name)}</td><td>${esc(x.username)}</td><td>${K.roleName(x.role)}</td><td>${x.branch_id ? esc(K.branchName(x.branch_id)) : 'All'}</td></tr>`).join('')}</tbody></table></div>
        <h3 class="mt">What each role can do</h3><div class="table-wrap mt-s"><table class="t"><thead><tr><th>Action</th><th>Staff</th><th>Manager</th><th>Admin</th></tr></thead><tbody>
        ${PERMS.map(([l, r]) => `<tr><td>${esc(l)}</td>${[1, 2, 3].map((x) => `<td>${x >= r ? '<span class="chip ok">Yes</span>' : '<span class="muted">No</span>'}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
        <p class="small muted mt-s">Every action is checked on the server, not only hidden in the screen. Staff do not see costs or supplier links.</p>`));
      if (K.isMgr()) {
        const today = K.isoDay(new Date());
        out.push(sec('Event calendar', `<p class="small mb">Tell the estimate about days that will be busier or quieter than normal: festivals, local holidays, a big pre-order season.</p>
          ${d.calendar.length ? `<ul class="list" style="margin:0 -20px 12px">${d.calendar.map((c) => `<li class="row"><span class="strong">${K.day(c.date)}</span><span>${esc(c.name)}</span>${K.chip('Demand x' + c.multiplier, c.multiplier > 1 ? 'warn' : c.multiplier < 1 ? 'info' : '')}<span class="spacer"></span>${c.date >= today ? `<button class="btn sm ghost" data-act="calDel" data-id="${c.id}">Remove</button>` : '<span class="tiny muted">Past</span>'}</li>`).join('')}</ul>` : ''}
          <form data-form="calendar" class="form-grid" style="grid-template-columns:1fr 2fr 1fr auto;align-items:end">
            ${K.field('Date', `<input type="date" name="date" required min="${today}">`)}${K.field('Event', '<input type="text" name="name" required placeholder="e.g. Pongal holiday">')}
            ${K.field('Demand', `<select name="multiplier">${K.opts([[0.5, 'Half (0.5x)'], [0.8, 'Quieter (0.8x)'], [1.2, 'Busier (1.2x)'], [1.5, 'Much busier (1.5x)'], [2, 'Double (2x)']], 1.2)}</select>`)}
            <button class="btn" type="submit">Add</button></form>`));
        out.push(sec('Import from Tally, Excel or billing software', `<p class="small mb">Upload a CSV export of your item list. Existing items are updated, new ones added.</p><button class="btn" data-act="importDlg">Import items from CSV</button> <a class="btn ghost" href="/templates/items-template.csv" download>Download template</a>`));
      }
      if (K.isAdmin()) {
        const st = d.settings || {};
        out.push(sec('Connect other software (API)', `<p class="small">Billing, POS or a Tally add-on can send stock movements here. Each call updates the dashboard and alerts live.</p>
          <div class="row mt-s"><input type="text" readonly value="${esc(st.api_key || '')}" aria-label="API key" onclick="this.select()"><button class="btn sm" data-act="newKey">New key</button></div>
          <pre class="small" style="background:var(--surface-2);border:1px solid var(--line);border-radius:6px;padding:12px;overflow:auto;margin-top:10px">curl -X POST ${esc((net ? net.base_url : location.origin))}/api/v1/stock \\
  -H "X-API-Key: ${esc(st.api_key || '')}" -H "Content-Type: application/json" \\
  -d '{"sku":"BRG-6203","branch_id":1,"type":"out","quantity":5,"system":"Billing"}'</pre>
          <form data-form="webhook" class="mt">${K.field('Webhook URL', `<input type="url" name="webhook_url" placeholder="https://your-system.example/alerts" value="${esc(st.webhook_url || '')}">`, 'we send each new alert here as JSON')}
          <div class="form-actions"><button class="btn" type="submit">Save webhook</button></div></form>`));
        out.push(sec('Demo controls', `<label class="check"><input type="checkbox" data-change="simToggle" ${b.simulate ? 'checked' : ''}> Simulated activity: add small random stock-outs every minute (labelled "Simulated" everywhere)</label>
          <div class="mt"><button class="btn danger" data-act="resetDemo">Reset sample data</button> <span class="small muted">Rebuilds 14 days of sample history ending now. Use just before the demo.</span></div>`, 'Sample data only'));
      }
      return out.join('').replace(/^<section class="card mt">/, '<section class="card">');
    },
  };
  K.forms.business = async (fd) => {
    const modules = ['inventory', 'customers', 'employees', 'supply_chain'].filter((k) => fd['mod_' + k]);
    await K.api('PUT', '/api/business', { name: fd.name, industry: fd.industry, location: fd.location, modules });
    K.toast('Business profile saved.', 'ok'); await K.refresh();
  };
  K.forms.calendar = async (fd, form) => { await K.api('POST', '/api/calendar', fd); form.reset(); K.toast('Event added. Estimates now include it.', 'ok'); await K.refresh(); };
  K.actions.calDel = async (el) => { try { await K.api('DELETE', '/api/calendar/' + el.dataset.id); K.toast('Event removed.', 'ok'); await K.refresh(); } catch (e) { K.toast(e.message, 'bad'); } };
  K.forms.webhook = async (fd) => { await K.api('PUT', '/api/admin/settings', { webhook_url: fd.webhook_url }); K.toast('Webhook saved.', 'ok'); await K.refresh(); };
  K.actions.newKey = async () => { try { await K.api('POST', '/api/admin/apikey', {}); K.toast('New API key created. The old key no longer works.', 'ok'); await K.refresh(); } catch (e) { K.toast(e.message, 'bad'); } };
  K.actions.simToggle = async (el) => {
    try { await K.api('PUT', '/api/admin/settings', { simulate: el.checked }); K.toast(el.checked ? 'Simulated activity on.' : 'Simulated activity off.', 'ok'); await K.refresh(); } catch (e) { K.toast(e.message, 'bad'); }
  };
  K.actions.resetDemo = () => {
    K.modal('Reset sample data?', `<p>All current records are replaced with fresh sample data: 14 days of history ending now, the same demo story, and the same demo accounts.</p><p class="small muted mt-s">Changes made since the last reset will be lost.</p>
      <div class="form-actions"><button class="btn" data-act="closeModal">Cancel</button><button class="btn primary" data-act="resetConfirm">Reset sample data</button></div>`);
  };
  K.actions.resetConfirm = async (el) => {
    el.disabled = true; el.textContent = 'Resetting...';
    try {
      const r = await K.api('POST', '/api/admin/reset', {});
      K.setSession(r.token, r.user);
      K.state.data = null; K.state.timeMin = 0; K.state.f = {};
      if (K.es) { K.es.close(); K.es = null; }
      K.closeModal(); K.toast('Sample data reset.', 'ok');
      K.go('#/overview');
    } catch (e) { K.toast(e.message, 'bad'); el.disabled = false; el.textContent = 'Reset sample data'; }
  };
})();

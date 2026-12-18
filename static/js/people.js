'use strict';
/* Customers (CRM) and Employees (attendance, shift count check). */
(() => {
  const esc = K.esc;
  const STATUSES = ['lead', 'enquiry', 'follow_up', 'won', 'lost'];
  const statusChip = (s) => K.chip(K.statusLabel(s), { won: 'ok', lost: '', follow_up: 'info', enquiry: 'info', lead: 'outline' }[s]);
  const KINDS = [['call', 'Phone call'], ['visit', 'Visit'], ['whatsapp', 'WhatsApp'], ['email', 'Email'], ['meeting', 'Meeting'], ['walk-in', 'Walk-in']];

  const custInfo = (c) => {
    const ints = K.state.data.interactions.filter((i) => i.customer_id === c.id);
    const open = ints.filter((i) => i.status === 'open').sort((a, b) => a.follow_up_date.localeCompare(b.follow_up_date))[0];
    return { ints, open, last: ints[0] };
  };
  const dueChip = (open) => {
    if (!open) return '<span class="muted">None</span>';
    const overdue = K.date(open.follow_up_date) < new Date();
    return `${K.when(open.follow_up_date)} ${overdue ? K.chip('Overdue', 'warn') : ''}`;
  };

  /* ---------------- customers list ---------------- */
  K.views.customers = {
    title: () => 'Customers',
    render() {
      const P = 'crm';
      const q = (K.F(P, 'q', '') || '').toLowerCase(), st = K.F(P, 'st', ''), only = K.F(P, 'due', '');
      const all = K.state.data.customers.filter(K.inBranch);
      const counts = Object.fromEntries(STATUSES.map((s) => [s, all.filter((c) => c.status === s).length]));
      const rows = all.map((c) => ({ c, ...custInfo(c) }))
        .filter(({ c, open }) => (!q || (c.name + ' ' + (c.contact_person || '') + ' ' + (c.city || '') + ' ' + (c.phone || '')).toLowerCase().includes(q))
          && (!st || c.status === st) && (!only || (open && K.date(open.follow_up_date) < new Date(Date.now() + 864e5))))
        .sort((a, b) => (a.open ? a.open.follow_up_date : '9') .localeCompare(b.open ? b.open.follow_up_date : '9') || a.c.name.localeCompare(b.c.name));
      const overdue = all.filter((c) => { const o = custInfo(c).open; return o && K.date(o.follow_up_date) < new Date(); }).length;
      return `<div class="page-head"><div><h2>${all.length} customers</h2><p>${overdue ? `${overdue} follow-ups overdue` : 'No follow-ups overdue'}</p></div>
        <div class="btn-row">${K.isMgr() ? '<button class="btn primary" data-act="customerDlg">Add customer</button>' : ''}
        ${K.isMgr() ? `<a class="btn" href="/api/export/customers.csv?token=${encodeURIComponent(K.state.token)}${K.state.branch ? '&branch=' + K.state.branch : ''}">Export CSV</a>` : ''}</div></div>
        <div class="metrics mb">${STATUSES.map((s) => `<button class="metric kpi" style="box-shadow:none${st === s ? ';border-color:var(--ink)' : ''}" data-act="crmStatus" data-v="${st === s ? '' : s}" aria-pressed="${st === s}"><div class="s">${K.statusLabel(s)}</div><div class="v">${counts[s]}</div></button>`).join('')}</div>
        <div class="filters">
          <label class="field grow"><span>Search</span><input id="crmSearch" type="search" placeholder="Name, contact, city or phone" value="${esc(K.F(P, 'q', ''))}" data-input="filter" data-page="${P}" data-key="q"></label>
          <label class="field"><span>Status</span><select data-change="filter" data-page="${P}" data-key="st">${K.opts(STATUSES.map((s) => [s, K.statusLabel(s)]), st, 'All')}</select></label>
          <label class="check" style="padding-bottom:8px"><input type="checkbox" data-change="filter" data-page="${P}" data-key="due" ${only ? 'checked' : ''}> Follow-ups due by tomorrow</label>
        </div>
        <section class="card"><div class="table-wrap"><table class="t"><thead><tr><th>Customer</th><th>Status</th><th>Next follow-up</th><th class="hide-m">Last note</th><th class="hide-m">Owner</th><th class="actions"><span class="sr-only">Actions</span></th></tr></thead>
        <tbody>${rows.map(({ c, open, last }) => `<tr class="click" data-href="#/customer/${c.id}"><td><a href="#/customer/${c.id}">${esc(c.name)}</a><span class="sub">${esc([c.contact_person, c.city].filter(Boolean).join(' · '))}</span></td>
          <td>${statusChip(c.status)}</td><td class="small">${dueChip(open)}</td>
          <td class="small hide-m">${last ? `${esc(last.note.slice(0, 70))}${last.note.length > 70 ? '...' : ''}<span class="sub">${K.when(last.created_at)}</span>` : '<span class="muted">No notes yet</span>'}</td>
          <td class="small hide-m">${esc(K.userName(c.owner_user_id))}</td>
          <td class="actions"><button class="btn sm" data-act="noteDlg" data-id="${c.id}">Add note</button></td></tr>`).join('')}</tbody></table>
        ${rows.length ? '' : K.empty('No customers match', 'Try a different search or filter.')}</div></section>`;
    },
  };
  K.actions.crmStatus = (el) => { K.state.f.crm = K.state.f.crm || {}; K.state.f.crm.st = el.dataset.v; K.render(); };

  /* ---------------- customer page ---------------- */
  K.views.customer = {
    title: (p) => { const c = K.idx.customers[Number(p[1])]; return c ? c.name : 'Customer'; },
    render(p) {
      const c = K.idx.customers[Number(p[1])];
      if (!c) return K.empty('Customer not found');
      const { ints } = custInfo(c);
      const orders = K.state.data.orders.filter((o) => o.customer_id === c.id);
      const phone = (c.phone || '').replace(/[^0-9]/g, '');
      const wa = phone ? `https://wa.me/${phone.length === 10 ? '91' + phone : phone}` : null;
      const minDT = K.inputDT(new Date());
      return `<div class="page-head"><div><div class="row wrap">${statusChip(c.status)}<span class="small muted">${esc([c.contact_person, c.city].filter(Boolean).join(' · '))}</span></div></div>
        <div class="btn-row">${c.phone ? `<a class="btn" href="tel:${esc(c.phone)}">Call ${esc(c.phone)}</a>` : ''}${wa ? `<a class="btn" href="${wa}" target="_blank" rel="noopener">WhatsApp</a>` : ''}${c.email ? `<a class="btn" href="mailto:${esc(c.email)}">Email</a>` : ''}
        ${K.isMgr() ? `<button class="btn" data-act="customerDlg" data-id="${c.id}">Edit</button>` : ''}${K.isMgr() && K.mod('supply_chain') ? `<button class="btn" data-act="newOrder" data-type="sales" data-customer="${c.id}">New customer order</button>` : ''}</div></div>
        <div class="grid g-7-5">
          <div class="stack">
            <section class="card"><div class="card-head"><h2>Add a note</h2></div><div class="card-body">
              <form data-form="note"><input type="hidden" name="customer_id" value="${c.id}">
                <div class="form-grid">${K.field('How', `<select name="kind">${K.opts(KINDS)}</select>`)}
                ${K.field('Next follow-up', `<input type="datetime-local" name="follow_up_date" min="${minDT}">`, 'optional')}
                <div class="full">${K.field('Note', '<textarea id="noteText" name="note" required placeholder="What was discussed, what they need, next step"></textarea>')}</div></div>
                <p class="tiny muted mt-s">Saving a note closes any earlier pending follow-up for this customer.</p>
                <div class="form-actions" style="margin-top:10px"><button class="btn primary" type="submit">Save note</button></div></form></div></section>
            <section class="card"><div class="card-head"><h2>History</h2><span class="muted small">${ints.length} notes</span></div>
              ${ints.length ? `<ul class="list">${ints.map((i) => `<li><div class="row wrap"><span class="chip outline">${esc((KINDS.find((k) => k[0] === i.kind) || [0, i.kind])[1])}</span><span class="small muted">${K.when(i.created_at)} · ${esc(i.by_name || '')}</span><span class="spacer"></span>
                ${i.status === 'open' ? `${K.date(i.follow_up_date) < new Date() ? K.chip('Overdue', 'warn') : K.chip('Follow-up ' + K.when(i.follow_up_date), 'info')}` : i.status === 'done' && i.follow_up_date ? K.chip('Follow-up done', 'ok') : ''}</div>
                <p style="margin-top:6px">${esc(i.note)}</p>
                ${i.status === 'open' ? `<div class="btn-row mt-s"><button class="btn sm" data-act="followDone" data-id="${i.id}">Mark follow-up done</button><button class="btn sm" data-act="followMove" data-id="${i.id}">Change date</button></div>` : ''}</li>`).join('')}</ul>` : K.empty('No notes yet', 'Add the first note above.')}</section>
          </div>
          <div class="stack">
            <section class="card"><div class="card-head"><h2>Details</h2></div><div class="card-body small">
              <dl style="display:grid;grid-template-columns:auto 1fr;gap:8px 14px;margin:0">
                <dt class="muted">Contact</dt><dd style="margin:0">${esc(c.contact_person || '-')}</dd><dt class="muted">Phone</dt><dd style="margin:0">${esc(c.phone || '-')}</dd>
                <dt class="muted">Email</dt><dd style="margin:0">${esc(c.email || '-')}</dd><dt class="muted">City</dt><dd style="margin:0">${esc(c.city || '-')}</dd>
                <dt class="muted">Branch</dt><dd style="margin:0">${esc(K.branchName(c.branch_id))}</dd><dt class="muted">Owner</dt><dd style="margin:0">${esc(K.userName(c.owner_user_id))}</dd>
                <dt class="muted">Added</dt><dd style="margin:0">${K.when(c.created_at)}</dd></dl>
              ${K.isMgr() ? `<label class="field mt"><span>Status</span><select data-change="custStatus" data-id="${c.id}">${K.opts(STATUSES.map((s) => [s, K.statusLabel(s)]), c.status)}</select></label>` : ''}</div></section>
            <section class="card"><div class="card-head"><h2>Orders</h2></div>${orders.length ? `<ul class="list">${orders.map((o) => `<li><div class="row"><a class="strong" href="#/supply/${o.id}">${esc(o.order_no)}</a><span class="spacer"></span>${K.chip(o.status, o.status === 'Delivered' ? 'ok' : '')}</div><div class="small muted">${K.qty(o.quantity, o.unit)} ${esc(o.product)} · due ${K.when(o.expected_delivery)}</div></li>`).join('')}</ul>` : K.empty('No orders yet')}</section>
          </div></div>`;
    },
  };
  K.forms.note = async (fd, form) => {
    await K.api('POST', `/api/customers/${fd.customer_id}/interactions`, { kind: fd.kind, note: fd.note, follow_up_date: fd.follow_up_date || null });
    form.reset(); K.toast('Note saved.', 'ok'); await K.refresh();
  };
  K.actions.noteDlg = (el) => {
    const c = K.idx.customers[Number(el.dataset.id)];
    K.modal('Add note · ' + c.name, `<form data-form="noteDlg"><input type="hidden" name="customer_id" value="${c.id}">
      <div class="form-grid">${K.field('How', `<select name="kind">${K.opts(KINDS)}</select>`)}${K.field('Next follow-up', `<input type="datetime-local" name="follow_up_date" min="${K.inputDT(new Date())}">`, 'optional')}
      <div class="full">${K.field('Note', '<textarea name="note" required autofocus></textarea>')}</div></div>
      <div class="form-actions"><button type="button" class="btn" data-act="closeModal">Cancel</button><button class="btn primary" type="submit">Save note</button></div></form>`);
  };
  K.forms.noteDlg = async (fd) => { await K.forms.note(fd, { reset() {} }); K.closeModal(); };
  K.actions.followDone = async (el) => {
    try { await K.api('POST', `/api/interactions/${el.dataset.id}/done`, {}); K.toast('Follow-up marked done.', 'ok'); await K.refresh(); } catch (e) { K.toast(e.message, 'bad'); }
  };
  K.actions.followMove = (el) => {
    const d = new Date(Date.now() + 864e5); d.setHours(11, 0, 0, 0);
    K.modal('Change follow-up date', `<form data-form="followMove"><input type="hidden" name="id" value="${esc(el.dataset.id)}">
      ${K.field('New date and time', `<input type="datetime-local" name="follow_up_date" required min="${K.inputDT(new Date())}" value="${K.inputDT(d)}">`)}
      <div class="form-actions"><button type="button" class="btn" data-act="closeModal">Cancel</button><button class="btn primary" type="submit">Save</button></div></form>`);
  };
  K.forms.followMove = async (fd) => { await K.api('POST', `/api/interactions/${fd.id}/reschedule`, { follow_up_date: fd.follow_up_date }); K.closeModal(); K.toast('Follow-up moved.', 'ok'); await K.refresh(); };
  K.actions.custStatus = async (el) => {
    try { await K.api('PUT', '/api/customers/' + el.dataset.id, { status: el.value }); K.toast('Status updated.', 'ok'); await K.refresh(); } catch (e) { K.toast(e.message, 'bad'); }
  };
  K.actions.customerDlg = (el) => {
    const c = el.dataset.id ? K.idx.customers[Number(el.dataset.id)] : null;
    K.modal(c ? 'Edit customer' : 'Add customer', `<form data-form="customer">${c ? `<input type="hidden" name="id" value="${c.id}">` : ''}
      <div class="form-grid">${K.field('Business / customer name', `<input type="text" name="name" required autofocus value="${esc(c ? c.name : '')}">`)}
      ${K.field('Contact person', `<input type="text" name="contact_person" value="${esc(c ? c.contact_person || '' : '')}">`)}
      ${K.field('Phone', `<input type="tel" name="phone" value="${esc(c ? c.phone || '' : '')}" placeholder="98xxxxxxxx">`)}
      ${K.field('Email', `<input type="email" name="email" value="${esc(c ? c.email || '' : '')}">`)}
      ${K.field('City', `<input type="text" name="city" value="${esc(c ? c.city || '' : '')}">`)}
      ${K.field('Status', `<select name="status">${K.opts(STATUSES.map((s) => [s, K.statusLabel(s)]), c ? c.status : 'lead')}</select>`)}
      ${c ? '' : K.field('Branch', `<select name="branch_id">${K.opts(K.state.data.branches.map((b) => [b.id, b.name]), K.state.branch || 1)}</select>`)}
      ${c ? '' : `<div class="full">${K.field('First note', '<textarea name="note" placeholder="What they need (optional)"></textarea>')}</div>`}</div>
      <div class="form-actions"><button type="button" class="btn" data-act="closeModal">Cancel</button><button class="btn primary" type="submit">${c ? 'Save' : 'Add customer'}</button></div></form>`, { wide: true });
  };
  K.forms.customer = async (fd) => {
    if (fd.id) { const id = fd.id; delete fd.id; await K.api('PUT', '/api/customers/' + id, fd); K.closeModal(); K.toast('Customer updated.', 'ok'); await K.refresh(); return; }
    if (!fd.note) delete fd.note;
    const r = await K.api('POST', '/api/customers', fd);
    K.closeModal(); K.toast('Customer added.', 'ok'); await K.load(); K.go('#/customer/' + r.id);
  };

  /* ---------------- employees ---------------- */
  const ATT = { present: ['Present', 'ok'], late: ['Late', 'warn'], absent: ['Absent', 'bad'], leave: ['On leave', ''] };
  K.views.employees = {
    title: () => 'Employees',
    async reload() {
      const [att, shift] = await Promise.all([
        K.api('GET', '/api/attendance'),
        K.api('GET', '/api/shift' + (K.state.branch ? '?branch=' + K.state.branch : (K.state.user.branch_id ? '?branch=' + K.state.user.branch_id : ''))),
      ]);
      K.state.att = att; K.state.shift = shift;
    },
    render() {
      const tab = K.F('emp', 'tab', 'today');
      const tabs = [['today', 'Today'], ['count', 'End-of-shift count'], ['history', 'Last 14 days'], ['staff', 'Staff list']];
      const body = tab === 'count' ? countTab() : tab === 'history' ? historyTab() : tab === 'staff' ? staffTab() : todayTab();
      return `<div class="page-head"><div class="seg" role="tablist">${tabs.map(([k, l]) => `<button role="tab" aria-selected="${tab === k}" aria-pressed="${tab === k}" data-act="empTab" data-v="${k}">${l}</button>`).join('')}</div>
        <div class="btn-row">${K.isMgr() ? '<button class="btn" data-act="employeeDlg">Add employee</button>' : ''}${K.isMgr() ? `<a class="btn" href="/api/export/attendance.csv?token=${encodeURIComponent(K.state.token)}${K.state.branch ? '&branch=' + K.state.branch : ''}">Export CSV</a>` : ''}</div></div>${body}`;
    },
  };
  K.actions.empTab = (el) => { K.state.f.emp = { tab: el.dataset.v }; K.render(); };

  function todayTab() {
    const rows = K.state.att.rows;
    const byEmp = Object.fromEntries(rows.map((r) => [r.employee_id, r]));
    const emps = K.state.data.employees.filter((e) => e.active && K.inBranch(e));
    const now = new Date();
    const shifts = K.state.data.shifts;
    const groups = ['A', 'B'].map((sh) => {
      const list = emps.filter((e) => e.shift === sh);
      const [s0, s1] = shifts[sh];
      const start = new Date(now); start.setHours(s0, 0, 0, 0);
      const started = now >= start;
      return `<section class="card mt"><div class="card-head"><h2>Shift ${sh} <span class="muted small" style="font-weight:400">${K.time(start)} to ${K.time(new Date(new Date(start).setHours(s1)))}</span></h2><span class="small muted">${list.filter((e) => byEmp[e.id] && byEmp[e.id].check_in).length} of ${list.length} checked in</span></div>
        <div class="table-wrap"><table class="t"><thead><tr><th>Employee</th><th class="hide-m">Department</th><th>Status</th><th>Check-in</th><th>Check-out</th><th class="actions"><span class="sr-only">Actions</span></th></tr></thead><tbody>
        ${list.map((e) => {
          const r = byEmp[e.id];
          let status = r ? K.chip(...ATT[r.status]) : started ? K.chip('Not checked in', 'warn') : K.chip('Starts ' + K.time(start), 'outline');
          let acts = '';
          if (!r) acts += `<button class="btn sm" data-act="checkIn" data-id="${e.id}">Check in</button>`;
          else if (r.check_in && !r.check_out) acts += `<button class="btn sm" data-act="checkOut" data-id="${e.id}">Check out</button>`;
          if (K.isMgr()) {
            if (r) acts += ` <button class="btn sm ghost" data-act="attCorrect" data-id="${r.id}">Fix time</button>`;
            else acts += ` <button class="btn sm ghost" data-act="attMark" data-id="${e.id}">Absent / leave</button>`;
          }
          return `<tr><td><strong>${esc(e.name)}</strong><span class="sub">${esc(e.emp_code)} · ${esc(e.role_title || '')}</span></td><td class="hide-m">${esc(e.department)}</td>
            <td>${status}</td><td class="num" style="text-align:left">${r && r.check_in ? K.time(r.check_in) : '-'}</td><td class="num" style="text-align:left">${r && r.check_out ? K.time(r.check_out) : '-'}</td><td class="actions">${acts}</td></tr>`;
        }).join('')}</tbody></table></div></section>`;
    }).join('');
    const audit = K.isMgr() && K.state.att.audit.length ? `<section class="card mt"><div class="card-head"><h2>Changes made today</h2><span class="small muted">Who changed what, and why</span></div>${auditList(K.state.att.audit)}</section>` : '';
    return `<p class="small muted">Late means more than 15 minutes after shift start. Missing check-ins raise an alert 30 minutes after shift start.</p>${groups}${audit}`;
  }
  const fmtVal = (j) => { try { const o = JSON.parse(j); return Object.entries(o).map(([k, v]) => `${k.replace('_', '-')}: ${v && String(v).length > 12 ? K.when(v) : (v == null ? 'none' : v)}`).join(', '); } catch (e) { return j; } };
  const auditList = (rows) => `<ul class="list">${rows.map((a) => `<li><div class="row wrap"><strong>${esc(a.employee)}</strong><span class="small muted">${esc(a.date)} · changed by ${esc(a.by_name || '')} ${K.when(a.timestamp)}</span></div>
    <div class="small mt-s">Before: ${esc(fmtVal(a.old_value))}<br>After: ${esc(fmtVal(a.new_value))}</div><div class="small">Reason: ${esc(a.reason)}</div></li>`).join('')}</ul>`;

  function countTab() {
    const s = K.state.shift;
    if (!s.shift) return `<section class="card card-pad">${esc(s.message)}</section>`;
    const done = s.items.filter((i) => i.counted != null).length;
    return `<section class="card"><div class="card-head"><h2>Shift ${s.shift} end-of-shift count · ${esc(K.branchName(s.branch_id))}</h2><span class="small muted">${done} of ${s.items.length} counted</span></div>
      <div class="card-body"><p class="small">Before closing the shift, count these ${s.items.length} items on the rack. The system picks different items each shift. If a count does not match, the stock is corrected and the difference is recorded.</p>
      ${s.accuracy_7d != null ? `<p class="small muted mt-s">Stock accuracy, last 7 days: <strong>${K.pct(s.accuracy_7d)}</strong> of counts matched.</p>` : ''}</div>
      <div class="table-wrap"><table class="t"><thead><tr><th>Item</th><th>Rack</th><th>Counted</th><th>Result</th></tr></thead><tbody>
      ${s.items.map((i) => `<tr><td><strong>${esc(i.name)}</strong><span class="sub">${esc(i.sku)}</span></td><td>${esc(i.rack || '-')}</td>
        <td>${i.counted != null ? `${K.qty(i.counted, i.unit)}` : `<form data-form="count" class="row"><input type="hidden" name="product_id" value="${i.product_id}"><label class="sr-only" for="cnt${i.product_id}">Counted ${esc(i.name)}</label><input id="cnt${i.product_id}" type="number" name="counted_qty" min="0" step="any" required style="width:110px" inputmode="decimal"><span class="small muted">${esc(i.unit)}</span><button class="btn sm" type="submit">Save</button></form>`}</td>
        <td>${i.counted == null ? '<span class="muted small">Not counted</span>' : i.matched ? K.chip('Matched', 'ok') : K.chip(`System had ${K.n(i.expected)}, corrected`, 'warn')}</td></tr>`).join('')}</tbody></table></div>
      <div class="card-body" style="border-top:1px solid var(--line)">${s.closed ? `<span class="chip ok">Shift closed</span> <span class="small muted">by ${esc(s.closed.by_name || '')} at ${K.time(s.closed.timestamp)}</span>`
        : `<button class="btn primary" data-act="closeShift" data-branch="${s.branch_id}" ${done < s.items.length ? 'disabled' : ''}>Close shift ${s.shift}</button> ${done < s.items.length ? `<span class="small muted">Count the remaining ${s.items.length - done} item${s.items.length - done === 1 ? '' : 's'} first.</span>` : ''}`}</div></section>`;
  }
  function historyTab() {
    const tr = K.state.att.trend;
    const total = K.state.data.employees.filter((e) => e.active).length;
    const rows = tr.map((t) => ({ ...t, rate: total ? Math.round((100 * t.present) / total) : null }));
    return `<section class="card"><div class="card-head"><h2>Attendance rate</h2><span class="small muted">All branches · present or late out of ${total} staff</span></div><div class="card-body">${K.charts.rate(rows, 'rate', { label: 'Attendance rate for the last 14 days' })}</div></section>
      <section class="card mt"><div class="table-wrap"><table class="t"><thead><tr><th>Date</th><th class="num">Present</th><th class="num">Late</th><th class="num">Absent</th><th class="num">Leave</th></tr></thead><tbody>
      ${rows.slice().reverse().map((t) => `<tr><td>${K.day(t.date)}</td><td class="num">${t.present}</td><td class="num">${t.late}</td><td class="num">${t.absent}</td><td class="num">${t.leave}</td></tr>`).join('')}</tbody></table></div></section>`;
  }
  function staffTab() {
    const emps = K.state.data.employees.filter(K.inBranch);
    return `<section class="card"><div class="table-wrap"><table class="t"><thead><tr><th>Employee</th><th>ID</th><th>Department</th><th>Shift</th><th class="hide-m">Branch</th></tr></thead><tbody>
      ${emps.map((e) => `<tr><td><strong>${esc(e.name)}</strong><span class="sub">${esc(e.role_title || '')}</span></td><td>${esc(e.emp_code)}</td><td>${esc(e.department)}</td><td>${esc(e.shift)}</td><td class="hide-m">${esc(K.branchName(e.branch_id))}</td></tr>`).join('')}</tbody></table></div></section>`;
  }

  K.actions.checkIn = async (el) => {
    try { const r = await K.api('POST', '/api/attendance/checkin', { employee_id: Number(el.dataset.id) }); K.toast(r.status === 'late' ? 'Checked in (late).' : 'Checked in.', r.status === 'late' ? 'warn' : 'ok'); await K.refresh(); } catch (e) { K.toast(e.message, 'bad'); }
  };
  K.actions.checkOut = async (el) => {
    try { await K.api('POST', '/api/attendance/checkout', { employee_id: Number(el.dataset.id) }); K.toast('Checked out.', 'ok'); await K.refresh(); } catch (e) { K.toast(e.message, 'bad'); }
  };
  K.actions.attMark = (el) => {
    const e = K.idx.employees[Number(el.dataset.id)];
    K.modal('Mark absent or leave · ' + e.name, `<form data-form="attMark"><input type="hidden" name="employee_id" value="${e.id}">
      ${K.field('Status', `<select name="status">${K.opts([['absent', 'Absent'], ['leave', 'On leave']])}</select>`)}
      <div class="mt">${K.field('Reason', '<input type="text" name="reason" required placeholder="e.g. Called in sick at 7:10 AM">')}</div>
      <div class="form-actions"><button type="button" class="btn" data-act="closeModal">Cancel</button><button class="btn primary" type="submit">Save</button></div></form>`);
  };
  K.forms.attMark = async (fd) => { await K.api('POST', '/api/attendance/mark', fd); K.closeModal(); K.toast('Saved. Recorded in the audit trail.', 'ok'); await K.refresh(); };
  K.actions.attCorrect = (el) => {
    const r = K.state.att.rows.find((x) => String(x.id) === el.dataset.id);
    const e = K.idx.employees[r.employee_id];
    const v = (s) => (s ? K.inputDT(K.date(s)) : '');
    K.modal('Correct attendance · ' + e.name, `<form data-form="attCorrect"><input type="hidden" name="id" value="${r.id}">
      <div class="form-grid">${K.field('Status', `<select name="status">${K.opts(Object.entries(ATT).map(([k, x]) => [k, x[0]]), r.status)}</select>`)}<div></div>
      ${K.field('Check-in', `<input type="datetime-local" name="check_in" value="${v(r.check_in)}">`)}${K.field('Check-out', `<input type="datetime-local" name="check_out" value="${v(r.check_out)}">`)}
      <div class="full">${K.field('Reason for correction', '<input type="text" name="reason" required placeholder="e.g. Forgot to check out, left at 2:05 PM (confirmed by supervisor)">')}</div></div>
      <p class="tiny muted mt-s">The old and new values, your name and the reason are saved in the audit trail.</p>
      <div class="form-actions"><button type="button" class="btn" data-act="closeModal">Cancel</button><button class="btn primary" type="submit">Save correction</button></div></form>`);
  };
  K.forms.attCorrect = async (fd) => {
    const id = fd.id; delete fd.id;
    await K.api('POST', `/api/attendance/${id}/correct`, fd); K.closeModal(); K.toast('Attendance corrected.', 'ok'); await K.refresh();
  };
  K.forms.count = async (fd) => {
    const r = await K.api('POST', '/api/counts', { product_id: Number(fd.product_id), counted_qty: fd.counted_qty });
    K.toast(r.matched ? 'Count matches the system.' : `Did not match. System had ${K.n(r.system)}, counted ${K.n(r.counted)}. Stock corrected.`, r.matched ? 'ok' : 'warn');
    await K.refresh();
  };
  K.actions.closeShift = async (el) => {
    try { await K.api('POST', '/api/shift/close', { branch_id: Number(el.dataset.branch) }); K.toast('Shift closed.', 'ok'); await K.refresh(); } catch (e) { K.toast(e.message, 'bad'); }
  };
  K.actions.employeeDlg = () => {
    K.modal('Register employee', `<form data-form="employee"><div class="form-grid">
      ${K.field('Full name', '<input type="text" name="name" required autofocus>')}${K.field('Employee ID', '<input type="text" name="emp_code" required placeholder="e.g. KP-115">')}
      ${K.field('Department', '<input type="text" name="department" required list="deptList"><datalist id="deptList"><option value="Stores"><option value="Sales"><option value="Dispatch"><option value="Service"><option value="Accounts"></datalist>')}
      ${K.field('Role', '<input type="text" name="role_title" placeholder="e.g. Store helper">')}
      ${K.field('Shift', `<select name="shift">${K.opts([['A', 'A · 6 AM to 2 PM'], ['B', 'B · 2 PM to 10 PM']])}</select>`)}
      ${K.field('Branch', `<select name="branch_id">${K.opts(K.state.data.branches.map((b) => [b.id, b.name]), K.state.branch || 1)}</select>`)}</div>
      <div class="form-actions"><button type="button" class="btn" data-act="closeModal">Cancel</button><button class="btn primary" type="submit">Register</button></div></form>`, { wide: true });
  };
  K.forms.employee = async (fd) => { await K.api('POST', '/api/employees', fd); K.closeModal(); K.toast('Employee registered.', 'ok'); await K.refresh(); };
})();

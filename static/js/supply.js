'use strict';
/* Supply Chain: purchase and sales orders, stage tracking, supplier status links, WhatsApp reorder. */
(() => {
  const esc = K.esc;
  const STAGES = ['Placed', 'Processing', 'Dispatched', 'In Transit', 'Delivered'];
  const isLate = (o) => o.status !== 'Delivered' && K.date(o.expected_delivery) < new Date();
  const baseUrl = () => {
    const net = K.state.net;
    return net && (location.hostname === 'localhost' || location.hostname === '127.0.0.1') ? net.base_url : location.origin;
  };
  const supplierUrl = (s) => `${baseUrl()}/#/supplier/${s.token}`;
  const waLink = (phone, text) => {
    const p = (phone || '').replace(/[^0-9]/g, '');
    return `https://wa.me/${p.length === 10 ? '91' + p : p}?text=${encodeURIComponent(text)}`;
  };
  const nextStage = (o) => STAGES[Math.min(STAGES.indexOf(o.status) + 1, 4)];

  K.views.supply = {
    title: (p) => (p[1] && K.idx.orders[Number(p[1])] ? K.idx.orders[Number(p[1])].order_no : 'Supply Chain'),
    render(p) { return p[1] ? detail(Number(p[1])) : list(); },
  };

  function list() {
    const P = 'sup';
    const tab = K.F(P, 'tab', 'purchase'), show = K.F(P, 'show', 'open');
    const all = K.state.data.orders.filter(K.inBranch);
    if (tab === 'suppliers') return head(tab, all) + suppliersTab();
    const rows = all.filter((o) => o.type === tab).filter((o) => (show === 'open' ? o.status !== 'Delivered' : show === 'late' ? isLate(o) : show === 'delivered' ? o.status === 'Delivered' : true))
      .sort((a, b) => (isLate(b) - isLate(a)) || a.expected_delivery.localeCompare(b.expected_delivery));
    return `${head(tab, all)}
      <div class="filters"><label class="field"><span>Show</span><select data-change="filter" data-page="${P}" data-key="show">${K.opts([['open', 'Open orders'], ['late', 'Late only'], ['delivered', 'Delivered'], ['all', 'All']], show)}</select></label></div>
      <section class="card"><div class="table-wrap"><table class="t"><thead><tr><th>Order</th><th>Item</th><th class="hide-m">${tab === 'purchase' ? 'Supplier' : 'Customer'}</th><th>Where it is</th><th>Due</th><th class="actions"><span class="sr-only">Actions</span></th></tr></thead><tbody>
      ${rows.map((o) => `<tr class="click" data-href="#/supply/${o.id}"><td><a href="#/supply/${o.id}" class="strong">${esc(o.order_no)}</a><span class="sub">${esc(K.branchName(o.branch_id))}</span></td>
        <td>${K.qty(o.quantity, o.unit)} ${esc(o.product)}<span class="sub">${esc(o.sku)}</span></td><td class="hide-m">${esc(o.supplier || o.customer || '')}</td>
        <td>${K.steps(o.status, isLate(o))}<div class="stage-text">${esc(o.status)}</div></td>
        <td class="small">${K.when(o.status === 'Delivered' ? o.delivered_at : o.expected_delivery)} ${isLate(o) ? K.chip('Late ' + K.dur(Date.now() - K.date(o.expected_delivery)), 'bad') : o.status === 'Delivered' ? (o.delivered_at > o.expected_delivery ? K.chip('Delivered late', 'warn') : K.chip('On time', 'ok')) : ''}</td>
        <td class="actions">${o.status !== 'Delivered' ? `<button class="btn sm" data-act="advanceOrder" data-id="${o.id}">Mark ${esc(nextStage(o))}</button>` : ''}</td></tr>`).join('')}</tbody></table>
      ${rows.length ? '' : K.empty('No orders here', show === 'late' ? 'Nothing is late.' : '')}</div></section>`;
  }
  function head(tab, all) {
    const late = all.filter(isLate).length;
    const tabs = [['purchase', 'Buying from suppliers'], ['sales', 'Customer orders'], ['suppliers', 'Suppliers']];
    return `<div class="page-head"><div><div class="seg" role="tablist">${tabs.map(([k, l]) => `<button role="tab" aria-selected="${tab === k}" aria-pressed="${tab === k}" data-act="supTab" data-v="${k}">${l}</button>`).join('')}</div>
      <p class="mt-s">${all.filter((o) => o.status !== 'Delivered').length} open · ${late ? `<span class="sev-high strong">${late} late</span>` : 'none late'}</p></div>
      <div class="btn-row">${K.isMgr() ? `<button class="btn primary" data-act="newOrder" data-type="${tab === 'sales' ? 'sales' : 'purchase'}">${tab === 'sales' ? 'New customer order' : 'Order from supplier'}</button>` : ''}
      ${K.isMgr() ? `<a class="btn" href="/api/export/orders.csv?token=${encodeURIComponent(K.state.token)}${K.state.branch ? '&branch=' + K.state.branch : ''}">Export CSV</a>` : ''}</div></div>`;
  }
  K.actions.supTab = (el) => { K.state.f.sup = { ...(K.state.f.sup || {}), tab: el.dataset.v }; K.render(); };

  function suppliersTab() {
    const sups = K.state.data.suppliers;
    const orders = K.state.data.orders;
    return `<section class="card"><div class="table-wrap"><table class="t"><thead><tr><th>Supplier</th><th class="hide-m">Supplies</th><th class="num">Orders on the way</th><th class="num">Delivered on time</th>${K.isMgr() ? '<th>Status link</th>' : ''}</tr></thead><tbody>
      ${sups.map((s) => {
        const mine = orders.filter((o) => o.supplier_id === s.id);
        const del = mine.filter((o) => o.status === 'Delivered');
        const on = del.filter((o) => o.delivered_at <= o.expected_delivery).length;
        return `<tr><td><strong>${esc(s.name)}</strong><span class="sub">${esc([s.contact_person, s.city, s.phone].filter(Boolean).join(' · '))}</span></td><td class="hide-m">${esc(s.category || '')}</td>
          <td class="num">${mine.filter((o) => o.status !== 'Delivered').length}</td><td class="num">${del.length ? `${K.pct((100 * on) / del.length)} <span class="muted small">of ${del.length}</span>` : '-'}</td>
          ${K.isMgr() ? `<td><button class="btn sm" data-act="copyLink" data-url="${esc(supplierUrl(s))}">Copy link</button> <a class="btn sm ghost" href="#/supplier/${esc(s.token)}" target="_blank" rel="noopener">Open</a></td>` : ''}</tr>`;
      }).join('')}</tbody></table></div></section>
      <p class="small muted mt">Each supplier gets a private link. They open it on their phone (no login) and update dispatch status and expected date. Only the store can mark goods as delivered.</p>`;
  }

  function detail(id) {
    const o = K.idx.orders[id];
    if (!o) return K.empty('Order not found');
    const late = isLate(o);
    const idx = STAGES.indexOf(o.status);
    const hist = o.history || [];
    const stamp = (s) => { const h = hist.filter((x) => x.status === s).pop(); return h ? K.when(h.timestamp) : ''; };
    const sup = o.supplier_id ? K.idx.suppliers[o.supplier_id] : null;
    const prod = K.idx.products[o.product_id];
    const stepper = `<ol class="row wrap" style="list-style:none;padding:0;margin:0;gap:0">${STAGES.map((s, i) => `<li style="flex:1;min-width:110px"><div style="height:6px;border-radius:3px;margin-right:4px;background:${i <= idx ? (late && i === idx ? 'var(--bad)' : 'var(--ink-2)') : 'var(--line)'}"></div>
      <div class="small ${i === idx ? 'strong' : i < idx ? '' : 'muted'}" style="margin-top:6px">${s}</div><div class="tiny muted">${stamp(s)}</div></li>`).join('')}</ol>`;
    const canMove = o.status !== 'Delivered';
    const nextOpts = STAGES.slice(idx).map((s) => [s, s === o.status ? `${s} (no change)` : s]);
    let supplierBox = '';
    if (sup && K.isMgr() && o.status !== 'Delivered') {
      const url = supplierUrl(sup);
      const msg = `Hello ${sup.contact_person || sup.name}, this is ${K.state.data.business.name}. Order ${o.order_no}: ${K.qty(o.quantity, o.unit)} ${o.product} (${o.sku}), needed by ${K.when(o.expected_delivery)}. Please update dispatch status here: ${url}`;
      supplierBox = `<section class="card"><div class="card-head"><h2>Supplier link</h2></div><div class="card-body">
        <p class="small">${esc(sup.name)} can update this order from their phone. No login needed.</p>
        <div class="row mt-s"><input type="text" readonly value="${esc(url)}" aria-label="Supplier link" onclick="this.select()"><button class="btn sm" data-act="copyLink" data-url="${esc(url)}">Copy</button></div>
        <div class="btn-row mt">${sup.phone ? `<a class="btn" href="${waLink(sup.phone, msg)}" target="_blank" rel="noopener">Send on WhatsApp</a>` : ''}${sup.phone ? `<a class="btn ghost" href="tel:${esc(sup.phone)}">Call ${esc(sup.phone)}</a>` : ''}</div></div></section>`;
    }
    return `<div class="page-head"><div><div class="row wrap">${K.chip(o.type === 'purchase' ? 'Buying from supplier (PO)' : 'Customer order (SO)', 'outline')}${late ? K.chip('Late by ' + K.dur(Date.now() - K.date(o.expected_delivery)), 'bad') : ''}${o.status === 'Delivered' ? K.chip('Delivered', 'ok') : ''}</div>
      <p class="mt-s">${K.qty(o.quantity, o.unit)} <a href="#/item/${o.product_id}">${esc(o.product)}</a> · ${o.type === 'purchase' ? 'from' : 'for'} ${o.customer_id ? `<a href="#/customer/${o.customer_id}">${esc(o.customer)}</a>` : esc(o.supplier || '')} · ${esc(K.branchName(o.branch_id))}</p></div>
      <div class="btn-row"><a class="btn" href="#/supply">All orders</a></div></div>
      <section class="card card-pad">${stepper}<p class="small mt">${o.status === 'Delivered' ? `Delivered ${K.when(o.delivered_at)}. Expected ${K.when(o.expected_delivery)}.` : `Expected ${K.when(o.expected_delivery)}.`}
        ${o.type === 'sales' ? (o.stock_posted ? ' Stock was taken out automatically at dispatch.' : ' Stock will be taken out automatically when dispatched.') : (o.stock_posted ? ' Stock was added automatically on delivery.' : ' Stock will be added automatically when marked delivered.')}</p>
        ${o.type === 'sales' && prod && !o.stock_posted && prod.quantity < o.quantity ? `<div class="form-error mt-s">Only ${K.qty(prod.quantity, prod.unit)} in stock. This order needs ${K.qty(o.quantity, o.unit)}.</div>` : ''}</section>
      <div class="grid g-7-5 mt">
        <section class="card"><div class="card-head"><h2>Updates</h2></div>
          <ul class="list">${hist.slice().reverse().map((h) => `<li class="timeline-item"><time>${K.when(h.timestamp)}</time><div><strong>${esc(h.status)}</strong> <span class="small muted">by ${esc(h.updated_by_label || '')}</span>${h.note ? `<div class="small">${esc(h.note)}</div>` : ''}${h.expected_delivery ? `<div class="tiny muted">Expected then: ${K.when(h.expected_delivery)}</div>` : ''}</div></li>`).join('')}</ul></section>
        <div class="stack">
          ${canMove ? `<section class="card"><div class="card-head"><h2>Update this order</h2></div><div class="card-body"><form data-form="orderStatus"><input type="hidden" name="id" value="${o.id}">
            ${K.field('Where is it now?', `<select name="status">${K.opts(nextOpts, nextStage(o))}</select>`)}
            <div class="mt">${K.field('Expected delivery', `<input type="datetime-local" name="expected_delivery" value="${K.inputDT(K.date(o.expected_delivery))}">`, 'change only if it moved')}</div>
            <div class="mt">${K.field('Note', '<input type="text" name="note" placeholder="e.g. Vehicle left Tiruppur at 3 PM">')}</div>
            <div class="form-actions"><button class="btn primary" type="submit">Save update</button></div></form></div></section>` : ''}
          ${supplierBox}</div></div>`;
  }

  K.forms.orderStatus = async (fd) => {
    const o = K.idx.orders[Number(fd.id)];
    const body = { status: fd.status, note: fd.note || null };
    if (fd.expected_delivery && fd.expected_delivery !== K.inputDT(K.date(o.expected_delivery))) body.expected_delivery = fd.expected_delivery;
    await K.api('POST', `/api/orders/${fd.id}/status`, body);
    K.toast(`${o.order_no} updated.`, 'ok'); await K.refresh();
  };
  K.actions.advanceOrder = async (el) => {
    const o = K.idx.orders[Number(el.dataset.id)];
    try { await K.api('POST', `/api/orders/${o.id}/status`, { status: nextStage(o) }); K.toast(`${o.order_no} moved to ${nextStage(o)}.`, 'ok'); await K.refresh(); }
    catch (e) { K.toast(e.message, 'bad'); }
  };
  K.actions.copyLink = async (el) => {
    try { await navigator.clipboard.writeText(el.dataset.url); K.toast('Link copied.', 'ok', { ms: 2500 }); }
    catch (e) { window.prompt('Copy this link:', el.dataset.url); }
  };

  /* ---------------- new order ---------------- */
  K.actions.newOrder = (el) => {
    const type = el.dataset.type || 'purchase';
    const d = K.state.data;
    const p = el.dataset.product ? K.idx.products[Number(el.dataset.product)] : null;
    const plist = d.products.filter(K.inBranch);
    const due = new Date(Date.now() + 864e5); due.setHours(11, 0, 0, 0);
    let sugQty = '';
    let sugSup = '';
    if (p && type === 'purchase') {
      const booked = (p.forecast.booked || []).reduce((s, o) => s + o.quantity, 0);
      sugQty = Math.max(p.reorder_level, Math.ceil((p.reorder_level * 2 + booked - p.quantity) / 10) * 10);
      const s = d.suppliers.find((x) => (x.category || '').toLowerCase().includes(p.category.toLowerCase()));
      sugSup = s ? s.id : '';
    }
    K.modal(type === 'purchase' ? 'Order from a supplier' : 'New customer order', `<form data-form="newOrder"><input type="hidden" name="type" value="${type}">
      <div class="form-grid">
        <div class="full">${K.field('Item', `<select name="product_id" required ${p ? '' : 'autofocus'}><option value="">Choose an item</option>${plist.map((x) => `<option value="${x.id}" ${p && p.id === x.id ? 'selected' : ''}>${esc(x.name)} (${esc(x.sku)}) · ${esc(K.branchName(x.branch_id))} · ${K.n(x.quantity)} ${esc(x.unit)} in stock</option>`).join('')}</select>`)}</div>
        ${type === 'purchase' ? K.field('Supplier', `<select name="supplier_id" required>${K.opts(d.suppliers.map((s) => [s.id, s.name]), sugSup, 'Choose a supplier')}</select>`)
          : K.field('Customer', `<select name="customer_id" required>${K.opts(d.customers.map((c) => [c.id, c.name]), el.dataset.customer || '', 'Choose a customer')}</select>`)}
        ${K.field('Quantity', `<input type="number" name="quantity" min="0" step="any" required value="${sugQty}" ${p ? 'autofocus' : ''}>`, p && type === 'purchase' ? 'suggested: enough for twice the reorder level plus booked orders' : '')}
        ${K.field(type === 'purchase' ? 'Expected delivery' : 'Deliver by', `<input type="datetime-local" name="expected_delivery" required min="${K.inputDT(new Date())}" value="${K.inputDT(due)}">`)}
        ${K.field('Note', '<input type="text" name="note" placeholder="optional">')}
      </div>
      <div class="form-actions"><button type="button" class="btn" data-act="closeModal">Cancel</button><button class="btn primary" type="submit">Place order</button></div></form>`, { wide: true });
  };
  K.forms.newOrder = async (fd) => {
    const r = await K.api('POST', '/api/orders', fd);
    await K.load();
    const o = K.idx.orders[r.id];
    const sup = o && o.supplier_id ? K.idx.suppliers[o.supplier_id] : null;
    if (sup && sup.phone && sup.token) {
      const url = supplierUrl(sup);
      const msg = `Hello ${sup.contact_person || sup.name}, this is ${K.state.data.business.name}. New order ${o.order_no}: ${K.qty(o.quantity, o.unit)} ${o.product} (${o.sku}), needed by ${K.when(o.expected_delivery)}. Please confirm and update dispatch status here: ${url}`;
      K.modal(`${o.order_no} placed`, `<p>Send the order to <strong>${esc(sup.name)}</strong>. The message includes their status link.</p>
        <div class="card card-pad mt small" style="background:var(--surface-2)">${esc(msg)}</div>
        <div class="form-actions"><a class="btn" href="#/supply/${o.id}" data-act="closeModal">View order</a><a class="btn primary" href="${waLink(sup.phone, msg)}" target="_blank" rel="noopener">Send on WhatsApp</a></div>`);
    } else {
      K.closeModal();
      K.toast(`${r.order_no} placed.`, 'ok');
    }
    K.render();
  };
})();

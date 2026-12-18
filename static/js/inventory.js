'use strict';
/* Inventory: item list, item page (history + estimate), stock in/out, add/edit, CSV import, QR labels. */
(() => {
  const esc = K.esc;
  const REASONS = {
    in: ['Received from supplier', 'Returned by customer', 'Transfer in from branch', 'Other'],
    out: ['Sold at counter', 'Issued to service job', 'Dealer pickup', 'Damaged / scrap', 'Transfer to branch', 'Other'],
  };

  const products = () => K.state.data.products.filter(K.inBranch);

  const nextNote = (p) => {
    const f = p.forecast || {};
    if (f.at_risk && f.at_risk.length) return `<span class="chip bad">${esc(f.at_risk[0].order_no)} may be short</span>`;
    if (p.quantity <= 0) return '<span class="sev-high strong">Out of stock</span>';
    if (f.runout_at) return `Runs out around ${K.when(f.runout_at)}`;
    if (f.reorder_at) return `Runs low around ${K.when(f.reorder_at)}`;
    return '<span class="muted">Enough for 12 h</span>';
  };

  K.views.inventory = {
    title: () => 'Inventory',
    render() {
      const P = 'inv';
      const q = (K.F(P, 'q', '') || '').toLowerCase();
      const cat = K.F(P, 'cat', ''), st = K.F(P, 'st', '');
      const all = products();
      const cats = [...new Set(all.map((p) => p.category))].sort();
      const rows = all.filter((p) => (!q || (p.name + ' ' + p.sku + ' ' + (p.rack || '')).toLowerCase().includes(q))
        && (!cat || p.category === cat) && (!st || K.stockStatus(p) === st))
        .sort((a, b) => ({ out: 0, low: 1, ok: 2 }[K.stockStatus(a)] - { out: 0, low: 1, ok: 2 }[K.stockStatus(b)]) || a.name.localeCompare(b.name));
      const low = all.filter((p) => K.stockStatus(p) !== 'ok').length;
      const value = K.isMgr() ? all.reduce((s, p) => s + p.quantity * (p.unit_cost || 0), 0) : null;
      return `<div class="page-head"><div><h2>${all.length} items</h2><p>${low} running low${value != null ? ` · Stock value ${K.money(value)} (before GST)` : ''}</p></div>
        <div class="btn-row"><button class="btn primary" data-act="stockDlg">Record stock in / out</button>
        ${K.isMgr() ? '<button class="btn" data-act="productDlg">Add item</button><button class="btn" data-act="importDlg">Import CSV</button>' : ''}
        <a class="btn" href="#/labels">QR labels</a>
        ${K.isMgr() ? `<a class="btn" href="/api/export/inventory.csv?token=${encodeURIComponent(K.state.token)}${K.state.branch ? '&branch=' + K.state.branch : ''}">Export CSV</a>` : ''}</div></div>
        <div class="filters">
          <label class="field grow"><span>Search</span><input id="invSearch" type="search" placeholder="Item name, code or rack" value="${esc(K.F(P, 'q', ''))}" data-input="filter" data-page="${P}" data-key="q"></label>
          <label class="field"><span>Category</span><select data-change="filter" data-page="${P}" data-key="cat">${K.opts(cats, cat, 'All categories')}</select></label>
          <label class="field"><span>Status</span><select data-change="filter" data-page="${P}" data-key="st">${K.opts([['low', 'Running low'], ['out', 'Out of stock'], ['ok', 'OK']], st, 'All')}</select></label>
        </div>
        <section class="card"><div class="table-wrap"><table class="t"><thead><tr><th>Item</th><th class="hide-m">Category</th><th class="hide-m">Branch</th><th class="num">In stock</th><th class="num">Order more at</th><th>Status</th><th class="hide-m">Next 12 hours</th><th class="actions"><span class="sr-only">Actions</span></th></tr></thead>
        <tbody>${rows.map((p) => `<tr class="click" data-href="#/item/${p.id}"><td><a href="#/item/${p.id}">${esc(p.name)}</a><span class="sub">${esc(p.sku)}${p.rack ? ' · Rack ' + esc(p.rack) : ''}</span></td>
          <td class="hide-m">${esc(p.category)}</td><td class="hide-m">${esc(K.branchName(p.branch_id))}</td>
          <td class="num"><strong>${K.n(p.quantity)}</strong> ${esc(p.unit)}</td><td class="num">${K.n(p.reorder_level)}</td>
          <td>${K.stockChip(K.stockStatus(p))}</td><td class="small hide-m">${nextNote(p)}</td>
          <td class="actions"><button class="btn sm" data-act="stockDlg" data-id="${p.id}" data-type="in" title="Items came in">+ In</button> <button class="btn sm" data-act="stockDlg" data-id="${p.id}" data-type="out" title="Items went out">− Out</button></td></tr>`).join('')}</tbody></table>
        ${rows.length ? '' : K.empty('No items match', 'Try a different search or filter.')}</div></section>`;
    },
  };

  /* ---------------- item page ---------------- */
  K.views.item = {
    title: () => (K.state.item ? K.state.item.product.name : 'Item'),
    async reload(p) { K.state.item = await K.api('GET', '/api/products/' + Number(p[1])); },
    render() {
      const d = K.state.item, p = d.product, f = d.forecast;
      const st = K.stockStatus(p);
      const pace = f.pace_expected >= 2 ? `${K.qty(f.pace_actual, p.unit)} used today so far. Normal by this time: about ${K.qty(Math.round(f.pace_expected), p.unit)}.` : 'Not enough of today yet to compare with normal.';
      const estimate = f.runout_at ? `Expected to run out around <strong>${K.when(f.runout_at)}</strong>.`
        : f.reorder_at ? `Expected to run low (below ${K.n(p.reorder_level)}) around <strong>${K.when(f.reorder_at)}</strong>.`
          : st !== 'ok' ? 'Already running low. Time to order more.' : 'Enough stock for the next 12 hours.';
      const risk = (f.at_risk || []).map((r) => `<div class="form-error" style="margin:10px 0 0;background:var(--bad-bg)"><strong>Order ${esc(r.order_no)} may be short.</strong> It needs ${K.qty(r.quantity, p.unit)} by ${K.when(r.due)}; estimated shortfall ${K.qty(r.shortfall, p.unit)}.</div>`).join('');
      const late = (f.late_incoming || []).map((o) => `<div class="small mt-s"><span class="chip warn">Late delivery</span> ${esc(o.order_no)} (${K.qty(o.quantity, p.unit)}) was due ${K.when(o.due)}. Not counted in the estimate until it moves.</div>`).join('');
      const mgr = K.isMgr();
      const tx = d.transactions.slice(0, 40);
      const src = { web: 'Web', qr: 'QR scan', auto: 'Auto (order)', api: 'API', import: 'CSV import', count: 'Count check', simulated: 'Simulated (sample)', seed: 'Sample' };
      return `<div class="page-head"><div><div class="row wrap">${K.stockChip(st)}<span class="muted small">${esc(p.sku)} · ${esc(p.category)} · ${esc(d.branch)}${p.rack ? ' · Rack ' + esc(p.rack) : ''}</span></div></div>
        <div class="btn-row"><button class="btn primary" data-act="stockDlg" data-id="${p.id}" data-type="out">Stock out</button><button class="btn" data-act="stockDlg" data-id="${p.id}" data-type="in">Stock in</button>
        ${mgr ? `<button class="btn" data-act="stockDlg" data-id="${p.id}" data-type="adjust">Adjust after count</button>` : ''}
        ${mgr && K.mod('supply_chain') ? `<button class="btn" data-act="newOrder" data-type="purchase" data-product="${p.id}">Order more</button>` : ''}
        ${mgr ? `<button class="btn" data-act="productDlg" data-id="${p.id}">Edit</button>` : ''}
        <a class="btn" href="#/labels/${p.id}">QR label</a></div></div>
        <div class="metrics"><div class="metric"><div class="s">In stock</div><div class="v">${K.qty(p.quantity, p.unit)}</div></div>
          <div class="metric"><div class="s">Order more at</div><div class="v">${K.qty(p.reorder_level, p.unit)}</div></div>
          <div class="metric"><div class="s">Normal daily use</div><div class="v">${K.qty(Math.round(f.daily_mean), p.unit)}</div><div class="s">Average of last 14 days</div></div>
          <div class="metric"><div class="s">Expected use, next 4 h</div><div class="v">${K.qty(Math.round(f.next_4h), p.unit)}</div></div>
          ${mgr ? `<div class="metric"><div class="s">Unit cost · GST</div><div class="v">${K.money(p.unit_cost)}</div><div class="s">GST ${K.n(p.gst_rate)}%</div></div>` : ''}</div>
        <section class="card mt"><div class="card-head"><div><h2>Stock level</h2><p class="card-sub">Solid line: what really happened. Dashed line: what is likely next.</p></div><span class="muted small">Last 24 h and next 12 h</span></div><div class="card-body">
          ${K.charts.stock(d.past, f, p.reorder_level, p.unit)}
          <p class="mt-s">${estimate}</p><p class="small muted mt-s">${pace}</p>${risk}${late}
          <p class="tiny muted mt-s">Estimate uses the last 14 days by weekday and hour, today's pace, booked customer orders, on-time supplier deliveries and the event calendar. It is an estimate, not a promise.</p></div></section>
        <div class="grid g-7-5 mt">
          <section class="card"><div class="card-head"><h2>History</h2><span class="muted small">Every change is recorded</span></div>
            <div class="table-wrap"><table class="t"><thead><tr><th>When</th><th>Change</th><th class="num">Qty</th><th class="num">After</th><th class="hide-m">By</th></tr></thead><tbody>
            ${tx.map((x) => `<tr><td class="small">${K.when(x.timestamp)}</td><td>${x.type === 'in' ? K.chip('In', 'ok') : x.type === 'out' ? K.chip('Out', '') : K.chip('Adjust', 'warn')} <span class="small">${esc(x.reason || '')}</span><span class="sub">${esc(src[x.source] || x.source)}</span></td>
              <td class="num">${x.delta > 0 ? '+' : ''}${K.n(x.delta)}</td><td class="num">${K.n(x.balance_after)}</td><td class="small hide-m">${esc(x.by_name || (x.source === 'simulated' ? 'Simulated' : x.source === 'api' ? 'API' : 'System'))}</td></tr>`).join('')}
            </tbody></table>${tx.length ? '' : K.empty('No changes recorded yet')}</div></section>
          <div class="stack">
            <section class="card"><div class="card-head"><h2>Orders</h2></div>${d.orders.length ? `<ul class="list">${d.orders.slice(0, 6).map((o) => `<li><div class="row"><a class="strong" href="#/supply/${o.id}">${esc(o.order_no)}</a><span class="small muted">${o.type === 'purchase' ? 'from ' + esc(o.supplier) : 'for ' + esc(o.customer)}</span><span class="spacer"></span>${K.chip(o.status, o.status === 'Delivered' ? 'ok' : '')}</div><div class="small muted">${o.type === 'purchase' ? '+' : '−'}${K.qty(o.quantity, p.unit)} · due ${K.when(o.expected_delivery)}</div></li>`).join('')}</ul>` : K.empty('No orders')}</section>
            <section class="card"><div class="card-head"><h2>Shift counts</h2></div>${d.counts.length ? `<ul class="list">${d.counts.map((c) => `<li class="row"><span class="small">${K.when(c.timestamp)} · Shift ${esc(c.shift)}</span><span class="spacer"></span>${Math.abs(c.counted_qty - c.expected_qty) < 1e-9 ? K.chip('Matched', 'ok') : K.chip(`System ${K.n(c.expected_qty)}, counted ${K.n(c.counted_qty)}`, 'warn')}</li>`).join('')}</ul>` : K.empty('No count checks yet')}</section>
          </div></div>`;
    },
  };

  /* ---------------- stock dialog ---------------- */
  K.actions.stockDlg = (el) => {
    const id = el.dataset.id ? Number(el.dataset.id) : null;
    const type = el.dataset.type || 'out';
    const plist = products();
    const p = id ? K.idx.products[id] : null;
    const types = [['out', 'Stock out'], ['in', 'Stock in']].concat(K.isMgr() ? [['adjust', 'Adjust']] : []);
    K.modal(type === 'adjust' ? 'Adjust stock after a count' : 'Record stock movement', `<form data-form="stock" id="stockForm">
      ${p ? `<input type="hidden" name="product_id" value="${p.id}"><p class="mb"><strong>${esc(p.name)}</strong> <span class="muted">${esc(p.sku)} · ${esc(K.branchName(p.branch_id))}</span></p>`
        : K.field('Item', `<select name="product_id" required data-change="stockPreview" autofocus><option value="">Choose an item</option>${plist.map((x) => `<option value="${x.id}">${esc(x.name)} (${esc(x.sku)}) · ${esc(K.branchName(x.branch_id))}</option>`).join('')}</select>`)}
      <div class="field mt"><span class="label">Type</span><div class="seg" role="group" aria-label="Movement type">${types.map(([v, l]) => `<button type="button" data-act="stockType" data-v="${v}" aria-pressed="${v === type}">${l}</button>`).join('')}</div></div>
      <input type="hidden" name="type" value="${type}">
      <div class="form-grid mt">
        <div class="full" id="qtyWrap">${type === 'adjust' ? K.field('Counted quantity', '<input type="number" name="new_quantity" min="0" step="any" required inputmode="decimal" data-input="stockPreview">', 'what is physically on the rack')
          : K.field('Quantity', '<input type="number" name="quantity" min="0" step="any" required inputmode="decimal" data-input="stockPreview"' + (p ? ' autofocus' : '') + '>')}</div>
        <div class="full" id="reasonWrap">${reasonField(type)}</div>
      </div>
      <p class="small mt" id="stockPreview" aria-live="polite"></p>
      <div class="form-actions"><button type="button" class="btn" data-act="closeModal">Cancel</button><button class="btn primary" type="submit">Save</button></div></form>`);
    K.actions.stockPreview();
  };
  const reasonField = (type) => (type === 'adjust'
    ? K.field('Reason', '<input type="text" name="reason" required placeholder="e.g. Monthly count, 2 found damaged">')
    : K.field('Reason', `<select name="reason">${K.opts(REASONS[type])}</select>`));
  K.actions.stockType = (el) => {
    const form = document.getElementById('stockForm');
    const v = el.dataset.v;
    form.type.value = v;
    form.querySelectorAll('[data-act=stockType]').forEach((b) => b.setAttribute('aria-pressed', b.dataset.v === v));
    document.getElementById('qtyWrap').innerHTML = v === 'adjust' ? K.field('Counted quantity', '<input type="number" name="new_quantity" min="0" step="any" required inputmode="decimal" data-input="stockPreview">', 'what is physically on the rack')
      : K.field('Quantity', '<input type="number" name="quantity" min="0" step="any" required inputmode="decimal" data-input="stockPreview">');
    document.getElementById('reasonWrap').innerHTML = reasonField(v);
    K.actions.stockPreview();
  };
  K.actions.stockPreview = () => {
    const form = document.getElementById('stockForm');
    const out = document.getElementById('stockPreview');
    if (!form || !out) return;
    const p = K.idx.products[Number(form.product_id.value)];
    if (!p) { out.textContent = ''; return; }
    const type = form.type.value;
    const v = Number((form.quantity || form.new_quantity).value);
    let after = p.quantity;
    if (type === 'adjust') after = (form.new_quantity.value === '' ? p.quantity : v);
    else if (v > 0) after = type === 'in' ? p.quantity + v : p.quantity - v;
    let msg = `Now ${K.qty(p.quantity, p.unit)}. After saving: <strong>${K.qty(after, p.unit)}</strong>.`;
    if (after < 0) msg = `<span class="sev-high">Only ${K.qty(p.quantity, p.unit)} in stock.</span>`;
    else if (after <= p.reorder_level && p.quantity > p.reorder_level) msg += ' <span class="chip warn">Will be running low</span>';
    else if (after <= p.reorder_level) msg += ' <span class="chip warn">Running low</span>';
    out.innerHTML = msg;
  };
  K.forms.stock = async (fd) => {
    const body = { product_id: Number(fd.product_id), type: fd.type, reason: fd.reason };
    if (fd.type === 'adjust') body.new_quantity = fd.new_quantity; else body.quantity = fd.quantity;
    const r = await K.api('POST', '/api/stock', body);
    K.closeModal();
    K.toast(`${r.name}: now ${K.qty(r.quantity, r.unit)}.`, 'ok', { title: 'Saved' });
    await K.refresh();
  };

  /* ---------------- add / edit item ---------------- */
  K.actions.productDlg = (el) => {
    const p = el.dataset.id ? K.idx.products[Number(el.dataset.id)] : null;
    const d = K.state.data;
    const cats = [...new Set(d.products.map((x) => x.category))].sort();
    K.modal(p ? 'Edit item' : 'Add item', `<form data-form="product">${p ? `<input type="hidden" name="id" value="${p.id}">` : ''}
      <div class="form-grid">
        ${K.field('Item name', `<input type="text" name="name" required value="${esc(p ? p.name : '')}" autofocus>`)}
        ${p ? K.field('Item code', `<input type="text" value="${esc(p.sku)}" disabled>`) : K.field('Item code', '<input type="text" name="sku" required placeholder="e.g. BRG-6205">', 'SKU')}
        ${K.field('Category', `<input type="text" name="category" required list="catList" value="${esc(p ? p.category : '')}"><datalist id="catList">${cats.map((c) => `<option value="${esc(c)}">`).join('')}</datalist>`)}
        ${K.field('Unit', `<select name="unit">${K.opts(['pcs', 'm', 'kg', 'L', 'set', 'box'], p ? p.unit : 'pcs')}</select>`)}
        ${p ? '' : K.field('Branch', `<select name="branch_id">${K.opts(d.branches.map((b) => [b.id, b.name]), K.state.branch || 1)}</select>`)}
        ${p ? '' : K.field('Opening quantity', '<input type="number" name="quantity" min="0" step="any" value="0">')}
        ${K.field('Order more at', `<input type="number" name="reorder_level" min="0" step="any" required value="${p ? p.reorder_level : ''}">`, 'warn when stock falls to this')}
        ${K.field('Unit cost (₹)', `<input type="number" name="unit_cost" min="0" step="any" value="${p ? p.unit_cost : ''}">`)}
        ${K.field('GST rate (%)', `<select name="gst_rate">${K.opts([0, 5, 12, 18, 28].map((g) => [g, g + '%']), p ? p.gst_rate : 18)}</select>`)}
        ${K.field('Rack / location', `<input type="text" name="rack" value="${esc(p ? p.rack || '' : '')}">`)}
      </div>
      <div class="form-actions"><button type="button" class="btn" data-act="closeModal">Cancel</button><button class="btn primary" type="submit">${p ? 'Save changes' : 'Add item'}</button></div></form>`, { wide: true });
  };
  K.forms.product = async (fd) => {
    if (fd.id) { const id = fd.id; delete fd.id; await K.api('PUT', '/api/products/' + id, fd); K.toast('Item updated.', 'ok'); }
    else { await K.api('POST', '/api/products', fd); K.toast('Item added.', 'ok'); }
    K.closeModal(); await K.refresh();
  };

  /* ---------------- CSV import ---------------- */
  K.actions.importDlg = () => {
    K.modal('Import items from CSV', `<form data-form="importCsv">
      <p class="small mb">Export your item list from Tally, Excel or your billing software as CSV. Existing SKUs are updated; new SKUs are added. Stock differences are recorded as adjustments.</p>
      ${K.field('CSV file', '<input type="file" name="file" accept=".csv,text/csv" required>')}
      <p class="small mt-s">Columns: <code>sku, name, category, unit, quantity, reorder_level</code>, optional <code>unit_cost, gst_rate, rack, branch</code>. <a href="/templates/items-template.csv" download>Download template</a></p>
      <div id="importResult"></div>
      <div class="form-actions"><button type="button" class="btn" data-act="closeModal">Close</button><button class="btn primary" type="submit">Import</button></div></form>`);
  };
  K.forms.importCsv = async (fd, form) => {
    const file = form.file.files[0];
    if (!file) throw new Error('Choose a CSV file.');
    const text = await file.text();
    const r = await K.api('POST', '/api/import/products', text);
    document.getElementById('importResult').innerHTML = `<div class="card card-pad mt"><strong>${r.added} added, ${r.updated} updated.</strong>${r.errors.length ? `<ul class="small">${r.errors.map((e) => `<li>${esc(e)}</li>`).join('')}</ul>` : ''}</div>`;
    K.toast(`Import done: ${r.added} added, ${r.updated} updated.`, r.errors.length ? 'warn' : 'ok');
    K.refresh();
  };

  /* ---------------- QR labels ---------------- */
  K.views.labels = {
    title: () => 'QR labels',
    render(p) {
      const net = K.state.net || { base_url: location.origin, qr: K.state.data.qr };
      const base = location.hostname === 'localhost' || location.hostname === '127.0.0.1' ? net.base_url : location.origin;
      const list = p[1] ? [K.idx.products[Number(p[1])]].filter(Boolean) : products();
      return `<div class="page-head no-print"><div><h2>Shelf labels</h2><p>Stick one on each rack. Staff scan it with the phone camera and record stock in two taps.</p></div>
        <div class="btn-row"><button class="btn primary" data-act="print">Print labels</button><a class="btn" href="#/inventory">Back to inventory</a></div></div>
        <p class="small muted no-print mb">Phones must be on the same Wi-Fi or hotspot as this laptop. Link: <code>${esc(base)}/#/tap/&lt;item&gt;</code>${net.qr ? '' : ' · QR images are still being prepared, refresh in a minute.'}</p>
        <div class="labels">${list.map((x) => {
          const url = `${base}/#/tap/${x.id}`;
          return `<div class="label-card"><img alt="QR code for ${esc(x.name)}" src="/api/qr?data=${encodeURIComponent(url)}" onerror="this.replaceWith(Object.assign(document.createElement('div'),{className:'small muted',style:'padding:40px 0',textContent:'QR not ready yet'}))">
          <div class="n">${esc(x.name)}</div><div class="small muted">${esc(x.sku)}${x.rack ? ' · Rack ' + esc(x.rack) : ''}</div><div class="tiny muted">${esc(K.branchName(x.branch_id))}</div></div>`;
        }).join('')}</div>`;
    },
  };
  K.actions.print = () => window.print();
})();

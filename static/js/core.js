'use strict';
/* Kaalam core: state, API, formatting, shell, dialogs, live updates. */
const K = window.K = {
  state: {
    token: sessionStorage.getItem('k_token') || localStorage.getItem('k_token'),
    user: JSON.parse(sessionStorage.getItem('k_user') || localStorage.getItem('k_user') || 'null'),
    branch: localStorage.getItem('k_branch') ? Number(localStorage.getItem('k_branch')) : null,
    data: null, snap: null, timeMin: 0, conn: 'connecting', updatedAt: null, net: null,
    f: {}, // per-page filters
  },
  views: {}, actions: {}, forms: {}, idx: {},
};

/* ---------------- formatting ---------------- */
const esc = K.esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const D = K.date = (s) => (s instanceof Date ? s : new Date(String(s).length === 10 ? s + 'T00:00:00' : s));
const pad = (n) => String(n).padStart(2, '0');
K.iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
K.isoDay = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
K.inputDT = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
K.now = () => new Date();
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
K.time = (s) => { if (!s) return '-'; const d = D(s); const h = d.getHours() % 12 || 12; return `${h}:${pad(d.getMinutes())} ${d.getHours() < 12 ? 'AM' : 'PM'}`; };
K.timeS = (s) => { const d = D(s); const h = d.getHours() % 12 || 12; return `${h}:${pad(d.getMinutes())}:${pad(d.getSeconds())} ${d.getHours() < 12 ? 'AM' : 'PM'}`; };
K.day = (s) => { const d = D(s); return `${d.getDate()} ${MON[d.getMonth()]}`; };
K.sameDay = (a, b) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
K.when = (s) => {
  if (!s) return '-';
  const d = D(s), n = K.now();
  if (K.sameDay(d, n)) return K.time(s);
  const y = new Date(n); y.setDate(n.getDate() - 1);
  const t = new Date(n); t.setDate(n.getDate() + 1);
  if (K.sameDay(d, y)) return 'Yesterday ' + K.time(s);
  if (K.sameDay(d, t)) return 'Tomorrow ' + K.time(s);
  return `${K.day(s)}, ${K.time(s)}`;
};
K.dur = (ms) => {
  const m = Math.round(Math.abs(ms) / 60000);
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60), r = m % 60;
  if (h < 24) return r ? `${h} h ${r} min` : `${h} h`;
  const d = Math.floor(h / 24), rh = h % 24;
  return rh ? `${d} d ${rh} h` : `${d} d`;
};
K.ago = (s) => { const ms = K.now() - D(s); return ms < 60000 ? 'just now' : K.dur(ms) + ' ago'; };
K.n = (v, dec) => {
  if (v == null || v === '') return '-';
  const x = Number(v);
  const d = dec != null ? dec : (Number.isInteger(Math.round(x * 1000) / 1000) ? 0 : 1);
  return x.toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d });
};
K.qty = (v, unit) => `${K.n(v)}${unit ? ' ' + unit : ''}`;
K.money = (v) => (v == null ? '-' : '₹' + Math.round(v).toLocaleString('en-IN'));
K.pct = (v) => (v == null ? '-' : `${K.n(v, 0)}%`);
K.cap = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : '');
K.statusLabel = (s) => ({ follow_up: 'Follow-up', lead: 'Lead', enquiry: 'Enquiry', won: 'Won', lost: 'Lost' }[s] || K.cap(s));

/* ---------------- roles ---------------- */
K.rank = () => ({ staff: 1, manager: 2, admin: 3 }[K.state.user && K.state.user.role] || 0);
K.isMgr = () => K.rank() >= 2;
K.isAdmin = () => K.rank() >= 3;
K.roleName = (r) => ({ admin: 'Admin', manager: 'Manager', staff: 'Staff' }[r] || r);

/* ---------------- API ---------------- */
K.api = async (method, path, body, opts = {}) => {
  const headers = {};
  if (K.state.token) headers.Authorization = 'Bearer ' + K.state.token;
  let payload;
  if (body !== undefined) {
    if (typeof body === 'string') { headers['Content-Type'] = 'text/plain'; payload = body; }
    else { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body); }
  }
  let res;
  try { res = await fetch(path, { method, headers, body: payload }); }
  catch (e) { throw new Error('Cannot reach the Kaalam server. Check it is running and you are on the same network.'); }
  let data = null;
  try { data = await res.json(); } catch (e) { /* not json */ }
  if (res.status === 401 && !opts.public) { K.signOut(); throw new Error((data && data.error) || 'Please sign in.'); }
  if (!res.ok) throw new Error((data && data.error) || `Request failed (${res.status}).`);
  return data;
};

K.setSession = (token, user) => {
  K.state.token = token; K.state.user = user;
  [localStorage, sessionStorage].forEach((st) => { st.setItem('k_token', token); st.setItem('k_user', JSON.stringify(user)); });
  K.state.branch = user.branch_id && user.role === 'staff' ? user.branch_id : null;
  if (K.state.branch) localStorage.setItem('k_branch', K.state.branch); else localStorage.removeItem('k_branch');
};
K.signOut = () => {
  const wasTap = location.hash.startsWith('#/tap');
  if (K.state.token) fetch('/api/logout', { method: 'POST', headers: { Authorization: 'Bearer ' + K.state.token } }).catch(() => {});
  K.state.token = null; K.state.user = null; K.state.data = null; K.state.snap = null;
  [localStorage, sessionStorage].forEach((st) => { st.removeItem('k_token'); st.removeItem('k_user'); });
  if (K.es) { K.es.close(); K.es = null; }
  location.hash = wasTap ? '#/tap' : '#/login';
  K.route();
};

/* ---------------- data ---------------- */
K.index = () => {
  const d = K.state.data, ix = K.idx = {};
  const by = (arr) => Object.fromEntries((arr || []).map((r) => [r.id, r]));
  ix.products = by(d.products); ix.customers = by(d.customers); ix.employees = by(d.employees);
  ix.users = by(d.users); ix.suppliers = by(d.suppliers); ix.branches = by(d.branches); ix.orders = by(d.orders);
  ix.att = Object.fromEntries((d.attendance_today || []).map((r) => [r.employee_id, r]));
};
K.inBranch = (r) => !K.state.branch || r.branch_id == null || r.branch_id === K.state.branch;
K.branchName = (id) => (K.idx.branches && K.idx.branches[id] ? K.idx.branches[id].name : '');
K.userName = (id) => (K.idx.users && K.idx.users[id] ? K.idx.users[id].display_name : '-');
K.mod = (m) => K.state.data && K.state.data.modules.includes(m);

K.load = async () => {
  const d = await K.api('GET', '/api/bootstrap');
  K.state.data = d; K.index();
  K.state.updatedAt = new Date();
  if (!K.state.net) K.api('GET', '/api/network').then((n) => { K.state.net = n; }).catch(() => {});
  if (!K.es) K.connect();
};
K.loadSnap = async () => {
  const at = K.state.timeMin ? K.iso(new Date(Date.now() + K.state.timeMin * 60000)) : '';
  const q = new URLSearchParams();
  if (at) q.set('at', at);
  if (K.state.branch) q.set('branch', K.state.branch);
  K.state.snap = await K.api('GET', '/api/snapshot?' + q.toString());
};

let refreshTimer = null;
K.refreshSoon = (ms = 250) => { clearTimeout(refreshTimer); refreshTimer = setTimeout(K.refresh, ms); };
K.refresh = async () => {
  if (!K.state.token) return;
  try {
    await K.load();
    const v = K.currentView();
    if (v && v.needsSnap) await K.loadSnap();
    if (v && v.reload) await v.reload();
    K.render();
  } catch (e) { K.toast(e.message, 'bad'); }
};

/* ---------------- live updates (Server-Sent Events, with polling fallback) ---------------- */
K.connect = () => {
  if (K.es) K.es.close();
  const es = new EventSource('/api/stream?token=' + encodeURIComponent(K.state.token));
  K.es = es;
  es.onopen = () => { K.state.conn = 'live'; K.paintConn(); };
  es.onerror = () => {
    // Closed for good (server has no live push, e.g. the Vercel copy): refresh on a timer instead.
    if (es.readyState === EventSource.CLOSED && navigator.onLine !== false) { K.state.conn = 'auto'; K.paintConn(); return; }
    K.state.conn = navigator.onLine === false ? 'offline' : 'reconnecting'; K.paintConn();
  };
  es.onmessage = (m) => {
    let ev; try { ev = JSON.parse(m.data); } catch (e) { return; }
    if (ev.type === 'hello') { K.state.conn = 'live'; K.paintConn(); return; }
    if (ev.type === 'reset') { K.toast('Sample data was reset.', 'info'); K.refreshSoon(50); return; }
    (ev.alerts || []).forEach((a) => {
      const mine = K.isMgr() || a.owner_user_id === (K.state.user && K.state.user.id);
      if (mine) K.toast(a.title, a.priority === 'high' ? 'bad' : 'warn', { title: 'New alert' + (a.priority === 'high' ? ' · High' : '') });
    });
    K.refreshSoon();
  };
};
setInterval(() => { if (K.state.token && K.state.conn !== 'live' && K.state.conn !== 'auto' && K.state.data) K.refresh(); }, 15000);
setInterval(() => { if (K.state.token && K.state.conn === 'auto' && K.state.data && !document.hidden) K.refresh(); }, 5000);

K.paintConn = () => {
  const el = document.getElementById('conn');
  if (!el) return;
  const c = K.state.conn;
  const dot = c === 'live' || c === 'auto' ? '' : (c === 'offline' ? 'bad' : 'warn');
  const label = c === 'live' ? 'Live' : c === 'auto' ? 'Auto-refresh' : (c === 'offline' ? 'Offline' : 'Reconnecting');
  el.innerHTML = `<span class="dot ${dot}" aria-hidden="true"></span><span><strong>${label}</strong><span class="upd"> · Updated ${K.state.updatedAt ? K.timeS(K.state.updatedAt) : '-'}</span></span>`;
};

/* ---------------- UI helpers ---------------- */
K.toast = (msg, kind = 'info', opts = {}) => {
  const box = document.getElementById('toasts');
  const t = document.createElement('div');
  t.className = 'toast ' + kind;
  t.innerHTML = (opts.title ? `<div class="toast-title">${esc(opts.title)}</div>` : '') + `<div>${esc(msg)}</div>`;
  box.appendChild(t);
  while (box.children.length > 4) box.firstChild.remove();
  setTimeout(() => { t.classList.add('out'); setTimeout(() => t.remove(), 300); }, opts.ms || 6000);
};
K.modal = (title, body, opts = {}) => {
  const d = document.getElementById('dlg');
  d.innerHTML = `<div class="dlg-head"><h2 id="dlg-title">${esc(title)}</h2><button type="button" class="icon-btn" data-act="closeModal" aria-label="Close">&times;</button></div><div class="dlg-body">${body}</div>`;
  d.className = opts.wide ? 'wide' : '';
  if (!d.open) d.showModal();
  const f = d.querySelector('[autofocus]') || d.querySelector('.dlg-body input:not([type=hidden]), .dlg-body select, .dlg-body textarea');
  if (f) f.focus();
};
K.closeModal = () => { const d = document.getElementById('dlg'); if (d.open) d.close(); };
K.actions.closeModal = K.closeModal;
K.formError = (form, msg) => {
  let box = form.querySelector('.form-error');
  if (!box) { box = document.createElement('div'); box.className = 'form-error'; box.setAttribute('role', 'alert'); form.prepend(box); }
  box.textContent = msg; box.hidden = !msg;
};
K.chip = (text, kind = '') => `<span class="chip ${kind}">${esc(text)}</span>`;
K.stockChip = (s) => (s === 'out' ? K.chip('Out of stock', 'bad') : s === 'low' ? K.chip('Running low', 'warn') : K.chip('OK', 'ok'));
K.prioChip = (p) => (p === 'high' ? K.chip('Urgent', 'bad') : p === 'medium' ? K.chip('Soon', 'warn') : K.chip('Info', ''));
K.empty = (title, sub) => `<div class="empty"><strong>${esc(title)}</strong>${sub ? esc(sub) : ''}</div>`;
K.opts = (list, sel, all) => (all ? `<option value="">${esc(all)}</option>` : '') + list.map((o) => {
  const [v, l] = Array.isArray(o) ? o : [o, o];
  return `<option value="${esc(v)}"${String(v) === String(sel ?? '') ? ' selected' : ''}>${esc(l)}</option>`;
}).join('');
K.field = (label, input, hint) => `<label class="field"><span>${esc(label)}${hint ? ` <span class="hint">${esc(hint)}</span>` : ''}</span>${input}</label>`;
K.stockStatus = (p) => (p.quantity <= 0 ? 'out' : p.quantity <= p.reorder_level ? 'low' : 'ok');

/* ---------------- routing & shell ---------------- */
K.nav = [
  ['overview', 'Overview', null],
  ['inventory', 'Inventory', 'inventory'],
  ['customers', 'Customers', 'customers'],
  ['employees', 'Employees', 'employees'],
  ['supply', 'Supply Chain', 'supply_chain'],
  ['reports', 'Reports', 'mgr'],
];
K.parts = () => (location.hash.slice(1) || '/overview').split('?')[0].split('/').filter(Boolean);
K.currentView = () => {
  const p = K.parts();
  return K.views[p[0]] || null;
};
K.go = (h) => { if (location.hash === h) K.route(); else location.hash = h; };

K.route = async () => {
  const p = K.parts();
  const name = p[0] || 'overview';
  const view = K.views[name];
  K.closeModal();
  if (view && view.public) { return view.show(p); }
  if (!K.state.token) { return K.views.login.show(p); }
  if (!view) { location.hash = '#/overview'; return; }
  if (view.mgr && !K.isMgr()) { K.toast('Reports are for managers and admins.', 'warn'); location.hash = '#/overview'; return; }
  try {
    if (!K.state.data) { K.renderLoading(); await K.load(); }
    if (view.needsSnap) await K.loadSnap();
    if (view.reload) await view.reload(p);
    K.render();
    window.scrollTo(0, 0);
  } catch (e) {
    document.getElementById('app').innerHTML = `<div class="public"><div class="card card-pad login-card"><h2>Could not load</h2><p class="muted mt-s">${esc(e.message)}</p><div class="btn-row mt"><button class="btn primary" data-act="retry">Try again</button><button class="btn" data-act="signOut">Sign out</button></div></div></div>`;
  }
};
K.actions.retry = () => K.route();
K.actions.signOut = () => K.signOut();

K.renderLoading = () => {
  document.getElementById('app').innerHTML = '<div class="public"><p class="muted">Loading...</p></div>';
};

K.render = () => {
  const p = K.parts();
  const view = K.views[p[0]];
  if (!view || view.public || !K.state.data) return;
  const app = document.getElementById('app');
  const active = document.activeElement;
  const keep = active && active.id ? { id: active.id, s: active.selectionStart, e: active.selectionEnd } : null;
  const y = window.scrollY;
  const body = view.render(p);
  if (view.bare) app.innerHTML = body;
  else app.innerHTML = K.shell(view, body);
  K.paintConn();
  if (keep) {
    const el = document.getElementById(keep.id);
    if (el) { el.focus(); try { if (keep.s != null) el.setSelectionRange(keep.s, keep.e); } catch (e) { /* not text */ } }
  }
  window.scrollTo(0, y);
  if (view.after) view.after(p);
};

K.shell = (view, body) => {
  const d = K.state.data, u = K.state.user;
  const p = K.parts();
  const openAlerts = d.alerts.filter((a) => a.status !== 'resolved' && K.inBranch(a));
  const mine = openAlerts.filter((a) => a.owner_user_id === u.id || K.isMgr());
  const nav = K.nav.filter(([, , m]) => !m || (m === 'mgr' ? K.isMgr() : K.mod(m))).map(([k, label]) => {
    let count = '';
    if (k === 'overview' && openAlerts.length) count = `<span class="count" aria-label="${openAlerts.length} open alerts">${openAlerts.length}</span>`;
    return `<a href="#/${k}"${p[0] === k || (k === 'inventory' && p[0] === 'item') || (k === 'customers' && p[0] === 'customer') ? ' aria-current="page"' : ''}>${label}${count}</a>`;
  }).join('');
  const branchSel = (u.role !== 'staff' || !u.branch_id)
    ? `<label class="sr-only" for="branchSel">Branch</label><select id="branchSel" data-change="branch">${K.opts(d.branches.map((b) => [b.id, b.name]), K.state.branch, 'All branches')}</select>`
    : `<span class="chip outline">${esc(K.branchName(u.branch_id))}</span>`;
  return `<div class="shell" id="shell">
    <aside class="side" aria-label="Main navigation">
      <div class="brand"><a class="wordmark" href="#/overview"><span class="mark" aria-hidden="true"></span>Kaalam</a>
        <div class="biz">${esc(d.business.name)}<br>${esc(d.business.location)}</div></div>
      <nav class="nav">${nav}<div class="sep"></div><a href="#/settings"${p[0] === 'settings' ? ' aria-current="page"' : ''}>Settings</a>
        <a href="#/tap" title="Phone screen for quick stock updates">Quick update (phone)</a>
        <button type="button" class="nav-btn" data-act="help">How to use</button></nav>
      <div class="side-foot"><div class="who">${esc(u.display_name)}</div><div>${K.roleName(u.role)}${u.branch_id ? ' · ' + esc(K.branchName(u.branch_id)) : ''}</div>
        <button class="btn sm mt-s" style="background:transparent;color:#C9CED6;border-color:#3A3F48" data-act="signOut">Sign out</button></div>
    </aside>
    <div class="main">
      <header class="topbar">
        <button class="icon-btn menu-btn" data-act="toggleNav" aria-label="Open menu">&#9776;</button>
        <h1 title="${esc(view.title ? view.title(p) : '')}">${esc(view.title ? view.title(p) : '')}</h1>
        ${d.business.sample_mode ? '<span class="badge-sample" title="All data shown is sample data for the demo">SAMPLE DATA</span>' : ''}
        ${d.business.simulate ? '<span class="chip info" title="Some stock movements are simulated for the demo">Simulated activity on</span>' : ''}
        <span class="conn" id="conn" aria-live="off" title="Live: changes appear by themselves, no need to refresh"></span>
        <button class="btn sm" data-act="refresh" title="Refresh now">Refresh</button>
        ${branchSel}
        <button class="btn sm" data-act="bell" aria-haspopup="true" aria-expanded="false" id="bellBtn">Alerts <span class="chip ${mine.some((a) => a.priority === 'high') ? 'bad' : ''}">${mine.length}</span></button>
        <button class="btn sm primary" data-act="asstToggle" title="Ask by voice or text">Assistant</button>
        <button class="btn sm" data-act="help" title="How to use Kaalam">Help</button>
      </header>
      <main class="content" id="main" tabindex="-1">${K.pageIntro && K.pageIntro(p) ? `<p class="page-intro">${esc(K.pageIntro(p))}</p>` : ''}${body}</main>
    </div></div><div id="pop"></div>`;
};
K.actions.toggleNav = () => document.getElementById('shell').classList.toggle('nav-open');
K.actions.refresh = async () => { await K.refresh(); K.toast('Up to date.', 'ok', { ms: 2000 }); };

K.actions.bell = (el) => {
  const pop = document.getElementById('pop');
  if (pop.innerHTML) { pop.innerHTML = ''; el.setAttribute('aria-expanded', 'false'); return; }
  el.setAttribute('aria-expanded', 'true');
  const u = K.state.user;
  const list = K.state.data.alerts.filter((a) => a.status !== 'resolved' && K.inBranch(a) && (K.isMgr() || a.owner_user_id === u.id))
    .sort((a, b) => ({ high: 0, medium: 1, low: 2 }[a.priority] - { high: 0, medium: 1, low: 2 }[b.priority]));
  pop.innerHTML = `<div class="card popover" role="dialog" aria-label="Open alerts"><div class="card-head"><h2>Open alerts</h2><button class="icon-btn" data-act="bell" aria-label="Close">&times;</button></div>
    ${list.length ? `<ul class="list">${list.map((a) => `<li><div class="row" style="align-items:flex-start">${K.prioChip(a.priority)}<div><div class="strong">${esc(a.title)}</div><div class="small muted">${esc(a.detail || '')}</div><div class="tiny muted mt-s">Since ${K.when(a.created_at)}${a.owner_user_id ? ' · ' + esc(K.userName(a.owner_user_id)) : ''}</div></div></div></li>`).join('')}</ul>` : K.empty('No open alerts', 'Everything is in order.')}
    <div class="card-body"><a class="btn sm" href="#/overview" data-act="closePop">Go to overview</a></div></div>`;
};
K.actions.closePop = () => { document.getElementById('pop').innerHTML = ''; };

/* ---------------- event delegation ---------------- */
K.onClick = (e) => {
  const el = e.target.closest('[data-act]');
  if (!el) {
    const row = e.target.closest('tr[data-href]');
    if (row && !e.target.closest('a,button,input,select')) K.go(row.dataset.href);
    const pop = document.getElementById('pop');
    if (pop && pop.innerHTML && !e.target.closest('.popover')) pop.innerHTML = '';
    return;
  }
  const fn = K.actions[el.dataset.act];
  if (fn) { if (!(el.tagName === 'A' && el.getAttribute('href'))) e.preventDefault(); fn(el, e); }
};
K.onSubmit = async (e) => {
  const form = e.target.closest('form[data-form]');
  if (!form) return;
  e.preventDefault();
  const fn = K.forms[form.dataset.form];
  if (!fn) return;
  const fd = {};
  new FormData(form).forEach((v, k) => { fd[k] = typeof v === 'string' ? v.trim() : v; });
  const btn = form.querySelector('[type=submit]');
  K.formError(form, '');
  if (btn) { btn.disabled = true; btn.dataset.label = btn.textContent; btn.textContent = 'Saving...'; }
  try { await fn(fd, form); }
  catch (err) { if (form.isConnected) K.formError(form, err.message); else K.toast(err.message, 'bad'); }
  finally { if (btn && btn.isConnected) { btn.disabled = false; btn.textContent = btn.dataset.label; } }
};
K.onChange = (e) => {
  const el = e.target.closest('[data-change]');
  if (!el) return;
  const fn = K.actions[el.dataset.change];
  if (fn) fn(el, e);
};
K.onInput = (e) => {
  const el = e.target.closest('[data-input]');
  if (!el) return;
  const fn = K.actions[el.dataset.input];
  if (fn) fn(el, e);
};
K.actions.branch = async (el) => {
  K.state.branch = el.value ? Number(el.value) : null;
  if (K.state.branch) localStorage.setItem('k_branch', K.state.branch); else localStorage.removeItem('k_branch');
  const v = K.currentView();
  if (v && v.needsSnap) await K.loadSnap();
  if (v && v.reload) await v.reload(K.parts());
  K.render();
};
/* generic "set filter and re-render" */
K.actions.filter = (el) => {
  const page = el.dataset.page, key = el.dataset.key;
  K.state.f[page] = K.state.f[page] || {};
  K.state.f[page][key] = el.type === 'checkbox' ? el.checked : el.value;
  if (el.dataset.reload) { const v = K.currentView(); Promise.resolve(v.reload && v.reload(K.parts())).then(K.render).catch((e) => K.toast(e.message, 'bad')); }
  else K.render();
};
K.F = (page, key, def) => ((K.state.f[page] || {})[key] ?? def);

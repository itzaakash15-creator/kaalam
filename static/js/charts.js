'use strict';
/* Small hand-made SVG charts. No libraries, works offline. */
(() => {
  const C = K.charts = {};
  const esc = K.esc;
  const ms = (s) => K.date(s).getTime();

  const niceMax = (v) => {
    if (v <= 0) return 1;
    const p = Math.pow(10, Math.floor(Math.log10(v)));
    const n = v / p;
    return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
  };
  const ticks = (max, n = 4) => Array.from({ length: n + 1 }, (_, i) => (max / n) * i);

  /* Stock level: 24 h of real history (solid) + 12 h estimate (dashed, with a range band). */
  C.stock = (past, fc, reorder, unit, opts = {}) => {
    const W = 760, H = 250, L = 46, R = 14, T = 14, B = 30;
    const pts = past.map((p) => ({ x: ms(p.t), y: p.qty }));
    const f = (fc && fc.points) || [];
    const all = pts.map((p) => p.y).concat(f.map((p) => p.high), [reorder * 1.15]);
    const ymax = niceMax(Math.max(...all, 1));
    const x0 = pts.length ? pts[0].x : Date.now() - 864e5;
    const x1 = f.length ? ms(f[f.length - 1].t) : Date.now();
    const sx = (x) => L + ((x - x0) / (x1 - x0)) * (W - L - R);
    const sy = (y) => T + (1 - Math.max(0, y) / ymax) * (H - T - B);
    const nowX = sx(Date.now());
    let g = '';
    ticks(ymax).forEach((v) => {
      g += `<line x1="${L}" x2="${W - R}" y1="${sy(v)}" y2="${sy(v)}" stroke="#EEF0F3"/><text x="${L - 6}" y="${sy(v) + 4}" text-anchor="end">${K.n(v)}</text>`;
    });
    // x labels every 6 h
    const start = new Date(x0); start.setMinutes(0, 0, 0);
    for (let t = start.getTime(); t <= x1; t += 36e5) {
      const d = new Date(t);
      if (d.getHours() % 6 !== 0 || t < x0) continue;
      g += `<line x1="${sx(t)}" x2="${sx(t)}" y1="${H - B}" y2="${H - B + 4}" stroke="#CDD2D8"/><text x="${sx(t)}" y="${H - 10}" text-anchor="middle">${d.getHours() === 0 ? K.day(d) : K.time(d)}</text>`;
    }
    // range band
    if (f.length) {
      const up = f.map((p) => `${sx(ms(p.t))},${sy(p.high)}`).join(' ');
      const dn = f.slice().reverse().map((p) => `${sx(ms(p.t))},${sy(p.low)}`).join(' ');
      g += `<polygon points="${up} ${dn}" fill="#DDE3EA" opacity=".8"/>`;
    }
    // reorder line
    g += `<line x1="${L}" x2="${W - R}" y1="${sy(reorder)}" y2="${sy(reorder)}" stroke="#D9480F" stroke-dasharray="5 4" stroke-width="1.3"/>`;
    g += `<text x="${W - R}" y="${sy(reorder) - 5}" text-anchor="end" style="fill:#B33C0C">Order more at ${K.n(reorder)}</text>`;
    // history (step line)
    if (pts.length) {
      let d = `M${sx(pts[0].x)},${sy(pts[0].y)}`;
      for (let i = 1; i < pts.length; i++) d += ` H${sx(pts[i].x)} V${sy(pts[i].y)}`;
      g += `<path d="${d}" fill="none" stroke="#2B313A" stroke-width="2"/>`;
    }
    if (f.length) {
      const d = f.map((p, i) => `${i ? 'L' : 'M'}${sx(ms(p.t))},${sy(p.mid)}`).join(' ');
      g += `<path d="${d}" fill="none" stroke="#2B313A" stroke-width="2" stroke-dasharray="6 5"/>`;
    }
    // booked orders & incoming
    (fc && fc.booked || []).forEach((o) => {
      const x = sx(Math.max(ms(o.due), Date.now()));
      if (x > W - R) return;
      g += `<line x1="${x}" x2="${x}" y1="${T}" y2="${H - B}" stroke="#8B95A3" stroke-dasharray="2 3"/><text x="${x + 4}" y="${T + 10}" style="fill:#464D58">${esc(o.order_no)} -${K.n(o.quantity)}</text>`;
    });
    (fc && fc.incoming || []).forEach((o) => {
      const x = sx(ms(o.due));
      if (x > W - R) return;
      g += `<line x1="${x}" x2="${x}" y1="${T}" y2="${H - B}" stroke="#2E7D5B" stroke-dasharray="2 3"/><text x="${x + 4}" y="${T + 24}" style="fill:#17703F">${esc(o.order_no)} +${K.n(o.quantity)}</text>`;
    });
    g += `<line x1="${nowX}" x2="${nowX}" y1="${T - 4}" y2="${H - B}" stroke="#15181D" stroke-width="1.2"/><text x="${nowX}" y="${T - 4}" text-anchor="middle" style="fill:#15181D;font-weight:600">Now</text>`;
    const label = opts.label || 'Stock level over the last 24 hours and the estimate for the next 12 hours';
    return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)}">${g}</svg>
      <div class="legend"><span><i></i>Recorded stock</span><span><i class="dash"></i>Estimate</span><span><i class="band"></i>Likely range</span><span><i class="ref"></i>Order more at</span></div>`;
  };

  /* Grouped daily bars, e.g. stock in vs out value. series: [{key,label,cls,color}] */
  C.bars = (rows, series, opts = {}) => {
    const W = opts.w || 760, H = opts.h || 220, L = 56, R = 10, T = 12, B = 28;
    const max = niceMax(Math.max(1, ...rows.flatMap((r) => series.map((s) => r[s.key] || 0))));
    const bw = (W - L - R) / rows.length;
    const inner = Math.min(bw * 0.8, 34);
    const one = inner / series.length;
    const sy = (v) => T + (1 - v / max) * (H - T - B);
    let g = '';
    ticks(max).forEach((v) => {
      g += `<line x1="${L}" x2="${W - R}" y1="${sy(v)}" y2="${sy(v)}" stroke="#EEF0F3"/><text x="${L - 6}" y="${sy(v) + 4}" text-anchor="end">${opts.fmt ? opts.fmt(v) : K.n(v)}</text>`;
    });
    rows.forEach((r, i) => {
      const cx = L + bw * i + bw / 2;
      series.forEach((s, j) => {
        const v = r[s.key] || 0;
        const x = cx - inner / 2 + one * j;
        g += `<rect x="${x + 1}" y="${sy(v)}" width="${Math.max(1, one - 2)}" height="${H - B - sy(v)}" fill="${s.color}"><title>${esc(K.day(r.date))} · ${esc(s.label)}: ${opts.fmt ? opts.fmt(v) : K.n(v)}</title></rect>`;
      });
      if (rows.length <= (opts.w ? 8 : 16) || i % 2 === 0) g += `<text x="${cx}" y="${H - 10}" text-anchor="middle">${esc(K.day(r.date).split(' ')[0])}</text>`;
    });
    return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(opts.label || 'Bar chart')}">${g}</svg>
      <div class="legend">${series.map((s) => `<span><i style="background:${s.color};height:10px"></i>${esc(s.label)}</span>`).join('')}</div>`;
  };

  /* Line chart for percentages over days (attendance rate) */
  C.rate = (rows, key, opts = {}) => {
    const W = opts.w || 760, H = opts.h || 200, L = 40, R = 12, T = 12, B = 28;
    const vals = rows.map((r) => r[key]);
    const sx = (i) => L + (rows.length === 1 ? (W - L - R) / 2 : (i / (rows.length - 1)) * (W - L - R));
    const sy = (v) => T + (1 - v / 100) * (H - T - B);
    let g = '';
    [0, 25, 50, 75, 100].forEach((v) => { g += `<line x1="${L}" x2="${W - R}" y1="${sy(v)}" y2="${sy(v)}" stroke="#EEF0F3"/><text x="${L - 6}" y="${sy(v) + 4}" text-anchor="end">${v}%</text>`; });
    const pts = vals.map((v, i) => (v == null ? null : [sx(i), sy(v)])).filter(Boolean);
    if (pts.length) g += `<polyline points="${pts.map((p) => p.join(',')).join(' ')}" fill="none" stroke="#2B313A" stroke-width="2"/>`;
    vals.forEach((v, i) => {
      if (v == null) return;
      g += `<circle cx="${sx(i)}" cy="${sy(v)}" r="3.5" fill="#fff" stroke="#2B313A" stroke-width="1.5"><title>${esc(K.day(rows[i].date))}: ${K.pct(v)}</title></circle>`;
      if (rows.length <= (opts.w ? 8 : 16) || i % 2 === 0) g += `<text x="${sx(i)}" y="${H - 10}" text-anchor="middle">${esc(K.day(rows[i].date).split(' ')[0])}</text>`;
    });
    return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(opts.label || 'Rate over time')}">${g}</svg>`;
  };

  /* Horizontal bars with labels (pipeline, top items) */
  C.hbars = (items, opts = {}) => {
    const max = Math.max(1, ...items.map((i) => i.value));
    return `<div class="stack" style="gap:10px">${items.map((i) => `
      <div><div class="row" style="justify-content:space-between"><span class="small">${esc(i.label)}</span><span class="small strong num">${esc(i.text != null ? i.text : K.n(i.value))}</span></div>
      <div class="bar ${i.cls || ''}" style="margin-top:4px"><span style="width:${(100 * i.value) / max}%"></span></div></div>`).join('')}</div>`;
  };

  C.miniBar = (value, max, cls) => `<div class="bar ${cls || ''}" aria-hidden="true"><span style="width:${Math.max(0, Math.min(100, (100 * value) / (max || 1)))}%"></span></div>`;
})();

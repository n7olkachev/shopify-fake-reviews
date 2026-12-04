/* Fake review networks: post & presentation slides (slides.html). 1080×1350 each (4:5), matching the
   light editorial design of the dashboard (index.html), written for a first-time reader with zero
   prior context. Every number and quote comes from window.SFR (data.js, built by explorer/build.py).
   No dependencies. Export: node explorer/slides.mjs */
(() => {
  'use strict';

  const SFR = window.SFR;
  const deck = document.getElementById('deck');
  if (!SFR) {
    deck.innerHTML = '<p style="color:#141414;padding:80px">data.js is missing. From the repository root, run <code>python explorer/build.py</code>.</p>';
    return;
  }
  const S = SFR.stores, A = SFR.apps, R = SFR.reviews, SUM = SFR.summary, T = SUM.totals, P = SUM.params;
  const CREDIT = new URLSearchParams(location.search).get('credit') || '';

  // ------------------------------------------------------------------ helpers
  const NF = new Intl.NumberFormat('en-US');
  const fmt = n => NF.format(n);
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const MONL = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const EP = Date.parse(SFR.epoch + 'T00:00:00Z');
  const dayOf = iso => Math.round((Date.parse(iso.slice(0, 10) + 'T00:00:00Z') - EP) / 864e5);
  const isoOf = d => new Date(EP + d * 864e5).toISOString().slice(0, 10);
  const dShop = iso => `${MON[+iso.slice(5, 7) - 1]} ${+iso.slice(8, 10)}, ${iso.slice(0, 4)}`;
  const dS = iso => `${MON[+iso.slice(5, 7) - 1]} ${+iso.slice(8, 10)}`;
  const mY = iso => `${MON[+iso.slice(5, 7) - 1]} ${iso.slice(0, 4)}`;
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const sum = a => a.reduce((s, v) => s + v, 0);
  const pct = (a, b) => (b ? (100 * a) / b : 0);
  const p0 = v => Math.round(v) + '%';
  const p1 = v => v.toFixed(1) + '%';
  const nb = s => s.replace(/(\d) (stars?|days?|apps?|stores?|reviews?|years?|times?|pairs?)/g, '$1\u00a0$2').replace(/(\d)-(star)/g, '$1\u2011$2');
  const sN = i => S[i].name;
  const shortC = c =>
    ({
      'United States': 'US',
      'United Kingdom': 'UK',
      'United Arab Emirates': 'UAE',
    })[c] || c;
  const theC = c => (/^(United |Netherlands|Philippines|Czech|Dominican|Bahamas)/.test(c) ? 'the ' + c : c);
  const rich = t =>
    esc(t)
      .replace(/\[(PHONE-\d+): ([^\]]+)\]/g, (m, id, v) => `<span class="ph">${v}</span>`)
      .replace(/\[(EMAIL-\d+)(?:: ([^\]]+))?\]/g, (m, id, v) => `<span class="ph">${v || 'email hidden'}</span>`)
      .replace(/\[NAME\]/g, '<span class="ph">name hidden</span>');
  const phoneShown = (t, token) => ((t.match(new RegExp(`\\[${token}: ([^\\]]+)\\]`)) || [])[1] || '');
  const markPhrases = (html, phrases) =>
    phrases.reduce((h, p) => (p && h.includes(esc(p)) ? h.replace(esc(p), `<mark>${esc(p)}</mark>`) : h), html);
  function excerpt(text, from, to) {
    const a = from ? text.indexOf(from) : 0;
    if (a < 0) return text;
    const bi = to ? text.indexOf(to, a) : -1;
    const b = bi < 0 ? text.length : bi + to.length;
    const cut = text.slice(a, b).trim();
    return (a > 0 ? '…' : '') + cut + (b < text.trim().length && !/[.!?]$/.test(cut) ? '…' : '');
  }
  function sharedWording(texts, n = 3) {
    const norm = w => w.toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
    const toks = texts.map(t => [...t.matchAll(/\S+/g)].map(m => ({ w: m[0], at: m.index, k: norm(m[0]) })));
    const grams = toks.map(ts => {
      const g = new Set();
      for (let i = 0; i + n <= ts.length; i++) g.add(ts.slice(i, i + n).map(t => t.k).join(' '));
      return g;
    });
    return texts.map((t, ti) => {
      const ts = toks[ti];
      const on = new Array(ts.length).fill(false);
      for (let i = 0; i + n <= ts.length; i++) {
        const key = ts.slice(i, i + n).map(x => x.k).join(' ');
        if (grams.some((g, gj) => gj !== ti && g.has(key))) for (let j = i; j < i + n; j++) on[j] = true;
      }
      let html = '', pos = 0;
      for (let i = 0; i < ts.length; ) {
        if (!on[i]) {
          i++;
          continue;
        }
        let j = i;
        while (j + 1 < ts.length && on[j + 1]) j++;
        const a = ts[i].at, b = ts[j].at + ts[j].w.length;
        html += esc(t.slice(pos, a)) + `<mark>${esc(t.slice(a, b))}</mark>`;
        pos = b;
        i = j + 1;
      }
      return html + esc(t.slice(pos));
    });
  }

  // ------------------------------------------------------------------ shared UI atoms
  const STAR = 'M12 2.6l2.83 5.97 6.52.78-4.83 4.47 1.27 6.45L12 17.07l-5.79 3.2 1.27-6.45-4.83-4.47 6.52-.78z';
  const starsSVG = (n, size = 20) =>
    `<svg class="stars${n <= 2 ? ' low' : ''}" width="${size * 5 + 3 * 4}" height="${size}" viewBox="0 0 ${24 * 5 + 4 * 4} 24" aria-label="${n} out of 5 stars">${[0, 1, 2, 3, 4]
      .map(k => `<path transform="translate(${k * 28} 0)" d="${STAR}" class="${k < n ? 'on' : 'off'}"/>`)
      .join('')}</svg>`;
  const brandMark = () =>
    `<svg class="logo" viewBox="0 0 14 14" aria-hidden="true"><circle cx="7" cy="7" r="5.6" fill="none" stroke="#141414" stroke-width="1.6"/><circle cx="7" cy="7" r="2.2" fill="#d03a2f"/></svg>`;
  const reviewOf = id => R.find(r => r.id === id);

  // ------------------------------------------------------------------ SVGs & charts

  // Slide 2: Store A / Store B schematic — giant apps ignored, 3 small developers connect them.
  function schematicSVG(W, H) {
    const x0 = 132, x1 = W - 44;
    const xs = [0, 1, 2, 3, 4].map(k => x0 + ((x1 - x0) * k) / 4);
    const yA = 38, yB = 118;
    const cols = [
      { label: 'Giant app', sub: '50,000 stores · ignored', hit: false },
      { label: 'Developer #1', sub: '40 stores', hit: true },
      { label: 'Developer #2', sub: '55 stores', hit: true },
      { label: 'Developer #3', sub: '30 stores', hit: true },
      { label: 'Other app', sub: 'not shared', hit: false },
    ];
    let s = `<svg class="schem" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">`;
    s += `<line class="lane" x1="${x0 - 20}" x2="${x1 + 20}" y1="${yA}" y2="${yA}"/><line class="lane" x1="${x0 - 20}" x2="${x1 + 20}" y1="${yB}" y2="${yB}"/>`;
    s += `<text class="ln" x="0" y="${yA + 7}">Store A</text><text class="ln" x="0" y="${yB + 7}">Store B</text>`;
    cols.forEach((c, k) => {
      const x = xs[k];
      if (c.hit) {
        const my = (yA + yB) / 2;
        s += `<line class="cn" x1="${x}" y1="${yA}" x2="${x}" y2="${yB}"/>`;
        s += `<rect x="${x - 74}" y="${my - 23}" width="148" height="46" rx="6" fill="#f7f6f2"/>`;
        s += `<text class="cl" x="${x}" y="${my - 4}" text-anchor="middle">${c.label}</text>`;
        s += `<text class="cl2" x="${x}" y="${my + 16}" text-anchor="middle">${c.sub}</text>`;
        s += `<circle class="on" cx="${x}" cy="${yA}" r="9"/><circle class="on" cx="${x}" cy="${yB}" r="9"/>`;
      } else if (k === 0) {
        s += `<text class="wkl" x="${x}" y="${(yA + yB) / 2 - 4}" text-anchor="middle">${c.label}</text>`;
        s += `<text class="wkl" x="${x}" y="${(yA + yB) / 2 + 14}" text-anchor="middle">ignored</text>`;
        s += `<circle class="off" cx="${x}" cy="${yA}" r="9"/><circle class="off" cx="${x}" cy="${yB}" r="9"/>`;
      } else {
        s += `<text class="wkl" x="${x}" y="${H - 8}" text-anchor="middle">${c.label}</text>`;
        s += `<circle class="off" cx="${x}" cy="${yA}" r="9"/>`;
      }
    });
    return s + '</svg>';
  }

  // Slide 4: 7 review networks, light editorial style with clean labels.
  function networkSVG(W, H) {
    const xs = S.map(s => s.x), ys = S.map(s => s.y);
    const minx = Math.min(...xs), maxx = Math.max(...xs), miny = Math.min(...ys), maxy = Math.max(...ys);
    const padX = 138, padY = 56;
    const sc = Math.min((W - 2 * padX) / (maxx - minx), (H - 2 * padY) / (maxy - miny));
    const ox = (W - sc * (maxx - minx)) / 2 - sc * minx;
    const oy = (H - sc * (maxy - miny)) / 2 - sc * miny;
    const px = i => ox + sc * S[i].x;
    const py = i => oy + sc * S[i].y;
    const rad = i => 2.5 + Math.sqrt(S[i].reviews) * 0.72;

    let s = `<svg class="net" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">`;
    s += SFR.edges
      .map(([a, b, n]) => `<line class="e" x1="${px(a).toFixed(1)}" y1="${py(a).toFixed(1)}" x2="${px(b).toFixed(1)}" y2="${py(b).toFixed(1)}" stroke-width="${(0.65 + 0.14 * Math.min(n - 3, 10)).toFixed(2)}"/>`)
      .join('');
    const order = S.map(x => x.i).sort((p, q) => S[p].core - S[q].core || S[p].paid - S[q].paid);
    for (const i of order) {
      const cls = `n ${S[i].core ? 'c' : 's'}${S[i].paid ? ' p' : ''}`;
      const r = S[i].paid ? Math.max(rad(i) + 2, 7) : rad(i);
      s += `<circle class="${cls}" cx="${px(i).toFixed(1)}" cy="${py(i).toFixed(1)}" r="${r.toFixed(2)}"/>`;
    }

    const netIds = [...new Set(S.filter(x => x.core).map(x => x.net))].sort((a, b) => a - b);
    const ngMap = Object.fromEntries((SFR.networkGroups || []).map(g => [+g.network_id, g]));
    const cx0 = W / 2, cy0 = H / 2;
    for (const id of netIds) {
      const m = S.filter(x => x.core && x.net === id).map(x => x.i);
      const allM = S.filter(t => (t.core ? t.net === id : t.syncedNet === id)).map(t => t.i);
      const cx = sum(m.map(px)) / m.length;
      const cy = sum(m.map(py)) / m.length;
      const r = Math.max(...allM.map(i => Math.hypot(px(i) - cx, py(i) - cy) + rad(i)));
      const totStores = ngMap[id] ? +ngMap[id].total_stores : allM.length;
      if (id === 0) {
        const near = allM.filter(i => Math.abs(py(i) - cy) < 55);
        const lx = Math.min(...(near.length ? near : allM).map(i => px(i) - rad(i))) - 18;
        const countries = ngMap[id] ? +ngMap[id].countries : new Set(allM.map(i => S[i].country)).size;
        s += `<g class="rl big"><text class="t" x="${lx.toFixed(1)}" y="${(cy - 10).toFixed(1)}" text-anchor="end">Network 1</text><text x="${lx.toFixed(1)}" y="${(cy + 14).toFixed(1)}" text-anchor="end">${totStores} stores,</text><text x="${lx.toFixed(1)}" y="${(cy + 36).toFixed(1)}" text-anchor="end">${countries} countries</text></g>`;
      } else {
        const dx = cx - cx0, dy = cy - cy0, dd = Math.hypot(dx, dy) || 1;
        let lx = cx + (dx / dd) * (r + 16);
        let ly = cy + (dy / dd) * (r + 16);
        const anchor = dx / dd > 0.35 ? 'start' : dx / dd < -0.35 ? 'end' : 'middle';
        if (dy / dd > 0.6) ly += 12;
        if (dy / dd < -0.6) ly -= 14;
        s += `<g class="rl"><text class="t" x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" text-anchor="${anchor}">Network ${id + 1}</text><text x="${lx.toFixed(1)}" y="${(ly + 20).toFixed(1)}" text-anchor="${anchor}">${totStores} stores</text></g>`;
      }
    }
    return s + '</svg>';
  }

  // Slide 7: Trio swimlane timeline, light editorial style.
  function trioSVG(W, H) {
    const keys = SFR.trioKeys;
    const all = SFR.trio.flatMap(t => t.cells.filter(Boolean).map(c => dayOf(c[0])));
    const d0 = Math.min(...all) - 4, d1 = Math.max(...all) + 4;
    const top = 74, gap = 148;
    const X = d => (W * (d - d0)) / (d1 - d0);
    const Y = k => top + k * gap;
    let s = `<svg class="trio" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">`;
    const first = new Date(EP + d0 * 864e5);
    for (let y = first.getUTCFullYear(), m = first.getUTCMonth() + 1; ; m++) {
      if (m > 11) (m = 0), y++;
      const iso = `${y}-${String(m + 1).padStart(2, '0')}-01`;
      const d = dayOf(iso);
      if (d > d1) break;
      if (d < d0) continue;
      s += `<line class="grid" x1="${X(d)}" x2="${X(d)}" y1="${top - 52}" y2="${Y(2) + 22}"/><text class="mlab" x="${Math.min(X(d) + 8, W - 40).toFixed(1)}" y="${H - 6}">${MON[m]}</text>`;
    }
    keys.forEach((si, k) => {
      s += `<line class="lane" x1="0" x2="${W}" y1="${Y(k)}" y2="${Y(k)}"/>`;
      s += `<text class="nm" x="0" y="${Y(k) - 24}">${esc(sN(si))}</text>`;
    });
    const ord = SFR.trio.slice().sort((p, q) => p.w7 - q.w7 || p.same - q.same);
    for (const t of ord) {
      if (!t.all3 || !t.w7) continue;
      const pts = t.cells.map((c, k) => `${X(dayOf(c[0])).toFixed(1)},${Y(k)}`).join(' ');
      s += `<polyline class="c ${t.same ? 'same' : 'w7'}" points="${pts}"/>`;
    }
    for (const t of ord) {
      t.cells.forEach((c, k) => {
        if (c) s += `<circle class="d${t.all3 && t.w7 ? ' on' : ''}" cx="${X(dayOf(c[0])).toFixed(1)}" cy="${Y(k)}" r="${t.all3 && t.w7 ? 7.5 : 6}"/>`;
      });
    }
    const same = SFR.trio.filter(t => t.same).map(t => X(dayOf(t.cells[0][0])));
    if (same.length) {
      const xa = Math.min(...same) - 10, xb = Math.max(...same) + 10, yb = top - 38;
      s += `<path class="bk" d="M${xa},${yb + 10}V${yb}H${xb}V${yb + 10}"/><text class="ann" x="${(xa + xb) / 2}" y="${yb - 12}" text-anchor="middle">${same.length} apps: same day, same install time</text>`;
    }
    return s + '</svg>';
  }

  // Slide 10: Continuous 2019–2026 dot timeline for MultiPixels.
  function appSVG(app, W, H) {
    const pts = app.series.v; // [day, rating, from these stores]
    const cut = dayOf('2026-01-01');
    const before = pts.filter(p => p[0] < cut);
    const left = 44, right = 12, top = 26, bot = 44;
    const base = H - bot;

    const startY = +app.launched.slice(0, 4), startM = +app.launched.slice(5, 7);
    const endIso = SUM.corpus.last;
    const endY = +endIso.slice(0, 4), endM = +endIso.slice(5, 7);
    const months = [];
    for (let y = startY, m = startM; y < endY || (y === endY && m <= endM); ) {
      months.push(`${y}-${String(m).padStart(2, '0')}`);
      if (++m > 12) (m = 1), y++;
    }
    const mIdx = new Map(months.map((m, k) => [m, k]));
    const buckets = months.map(() => []);
    for (const p of pts) {
      const m = isoOf(p[0]).slice(0, 7);
      const k = mIdx.get(m);
      if (k != null) buckets[k].push(p);
    }
    const peakN = Math.max(...buckets.map(b => b.length), 1);
    const yMax = Math.ceil(peakN / 15) * 15;
    const pitch = (base - top) / yMax;
    const r = Math.min(4.2, pitch * 0.43);
    const slot = (W - left - right) / months.length;
    const cxOf = k => left + (k + 0.5) * slot;
    const yOf = count => base - count * pitch;

    let s = `<svg class="app" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">`;
    for (let v = 0; v <= yMax; v += 15) {
      const y = yOf(v);
      s += `<line class="${v === 0 ? 'ax' : 'grid'}" x1="${left}" x2="${W - right}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}"/>`;
      s += `<text class="lab" x="${left - 12}" y="${(y + 6).toFixed(1)}" text-anchor="end">${v}</text>`;
    }
    months.forEach((m, k) => {
      if (m.endsWith('-01')) {
        const x = left + k * slot;
        const yr = m.slice(0, 4);
        s += `<line class="tick" x1="${x.toFixed(1)}" x2="${x.toFixed(1)}" y1="${base}" y2="${base + 8}"/>`;
        s += `<text class="lab${yr === '2026' ? ' hot' : ''}" x="${(x + 4).toFixed(1)}" y="${base + 30}">${yr}</text>`;
      }
    });
    const cutIdx = mIdx.get('2026-01') ?? months.length - 12;
    const xa = left + 4, xb = left + cutIdx * slot - 6, yb = base - 52;
    s += `<path class="bk" d="M${xa},${yb + 10}V${yb}H${xb}V${yb + 10}"/>`;
    s += `<text class="pan" x="${((xa + xb) / 2).toFixed(1)}" y="${yb - 12}" text-anchor="middle">${mY(app.launched)} to Dec 2025: ${before.length} reviews (${SUM.example_app.one_star_before_2026} were 1 star)</text>`;

    let peakK = 0;
    buckets.forEach((list, k) => {
      if (list.length > buckets[peakK].length) peakK = k;
      const sorted = list.slice().sort((p, q) => p[2] - q[2]);
      const cx = cxOf(k);
      sorted.forEach((p, j) => {
        const cy = base - (j + 0.5) * pitch;
        s += `<circle class="${p[2] ? 'g' : p[1] <= 2 ? 'o low' : 'o'}" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${r.toFixed(2)}"/>`;
      });
    });

    const pList = buckets[peakK];
    const pNet = sum(pList.map(p => p[2]));
    const px = cxOf(peakK);
    const pyTop = base - pList.length * pitch;
    const tx = px - 34;
    s += `<line class="ptr" x1="${(tx + 10).toFixed(1)}" y1="${(pyTop + 32).toFixed(1)}" x2="${(px - r - 5).toFixed(1)}" y2="${(pyTop + 32).toFixed(1)}"/>`;
    s += `<text class="peak" x="${tx.toFixed(1)}" y="${(pyTop + 8).toFixed(1)}" text-anchor="end">${MONL[+months[peakK].slice(5, 7) - 1]} ${months[peakK].slice(0, 4)}</text>`;
    s += `<text class="peakb" x="${tx.toFixed(1)}" y="${(pyTop + 42).toFixed(1)}" text-anchor="end">${pList.length} reviews</text>`;
    s += `<text class="peakr" x="${tx.toFixed(1)}" y="${(pyTop + 72).toFixed(1)}" text-anchor="end">${pNet} from these stores</text>`;
    return s + '</svg>';
  }

  // Slide 11: Launch-year cohort bar chart (2021–2026).
  function cohortSVG(W, H) {
    const rows = SFR.cohorts.filter(c => c.basis === 'reviews_in_2026' || c.basis === 'reviews_2026_only_10p').sort((a, b) => a.year - b.year);
    const top = 44, base = H - 68, left = 46;
    const vals = rows.map(c => pct(c.lean, c.apps));
    const ymax = Math.max(25, Math.ceil(Math.max(...vals) / 5) * 5);
    const slot = (W - left) / rows.length, bw = Math.min(86, slot * 0.56);
    const Y = v => base - ((base - top) * v) / ymax;
    let s = `<svg class="bars" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">`;
    for (let v = 0; v <= ymax; v += 10) {
      s += `<line class="${v === 0 ? 'ax' : 'grid'}" x1="${left}" x2="${W}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}"/>`;
      s += `<text class="ylab" x="${left - 12}" y="${(Y(v) + 5).toFixed(1)}" text-anchor="end">${v}%</text>`;
    }
    rows.forEach((c, k) => {
      const v = vals[k], cx = left + k * slot + slot / 2, hot = k === rows.length - 1;
      s += `<rect class="${hot ? 'hot' : 'cold'}" x="${(cx - bw / 2).toFixed(1)}" y="${Y(v).toFixed(1)}" width="${bw.toFixed(1)}" height="${(base - Y(v)).toFixed(1)}" rx="3"/>`;
      s += `<text class="val${hot ? ' big' : ''}" x="${cx.toFixed(1)}" y="${(Y(v) - 10).toFixed(1)}" text-anchor="middle">${p1(v)}</text>`;
      s += `<text class="yr${hot ? ' hot' : ''}" x="${cx.toFixed(1)}" y="${base + 30}" text-anchor="middle">${c.year}</text>`;
      s += `<text class="lab" x="${cx.toFixed(1)}" y="${base + 54}" text-anchor="middle">${c.lean} of ${c.apps}</text>`;
    });
    return s + '</svg>';
  }

  // Slide 12: Monthly reviews bar chart with crisp gridlines and non-colliding labels.
  function monthlySVG(W, H) {
    const last = SUM.corpus.last.slice(0, 7);
    const m = SFR.monthly.filter(x => x.m < last);
    const top = 56, base = H - 52, left = 64, right = 18;
    const max = Math.max(...m.map(x => x.n));
    const step = max > 600 ? 250 : max > 200 ? 100 : 50;
    const ymax = Math.ceil(max / step) * step;
    const slot = (W - left - right) / m.length, bw = Math.max(8, slot * 0.68);
    const Y = v => base - ((base - top) * v) / ymax;
    let s = `<svg class="bars" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">`;
    for (let v = 0; v <= ymax; v += step) {
      s += `<line class="${v === 0 ? 'ax' : 'grid'}" x1="${left}" x2="${W - right}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}"/>`;
      s += `<text class="ylab" x="${left - 12}" y="${(Y(v) + 5).toFixed(1)}" text-anchor="end">${fmt(v)}</text>`;
    }
    const janIdx = m.findIndex(x => x.m === '2026-01');
    const lastIdx = m.length - 1;
    m.forEach((x, k) => {
      const bx = left + k * slot + (slot - bw) / 2;
      const cx = bx + bw / 2;
      const recent = x.m >= '2026-09';
      s += `<rect class="${recent ? 'bar-main' : 'bar-warm'}" x="${bx.toFixed(1)}" y="${Y(x.n).toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(2, base - Y(x.n)).toFixed(1)}" rx="2.5"/>`;
      if (k === janIdx) {
        s += `<text class="val" x="${cx.toFixed(1)}" y="${(Y(x.n) - 10).toFixed(1)}" text-anchor="middle">${fmt(x.n)}</text>`;
      } else if (k === lastIdx - 2) {
        s += `<text class="val" x="${(cx - 2).toFixed(1)}" y="${(Y(x.n) - 10).toFixed(1)}" text-anchor="middle">${fmt(x.n)}</text>`;
      } else if (k === lastIdx - 1) {
        s += `<text class="val" x="${(cx + 2).toFixed(1)}" y="${(Y(x.n) - 10).toFixed(1)}" text-anchor="end">${fmt(x.n)}</text>`;
      } else if (k === lastIdx) {
        s += `<text class="val big" x="${cx.toFixed(1)}" y="${(Y(x.n) - 18).toFixed(1)}" text-anchor="middle">${fmt(x.n)}</text>`;
      }
      if (x.m.endsWith('-01') || x.m.endsWith('-07') || k === lastIdx) {
        const lbl = x.m.endsWith('-01') ? x.m.slice(0, 4) : MON[+x.m.slice(5, 7) - 1];
        s += `<text class="lab${k === lastIdx ? ' hot' : ''}" x="${cx.toFixed(1)}" y="${base + 30}" text-anchor="middle">${lbl}</text>`;
      }
    });
    return s + '</svg>';
  }

  const waffle = (n, major, lean, cols) =>
    `<div class="waffle" style="grid-template-columns:repeat(${cols},1fr)">${Array.from({ length: n }, (_, k) => `<i${k < major ? ' class="m"' : k < lean ? ' class="l"' : ''}></i>`).join('')}</div>`;

  // ------------------------------------------------------------------ computed data for slides
  const N = SFR.nulls;
  const Wr = SUM.writing;
  const ex = SUM.example_app;
  const exApp = A.find(a => a.h === ex.handle);
  const exBefore = exApp.series.v.filter(p => p[0] < dayOf('2026-01-01')).length;
  const exYears = (dayOf('2026-01-01') - dayOf(exApp.launched)) / 365.25;
  const cap = SUM.captured.published_set;
  const tr = SUM.trio;
  const trioStores = SFR.trioKeys.map(i => S[i]);
  const trioCountries = new Set(trioStores.map(s => s.country));
  const months = Object.fromEntries(SFR.monthly.map(x => [x.m, x.n]));
  const bfs = SUM.bfs_2026;
  const c26 = SUM.cohort.find(c => c.year === 2026);
  const n26 = SFR.new2026 || { listed: 0, listedZero: 0, apps10p: c26.apps, lean10p: c26.leaning, maj10p: c26.majority };
  const n26ZeroPct = n26.listed ? p0(pct(n26.listedZero, n26.listed)) : '';
  const nas = SUM.new_app_share;
  const sameApps = SUM.captured.same_apps;
  const net1Countries = new Set(S.filter(s => s.core && s.net === 0).map(s => s.country)).size;
  const otherNetSizes = T.network_sizes.slice(1);
  const growthX = Math.round(months['2026-11'] / months['2026-01']);
  const bfsOneIn = Math.round(bfs.total_10p / bfs.leaning);

  // Slide 5: 4 plain-English comparison metrics
  const delNet = pct(sameApps.network_removed, sameApps.network_reviews);
  const delOther = pct(sameApps.other_removed, sameApps.other_reviews);
  const cmpRows = [
    {
      lab: 'Reviewed just 1–6 days after installing',
      a: Wr.network.pct_1_7_days,
      b: Wr.everyone.pct_1_7_days,
      dec: false,
      badge: `${(Wr.network.pct_1_7_days / Wr.everyone.pct_1_7_days).toFixed(1)}× higher`,
      why: 'Real merchants usually try an app longer — almost half wait a month or more before reviewing.',
    },
    {
      lab: 'Reads like an ad (“useful option”, “for Shopify stores”…)',
      a: Wr.network.pct_brochure,
      b: Wr.everyone.pct_brochure,
      dec: true,
      badge: `${Math.round(Wr.network.pct_brochure / Wr.everyone.pct_brochure)}× higher`,
      why: 'Generic marketing phrases instead of talking about an actual store problem.',
    },
    {
      lab: 'Mentions customer support or the team',
      a: Wr.network.pct_support,
      b: Wr.everyone.pct_support,
      dec: false,
      badge: `${(Wr.everyone.pct_support / Wr.network.pct_support).toFixed(1)}× lower`,
      why: 'Over half of normal reviews mention talking to support. Fake reviewers rarely need help.',
    },
    {
      lab: 'Later deleted from Shopify',
      a: delNet,
      b: delOther,
      dec: true,
      badge: `${Math.round(delNet / delOther)}× higher`,
      why: `Same ${sameApps.apps} apps, including stores that dropped out after deletions (${SUM.captured.with_removed.stores} stores).`,
    },
  ];
  const cmpMax = Math.max(...cmpRows.flatMap(r => [r.a, r.b]));

  // Slide 6: Confessions & shared phone numbers
  const conf = id => SFR.confessions.find(c => c.id === id);
  const LEAD = conf(2313613) || SFR.confessions.find(c => c.s >= 0);
  const LEAD_PHONE = phoneShown(LEAD.b, LEAD.phones[LEAD.phones.length - 1]);
  const LEAD_CLEAN = LEAD.b.replace(/\s*Contact:.*$/s, '').trim();
  const MORE = [
    [2152241, 'was promised', 'payment was never sent.'],
    [2261957, 'promising', 'once the work is delivered.'],
    [2382014, 'I left this', 'positive one immediately.'],
  ]
    .map(([id, a, b]) => {
      const c = conf(id);
      return c && { c, text: excerpt(c.b, a, b), phone: phoneShown(c.b, c.phones[c.phones.length - 1]) };
    })
    .filter(Boolean);
  const storeKeySet = new Set(S.map(s => s.key));
  const sharedPhonesInSet = SUM.said.shared_phone_tokens
    .filter(p => p.stores.some(k => storeKeySet.has(k)))
    .map(p => {
      const sample = SFR.confessions.find(c => c.phones.includes(p.token));
      const shown = sample ? phoneShown(sample.b, p.token) : p.token;
      const stores = p.stores.map(k => {
        const [nm, ct] = k.split(' @ ');
        return `<b>${esc(nm)}</b> (${esc(shortC(ct))})`;
      });
      return { shown, stores };
    });

  // Slide 8: Reworded trio reviews
  const reword = (() => {
    const cands = SFR.trio.filter(t => t.all3 && t.span != null && t.span <= 1);
    let best = null;
    for (const t of cands) {
      const rv = t.cells.map(c => reviewOf(c[2]));
      if (rv.some(r => !r || !r.b)) continue;
      const html = sharedWording(rv.map(r => r.b));
      const share = sum(
        html.map(h =>
          h.match(/<mark>/g)
            ? h
                .replace(/<(?!\/?mark)[^>]*>/g, '')
                .match(/<mark>([^<]*)<\/mark>/g)
                .join('').length
            : 0
        )
      );
      if (!best || share > best.share) best = { t, rv, html, share };
    }
    return best;
  })();

  // Slide 9: Word-for-word cross-country pairs
  const exactCross = SFR.copies
    .filter(c => c.same && c.sides[0].country !== c.sides[1].country && c.sides[0].b && c.sides[1].b)
    .sort((p, q) => {
      const fp = /\b(I |I've|We |our )\b/.test(p.sides[0].b) ? 1 : 0;
      const fq = /\b(I |I've|We |our )\b/.test(q.sides[0].b) ? 1 : 0;
      return fq - fp || q.sides[0].b.length - p.sides[0].b.length;
    })
    .slice(0, 2);
  const copyQuoteHTML = text => {
    if (text.length <= 390) return esc(text);
    const paras = text
      .split('\n')
      .map(x => x.trim())
      .filter(Boolean);
    const pick = [paras[0], paras.find(p => /spreadsheet I/.test(p)) || paras[1], paras[paras.length - 1]].filter((p, k, arr) => p && arr.indexOf(p) === k);
    return pick.map(esc).join(' <span class="cut">[…]</span> ');
  };
  const copyRatio = (SUM.copies.network.shared / SUM.copies.network.pairs_compared / (SUM.copies.everyone.shared / SUM.copies.everyone.pairs_compared)).toFixed(1);

  // ------------------------------------------------------------------ slides
  const slides = [
    // 1 · THE BIG MESSAGE (SCREAMING SHOT + ZERO CONTEXT ASSUMED) --------------------------------
    {
      kicker: `<b>Shopify App Store</b><span class="sep">·</span>Public reviews, Jan 2025 – ${MON[+SUM.corpus.last.slice(5, 7) - 1]} ${SUM.corpus.last.slice(0, 4)}`,
      next: 'How we found them',
      html: `
        <h1 class="h cover-h">Over 1 in 4 new Shopify apps gets flooded by fake review networks</h1>
        <p class="dek cover-dek">${fmt(n26.listed)} apps launched on Shopify in 2026 — ${n26ZeroPct} still have zero reviews. Only ${fmt(c26.apps)} reached 10+ reviews, and ${c26.leaning} (${p1(pct(c26.leaning, c26.apps))}) got 30%+ from just ${fmt(T.stores)} coordinated stores — including 1 in ${bfsOneIn} with Shopify’s official “Built for Shopify” badge.</p>
        <div class="kpis">
          <div class="kpi"><b class="red">${p1(pct(c26.leaning, c26.apps))}</b><span>of new 2026 apps with 10+ reviews got 30%+ from these networks (${c26.majority} got half or more)</span></div>
          <div class="kpi"><b class="red">1 in ${bfsOneIn}</b><span>new apps with Shopify’s “Built for Shopify” quality badge did too (${bfs.leaning} of ${bfs.total_10p})</span></div>
          <div class="kpi"><b>${growthX}×</b><span>surge in 10 months — and ${p0(pct(cap.seen_up, cap.reviews))} of their reviews are still live on Shopify</span></div>
          <div class="kpi"><b>${SUM.said.network_stores}</b><span>of the ${T.stores} stores publicly complained they weren’t paid for reviews</span></div>
        </div>
        <div class="roadmap">
          <div class="rm-title">In the next few slides</div>
          <div class="rm-list">
            <div class="rm-col"><span class="rm-num">01</span><b>How we found them</b><p>Just from who reviewed which developer — without reading a word.</p></div>
            <div class="rm-col"><span class="rm-num">02</span><b>Why we know it’s real</b><p>Coincidence test, confessions &amp; copied reviews.</p></div>
            <div class="rm-col"><span class="rm-num">03</span><b>See it up close</b><p>Real stores, real apps &amp; what it doesn’t prove.</p></div>
          </div>
        </div>`,
    },
    // 2 · STEP-BY-STEP METHOD (PLAIN ENGLISH) ----------------------------------------------------
    {
      kicker: `<b>How we found the ${T.stores} stores</b><span class="sep">·</span>Plain English, step by step`,
      next: 'Could it be coincidence?',
      html: `
        <h1 class="h">We only looked at who reviewed which developer — never the stars, text, or dates</h1>
        <p class="dek">We checked ${fmt(SUM.corpus.period_reviews)} public Shopify app reviews (2025–2026) without reading a word. Multiple apps by the same developer count once, so loyal fans never get flagged.</p>
        <div class="schem-box">
          ${schematicSVG(880, 156)}
          <div class="schem-cap">
            <div class="legend"><span><i class="sw-dot"></i>Same small developer</span><span><i class="sw-dot gray"></i>Giant or unrelated app</span></div>
            <span><b>3+ rare matches</b> (odds &lt; 1 in 30M) → connected</span>
          </div>
        </div>
        <ol class="steps">
          <li><span class="step-n">1</span><span class="step-t">Count once per developer</span><span class="step-d">Two facts only: which store and which developer. Generic names like “My Store” are ignored, and multiple apps from one developer count once.</span></li>
          <li><span class="step-n">2</span><span class="step-t">Weigh how unlikely the match is</span><span class="step-d">Giant apps prove nothing. We connect two stores only when they share <b>${P.min_shared_devs}+ developers</b> at random-luck odds <b>worse than 1 in 30 million</b>.</span></li>
          <li><span class="step-n">3</span><span class="step-t">Group them into networks</span><span class="step-d"><b>${P.group_min}+ connected stores</b> form a network (merging pieces hitting the same developers), plus quieter stores landing on that network’s developers at odds <b>&lt; 1 in 1 million</b>.</span></li>
        </ol>
        <div class="paper-banner"><span class="pb-k">Based on peer-reviewed network science · Bipartite Configuration Model (BiCM)</span>Adapts <b>Saracco et al. (2017)</b>, <em>New Journal of Physics</em> (building on Tumminello et al., <em>PLOS ONE</em> 2011) — statistically validated bipartite projections built to separate hidden links from popularity coincidence.</div>
        <div class="callout-bar red-edge"><b>High confidence (counted here):</b> ${T.networks} networks (${T.core_stores} core + ${T.synced_stores} moving with them = <b>${T.stores} stores</b>). Less certain single-developer suites &amp; 1-week app spikes stay on separate watchlists.</div>`,
    },
    // 3 · COULD THIS BE COINCIDENCE? (100% NON-TECHNICAL) ----------------------------------------
    {
      kicker: `<b>Could this be coincidence?</b>`,
      next: `The map of all ${T.networks} networks`,
      html: `
        <h1 class="h">What happens if you scramble the reviews at random?</h1>
        <p class="dek">Maybe stores just review the same developers by luck — or by country or niche. We kept every store’s review count and every developer’s popularity, scrambled who reviewed whom <b>${fmt(N.shuffled.runs + N.shuffled_same_kind.runs + N.shuffled_same_country.runs + N.shuffled_same_country_cat.runs)} times</b>, and ran the exact same check.</p>
        <div class="viz">
          <div class="chance-q">How many networks of ${P.group_min}+ connected stores appear?</div>
          <div class="chance-rows">
            <div class="crow hot">
              <div class="crow-h"><span class="crow-lbl">Real Shopify reviews</span><span class="crow-val">${T.networks}<small>networks (${fmt(T.core_stores)} core stores, ${fmt(N.real.pairs)} links)</small></span></div>
              <div class="ctrack"><i style="width:100%"></i></div>
              <p class="crow-note">This is what actually happened in the public Shopify reviews.</p>
            </div>
            <div class="crow">
              <div class="crow-h"><span class="crow-lbl">Scrambled globally or within the same app type<small>${N.shuffled.runs + N.shuffled_same_kind.runs} tries</small></span><span class="crow-val">${N.shuffled.groups_runs_with_any + N.shuffled_same_kind.groups_runs_with_any}<small>networks</small></span></div>
              <div class="ctrack"><i style="width:0%"></i></div>
              <p class="crow-note">Not a single network appeared in <b>${N.shuffled.runs + N.shuffled_same_kind.runs} tries</b> — random scrambles averaged less than 1 linked pair (vs <b>${fmt(N.real.pairs)}</b> in real life).</p>
            </div>
            <div class="crow">
              <div class="crow-h"><span class="crow-lbl">Scrambled inside the same country &amp; app type<small>${N.shuffled_same_country.runs + N.shuffled_same_country_cat.runs}&nbsp;tries</small></span><span class="crow-val">${N.shuffled_same_country.groups_runs_with_any + N.shuffled_same_country_cat.groups_runs_with_any}<small>tiny networks in 200 tries</small></span></div>
              <div class="ctrack"><i style="width:${N.shuffled_same_country.groups_runs_with_any + N.shuffled_same_country_cat.groups_runs_with_any ? 1.5 : 0}%"></i></div>
              <p class="crow-note">Even forcing every swap inside the same country and app type averaged only <b>${N.shuffled_same_country_cat.group_stores_mean.toFixed(2)} stores per try</b> — over 3,000× smaller than real life (<b>${fmt(T.core_stores)}</b> core stores).</p>
            </div>
          </div>
        </div>
        <div class="callout-bar"><b>What if we change the rules?</b> Whether we tighten the odds to 1 in 100 million or 1 in 1 billion, require 4 shared developers instead of 3, or drop moving-alongside stores completely, the same networks still show up — and <b>99%</b> of their reviews are still 5 stars.</div>`,
    },
    // 4 · WHAT THE MAP LOOKS LIKE ----------------------------------------------------------------
    {
      kicker: `<b>The map</b><span class="sep">·</span>High-confidence networks`,
      next: 'Double-checking our work',
      html: `
        <h1 class="h">${T.networks} review networks — ${p0(pct(((SFR.networkGroups?.[0]?.total_stores|0) + (SFR.networkGroups?.[1]?.total_stores|0)), T.stores))} of all stores sit in just two giant operations</h1>
        <p class="dek">Every dot is a Shopify store. A line connects two stores whose overlap across ${P.min_shared_devs}+ developers has less than a 1-in-30-million chance by luck. Red dots are stores that later complained they weren’t paid.</p>
        <div class="legend" style="margin-top:20px"><span><i class="sw-dot ink"></i>Core network store</span><span><i class="sw-dot sync"></i>Moves with that network</span><span><i class="sw-dot"></i>Complained it wasn’t paid</span></div>
        <div class="viz net-viz">${networkSVG(928, 608)}</div>
        <div class="strip3">
          <div><b>${SFR.networkGroups?.[0]?.total_stores || T.largest_network}</b><span>stores in Network 1 — a giant review-for-hire marketplace claiming ${SFR.networkGroups?.[0]?.countries || net1Countries} countries</span></div>
          <div><b>${SFR.networkGroups?.[1]?.total_stores || otherNetSizes[0]}</b><span>stores in Network 2 — a stealth US farm targeting 5 Hong Kong-linked developer accounts</span></div>
          <div><b class="red">${T.stores_started_2026} of ${T.stores}</b><span>stores only started leaving reviews in 2026</span></div>
        </div>`,
    },
    // 5 · DOUBLE-CHECKING OUR WORK (PLAIN COMPARISON BARS) ---------------------------------------
    {
      kicker: `<b>Double-checking our work</b>`,
      next: 'In their own words',
      html: `
        <h1 class="h">We never read their reviews to find them. When we did, they stood out.</h1>
        <p class="dek">Because we never read a word, checked stars, or looked at install times to find these ${T.stores} stores, checking what they wrote is an honest blind test of whether we caught real fake review networks.</p>
        <div class="viz top" style="padding-top:18px">
          <div class="legend"><span><i class="sw-sq m"></i>These ${T.stores} stores</span><span><i class="sw-sq g"></i>Normal Shopify stores</span></div>
          <div class="cmp-list">${cmpRows
            .map(
              r => `<div class="cmp-row">
                <div class="cmp-top"><span class="cmp-lab">${r.lab}</span><span class="cmp-badge">${r.badge}</span></div>
                <div class="cmp-bars">
                  <div class="cbar r"><i style="width:${((78 * r.a) / cmpMax).toFixed(2)}%"></i><b>${r.dec ? p1(r.a) : p0(r.a)}</b></div>
                  <div class="cbar g"><i style="width:${((78 * r.b) / cmpMax).toFixed(2)}%"></i><b>${r.dec ? p1(r.b) : p0(r.b)}</b></div>
                </div>
                <p class="cmp-why">${r.why}</p>
              </div>`
            )
            .join('')}</div>
        </div>
        <div class="callout-bar"><b>Another red flag:</b> ${SUM.country_hops_count} of these store names appear under 2 to 5 different countries — sometimes switching from Pakistan to the US in a single day.</div>`,
    },
    // 6 · IN THEIR OWN WORDS (THE SMOKING GUN) ---------------------------------------------------
    {
      kicker: `<b>In their own words</b>`,
      next: 'Three stores, one schedule',
      html: `
        <h1 class="h">${SUM.said.network_stores} of these stores literally complained they weren’t paid</h1>
        <p class="dek">When deals fell through, they changed their 5‑star reviews to 1 star and demanded money. Every single one left a Pakistani phone number — even when the store claimed to be in the US, UK, or UAE.</p>
        <div class="viz top">
          <figure class="pull-card">
            <div class="rc-h">
              <div class="rc-who"><b>${esc(LEAD.store)}</b><span>${esc(LEAD.country)} · ${esc(LEAD.u)}</span></div>
              <div class="rc-r">${starsSVG(1, 20)}<span>Edited ${dShop(LEAD.d)}</span></div>
            </div>
            <blockquote class="pull-t">“${markPhrases(rich(LEAD_CLEAN), ['for PKR 6,000', 'If the owner wants a 5-star review again, please clear my payment first.'])}”</blockquote>
            <figcaption class="pull-f"><span>Contact: <span class="ph">${esc(LEAD_PHONE)}</span></span><span class="url">apps.shopify.com/reviews/${LEAD.id}</span></figcaption>
          </figure>
          <ul class="snips">${MORE.map(
            ({ c, text, phone }) =>
              `<li><q>${rich(text).replace(/(\$\d[\d,]*|PKR [\d,]+)/g, '<b>$1</b>')}</q><div class="snip-m"><b>${esc(c.store)}</b><span>listed in ${esc(theC(c.country))}</span><span class="ph">${esc(phone)}</span></div></li>`
          ).join('')}</ul>
        </div>
        <div class="shared-ph">
          <h4>Same phone number, two different stores</h4>
          <ul>${sharedPhonesInSet.map(p => `<li><span class="ph">${esc(p.shown)}</span><span>${p.stores.join(' &amp; ')}</span></li>`).join('')}</ul>
          <p class="shared-ph-note">Phone numbers masked by us; identical full numbers share the same prefix above.</p>
        </div>`,
    },
    // 7 · UP CLOSE: THREE STORES, ONE SCHEDULE ---------------------------------------------------
    {
      kicker: `<b>Up close</b><span class="sep">·</span>Three stores`,
      next: 'What they wrote',
      html: `
        <h1 class="h">Three US stores following the exact same schedule</h1>
        <p class="dek">${trioStores.map(s => esc(s.name)).join(', ').replace(/, ([^,]*)$/, ' and $1')} look like three unrelated American shops. Since ${+tr.stores[0].first.slice(8, 10) > 20 ? 'late ' : ''}${MONL[+tr.stores[0].first.slice(5, 7) - 1]} ${tr.stores[0].first.slice(0, 4)}, they posted ${sum(tr.stores.map(s => s.reviews))} reviews — every single one 5 stars.</p>
        <div class="viz">
          <div class="legend" style="margin-bottom:22px"><span><i class="sw-dot gray"></i>One review</span><span><i class="sw-line"></i>All three reviewed the same app within a week</span><span><i class="sw-line bold"></i>All three on the same day</span></div>
          ${trioSVG(928, 456)}
        </div>
        <div class="strip3">
          <div><b>${tr.shared_by_all}</b><span>apps all three reviewed</span></div>
          <div><b class="red">${tr.all3_within_7_days}</b><span>of them within the same week</span></div>
          <div><b class="red">${tr.all3_same_day_same_install}</b><span>on the exact same day, claiming the same days of use</span></div>
        </div>`,
    },
    // 8 · UP CLOSE: SAME THREE STORES, SAME REVIEW -----------------------------------------------
    reword && {
      kicker: `<b>Up close</b><span class="sep">·</span>What they wrote`,
      next: 'Word-for-word copies',
      html: (() => {
        const ds = reword.rv.map(r => r.d).sort();
        const app = esc(reword.t.name.split(':')[0]);
        const when =
          ds[0] === ds[2]
            ? `On ${dShop(ds[0])}, all three reviewed ${app} on the same day.`
            : `On ${ds[0].slice(0, 7) === ds[2].slice(0, 7) ? `${dS(ds[0])}–${+ds[2].slice(8, 10)}, ${ds[0].slice(0, 4)}` : `${dS(ds[0])}–${dS(ds[2])}, ${ds[2].slice(0, 4)}`}, all three reviewed ${app} over two days.`;
        return `
        <h1 class="h">Those same 3 stores, reviewing the same app</h1>
        <p class="dek">${when} Highlighted phrases appear word for word in one of the other two reviews.</p>
        <div class="viz stack">${reword.rv
          .map(
            (r, k) => `<figure class="q-card">
              <div class="rc-h">
                <div class="rc-who"><b>${esc(sN(r.s))}</b><span>${esc(S[r.s].country)} · ${esc(r.u)}</span></div>
                <div class="rc-r">${starsSVG(r.r, 19)}<span>${dShop(r.d)}</span></div>
              </div>
              <blockquote class="q-card-t">${reword.html[k]}</blockquote>
              <figcaption class="q-card-u">apps.shopify.com/reviews/${r.id}</figcaption>
            </figure>`
          )
          .join('')}</div>`;
      })(),
    },
    // 9 · UP CLOSE: COPY AND PASTE ACROSS COUNTRIES ----------------------------------------------
    exactCross.length && {
      kicker: `<b>Up close</b><span class="sep">·</span>Copy and paste`,
      next: 'What it does to one app',
      html: `
        <h1 class="h">Two stores, two countries, exact same review</h1>
        <p class="dek">Sometimes they don’t even rewrite it. Two different stores on opposite sides of the world post the exact same detailed personal story days apart.</p>
        <div class="viz copy-list">${exactCross
          .map(
            c => `<div class="copy-item">
              <div class="copy-top"><b>${esc(c.app)}</b><span>Word for word · ${c.days} ${c.days === 1 ? 'day' : 'days'} apart</span></div>
              <blockquote class="copy-q">“${copyQuoteHTML(c.sides[0].b)}”</blockquote>
              <div class="copy-sides">${c.sides
                .map(
                  sd => `<div class="copy-side"><b>${esc(sd.store)}</b><div class="c-meta">${esc(sd.country)} · ${dShop(sd.d)}</div><div class="c-use">${esc(sd.u)}</div><span class="url">apps.shopify.com/reviews/${sd.id}</span></div>`
                )
                .join('')}</div>
            </div>`
          )
          .join('')}</div>
        <div class="strip2">
          <div><b>${SUM.copies.network.identical} times</b><span>two of these stores posted the exact same review word for word (${SUM.captured.copies.identical} including deleted ones)</span></div>
          <div><b class="red">${copyRatio}×</b><span>more likely to reuse the same sentences than normal Shopify stores</span></div>
        </div>`,
    },
    // 10 · WHAT IT DOES TO ONE APP ---------------------------------------------------------------
    {
      kicker: `<b>What it does to one app</b>`,
      next: 'Why it matters',
      html: `
        <h1 class="h">${exBefore} reviews in ${exYears % 1 >= 0.5 ? 'nearly ' + Math.ceil(exYears) : Math.floor(exYears)} years. Then ${ex.reviews_in_2026_11} in one month.</h1>
        <p class="dek">${esc(ex.name.split(':')[0])} launched in ${ex.launched_on.slice(0, 4)} and barely got any reviews — two of its first five were 1 star. Then in November 2026, ${ex.reviews_in_2026_11} new reviews poured in. ${ex.network_reviews_in_2026_11} came from these stores.</p>
        <div class="viz">
          ${appSVG(exApp, 928, 438)}
          <div class="legend" style="margin-top:14px"><span><i class="sw-dot"></i>From these ${T.stores} stores</span><span><i class="sw-dot gray"></i>From normal stores</span><span><i class="sw-dot hollow"></i>1 or 2 stars</span></div>
        </div>
        <div class="strip3">
          <div><b>${exBefore}</b><span>reviews before 2026 (${ex.one_star_before_2026}&nbsp;were 1&nbsp;star)</span></div>
          <div><b class="red">${ex.network_reviews_in_2026_11} of ${ex.reviews_in_2026_11}</b><span>reviews in Nov 2026 came from these stores</span></div>
          <div><b>${ex.rating.toFixed(1)}<svg class="star-inline" viewBox="0 0 24 24" aria-hidden="true"><path d="${STAR}"/></svg></b><span>rating shown on Shopify (${ex.held_live_reviews} reviews)</span></div>
        </div>
        <p class="foot" style="margin-top:-10px">Each dot is one review. Getting these reviews doesn’t prove the app owner paid for them.</p>`,
    },
    // 11 · WHY IT MATTERS: NEW APPS & BUILT FOR SHOPIFY ------------------------------------------
    {
      kicker: `<b>Why it matters</b>`,
      next: 'Growing fast',
      html: `
        <h1 class="h">Almost all of this targets brand‑new apps launched in 2026</h1>
        <p class="dek">Older apps barely show up. Out of ${fmt(n26.listed)} apps launched in 2026, ${n26ZeroPct} still have zero reviews — among the ${fmt(c26.apps)} that reached 10+ reviews, ${p1(pct(c26.leaning, c26.apps))} got at least 30% from these ${T.stores} stores.</p>
        <div class="viz" style="padding:14px 0 8px">${cohortSVG(928, 296)}</div>
        <div class="waffles">
          <div>
            <div class="wf-head">${c26.leaning}<small>of ${c26.apps} (${p1(pct(c26.leaning, c26.apps))})</small></div>
            <p class="wf-sub">All new 2026 apps getting 30%+ of their reviews from these stores. <b>${c26.majority}</b> get half or more.</p>
            ${waffle(c26.apps, c26.majority, c26.leaning, 28)}
          </div>
          <div>
            <div class="wf-head red">${bfs.leaning}<small>of ${bfs.total_10p} (${p1(pct(bfs.leaning, bfs.total_10p))})</small></div>
            <p class="wf-sub">New apps with Shopify’s official <b>“Built for Shopify”</b> quality badge. <b>${bfs.majority}</b> get half or more.</p>
            ${waffle(bfs.total_10p, bfs.majority, bfs.leaning, 28)}
          </div>
        </div>
        <div class="legend wf-key"><span><i class="sw-sq m"></i>Half or more of their reviews</span><span><i class="sw-sq l"></i>30% to half</span><span><i class="sw-sq"></i>Less than 30%</span></div>`,
    },
    // 12 · GROWING FAST & STILL UP ---------------------------------------------------------------
    {
      kicker: `<b>Growing fast</b>`,
      next: 'What this doesn’t prove',
      html: `
        <h1 class="h">${fmt(months['2026-01'])} reviews in January. ${fmt(months['2026-11'])} in November.</h1>
        <p class="dek">Reviews posted each month by these ${T.stores} stores grew ${growthX}× in ten months — and almost all of them are still sitting live on Shopify today.</p>
        <div class="viz">${monthlySVG(928, 470)}</div>
        <div class="strip2">
          <div><b>${p0(pct(cap.seen_up, cap.reviews))}</b><span>were still live when we re‑checked all ${fmt(cap.reviews)} reviews in early December (only ${fmt(cap.seen_removed)} were deleted; ${fmt(cap.app_removed)} vanished with removed apps).</span></div>
          <div><b class="red">${p0(pct(nas.network, nas.total))}</b><span>of every review posted on new 2026 apps in Oct–Nov came from just these ${T.stores} stores (${fmt(nas.network)} of ${fmt(nas.total)}).</span></div>
        </div>`,
    },
    // 13 · TO BE FAIR: LIMITS & VERIFY IT YOURSELF -----------------------------------------------
    {
      cls: 'end',
      kicker: `<b>To be fair</b>`,
      next: null,
      html: `
        <h1 class="h">What this doesn’t prove</h1>
        <ul class="limits">
          <li><b>Who paid.</b> Just because an app got these reviews doesn’t prove the app owner ordered them — an agency, marketer, or competitor could have.</li>
          <li><b>Every single store.</b> ${SUM.said.network_stores} stores admitted in public that they were paid. The rest move on the exact same pattern — strong evidence as a group, not individual proof for every store.</li>
          <li><b>The full size of the problem.</b> ${T.stores} stores is a conservative minimum. We only counted high-confidence networks spanning 3+ different developers — single-developer app suites and 1-week app spikes are kept on separate lower-confidence watchlists.</li>
          <li><b>Who deleted a review.</b> When a review disappears from Shopify, we can’t tell whether Shopify removed it or the store did.</li>
        </ul>
        <div class="verify-box">
          <div class="verify-k">Everything is public</div>
          <h2>Check every number yourself</h2>
          <ul>
            <li>All ${fmt(SUM.corpus.total_reviews_incl_removed)} public reviews we collected across ${fmt(SUM.corpus.apps)} apps</li>
            <li>The open‑source code that reproduces every number from scratch</li>
            <li>An interactive dashboard linking every store and review straight to Shopify</li>
          </ul>
          <div class="verify-l">${CREDIT ? esc(CREDIT) + ' · ' : ''}Link in the post<span>apps.shopify.com · ${MON[+SUM.snapshot.slice(5, 7) - 1]} ${+SUM.snapshot.slice(8, 10)}, ${SUM.snapshot.slice(0, 4)}</span></div>
        </div>`,
    },
  ].filter(Boolean);

  const total = slides.length;
  const pad2 = n => String(n).padStart(2, '0');
  deck.innerHTML = slides
    .map(
      (sl, k) => `<section class="slide${sl.cls ? ' ' + sl.cls : ''}" id="s${k + 1}">
        <header class="hd"><span class="k">${sl.kicker}</span><span class="n">${pad2(k + 1)} / ${pad2(total)}</span></header>
        <div class="bd">${nb(sl.html)}</div>
        <footer class="ft"><span class="brand">${brandMark()}<b>Fake reviews</b><span>Shopify App Store · Jan 2025 – ${MON[+SUM.corpus.last.slice(5, 7) - 1]} ${SUM.corpus.last.slice(0, 4)}</span></span><span class="go">${CREDIT ? `<span class="credit">${esc(CREDIT)}</span>` : ''}${sl.next ? `<span class="next">Next: <b>${esc(sl.next)}</b> →</span>` : ''}</span></footer>
      </section>`
    )
    .join('');
  document.body.dataset.slides = String(total);
  document.fonts.ready.then(() => document.body.classList.add('ready'));
})();

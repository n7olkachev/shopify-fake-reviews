/* Fake review networks explorer: interactive website (index.html). Reads window.SFR from data.js
   (built by explorer/build.py from this repository's data/ and results/). No dependencies. */
(() => {
  'use strict';

  const SFR = window.SFR;
  const main = document.getElementById('main');
  if (!SFR) {
    main.innerHTML = '<p style="padding:96px 0;color:#6e6d67">data.js is missing. From the repository root, run <code>python explorer/build.py</code>.</p>';
    return;
  }
  const S = SFR.stores, A = SFR.apps, R = SFR.reviews, SUM = SFR.summary, T = SUM.totals, P = SUM.params;

  // ------------------------------------------------------------------ formatting & helpers
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const MONL = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const NF = new Intl.NumberFormat('en-US');
  const fmt = n => NF.format(n);
  const pct = (a, b) => (b ? (100 * a) / b : 0);
  const pc = (a, b, d = 1) => pct(a, b).toFixed(d) + '%';
  const p0 = v => Math.round(v) + '%';
  const p1 = v => v.toFixed(1) + '%';
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const dL = iso => (iso ? `${MON[+iso.slice(5, 7) - 1]} ${+iso.slice(8, 10)}, ${iso.slice(0, 4)}` : '');
  const dS = iso => (iso ? `${MON[+iso.slice(5, 7) - 1]} ${+iso.slice(8, 10)}` : '');
  const mL = iso => `${MONL[+iso.slice(5, 7) - 1]} ${iso.slice(0, 4)}`;
  const mS = iso => `${MON[+iso.slice(5, 7) - 1]} ${iso.slice(0, 4)}`;
  const EP = Date.parse(SFR.epoch + 'T00:00:00Z');
  const dayOf = iso => Math.round((Date.parse(iso.slice(0, 10) + 'T00:00:00Z') - EP) / 864e5);
  const isoOf = d => new Date(EP + d * 864e5).toISOString().slice(0, 10);
  const SNAP = SFR.snapshot.slice(0, 10);
  const SNAP_DAY = dayOf(SNAP);
  const plural = (n, one, many) => `${fmt(n)} ${n === 1 ? one : many || one + 's'}`;
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const sum = arr => arr.reduce((s, v) => s + v, 0);
  const onShopify = id => `https://apps.shopify.com/reviews/${id}`;
  const shortC = c => ({ 'United States': 'US', 'United Kingdom': 'UK', 'United Arab Emirates': 'UAE' })[c] || c;
  const theC = c => (/^(United |Netherlands|Philippines|Czech|Dominican|Bahamas|Maldives|Gambia)/.test(c) ? 'the ' + c : c);
  const $ = (sel, el = document) => el.querySelector(sel);
  const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
  const by = (arr, f) => {
    const m = new Map();
    for (const x of arr) {
      const k = f(x);
      let l = m.get(k);
      if (!l) m.set(k, (l = []));
      l.push(x);
    }
    return m;
  };

  // ------------------------------------------------------------------ shared UI helpers
  const STAR_PATH = 'M12 2.6l2.83 5.97 6.52.78-4.83 4.47 1.27 6.45L12 17.07l-5.79 3.2 1.27-6.45-4.83-4.47 6.52-.78z';
  const starsSVG = (n, size = 15) =>
    `<svg class="stars-svg${n <= 2 ? ' low' : ''}" width="${size * 5 + 2 * 4}" height="${size}" viewBox="0 0 ${24 * 5 + 4 * 4} 24" aria-label="${n} out of 5 stars">${[0, 1, 2, 3, 4]
      .map(k => `<path transform="translate(${k * 28} 0)" d="${STAR_PATH}" class="${k < n ? 'on' : 'off'}"/>`)
      .join('')}</svg>`;
  const netNo = r => r + 1;
  const netName = r => `Network ${r + 1}`;
  const sN = i => S[i].name;
  const aN = i => A[i].name;
  const dN = d => d || 'Unknown developer';
  const rich = t =>
    esc(t || '')
      .replace(/\[(PHONE-\d+): ([^\]]+)\]/g, (m, id, v) => `<span class="tok" data-p="${id}">${v}</span>`)
      .replace(/\[(EMAIL-\d+)(?:: ([^\]]+))?\]/g, (m, id, v) => `<span class="tok">${v || 'email hidden'}</span>`)
      .replace(/\[NAME\]/g, '<span class="tok">name hidden</span>')
      .replace(/(\d)-(star)/gi, '$1\u2011$2');
  const phoneShown = (t, token) => ((t.match(new RegExp(`\\[${token}: ([^\\]]+)\\]`)) || [])[1] || '');
  const markPhrases = (html, phrases) =>
    phrases.reduce((h, p) => {
      const needle = esc(p).replace(/(\d)-(star)/gi, '$1\u2011$2');
      return needle && h.includes(needle) ? h.replace(needle, `<mark>${needle}</mark>`) : h;
    }, html);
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
  const storeA = (i, cls = 'lnk') => `<a class="${cls}" href="#/store/${i}">${esc(sN(i))}</a>`;
  const appA = (ai, cls = 'lnk') => `<a class="${cls}" href="#/app/${encodeURIComponent(A[ai].h)}">${esc(aN(ai))}</a>`;
  const storeRef = (i, name, cls) => (i >= 0 ? storeA(i, cls) : `<span>${esc(name)}</span>`);
  const groupName = i => (S[i].core ? netName(S[i].net) : 'Moves alongside');
  const groupA = i => (S[i].core ? `<a class="lnk" href="#/network/${netNo(S[i].net)}">${netName(S[i].net)}</a>` : `<a class="lnk" href="#/stores?network=tag">moves alongside networks</a>`);
  const paperBanner = (onMethod = false) => `
    <aside class="paper-banner" aria-label="Peer-reviewed graph paper">
      <div class="pb-icon" aria-hidden="true">
        <svg viewBox="0 0 40 40" fill="none">
          <line x1="10" y1="8" x2="30" y2="8" stroke="#d2d1cb" stroke-width="1.3"/>
          <line x1="10" y1="20" x2="30" y2="8" stroke="#d2d1cb" stroke-width="1.3"/>
          <line x1="10" y1="8" x2="30" y2="20" stroke="#d03a2f" stroke-width="1.8"/>
          <line x1="10" y1="20" x2="30" y2="20" stroke="#d03a2f" stroke-width="1.8"/>
          <line x1="10" y1="8" x2="30" y2="32" stroke="#d03a2f" stroke-width="1.8"/>
          <line x1="10" y1="20" x2="30" y2="32" stroke="#d03a2f" stroke-width="1.8"/>
          <line x1="10" y1="32" x2="30" y2="32" stroke="#d2d1cb" stroke-width="1.3"/>
          <circle cx="10" cy="8" r="3.4" fill="#d03a2f"/>
          <circle cx="10" cy="20" r="3.4" fill="#d03a2f"/>
          <circle cx="10" cy="32" r="3.2" fill="#9b9a94"/>
          <rect x="26.8" y="4.8" width="6.4" height="6.4" rx="1.6" fill="#9b9a94"/>
          <rect x="26.8" y="16.8" width="6.4" height="6.4" rx="1.6" fill="#141414"/>
          <rect x="26.8" y="28.8" width="6.4" height="6.4" rx="1.6" fill="#141414"/>
        </svg>
      </div>
      <div class="pb-body">
        <div class="pb-kicker"><b>Based on peer-reviewed network science</b><span class="sep">·</span>Bipartite Configuration Model (BiCM)</div>
        <h3 class="pb-title">Not a home-grown heuristic — built on statistically validated bipartite projections</h3>
        <p class="pb-desc">Our detector adapts the <b>Bipartite Configuration Model (BiCM)</b> from <b>Saracco et al. (2017)</b>, <em>“Inferring monopartite projections of bipartite networks: an entropy-based approach”</em> (<em>New Journal of Physics</em>, building on Saracco et al., <em>Scientific Reports</em> 2015 and Tumminello et al., <em>PLOS ONE</em> 2011) — a network-science method designed to separate real hidden links from popularity coincidence, later also used to uncover coordinated bot campaigns.${onMethod ? ' Because our store–developer graph is extremely sparse (~0.02% density), we use the closed-form sparse configuration-model overlap bound and verify every cutoff empirically across 400 degree-preserving random shuffles below.' : ''}</p>
        <div class="pb-links">
          <a href="https://doi.org/10.1088/1367-2630/aa6b38" target="_blank" rel="noopener">Read Saracco et al. (2017) ↗</a>
          <a href="https://arxiv.org/abs/1607.02481" target="_blank" rel="noopener">Open-access paper on arXiv ↗</a>
          ${onMethod ? '<a href="https://doi.org/10.1038/srep10595" target="_blank" rel="noopener">Saracco et al. (2015) ↗</a><a href="https://doi.org/10.1371/journal.pone.0017994" target="_blank" rel="noopener">Tumminello et al. (2011) ↗</a>' : '<a href="#/method">Exact formula &amp; 400-shuffle validation →</a>'}
        </div>
      </div>
    </aside>`;
  const stars = r => `<span class="stars${r <= 2 ? ' low' : ''}" title="${r} out of 5 stars">${'★'.repeat(r)}<s>${'★'.repeat(5 - r)}</s></span>`;
  const GH_REPO = (() => {
    const m = /^([^.]+)\.github\.io$/i.exec(location.hostname);
    const seg = location.pathname.split('/').filter(Boolean)[0];
    return m && seg ? `https://github.com/${m[1]}/${seg}/blob/main/` : '';
  })();
  const repoLink = (path, label) => {
    const href = GH_REPO
      ? (path.endsWith('/') ? GH_REPO.replace('/blob/', '/tree/') : GH_REPO) + path
      : `../${path}`;
    const ext = GH_REPO ? ' target="_blank" rel="noopener"' : '';
    return `<a href="${href}"${ext}><code>${label || path}</code></a>`;
  };

  // ------------------------------------------------------------------ indexes
  for (const r of R) r.day = dayOf(r.d);
  const LIVE = R.filter(r => !r.x);
  const revByStore = by(R, r => r.s);
  const revByApp = by(R, r => r.a);
  const reviewById = new Map(R.map(r => [r.id, r]));
  // "together": another of the coordinated stores reviewed the same app within 7 days
  for (const list of by(LIVE, r => r.a).values()) for (const r of list) r.tog = list.some(o => o.s !== r.s && Math.abs(o.day - r.day) <= 7);
  const LINKS = new Map(S.map(s => [s.i, []]));
  for (const [a, b, n] of SFR.edges) {
    LINKS.get(a).push([b, n]);
    LINKS.get(b).push([a, n]);
  }
  const ALONG = new Map(S.map(s => [s.i, []]));
  for (const [a, b, n] of SFR.together) {
    ALONG.get(a).push([b, n]);
    ALONG.get(b).push([a, n]);
  }
  for (const m of [LINKS, ALONG]) for (const l of m.values()) l.sort((x, y) => y[1] - x[1] || x[0] - y[0]);
  const NET_IDS = [...new Set(S.filter(s => s.core).map(s => s.net))].sort((a, b) => a - b);
  const membersOf = id => S.filter(s => (id < 0 ? !s.core : s.core && s.net === id)).map(s => s.i);
  const PERIOD_MONTHS = [];
  for (let y = 2025; y <= 2026; y++) for (let m = 1; m <= 12; m++) PERIOD_MONTHS.push(`${y}-${String(m).padStart(2, '0')}`);

  const statCache = new Map();
  function groupStats(id) {
    if (statCache.has(id)) return statCache.get(id);
    const idx = membersOf(id);
    const set = new Set(idx);
    const rv = LIVE.filter(r => set.has(r.s));
    const cc = new Map();
    for (const i of idx) cc.set(S[i].country, (cc.get(S[i].country) || 0) + 1);
    let tog = 0;
    for (const list of by(rv, r => r.a).values()) for (const r of list) if (list.some(o => o.s !== r.s && Math.abs(o.day - r.day) <= 7)) tog++;
    const withH = rv.filter(r => r.h != null);
    const dates = rv.map(r => r.d).sort();
    const months = new Map(PERIOD_MONTHS.map(m => [m, 0]));
    for (const r of rv) {
      const m = r.d.slice(0, 7);
      if (months.has(m)) months.set(m, months.get(m) + 1);
    }
    const st = {
      id, idx, rv,
      n: idx.length,
      reviews: rv.length,
      apps: new Set(rv.map(r => r.a)).size,
      devs: new Set(rv.map(r => A[r.a].dev)).size,
      countries: [...cc.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])),
      five: rv.filter(r => r.r === 5).length,
      tog,
      withH: withH.length,
      week: withH.filter(r => r.h < 168).length,
      first: dates[0],
      last: dates[dates.length - 1],
      months: [...months.values()],
      paid: idx.filter(i => S[i].paid).length,
    };
    statCache.set(id, st);
    return st;
  }

  // ------------------------------------------------------------------ tooltip
  const tip = document.createElement('div');
  tip.className = 'tip';
  document.body.appendChild(tip);
  function placeTip(e) {
    const pad = 16, w = tip.offsetWidth, h = tip.offsetHeight;
    let x = e.clientX + pad, y = e.clientY + pad;
    if (x + w > innerWidth - 8) x = e.clientX - w - pad;
    if (y + h > innerHeight - 8) y = e.clientY - h - pad;
    tip.style.left = Math.max(8, x) + 'px';
    tip.style.top = Math.max(8, y) + 'px';
  }
  function showTip(e, html) {
    tip.innerHTML = html;
    tip.style.display = 'block';
    placeTip(e);
  }
  const hideTip = () => (tip.style.display = 'none');

  // ------------------------------------------------------------------ router
  let view = { name: 'overview', parts: [], anchor: '', q: new URLSearchParams() };
  let redraw = null;
  function route() {
    const [h, anchor = ''] = location.hash.replace(/^#\/?/, '').split('#');
    const qi = h.indexOf('?');
    const parts = (qi < 0 ? h : h.slice(0, qi)).split('/').filter(Boolean).map(decodeURIComponent);
    view = { name: parts[0] || 'overview', parts, anchor, q: new URLSearchParams(qi < 0 ? '' : h.slice(qi + 1)) };
    const nav = { network: 'networks', ring: 'networks', rings: 'networks', app: 'apps', store: 'stores' }[view.name] || view.name;
    $$('.nav a').forEach(a => a.classList.toggle('on', a.dataset.v === nav));
    render();
  }
  function render() {
    hideTip();
    redraw = null;
    const p = view.parts;
    const pages = {
      networks: () => pageNetworks(),
      network: () => pageNetwork(Number(p[1]) - 1),
      rings: () => pageNetworks(),
      ring: () => pageNetwork(Number(p[1]) - 1),
      apps: () => pageApps(view.q),
      app: () => pageApp(p[1]),
      stores: () => pageStores(view.q),
      store: () => pageStore(Number(p[1])),
      reviews: () => pageReviews(view.q),
      method: () => pageMethod(),
    };
    (pages[view.name] || pageOverview)();
    const h1 = $('h1', main);
    document.title = view.name === 'overview' || !h1 ? 'Fake review networks on the Shopify App Store' : h1.textContent + ' · Fake reviews';
  }
  window.addEventListener('hashchange', () => {
    route();
    if (!view.anchor) window.scrollTo(0, 0);
  });
  let resizeT;
  window.addEventListener('resize', () => {
    clearTimeout(resizeT);
    resizeT = setTimeout(() => redraw && redraw(), 120);
  });
  document.addEventListener('click', e => {
    const jump = e.target.closest('[data-jump]');
    if (jump) {
      e.preventDefault();
      const target = $('#' + jump.dataset.jump);
      if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      return;
    }
    const tr = e.target.closest('[data-href]');
    if (tr && !e.target.closest('a,button,input,select')) location.hash = tr.dataset.href;
  });

  const pageFoot = () =>
    `<footer class="pagefoot">Source: public review pages on apps.shopify.com collected through ${dL(SNAP)} (${SFR.snapshot.slice(11, 16)} UTC). Personal phone numbers and emails inside quoted reviews are masked. Every figure is generated automatically from the published dataset (${repoLink('data/')} and ${repoLink('results/')}) — see <a href="#/method">Method</a> or ${repoLink('METHODOLOGY.md')} for full technical details.</footer>`;

  // ================================================================== OVERVIEW
  function pageOverview() {
    const ex = SUM.example_app;
    const exi = A.findIndex(a => a.h === ex.handle);
    const months = Object.fromEntries(SFR.monthly.map(x => [x.m, x.n]));
    const c26 = SUM.cohort.find(c => c.year === 2026);
    const n26 = SFR.new2026 || { listed: 0, listedZero: 0, apps10p: c26.apps, lean10p: c26.leaning, maj10p: c26.majority };
    const n26ZeroPct = n26.listed ? p0(pct(n26.listedZero, n26.listed)) : '';
    const bfs = SUM.bfs_2026;
    const bfsOneIn = Math.round(bfs.total_10p / bfs.leaning);
    const cap = SUM.captured.published_set;
    const growthX = Math.round(months['2026-11'] / months['2026-01']);

    main.innerHTML = `
      <section class="hero">
        <p class="kicker"><b>Shopify App Store</b><span class="sep">·</span>Public reviews, Jan 2025 – ${mS(SUM.corpus.last)}</p>
        <h1 class="display">Over 1 in 4 new Shopify apps gets flooded by fake review networks</h1>
        <p class="dek">Online shops on Shopify rely on star ratings to pick add‑on apps. Out of ${fmt(n26.listed)} apps launched in 2026, ${n26ZeroPct} still have zero reviews — only ${fmt(c26.apps)} reached 10+ reviews, and ${c26.leaning} (${p1(pct(c26.leaning, c26.apps))}) got at least 30% of them from just ${fmt(T.stores)} coordinated stores, including 1 in ${bfsOneIn} with Shopify’s official “Built for Shopify” badge.</p>
        <div class="figs">
          <div><b class="red">${p1(pct(c26.leaning, c26.apps))}</b><span>of new 2026 apps with 10+ reviews got 30%+ from these networks (${c26.majority} got half or more)</span></div>
          <div><b class="red">1 in ${bfsOneIn}</b><span>new apps with Shopify’s “Built for Shopify” quality badge did too (${bfs.leaning} of ${bfs.total_10p})</span></div>
          <div><b>${growthX}×</b><span>surge in 10 months — and ${p0(pct(cap.seen_up, cap.reviews))} of their reviews are still live on Shopify</span></div>
          <div><b>${SUM.said.network_stores}</b><span>of the ${T.stores} stores publicly complained they weren’t paid for reviews</span></div>
        </div>
        <div class="roadmap">
          <div class="rm-title">What’s on this page</div>
          <div class="rm-list">
            <a class="rm-col" href="#/#sec-how" data-jump="sec-how"><span class="rm-num">01</span><b>How we found them</b><p>Just from who reviewed which developer — without reading a word.</p></a>
            <a class="rm-col" href="#/#sec-chance" data-jump="sec-chance"><span class="rm-num">02</span><b>Why we know it’s real</b><p>Coincidence test, confessions &amp; copied reviews.</p></a>
            <a class="rm-col" href="#/#sec-trio" data-jump="sec-trio"><span class="rm-num">03</span><b>See it up close</b><p>Real stores, real apps &amp; what this doesn’t prove.</p></a>
          </div>
          <div class="rm-raw">
            <span>Or jump straight into the raw data:</span>
            <a href="#/networks">All ${T.networks} networks</a>
            <a href="#/apps">All ${fmt(A.filter(a => !a.onlyRemoved).length)} apps</a>
            <a href="#/stores">All ${T.stores} stores</a>
            <a href="#/reviews">All ${fmt(R.length)} reviews</a>
            <a href="#/method">Full method</a>
          </div>
        </div>
      </section>
      ${secHow()}
      ${secChance()}
      ${secNetworksOverview()}
      ${secChecks()}
      ${secWords()}
      ${secTrio()}
      ${secCopies()}
      ${secApp(exi)}
      ${secImpact()}
      ${secGrowth()}
      ${secLimits()}
      ${pageFoot()}`;

    const draw = () => {
      drawNetwork($('#ovnet'), { mode: 'all' });
      drawTrio($('#trio'));
      drawAppTimeline($('#exapp'), exi, { maxH: 240, note: true });
      drawCohorts($('#cohorts'));
      drawMonthly($('#monthly'), { fullOnly: true });
    };
    draw();
    redraw = draw;
    bindQuotes();
    const more = $('#morePairs');
    if (more)
      more.onclick = () => {
        $('#pairs').innerHTML = sortedIdenticalPairs().map(copyCardHTML).join('');
        more.remove();
      };
    if (view.anchor && $('#' + view.anchor)) setTimeout(() => $('#' + view.anchor).scrollIntoView(), 0);
  }

  // ---------------------------------------------------------- 1 · How we found them
  function secHow() {
    const five = SFR.five;
    const ng = SFR.networkGroups || [];
    const top2 = ng.slice(0, 2).reduce((s, g) => s + (+g.total_stores || 0), 0);
    return `
      <section class="sec" id="sec-how">
        <div class="sec-h">
          <div class="sec-k"><b>How we found the ${T.stores} stores</b><span class="sep">·</span>Plain English, step by step</div>
          <h2>We only looked at who reviewed which developer — never the stars, text, or dates</h2>
          <p>We checked ${fmt(SUM.corpus.period_reviews)} public Shopify app reviews from 2025–2026 without reading a single word or checking a single star rating. Two strangers both reviewing a giant like Judge.me proves nothing — but two stores repeatedly reviewing the exact same tiny developers does.</p>
        </div>
        <div class="cols">
          <div class="schem-box">
            ${schematic()}
            <div class="schem-cap">
              <div class="legend"><span><i class="sw-dot"></i>Same small developer</span><span><i class="sw-dot gray"></i>Giant or unrelated app</span></div>
              <span><b>3+ rare matches</b> (odds &lt; 1 in 30M) → connected</span>
            </div>
          </div>
          <ol class="steps">
            <li><span class="step-n">1</span><span class="step-t">Count once per developer</span><span class="step-d">We only look at two facts: <b>which store</b> wrote the review and <b>which developer</b> made the app. Generic names like “My Store” are ignored, and reviewing several apps from the same developer counts once — so loyal customers of one developer never get flagged.</span></li>
            <li><span class="step-n">2</span><span class="step-t">Weigh how unlikely the overlap is</span><span class="step-d">Giant apps prove nothing, and hyper-active stores overlap more easily. So we calculate the exact chance of two stores sharing <b>${P.min_shared_devs}+ developers</b> by pure luck. Only when those odds are <b>worse than 1 in 30 million</b> do we connect them.</span></li>
            <li><span class="step-n">3</span><span class="step-t">Group them into networks</span><span class="step-d">Clusters of <b>${P.group_min}+ connected stores</b> form a network (merging pieces that target mostly the same developers). We also add quieter stores whose reviews land on that network’s developers at odds <b>worse than 1 in 1 million</b>.</span></li>
          </ol>
        </div>
        ${paperBanner(false)}
        <div class="callout-bar red-edge"><b>High confidence (counted everywhere on this site):</b> <b>${T.stores} stores</b> across <b>${T.networks} networks</b> (${T.core_stores} core stores + ${T.synced_stores} moving with them), posting ${fmt(T.reviews)} live reviews (${pc(T.five_star, T.reviews)} of them 5 stars, vs ${pc(five.others[1], five.others[0])} for normal Shopify stores). ${top2 ? `${p0(pct(top2, T.stores))} of them sit in just two giant operations.` : ''}</div>
        <div class="callout-bar" style="margin-top:10px"><b>What about less certain patterns?</b> Single developers whose apps share lots of reviewers, or a single app suddenly spiking for one week, could be fake — <em>or</em> could be a real agency, promo blast, or review pop-up. We keep those <b>completely out</b> of our ${T.stores}-store headline and publish them separately with warnings. <a href="#/method#watchlists">See the separate watchlists →</a></div>
      </section>`;
  }

  function schematic() {
    const W = 620, H = 186, x0 = 96, x1 = W - 40;
    const xs = [0, 1, 2, 3, 4].map(k => x0 + ((x1 - x0) * k) / 4);
    const yA = 48, yB = 132;
    const cols = [
      { label: 'Giant app', sub: '50,000 stores', hit: false },
      { label: 'Developer #1', sub: '40 stores', hit: true },
      { label: 'Developer #2', sub: '55 stores', hit: true },
      { label: 'Developer #3', sub: '30 stores', hit: true },
      { label: 'Other app', sub: 'not shared', hit: false },
    ];
    let s = `<svg class="schem" viewBox="0 0 ${W} ${H}" role="img" aria-label="Store A and Store B both reviewed 3 of the same small developers, while giant apps are ignored">`;
    s += `<line class="lane" x1="${x0 - 14}" x2="${x1 + 14}" y1="${yA}" y2="${yA}"/><line class="lane" x1="${x0 - 14}" x2="${x1 + 14}" y1="${yB}" y2="${yB}"/>`;
    s += `<text class="ln" x="0" y="${yA + 5}">Store A</text><text class="ln" x="0" y="${yB + 5}">Store B</text>`;
    cols.forEach((c, k) => {
      const x = xs[k];
      if (c.hit) {
        const my = (yA + yB) / 2;
        s += `<line class="cn" x1="${x}" y1="${yA}" x2="${x}" y2="${yB}"/>`;
        s += `<rect x="${x - 52}" y="${my - 17}" width="104" height="34" rx="4" fill="#f7f6f2"/>`;
        s += `<text class="cl" x="${x}" y="${my - 3}" text-anchor="middle">${c.label}</text>`;
        s += `<text class="cl2" x="${x}" y="${my + 12}" text-anchor="middle">${c.sub}</text>`;
        s += `<circle class="dot-s" cx="${x}" cy="${yA}" r="7"/><circle class="dot-s" cx="${x}" cy="${yB}" r="7"/>`;
      } else if (k === 0) {
        s += `<text class="wkl" x="${x}" y="${(yA + yB) / 2 - 4}" text-anchor="middle">${c.label}</text>`;
        s += `<text class="wkl" x="${x}" y="${(yA + yB) / 2 + 11}" text-anchor="middle">ignored</text>`;
        s += `<circle class="dot-o" cx="${x}" cy="${yA}" r="7"/><circle class="dot-o" cx="${x}" cy="${yB}" r="7"/>`;
      } else {
        s += `<text class="wkl" x="${x}" y="${H - 8}" text-anchor="middle">${c.label}</text>`;
        s += `<circle class="dot-o" cx="${x}" cy="${yA}" r="7"/>`;
      }
    });
    return s + '</svg>';
  }

  // ---------------------------------------------------------- 2 · Could this be coincidence?
  function secChance() {
    const N = SFR.nulls;
    const totRuns = N.shuffled.runs + N.shuffled_same_kind.runs + N.shuffled_same_country.runs + N.shuffled_same_country_cat.runs;
    const gCat = N.shuffled.groups_runs_with_any + N.shuffled_same_kind.groups_runs_with_any;
    const cCat = N.shuffled_same_country.groups_runs_with_any + N.shuffled_same_country_cat.groups_runs_with_any;
    return `
      <section class="sec" id="sec-chance">
        <div class="sec-h">
          <div class="sec-k"><b>Could this be coincidence?</b></div>
          <h2>What happens if you scramble the reviews at random?</h2>
          <p>Maybe stores just happen to review the same developers by luck — or because merchants in the same country or niche use similar tools. To test that, we kept every store’s real review count and every developer’s real popularity, then randomly scrambled who reviewed whom <b>${fmt(totRuns)} times</b> and ran the exact same rule.</p>
        </div>
        <div class="chance-wrap">
          <div class="chance-q">How many networks of ${P.group_min}+ connected stores show up?</div>
          <div class="chance-rows">
            <div class="crow hot">
              <div class="crow-h"><span class="crow-lbl">Real Shopify reviews</span><span class="crow-val">${T.networks}<small>networks (${fmt(T.core_stores)} core stores, ${fmt(N.real.pairs)} links)</small></span></div>
              <div class="ctrack"><i style="width:100%"></i></div>
              <p class="crow-note">This is what actually happened in the public Shopify App Store.</p>
            </div>
            <div class="crow">
              <div class="crow-h"><span class="crow-lbl">Scrambled globally or within the same app type<small>${N.shuffled.runs + N.shuffled_same_kind.runs} tries</small></span><span class="crow-val">${gCat}<small>networks</small></span></div>
              <div class="ctrack"><i style="width:0%"></i></div>
              <p class="crow-note">Not a single network appeared in <b>${N.shuffled.runs + N.shuffled_same_kind.runs} tries</b> — random scrambles averaged less than 1 linked pair (vs <b>${fmt(N.real.pairs)}</b> in real life).</p>
            </div>
            <div class="crow">
              <div class="crow-h"><span class="crow-lbl">Scrambled inside the exact same country &amp; app type<small>${N.shuffled_same_country.runs + N.shuffled_same_country_cat.runs} tries</small></span><span class="crow-val">${cCat}<small>tiny networks across 200 tries</small></span></div>
              <div class="ctrack"><i style="width:${cCat ? 1.5 : 0}%"></i></div>
              <p class="crow-note">Even forcing every swap to stay inside the same country and app type averaged only <b>${N.shuffled_same_country_cat.group_stores_mean.toFixed(2)} stores per try</b> — over 3,000× smaller than real life (<b>${fmt(T.core_stores)}</b> core stores).</p>
            </div>
          </div>
          <div class="callout-bar"><b>What if we change the rules?</b> Whether we tighten the odds to 1 in 100 million or 1 in 1 billion, require 4 shared developers instead of 3, or drop quieter “moving-alongside” stores completely, the same networks still show up — and <b>99%</b> of their reviews are still 5 stars. <a href="#/method">See every test, rule change &amp; separate watchlists →</a></div>
        </div>
      </section>`;
  }

  // ---------------------------------------------------------- 3 · The map
  const netLegend = () =>
    `<div class="legend" style="margin:0 0 6px"><span><i class="sw-dot ink"></i>Core network store</span><span><i class="sw-dot sync"></i>Moves with that network</span><span><i class="sw-dot"></i>Complained it wasn’t paid</span><span class="faint">Hover a dot to see its connections · Click any dot or network to open it</span></div>`;

  function secNetworksOverview() {
    const ng = SFR.networkGroups || [];
    const n1 = ng[0] ? +ng[0].total_stores : T.largest_network;
    const n2 = ng[1] ? +ng[1].total_stores : (T.network_sizes[1] || 0);
    const top2Pct = p0(pct(n1 + n2, T.stores));
    const net1Countries = ng[0] ? +ng[0].countries : groupStats(0).countries.length;
    return `
      <section class="sec" id="sec-map">
        <div class="sec-h">
          <div class="sec-k"><b>The map</b><span class="sep">·</span>High-confidence networks</div>
          <h2>${T.networks} review networks — ${top2Pct} of all stores sit in just two giant operations</h2>
          <p>Every dot is a Shopify store (bigger dot = more reviews). A line connects two stores whose overlap across ${P.min_shared_devs}+ developers has less than a 1-in-30-million chance by luck. Red dots are stores that later complained they weren’t paid.</p>
        </div>
        ${netLegend()}
        <div id="ovnet" class="netbox"></div>
        <div class="strip3">
          <div><b>${n1}</b><span>stores in Network 1 — a giant review-for-hire marketplace claiming ${net1Countries} countries</span></div>
          <div><b>${n2}</b><span>stores in Network 2 — a stealth US farm targeting 5 Hong Kong-linked developer accounts</span></div>
          <div><b class="red">${T.stores_started_2026} of ${T.stores}</b><span>stores only started leaving reviews in 2026</span></div>
        </div>
        <p class="foot"><a href="#/networks">Explore all ${T.networks} networks with plain-English notes and activity charts →</a></p>
      </section>`;
  }

  // ---------------------------------------------------------- 4 · Double-checking our work
  function secChecks() {
    const Wr = SUM.writing, five = SFR.five, same = SUM.captured.same_apps;
    const delNet = pct(same.network_removed, same.network_reviews);
    const delOther = pct(same.other_removed, same.other_reviews);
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
        why: `Same ${same.apps} apps, including stores that dropped out after deletions (${SUM.captured.with_removed.stores} stores).`,
      },
    ];
    const cmpMax = Math.max(...cmpRows.flatMap(r => [r.a, r.b]));
    const hopEx = ['minimap.co', 'Ostrich Shoes', 'ZEHVARA', 'The Sunnah Store'].map(n => SFR.hops.find(h => h.name === n)).filter(Boolean);

    return `
      <section class="sec" id="sec-check">
        <div class="sec-h">
          <div class="sec-k"><b>Double-checking our work</b></div>
          <h2>We never read their reviews to find them. When we did, they stood out.</h2>
          <p>Because we never read a word, checked a star rating, or looked at install times to find these ${T.stores} stores, checking what they actually wrote — and how soon they reviewed after installing — is an honest blind test of whether we caught real fake review networks.</p>
        </div>
        <div class="legend" style="margin:0 0 8px"><span><i class="sw-sq m"></i>These ${T.stores} stores</span><span><i class="sw-sq g"></i>Normal Shopify stores</span></div>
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
        <div class="callout-bar" style="max-width:900px"><b>Stars and tone stand out too:</b> <b>${pc(T.five_star, T.reviews)}</b> of their reviews are 5 stars (vs ${pc(five.others[1], five.others[0])} for normal stores), they rarely say “thanks” (${p1(Wr.network.pct_thanks)} vs ${p1(Wr.everyone.pct_thanks)}), and use half as many exclamation marks (${p0(Wr.network.pct_exclam)} vs ${p0(Wr.everyone.pct_exclam)}).</div>
        <div class="cols mt">
          <div>
            <h3 class="fig-t">How long they had the app before reviewing</h3>
            <p class="fig-s">Every Shopify review shows how long the store had the app installed. Network 1 (the giant marketplace) usually reviews in 1–6 days, while Network 2 (the stealth US farm) deliberately waits 1–6 months before posting 100% 5-star reviews — creating the two spikes below. (5‑star reviews only.)</p>
            <div class="legend" style="margin:0 0 12px"><span><i class="sw-dot"></i>These ${T.stores} stores</span><span><i class="sw-dot gray"></i>Normal Shopify stores</span></div>
            ${installBars()}
          </div>
          <div>
            <h3 class="fig-t">Another red flag: same store name, switching countries</h3>
            <p class="fig-s">${SUM.country_hops_count} of these store names appear under 2 to 5 different countries — sometimes switching from Pakistan to the US in a single day. Two unrelated shops could share a name, so treat this as a clue rather than proof on its own.</p>
            <ul class="hops">${hopEx
              .map(
                h => `<li><div><b>${esc(h.name)}</b><div class="seq">${h.countries
                  .slice()
                  .sort((p, q) => p.sd.localeCompare(q.sd))
                  .map(c => `<a href="${onShopify(c.id)}" target="_blank" rel="noopener"><span>${esc(c.country)}</span></a> on ${dL(c.sd)}`)
                  .join(', then ')}</div></div></li>`
              )
              .join('')}</ul>
            <p class="foot"><a href="#/method#hops">See all ${SUM.country_hops_count} country‑switching names →</a></p>
          </div>
        </div>
        <p class="foot" style="margin-top:28px">How these numbers were counted: install time and wording use 5‑star reviews of 40+ characters (${fmt(Wr.network.n)} from these stores vs ${fmt(Wr.everyone.n)} from normal stores). Deletion rate compares reviews on the exact same ${same.apps} apps where we re‑checked every review (${fmt(same.network_reviews)} vs ${fmt(same.other_reviews)}, with deleted reviews included in the search, which finds ${SUM.captured.with_removed.stores} stores). We can’t tell who deleted a review.</p>
      </section>`;
  }

  function installBars() {
    const I = SFR.install;
    const rs = sum(I.net), os = sum(I.others);
    const pr = I.net.map(v => (100 * v) / rs), po = I.others.map(v => (100 * v) / os);
    const max = Math.max(...pr, ...po);
    const w = v => ((80 * v) / max).toFixed(2);
    return `<div class="hb">${I.labels
      .map(
        (l, k) => `<div class="hb-r"><span class="hb-l">${l}</span><span class="hb-b"><span class="r"><i style="width:${w(pr[k])}%"></i><em>${pr[k].toFixed(1)}%</em></span><span class="g"><i style="width:${w(po[k])}%"></i><em>${po[k].toFixed(1)}%</em></span></span></div>`
      )
      .join('')}</div>`;
  }

  // ---------------------------------------------------------- 5 · In their own words
  const LEAD_QUOTE = 2313613;
  function secWords() {
    const C = SFR.confessions.slice().sort((a, b) => (b.s >= 0) - (a.s >= 0) || a.d.localeCompare(b.d));
    const said = SUM.said;
    const lead = SFR.confessions.find(c => c.id === LEAD_QUOTE) || SFR.confessions.find(c => c.s >= 0) || C[0];
    const leadPhone = lead.phones.length ? phoneShown(lead.b, lead.phones[lead.phones.length - 1]) : '';
    const leadClean = lead.b.replace(/\s*Contact:.*$/s, '').trim();
    const where = c => (c.s >= 0 ? (S[c.s].core ? `In ${netName(S[c.s].net)}` : 'Moves with a network') : 'Outside our strict network rules');

    return `
      <section class="sec" id="sec-words">
        <div class="sec-h">
          <div class="sec-k"><b>In their own words</b></div>
          <h2>${said.network_stores} of these stores literally complained they weren’t paid</h2>
          <p>When deals fell through, they changed their 5‑star reviews to 1 star and demanded money. Every single one left a Pakistani phone number — even when the store claimed to be in the US, UK, or UAE. (${said.network_reviews} reviews came from ${said.network_stores} of our ${T.stores} stores, plus ${said.other_reviews} from stores below our strict cutoffs.)</p>
        </div>
        <figure class="pull-card">
          <div class="rc-h">
            <div class="rc-who">${lead.s >= 0 ? `<a href="#/store/${lead.s}">${esc(lead.store)}</a>` : `<b>${esc(lead.store)}</b>`}<span>${esc(lead.country)} · ${esc(lead.u)}</span></div>
            <div class="rc-r">${starsSVG(1, 16)}<span>Edited ${dL(lead.d)}</span></div>
          </div>
          <blockquote class="pull-t">“${markPhrases(rich(leadClean), ['for PKR 6,000', 'If the owner wants a 5-star review again, please clear my payment first.'])}”</blockquote>
          <figcaption class="pull-f">
            <span>Contact left in review: <span class="ph-chip">${esc(leadPhone)}</span></span>
            <a href="${onShopify(lead.id)}" target="_blank" rel="noopener">View live review on Shopify ↗</a>
          </figcaption>
        </figure>
        <div class="quotes-head">
          <h3 class="fig-t">All ${said.total_reviews} reviews complaining about unpaid review deals</h3>
          <span class="foot" style="margin:0">Hover any masked phone number below to highlight every store that used it.</span>
        </div>
        <div class="quotes" id="quotes">${C.map(
          c => `<figure class="q" data-ph="${c.phones.join(' ')}"><blockquote>${rich(c.b)}</blockquote><figcaption>${storeRef(c.s, c.store, 'who')} · ${esc(c.country)} · on ${c.a >= 0 ? appA(c.a, '') : esc(c.app)}<br>${dL(c.d)} · <span class="tag${c.s >= 0 ? ' red' : ''}">${where(c)}</span>${c.removed ? ' · deleted since' : ''} · <a href="${onShopify(c.id)}" target="_blank" rel="noopener">View on Shopify ↗</a></figcaption></figure>`
        ).join('')}</div>
        <div class="phones">
          <h4>Same phone number, two different stores</h4>
          <ul>${said.shared_phone_tokens
            .map(p => {
              const sample = SFR.confessions.find(c => c.phones.includes(p.token));
              const shown = sample ? phoneShown(sample.b, p.token) : p.token;
              const stores = p.stores.map(k => {
                const [nm, ct] = k.split(' @ ');
                return `<b>${esc(nm)}</b> (${esc(shortC(ct))})`;
              });
              return `<li data-p="${p.token}"><span class="tok" data-p="${p.token}">${esc(shown || p.token)}</span><span>${stores.join(' &amp; ')}</span></li>`;
            })
            .join('')}</ul>
          <p class="phones-note">Phone numbers are masked by us for privacy; identical full numbers share the same masked prefix above. Hover a number to highlight both reviews.</p>
        </div>
      </section>`;
  }

  function bindQuotes() {
    const box = $('#quotes');
    if (!box) return;
    const sec = box.closest('.sec');
    const on = p => {
      box.classList.add('focus');
      $$('.q', box).forEach(q => q.classList.toggle('on', q.dataset.ph.split(' ').includes(p)));
      $$(`.tok[data-p]`, sec).forEach(t => t.classList.toggle('on', t.dataset.p === p));
    };
    const off = () => {
      box.classList.remove('focus');
      $$('.q.on', box).forEach(q => q.classList.remove('on'));
      $$('.tok.on', sec).forEach(t => t.classList.remove('on'));
    };
    sec.addEventListener('mouseover', e => {
      const t = e.target.closest('[data-p]');
      if (t) on(t.dataset.p);
    });
    sec.addEventListener('mouseout', e => {
      if (e.target.closest('[data-p]')) off();
    });
  }

  // ---------------------------------------------------------- 6 · Up close: Three stores + What they wrote
  function findRewordedTrio() {
    const cands = SFR.trio.filter(t => t.all3 && t.span != null && t.span <= 1);
    let best = null;
    for (const t of cands) {
      const rv = t.cells.map(c => reviewById.get(c[2]));
      if (rv.some(r => !r || !r.b)) continue;
      const html = sharedWording(rv.map(r => r.b));
      const share = sum(
        html.map(h => {
          const m = h.match(/<mark>([^<]*)<\/mark>/g);
          return m ? m.join('').length : 0;
        })
      );
      if (!best || share > best.share) best = { t, rv, html, share };
    }
    return best;
  }

  function secTrio() {
    const tr = SUM.trio;
    const [a, b, c] = SFR.trioKeys;
    const same = SFR.trio.filter(t => t.same);
    const totalTrioReviews = sum(tr.stores.map(s => s.reviews));
    const startIso = tr.stores[0].first;
    const startLabel = `${+startIso.slice(8, 10) > 20 ? 'late ' : ''}${MONL[+startIso.slice(5, 7) - 1]} ${startIso.slice(0, 4)}`;
    const reword = findRewordedTrio();
    const rwDs = reword ? reword.rv.map(r => r.d).sort() : null;
    const rwSame = rwDs && rwDs[0] === rwDs[2];
    const rwRange = rwDs
      ? rwSame
        ? dL(rwDs[0])
        : rwDs[0].slice(0, 7) === rwDs[2].slice(0, 7)
          ? `${dS(rwDs[0])}–${+rwDs[2].slice(8, 10)}, ${rwDs[0].slice(0, 4)}`
          : `${dS(rwDs[0])}–${dS(rwDs[2])}, ${rwDs[2].slice(0, 4)}`
      : '';

    return `
      <section class="sec" id="sec-trio">
        <div class="sec-h">
          <div class="sec-k"><b>Up close</b><span class="sep">·</span>Three stores</div>
          <h2>Three US stores following the exact same schedule</h2>
          <p>${storeA(a)}, ${storeA(b)} and ${storeA(c)} look like three unrelated American shops. Since ${startLabel}, they posted ${totalTrioReviews} reviews — every single one 5 stars.</p>
        </div>
        <div id="trio" class="chart"></div>
        <div class="legend"><span><i class="sw-dot gray"></i>One review</span><span><i class="sw-line thin"></i>All three reviewed the same app within a week</span><span><i class="sw-line"></i>All three on the same day</span><span><i class="sw-line gray"></i>All three, more than a week apart</span><span class="faint">Hover a line to see the app · Click to open it</span></div>
        <div class="strip3">
          <div><b>${tr.shared_by_all}</b><span>apps all three reviewed</span></div>
          <div><b class="red">${tr.all3_within_7_days}</b><span>of them within the same week</span></div>
          <div><b class="red">${tr.all3_same_day_same_install}</b><span>on the exact same day, claiming the same days of use</span></div>
        </div>
        <div class="same3">${same
          .map(
            t => `<div><h4>${t.a >= 0 ? appA(t.a) : esc(t.name)}</h4><p>All three reviewed it on ${dL(t.cells[0][0])}, each claiming “${esc(t.cells[0][1])}”.</p><div class="links">${t.cells
              .map((cell, k) => (cell && cell[2] ? `<a href="${onShopify(cell[2])}" target="_blank" rel="noopener">${esc(sN(SFR.trioKeys[k]))} ↗</a>` : ''))
              .join('')}</div></div>`
          )
          .join('')}</div>
        ${reword
          ? `<div class="subblock">
              <div class="sec-k"><b>Up close</b><span class="sep">·</span>What they wrote</div>
              <h3>Those same 3 stores, reviewing the same app ${rwSame ? 'on the same day' : 'over two days'}</h3>
              <p>On ${rwRange}, all three reviewed ${reword.t.a >= 0 ? appA(reword.t.a) : esc(reword.t.name.split(':')[0])} ${rwSame ? 'on the same day' : 'over two days'}. Highlighted phrases appear word for word in one of the other two reviews.</p>
              <div class="q-card-grid">${reword.rv
                .map(
                  (r, k) => `<figure class="q-card">
                    <div class="rc-h">
                      <div class="rc-who"><a href="#/store/${r.s}">${esc(sN(r.s))}</a><span>${esc(S[r.s].country)} · ${esc(r.u)}</span></div>
                      <div class="rc-r">${starsSVG(r.r, 14)}<span>${dL(r.d)}</span></div>
                    </div>
                    <blockquote class="q-card-t">${reword.html[k]}</blockquote>
                    <figcaption class="q-card-u"><a href="${onShopify(r.id)}" target="_blank" rel="noopener">View on Shopify ↗</a></figcaption>
                  </figure>`
                )
                .join('')}</div>
            </div>`
          : ''}
      </section>`;
  }

  function drawTrio(box, o = {}) {
    const W = o.W || box.clientWidth;
    const keys = SFR.trioKeys;
    const L = o.above ? 0 : Math.min(210, W * 0.22), Rm = 6, top = o.above ? 40 : 54, gap = o.above ? 70 : 76, H = top + gap * 2 + 44;
    const d0 = dayOf('2026-07-24'), d1 = dayOf('2026-12-06');
    const X = d => L + ((W - L - Rm) * (d - d0)) / (d1 - d0);
    const Y = k => top + k * gap;
    let s = `<svg class="trio" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">`;
    for (const m of ['2026-08-01', '2026-09-01', '2026-10-01', '2026-11-01', '2026-12-01']) {
      const x = X(dayOf(m));
      s += `<line class="grid" x1="${x}" x2="${x}" y1="${top - (o.above ? 30 : 26)}" y2="${Y(2) + 16}"/><text class="mlab" x="${x + 5}" y="${H - 6}">${o.above ? MON[+m.slice(5, 7) - 1] : MONL[+m.slice(5, 7) - 1]}</text>`;
    }
    keys.forEach((si, k) => {
      s += `<line class="lane" x1="${L}" x2="${W - Rm}" y1="${Y(k)}" y2="${Y(k)}"/>`;
      if (o.above) s += `<text class="nm" x="0" y="${Y(k) - 14}">${esc(sN(si))}</text>`;
      else s += `<text class="nm" x="0" y="${Y(k) - 4}">${esc(sN(si))}</text><text class="sub" x="0" y="${Y(k) + 14}">${esc(S[si].country)} · ${S[si].reviews} reviews</text>`;
    });
    const rank = t => (t.same ? 2 : t.w7 ? 1 : 0);
    const order = SFR.trio.map((t, i) => i).sort((p, q) => rank(SFR.trio[p]) - rank(SFR.trio[q]));
    for (const ti of order) {
      const t = SFR.trio[ti];
      if (!t.all3 || (o.far === false && !t.w7)) continue;
      const pts = t.cells.map((c, k) => `${X(dayOf(c[0])).toFixed(1)},${Y(k)}`).join(' ');
      s += `<polyline class="c ${t.same ? 'same' : t.w7 ? 'w7' : 'far'}" data-t="${ti}" points="${pts}"/>`;
    }
    for (const ti of order) {
      const t = SFR.trio[ti];
      t.cells.forEach((c, k) => {
        if (c) s += `<circle class="d${t.w7 ? ' w7' : ''}" data-t="${ti}" cx="${X(dayOf(c[0])).toFixed(1)}" cy="${Y(k)}" r="${t.w7 ? 4.2 : 3.4}"/>`;
      });
    }
    const sx = SFR.trio.filter(t => t.same).map(t => X(dayOf(t.cells[0][0])));
    if (sx.length && o.ann !== false) {
      const x0 = Math.min(...sx) - 6, x1 = Math.max(...sx) + 6, y = top - 20;
      s += `<path class="bk" d="M${x0},${y + 6}V${y}H${x1}V${y + 6}"/><text class="ann" x="${(x0 + x1) / 2}" y="${y - 8}" text-anchor="middle">${sx.length} apps: same day, same install time</text>`;
    }
    s += `</svg>`;
    box.innerHTML = s;
    const svg = box.firstElementChild;
    const clear = () => {
      svg.classList.remove('focus');
      $$('.on', svg).forEach(el => el.classList.remove('on'));
      hideTip();
    };
    svg.addEventListener('mouseover', e => {
      const el = e.target.closest('[data-t]');
      if (!el) return;
      const ti = +el.dataset.t, t = SFR.trio[ti];
      clear();
      svg.classList.add('focus');
      $$(`[data-t="${ti}"]`, svg).forEach(n => n.classList.add('on'));
      const rows = t.cells.map((c, k) => (c ? `<b>${esc(sN(keys[k]))}</b>: ${dL(c[0])}, ${esc(c[1])}` : `<span class="muted">${esc(sN(keys[k]))}: didn’t review it</span>`)).join('<br>');
      showTip(e, `<div class="tt">${t.a >= 0 ? esc(aN(t.a)) : esc(t.name)}</div>${esc(dN(t.dev))}<hr>${rows}`);
    });
    svg.addEventListener('mousemove', e => e.target.closest('[data-t]') && placeTip(e));
    svg.addEventListener('mouseout', e => e.target.closest('[data-t]') && clear());
    svg.addEventListener('click', e => {
      const el = e.target.closest('[data-t]');
      if (el && SFR.trio[+el.dataset.t].a >= 0) location.hash = '#/app/' + encodeURIComponent(A[SFR.trio[+el.dataset.t].a].h);
    });
  }

  // ---------------------------------------------------------- 7 · Up close: Copy and paste
  function sortedIdenticalPairs() {
    return SFR.copies
      .filter(c => c.same && c.sides[0].b && c.sides[1].b)
      .sort((p, q) => {
        const xcP = p.sides[0].country !== p.sides[1].country ? 1 : 0;
        const xcQ = q.sides[0].country !== q.sides[1].country ? 1 : 0;
        const fpP = /\b(I |I've|We |our )\b/.test(p.sides[0].b) ? 1 : 0;
        const fpQ = /\b(I |I've|We |our )\b/.test(q.sides[0].b) ? 1 : 0;
        return xcQ - xcP || fpQ - fpP || q.sides[0].b.length - p.sides[0].b.length;
      });
  }
  function copyCardHTML(c) {
    const gap = c.days === 0 ? 'Same day' : `${c.days} ${c.days === 1 ? 'day' : 'days'} apart`;
    return `<div class="copy-item">
      <div class="copy-top">${c.a >= 0 ? appA(c.a, '') : `<b>${esc(c.app)}</b>`}<span>Word for word · ${gap}</span></div>
      <blockquote class="copy-q">“${rich(c.sides[0].b.trim())}”</blockquote>
      <div class="copy-sides">${c.sides
        .map(
          sd => `<div class="copy-side">${sd.s >= 0 ? `<a class="who" href="#/store/${sd.s}">${esc(sN(sd.s))}</a>` : `<b>${esc(sd.store)}</b>`}<div class="c-meta">${esc(sd.country)} · ${dL(sd.d)}</div><div>${esc(sd.u || 'Install time not shown')}</div><a class="v" href="${onShopify(sd.id)}" target="_blank" rel="noopener">View on Shopify ↗</a></div>`
        )
        .join('')}</div>
    </div>`;
  }
  function copyRatio() {
    const cp = SUM.copies;
    return cp.network.shared / cp.network.pairs_compared / (cp.everyone.shared / cp.everyone.pairs_compared);
  }
  function secCopies() {
    const ident = sortedIdenticalPairs();
    return `
      <section class="sec" id="sec-copies">
        <div class="sec-h">
          <div class="sec-k"><b>Up close</b><span class="sep">·</span>Copy and paste</div>
          <h2>Two stores, two countries, exact same review</h2>
          <p>Sometimes they don’t even rewrite it. Two different stores on opposite sides of the world post the exact same detailed personal story days apart.</p>
        </div>
        <div class="copy-list" id="pairs">${ident.slice(0, 2).map(copyCardHTML).join('')}</div>
        ${ident.length > 2 ? `<button class="more-btn" id="morePairs">Show all ${ident.length} word‑for‑word pairs</button>` : ''}
        <div class="strip2" style="max-width:920px">
          <div><b>${SUM.copies.network.identical} times</b><span>two of these stores posted the exact same review word for word (${SUM.captured.copies.identical} including deleted ones)</span></div>
          <div><b class="red">${copyRatio().toFixed(1)}×</b><span>more likely to reuse the same sentences than normal Shopify stores</span></div>
        </div>
      </section>`;
  }

  // ---------------------------------------------------------- 8 · What it does to one app
  function secApp(exi) {
    const ex = SUM.example_app;
    const a = A[exi];
    const pts = a.series.v;
    const cut = dayOf('2026-01-01');
    const before = pts.filter(p => p[0] < cut).length;
    const years = (cut - dayOf(a.launched)) / 365.25;
    const yrStr = years % 1 >= 0.5 ? 'nearly ' + Math.ceil(years) : String(Math.floor(years));
    return `
      <section class="sec" id="sec-app">
        <div class="sec-h">
          <div class="sec-k"><b>What it does to one app</b></div>
          <h2>${before} reviews in ${yrStr} years. Then ${ex.reviews_in_2026_11} in one month.</h2>
          <p>${esc(ex.name.split(':')[0])} launched in ${ex.launched_on.slice(0, 4)} and barely got any reviews — two of its first five were 1 star. Then in November 2026, ${ex.reviews_in_2026_11} new reviews poured in. ${ex.network_reviews_in_2026_11} came from these stores.</p>
        </div>
        <div id="exapp" class="chart"></div>
        <div class="legend"><span><i class="sw-dot"></i>From these ${T.stores} stores</span><span><i class="sw-dot gray"></i>From normal stores</span><span><i class="sw-dot hollow"></i>1 or 2 stars</span><span class="faint">Hover any dot to inspect that review</span></div>
        <div class="strip3">
          <div><b>${before}</b><span>reviews before 2026 (${ex.one_star_before_2026} were 1 star)</span></div>
          <div><b class="red">${ex.network_reviews_in_2026_11} of ${ex.reviews_in_2026_11}</b><span>reviews in Nov 2026 came from these stores</span></div>
          <div><b>${ex.rating.toFixed(1)}<svg class="star-inline" viewBox="0 0 24 24" aria-hidden="true"><path d="${STAR_PATH}"/></svg></b><span>rating shown on Shopify (${ex.held_live_reviews} reviews)</span></div>
        </div>
        <p class="foot">Each dot is one live review. Getting these reviews doesn’t prove the app owner paid for them. <a href="#/app/${encodeURIComponent(a.h)}">See every review of ${esc(ex.name.split(':')[0])} →</a></p>
      </section>`;
  }

  // Stacked dot timeline. items: [{day, cls, order, k}]
  function dotTimeline(box, items, o) {
    const W = o.W || box.clientWidth;
    const maxH = o.maxH || 200;
    const top = o.top ?? 34, bot = 26;
    const span = Math.max(1, o.d1 - o.d0 + 1);
    let D, bins, bw, maxS;
    for (D = 9; D >= 3; D--) {
      bins = Math.max(8, Math.floor(W / D));
      bw = span / bins;
      const st = new Map();
      for (const it of items) {
        const b = clamp(Math.floor((it.day - o.d0) / bw), 0, bins - 1);
        st.set(b, (st.get(b) || 0) + 1);
      }
      maxS = Math.max(1, ...st.values());
      if (maxS * D <= maxH) break;
    }
    if (maxS * D > maxH * 1.6) return false;
    const colW = W / bins;
    const xOf = day => ((day - o.d0) / bw) * colW;
    const plotH = Math.max(maxS * D, o.minH || 48);
    const H = top + plotH + bot, base = top + plotH;
    const groups = new Map();
    for (const it of items) {
      const b = clamp(Math.floor((it.day - o.d0) / bw), 0, bins - 1);
      if (!groups.has(b)) groups.set(b, []);
      groups.get(b).push(it);
    }
    let s = `<svg class="tl" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">`;
    const years = span > 900;
    const d1iso = isoOf(o.d1);
    let y = +isoOf(o.d0).slice(0, 4), m = +isoOf(o.d0).slice(5, 7);
    let lastX = -1e9;
    for (;;) {
      if (!years || m === 1) {
        const iso = `${y}-${String(m).padStart(2, '0')}-01`;
        if (iso > d1iso) break;
        const x = xOf(dayOf(iso));
        if (x >= 0 && x <= W - 20 && x - lastX > 34) {
          s += `<line class="grid" x1="${x}" x2="${x}" y1="${base}" y2="${base + 5}"/><text class="lab" x="${x + 3}" y="${base + 18}">${years ? y : m === 1 ? `${MON[0]} ${y}` : MON[m - 1]}</text>`;
          lastX = x;
        }
      }
      if (++m > 12) {
        m = 1;
        y++;
      }
      if (`${y}-${String(m).padStart(2, '0')}-01` > d1iso) break;
    }
    s += `<line class="ax" x1="0" x2="${W}" y1="${base + 0.5}" y2="${base + 0.5}"/>`;
    const r = Math.max(1.3, D / 2 - (D >= 6 ? 0.85 : 0.45));
    const tops = new Map();
    for (const [b, list] of groups) {
      list.sort((p, q) => (p.order || 0) - (q.order || 0) || p.day - q.day);
      const cx = (b + 0.5) * colW;
      tops.set(b, list.length);
      list.forEach((it, k) => {
        s += `<circle class="${it.cls}" data-k="${it.k}" cx="${cx.toFixed(1)}" cy="${(base - (k + 0.5) * D).toFixed(1)}" r="${r}"/>`;
      });
    }
    for (const n of o.notes || []) {
      if (n.span) {
        const xa = clamp(xOf(n.span[0]), 0, W), xb = clamp(xOf(n.span[1]), 0, W), yb = base - 3 * D - 14;
        s += `<path class="lead" d="M${xa},${yb + 5}V${yb}H${xb}V${yb + 5}"/><text class="ann" x="${(xa + xb) / 2}" y="${yb - 7}" text-anchor="middle"><tspan class="s">${n.html}</tspan></text>`;
        continue;
      }
      const x = clamp(xOf(n.day), 0, W);
      let hMax = 0;
      for (const [b, c] of tops) if (Math.abs((b + 0.5) * colW - x) <= (n.reach || 3) * colW) hMax = Math.max(hMax, c);
      const yTop = base - hMax * D - 12;
      const anchor = x > W * 0.72 ? 'end' : x < W * 0.2 ? 'start' : 'middle';
      const tx = anchor === 'end' ? x + 4 : anchor === 'start' ? x - 4 : x;
      s += `<text class="ann" x="${tx}" y="${Math.max(13, yTop)}" text-anchor="${anchor}">${n.html}</text>`;
    }
    s += `</svg>`;
    box.innerHTML = s;
    const svg = box.firstElementChild;
    if (o.tip) {
      svg.addEventListener('mouseover', e => {
        const c = e.target.closest('circle[data-k]');
        if (c) showTip(e, o.tip(+c.dataset.k));
      });
      svg.addEventListener('mousemove', e => e.target.closest('circle[data-k]') && placeTip(e));
      svg.addEventListener('mouseout', e => e.target.closest('circle[data-k]') && hideTip());
    }
    return true;
  }

  function drawAppTimeline(box, ai, o = {}) {
    const a = A[ai];
    const pts = a.series.v;
    if (!pts.length) {
      box.innerHTML = '<p class="foot">None of this app’s reviews are still live on Shopify.</p>';
      return;
    }
    if (a.series.kind === 'points') {
      const netByDay = by((revByApp.get(ai) || []).filter(r => !r.x), r => r.day);
      const items = pts.map((p, k) => ({ day: p[0], cls: p[2] ? 'g' : p[1] <= 2 ? 'o low' : 'o', order: p[2] ? 1 : 0, k }));
      const d0 = Math.min(a.launched ? dayOf(a.launched) : pts[0][0], pts[0][0]) - 10;
      const notes = [];
      const months = by(pts, p => isoOf(p[0]).slice(0, 7));
      let peak = null;
      for (const [m, list] of months) if (!peak || list.length > peak[1].length) peak = [m, list];
      if (peak && peak[1].length >= 4) {
        const g = sum(peak[1].map(p => p[2]));
        notes.push({
          day: dayOf(peak[0] + '-15'), reach: 6,
          html: `<tspan font-weight="600">${mS(peak[0] + '-01')}:</tspan> ${plural(peak[1].length, 'review')}${g ? `, <tspan fill="#d03a2f" font-weight="600">${g} from these stores</tspan>` : ''}`,
        });
      }
      if (o.note) {
        const cut = dayOf('2026-01-01');
        const before = pts.filter(p => p[0] < cut);
        const ones = before.filter(p => p[1] === 1).length;
        if (before.length) {
          const spanStart = a.launched ? dayOf(a.launched) : before[0][0];
          notes.push({
            span: [spanStart, cut - 1],
            html: `${mS(isoOf(spanStart))} to Dec 2025: ${plural(before.length, 'review')}${ones ? ` (${ones} were 1 star)` : ''}`,
          });
        }
      }
      const ok = dotTimeline(box, items, {
        W: o.W, d0, d1: SNAP_DAY + 3, maxH: o.maxH || 230, notes,
        tip: k => {
          const p = pts[k];
          const who = p[2]
            ? (netByDay.get(p[0]) || []).map(r => `${esc(sN(r.s))} <span class="muted">(${groupName(r.s)})</span>`).join('<br>')
            : `<span class="muted">Normal store (not in the ${T.stores} coordinated stores)</span>`;
          return `<div class="tt">${dL(isoOf(p[0]))}</div>${stars(p[1])}<hr>${who}`;
        },
      });
      if (ok) return;
    }
    drawMonthBars(box, ai);
  }

  function drawMonthBars(box, ai) {
    const a = A[ai];
    let rows;
    if (a.series.kind === 'months') rows = a.series.v.map(([m, t, g]) => [m, t, g]);
    else {
      const mm = by(a.series.v, p => isoOf(p[0]).slice(0, 7));
      rows = [...mm.entries()].map(([m, l]) => [m, l.length, sum(l.map(p => p[2]))]).sort();
    }
    const map = new Map(rows.map(r => [r[0], r]));
    const months = [];
    let [y, m] = rows[0][0].split('-').map(Number);
    const endM = SNAP.slice(0, 7);
    for (;;) {
      const k = `${y}-${String(m).padStart(2, '0')}`;
      months.push(map.get(k) || [k, 0, 0]);
      if (k >= endM) break;
      if (++m > 12) {
        m = 1;
        y++;
      }
    }
    const W = box.clientWidth, H = 230, top = 20, bot = 26, base = H - bot;
    const max = Math.max(...months.map(r => r[1]));
    const slot = W / months.length, bw = Math.max(1, slot * 0.72);
    const Y = v => base - ((base - top) * v) / max;
    let s = `<svg class="tl" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">`;
    months.forEach(([k, t, g], i) => {
      const x = i * slot + (slot - bw) / 2;
      if (t) s += `<rect class="bar-o" data-k="${i}" x="${x}" y="${Y(t)}" width="${bw}" height="${base - Y(t)}"/>`;
      if (g) s += `<rect class="bar-g" data-k="${i}" x="${x}" y="${Y(g)}" width="${bw}" height="${Math.max(1.5, base - Y(g))}"/>`;
      if (k.endsWith('-01') && (months.length < 40 || +k.slice(0, 4) % (months.length > 120 ? 2 : 1) === 0)) s += `<text class="lab" x="${i * slot}" y="${H - 8}">${k.slice(0, 4)}</text>`;
    });
    s += `<line class="ax" x1="0" x2="${W}" y1="${base + 0.5}" y2="${base + 0.5}"/><text class="lab" x="0" y="${top - 6}">${fmt(max)} reviews in its busiest month</text></svg>`;
    box.innerHTML = s;
    const svg = box.firstElementChild;
    svg.addEventListener('mouseover', e => {
      const el = e.target.closest('[data-k]');
      if (!el) return;
      const [k, t, g] = months[+el.dataset.k];
      showTip(e, `<div class="tt">${mL(k + '-01')}</div>${plural(t, 'review')}<br><span class="r">${g} from these ${T.stores} stores</span>`);
    });
    svg.addEventListener('mousemove', e => e.target.closest('[data-k]') && placeTip(e));
    svg.addEventListener('mouseout', () => hideTip());
  }

  // ---------------------------------------------------------- 9 · Why it matters (2026 & Built for Shopify)
  const waffle = (n, major, lean, cols) =>
    `<div class="waffle" style="grid-template-columns:repeat(${cols},1fr)">${Array.from({ length: n }, (_, k) => `<i${k < major ? ' class="m"' : k < lean ? ' class="l"' : ''}></i>`).join('')}</div>`;
  const waffleKey = () =>
    `<div class="legend" style="margin-top:14px"><span><i class="sw-sq m"></i>Half or more of their reviews</span><span><i class="sw-sq l"></i>30% to half</span><span><i class="sw-sq"></i>Less than 30%</span></div>`;

  function secImpact() {
    const bfs = SUM.bfs_2026;
    const c26 = SUM.cohort.find(c => c.year === 2026);
    const n26 = SFR.new2026 || { listed: 0, listedZero: 0, apps10p: c26.apps, lean10p: c26.leaning, maj10p: c26.majority };
    const n26ZeroPct = n26.listed ? p0(pct(n26.listedZero, n26.listed)) : '';
    return `
      <section class="sec" id="sec-impact">
        <div class="sec-h">
          <div class="sec-k"><b>Why it matters</b></div>
          <h2>Almost all of this targets brand‑new apps launched in 2026</h2>
          <p>Older apps barely show up. Out of ${fmt(n26.listed)} apps launched in 2026, ${n26ZeroPct} still have zero reviews — among the ${fmt(c26.apps)} that reached 10+ reviews, ${p1(pct(c26.leaning, c26.apps))} got at least 30% from these ${T.stores} stores.</p>
        </div>
        <h3 class="fig-t">Share of apps getting 30%+ of their 2026 reviews from these stores, by launch year</h3>
        <p class="fig-s">Includes every app that received at least 10 reviews in 2026.</p>
        <div id="cohorts" class="chart" style="max-width:900px"></div>
        <div class="cols mt">
          <div>
            <div class="big">${c26.leaning}<small>of ${c26.apps} (${p1(pct(c26.leaning, c26.apps))})</small></div>
            <p class="fig-s" style="margin-bottom:0">All new 2026 apps (with 10+ reviews) getting 30%+ of their reviews from these stores. <b>${c26.majority}</b> get half or more.</p>
            ${waffle(c26.apps, c26.majority, c26.leaning, 28)}
          </div>
          <div>
            <div class="big red">${bfs.leaning}<small>of ${bfs.total_10p} (${p1(pct(bfs.leaning, bfs.total_10p))})</small></div>
            <p class="fig-s" style="margin-bottom:0">New apps with Shopify’s official <b>“Built for Shopify”</b> quality badge. <b>${bfs.majority}</b> get half or more.</p>
            ${waffle(bfs.total_10p, bfs.majority, bfs.leaning, 28)}
          </div>
        </div>
        ${waffleKey()}
        <p class="foot">“Built for Shopify” is Shopify’s own top-tier quality badge, awarded to apps that meet strict speed, design, and review standards. Across all ${fmt(SUM.apps_counts.bfs_total)} “Built for Shopify” apps (any launch year), ${SUM.apps_counts.leaning_bfs} get at least 30% of their reviews from these stores and ${SUM.apps_counts.bfs_any} have at least one. Getting these reviews doesn’t prove an app paid for them. <a href="#/apps?f=bfs">Browse Built for Shopify apps →</a> · <a href="#/apps?f=new">Browse new 2026 apps →</a></p>
      </section>`;
  }

  function drawCohorts(box, o = {}) {
    const rows = SFR.cohorts.filter(c => c.basis === 'reviews_in_2026' || c.basis === 'reviews_2026_only_10p').sort((a, b) => a.year - b.year);
    const W = o.W || box.clientWidth, H = 260, top = 30, bot = 50, left = 40, base = H - bot;
    const vals = rows.map(c => pct(c.lean, c.apps));
    const ymax = Math.max(25, Math.ceil(Math.max(...vals) / 5) * 5);
    const slot = (W - left) / rows.length, bw = Math.min(72, slot * 0.56);
    const Y = v => base - ((base - top) * v) / ymax;
    let s = `<svg class="bars-v" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">`;
    for (let v = 0; v <= ymax; v += 10) {
      s += `<line class="${v === 0 ? 'ax' : 'grid'}" x1="${left}" x2="${W}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}"/>`;
      s += `<text class="lab" x="${left - 10}" y="${(Y(v) + 4).toFixed(1)}" text-anchor="end">${v}%</text>`;
    }
    rows.forEach((c, k) => {
      const v = vals[k], cx = left + k * slot + slot / 2, hot = c.year === 2026;
      s += `<rect class="bar${hot ? '' : ' gray'}" x="${(cx - bw / 2).toFixed(1)}" y="${Y(v).toFixed(1)}" width="${bw.toFixed(1)}" height="${(base - Y(v)).toFixed(1)}" rx="2.5"/>`;
      s += `<text class="val${hot ? ' red' : ''}" x="${cx.toFixed(1)}" y="${(Y(v) - 8).toFixed(1)}" text-anchor="middle">${v.toFixed(1)}%</text>`;
      s += `<text class="val${hot ? ' red' : ''}" x="${cx.toFixed(1)}" y="${base + 20}" text-anchor="middle">${c.year}</text>`;
      s += `<text class="sub" x="${cx.toFixed(1)}" y="${base + 38}" text-anchor="middle">${c.lean} of ${c.apps}</text>`;
    });
    s += `</svg>`;
    box.innerHTML = s;
  }

  // ---------------------------------------------------------- 10 · Growing fast & still live
  function secGrowth() {
    const months = Object.fromEntries(SFR.monthly.map(x => [x.m, x.n]));
    const cap = SUM.captured.published_set;
    const nas = SUM.new_app_share;
    const growthX = Math.round(months['2026-11'] / months['2026-01']);
    const partialMonth = SUM.corpus.last.slice(0, 7);
    const partialN = months[partialMonth] || 0;
    return `
      <section class="sec" id="sec-growth">
        <div class="sec-h">
          <div class="sec-k"><b>Growing fast</b></div>
          <h2>${fmt(months['2026-01'])} reviews in January. ${fmt(months['2026-11'])} in November.</h2>
          <p>Reviews posted each month by these ${T.stores} stores grew ${growthX}× in ten months — and almost all of them are still sitting live on Shopify today.</p>
        </div>
        <div id="monthly" class="chart" style="max-width:920px"></div>
        <p class="foot">Click any bar to read that month’s reviews.${partialN ? ` Full months shown above; our data ends ${dL(SUM.corpus.last)} (${fmt(partialN)} more reviews were posted in those first ${+SUM.corpus.last.slice(8, 10)} days of ${MON[+partialMonth.slice(5, 7) - 1]} — <a href="#/reviews?month=${partialMonth}">read them →</a>).` : ''}</p>
        <div class="strip2" style="max-width:920px">
          <div><b>${p0(pct(cap.seen_up, cap.reviews))}</b><span>were still live when we re‑checked all ${fmt(cap.reviews)} reviews in early December (only ${fmt(cap.seen_removed)} were deleted; ${fmt(cap.app_removed)} vanished with removed apps).</span></div>
          <div><b class="red">${p0(pct(nas.network, nas.total))}</b><span>of every review posted on new 2026 apps in Oct–Nov came from just these ${T.stores} stores (${fmt(nas.network)} of ${fmt(nas.total)}).</span></div>
        </div>
      </section>`;
  }

  function drawMonthly(box, o = {}) {
    const partial = SUM.corpus.last.slice(0, 7);
    const m = o.fullOnly ? SFR.monthly.filter(x => x.m < partial) : SFR.monthly;
    const W = o.W || box.clientWidth, H = 280, top = 30, bot = 32, left = 46, right = 12;
    const base = H - bot;
    const max = Math.max(...m.map(x => x.n));
    const step = max > 600 ? 250 : max > 200 ? 100 : 50;
    const ymax = Math.ceil(max / step) * step;
    const slot = (W - left - right) / m.length, bw = Math.max(4, slot * 0.68);
    const Y = v => base - ((base - top) * v) / ymax;
    const janIdx = m.findIndex(x => x.m === '2026-01');
    const lastIdx = m.length - 1;
    let s = `<svg class="bars-v" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">`;
    for (let v = 0; v <= ymax; v += step) {
      s += `<line class="${v === 0 ? 'ax' : 'grid'}" x1="${left}" x2="${W - right}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}"/>`;
      s += `<text class="lab" x="${left - 10}" y="${(Y(v) + 4).toFixed(1)}" text-anchor="end">${fmt(v)}</text>`;
    }
    m.forEach((x, k) => {
      const bx = left + k * slot + (slot - bw) / 2;
      const cx = bx + bw / 2;
      const cls = x.m === partial ? 'bar part' : x.m >= '2026-09' ? 'bar' : 'bar warm';
      s += `<rect class="${cls}" data-k="${k}" x="${bx.toFixed(1)}" y="${Y(x.n).toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(2, base - Y(x.n)).toFixed(1)}" rx="2"/>`;
      if (k === janIdx || k === lastIdx - 2 || k === lastIdx - 1) {
        s += `<text class="val" x="${cx.toFixed(1)}" y="${(Y(x.n) - 7).toFixed(1)}" text-anchor="middle">${fmt(x.n)}</text>`;
      } else if (k === lastIdx) {
        s += `<text class="val red" x="${cx.toFixed(1)}" y="${(Y(x.n) - 9).toFixed(1)}" text-anchor="middle">${fmt(x.n)}</text>`;
      }
      if (x.m.endsWith('-01') || x.m.endsWith('-07') || k === lastIdx) {
        const lbl = x.m.endsWith('-01') ? x.m.slice(0, 4) : MON[+x.m.slice(5, 7) - 1];
        s += `<text class="lab${k === lastIdx ? ' hot' : ''}" x="${cx.toFixed(1)}" y="${base + 20}" text-anchor="middle">${lbl}</text>`;
      }
    });
    s += `</svg>`;
    box.innerHTML = s;
    const svg = box.firstElementChild;
    svg.addEventListener('mouseover', e => {
      const el = e.target.closest('[data-k]');
      if (!el) return;
      const x = m[+el.dataset.k];
      showTip(e, `<div class="tt">${mL(x.m + '-01')}${x.m === partial ? ` (up to ${dS(SUM.corpus.last)})` : ''}</div><span class="r">${plural(x.n, 'review')}</span><br>from ${plural(x.stores, 'store')}, on ${plural(x.apps, 'app')}<br><span class="muted">Click to read them</span>`);
    });
    svg.addEventListener('mousemove', e => e.target.closest('[data-k]') && placeTip(e));
    svg.addEventListener('mouseout', () => hideTip());
    svg.addEventListener('click', e => {
      const el = e.target.closest('[data-k]');
      if (el) location.hash = '#/reviews?month=' + m[+el.dataset.k].m;
    });
  }

  // ---------------------------------------------------------- 11 · Limits & explore box
  const LIMITS = () => [
    ['Who paid.', 'Just because an app got these reviews doesn’t prove the app owner ordered them — an agency, marketer, or competitor could have.'],
    ['Every single store.', `${SUM.said.network_stores} stores admitted in public that they were paid. The rest move on the exact same pattern — strong evidence as a group, not individual proof for every store.`],
    ['The full size of the problem.', `${T.stores} stores is a conservative floor. We only counted high-confidence networks spanning 3+ different developers — the real number is almost certainly larger. (Counting deleted reviews too gives ${SUM.captured.with_removed.stores} stores.)`],
    ['Less certain patterns are kept separate.', 'Single developers reviewing their own apps and sudden 1-week spikes on one app can also come from real agencies, promos, or review pop-ups — so we never count them in our main numbers and list them separately on our Method & Watchlists page.'],
    ['Who deleted a review.', 'When a review disappears from Shopify, we can’t tell whether Shopify removed it or the store did.'],
  ];

  function secLimits() {
    const liveApps = A.filter(a => !a.onlyRemoved).length;
    return `
      <section class="sec" id="sec-limits">
        <div class="sec-h">
          <div class="sec-k"><b>To be fair</b></div>
          <h2>What this doesn’t prove</h2>
        </div>
        <ul class="limits">${LIMITS().map(([h, p]) => `<li><b>${h}</b>${p}</li>`).join('')}</ul>
        <div class="verify-box">
          <div class="verify-k">Everything is public</div>
          <h3>Check every number yourself</h3>
          <p>Every network, app, store, and review is open to inspect right here — with direct links straight to the live reviews on apps.shopify.com.</p>
          <div class="verify-grid">
            <a class="verify-card" href="#/networks"><b>${T.networks} networks</b><span>Interactive map, plain-English notes &amp; stats for every network</span><em>Open networks →</em></a>
            <a class="verify-card" href="#/apps"><b>${fmt(liveApps)} apps</b><span>Filter by Built for Shopify, new in 2026, or 30%+ network share</span><em>Open apps →</em></a>
            <a class="verify-card" href="#/stores"><b>${T.stores} stores</b><span>Every store, claimed country, and who it moves with</span><em>Open stores →</em></a>
            <a class="verify-card" href="#/reviews"><b>${fmt(R.length)} reviews</b><span>Search review text and jump straight to live Shopify links</span><em>Open reviews →</em></a>
            <a class="verify-card" href="#/method"><b>Method &amp; watchlists</b><span>Peer-reviewed graph method, scramble tests &amp; separate watchlists</span><em>Open method →</em></a>
          </div>
        </div>
      </section>`;
  }

  // ================================================================== NETWORKS
  function pageNetworks() {
    const ngById = Object.fromEntries((SFR.networkGroups || []).map(g => [+g.network_id, g]));
    const spark = months => {
      const max = Math.max(1, ...months);
      const w = 4, g = 1, h = 22;
      return `<svg class="spark" width="${months.length * (w + g)}" height="${h}">${months
        .map((v, k) => (v ? `<rect x="${k * (w + g)}" y="${h - Math.max(1.5, (h * v) / max)}" width="${w}" height="${Math.max(1.5, (h * v) / max)}"/>` : `<rect x="${k * (w + g)}" y="${h - 1}" width="${w}" height="1" style="fill:#e3e2dd"/>`))
        .join('')}</svg>`;
    };
    const row = id => {
      const st = groupStats(id);
      const note = id >= 0 ? (ngById[id]?.note || '') : 'Quieter stores that did not link directly to 3+ developers with one partner, but landed on a network’s developers at less than 1-in-1-million random odds.';
      return `<tr class="go" data-href="${id < 0 ? '#/stores?network=tag' : '#/network/' + netNo(id)}">
        <td><span class="nm">${id < 0 ? 'Moves alongside networks' : netName(id)}</span>${st.paid ? `<span class="badge red">${st.paid} said they weren’t paid</span>` : ''}${note ? `<span class="sb">${esc(note)}</span>` : ''}</td>
        <td class="r">${st.n}</td><td class="r">${fmt(st.reviews)}</td><td class="r">${st.apps}</td><td class="r">${st.devs}</td><td class="r">${pc(st.five, st.reviews)}</td>
        <td>${st.countries.slice(0, 2).map(([c, n]) => `${esc(c)} <span class="k">${n}</span>`).join(', ')}${st.countries.length > 2 ? `<span class="k">, +${st.countries.length - 2} more</span>` : ''}</td>
        <td class="num" style="white-space:nowrap">${mS(st.first)} – ${mS(st.last)}</td>
        <td>${spark(st.months)}</td></tr>`;
    };
    const top2 = (SFR.networkGroups || []).slice(0, 2).reduce((s, g) => s + (+g.total_stores || 0), 0);
    main.innerHTML = `
      <header class="ph">
        <div class="sec-k"><b>The map</b><span class="sep">·</span>${T.networks} high-confidence networks</div>
        <h1>${T.networks} review networks</h1>
        <p>Looking only at which store reviewed which developer (Jan 2025 – ${mS(SUM.corpus.last)}), we found <b>${T.networks} distinct networks</b> — ${T.core_stores} core stores plus ${T.synced_stores} quieter stores moving with them (<b>${T.stores} stores total</b>). ${top2 ? `<b>${p0(pct(top2, T.stores))}</b> of all caught stores sit in just the top two giant operations (Network 1 and Network 2).` : ''}</p>
        <p style="margin-top:8px">Every dot below is a store (bigger dot = more reviews). A line connects two stores that reviewed 3+ of the same developers at less than 1-in-30-million random odds. Click any network or store to inspect it.</p>
        ${netLegend().replace('margin:0 0 6px', 'margin:22px 0 0')}
      </header>
      <div id="net" class="netbox"></div>
      <section class="block">
        <h3 class="fig-t">Every network at a glance</h3>
        <p class="fig-s">Click any row to open that network’s full store list, review grid, and app‑by‑app timeline. Looking for less certain single-developer suites or 1-week app spikes? <a href="#/method#watchlists">See the separate lower-confidence watchlists →</a></p>
        <table class="t">
          <thead><tr><th>Network &amp; what it is</th><th class="r">Core stores</th><th class="r">Reviews</th><th class="r">Apps</th><th class="r">Developers</th><th class="r">5 stars</th><th>Claimed countries</th><th>Active</th><th>Monthly reviews (2025–26)</th></tr></thead>
          <tbody>${NET_IDS.map(row).join('')}${row(-1)}</tbody>
        </table>
      </section>
      ${pageFoot()}`;
    const draw = () => drawNetwork($('#net'), { mode: 'all' });
    draw();
    redraw = draw;
  }

  function storeTip(i) {
    const s = S[i];
    const partners = s.core
      ? `Connected to ${plural(LINKS.get(i).length, 'store')} (3+ shared developers, odds < 1 in 30M)`
      : `Repeatedly reviewed the same apps alongside ${plural(ALONG.get(i).filter(([p]) => S[p].core).length, 'network store')}`;
    return `<div class="tt">${esc(sN(i))}</div>${esc(s.country)} · ${s.core ? netName(s.net) : 'Moves alongside networks'}<hr>${plural(s.reviews, 'review')}, ${pc(s.five, s.reviews)} 5 stars<br>${partners}${s.paid ? '<br><span class="r">Complained it wasn’t paid for reviews</span>' : ''}`;
  }

  function drawNetwork(box, o) {
    const W = o.W || box.clientWidth;
    const ids = o.mode === 'network' ? membersOf(o.network) : S.map(s => s.i);
    const set = new Set(ids);
    const xs = ids.map(i => S[i].x), ys = ids.map(i => S[i].y);
    const minx = Math.min(...xs), maxx = Math.max(...xs), miny = Math.min(...ys), maxy = Math.max(...ys);
    const small = o.mode === 'network' && ids.length <= 25;
    const pad = small ? 54 : 30, padY = o.padY ?? (o.mode === 'all' ? 64 : pad);
    const spanX = Math.max(1e-6, maxx - minx), spanY = Math.max(1e-6, maxy - miny);
    const H = o.height || clamp(Math.round(((W - 2 * pad) * spanY) / spanX + 2 * padY), 300, o.mode === 'network' ? 560 : 760);
    const sc = Math.min((W - 2 * pad) / spanX, (H - 2 * padY) / spanY);
    const ox = (W - sc * spanX) / 2 - sc * minx, oy = (H - sc * spanY) / 2 - sc * miny;
    const px = i => ox + sc * S[i].x, py = i => oy + sc * S[i].y;
    const k = o.mode === 'network' ? (small ? 2.1 : 1.3) : 1;
    const rad = i => (1.9 + Math.sqrt(S[i].reviews) * 0.62) * k;
    const edges = SFR.edges.filter(([a, b]) => set.has(a) && set.has(b));
    let s = `<svg class="net" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">`;
    s += edges
      .map(([a, b, n], j) => `<line class="e" data-j="${j}" x1="${px(a).toFixed(1)}" y1="${py(a).toFixed(1)}" x2="${px(b).toFixed(1)}" y2="${py(b).toFixed(1)}" stroke-width="${((0.55 + 0.18 * Math.min(n - 3, 10)) * (small ? 1.6 : 1)).toFixed(2)}"/>`)
      .join('');
    if (small) s += edges.map(([a, b, n], j) => `<text class="el" data-j="${j}" x="${((px(a) + px(b)) / 2).toFixed(1)}" y="${((py(a) + py(b)) / 2 + 3.5).toFixed(1)}" text-anchor="middle">${n}</text>`).join('');
    s += `<g class="tmp"></g>`;
    const order = ids.slice().sort((p, q) => S[p].core - S[q].core || S[p].paid - S[q].paid);
    s += order
      .map(i => {
        const r = S[i].paid ? Math.max(rad(i) + 1.4, 5.2) : rad(i);
        return `<circle class="n ${S[i].core ? 'c' : 's'}${S[i].paid ? ' p' : ''}" data-i="${i}" cx="${px(i).toFixed(1)}" cy="${py(i).toFixed(1)}" r="${r.toFixed(2)}"/>`;
      })
      .join('');
    if (small) s += ids.map(i => `<text class="nl" data-i="${i}" x="${px(i).toFixed(1)}" y="${(py(i) - rad(i) - 6).toFixed(1)}" text-anchor="middle">${esc(sN(i))}</text>`).join('');
    if (o.mode === 'all') {
      const cx0 = W / 2, cy0 = H / 2;
      const ngMap = Object.fromEntries((SFR.networkGroups || []).map(g => [+g.network_id, g]));
      for (const id of NET_IDS) {
        const m = membersOf(id);
        const allM = S.filter(t => (t.core ? t.net === id : t.syncedNet === id)).map(t => t.i);
        const cx = sum(m.map(px)) / m.length, cy = sum(m.map(py)) / m.length;
        const r = Math.max(...allM.map(i => Math.hypot(px(i) - cx, py(i) - cy) + rad(i)));
        const totStores = ngMap[id] ? +ngMap[id].total_stores : allM.length;
        if (id === 0) {
          const near = allM.filter(i => Math.abs(py(i) - cy) < 55);
          const lx = Math.min(...(near.length ? near : allM).map(i => px(i) - rad(i))) - 14;
          const countries = ngMap[id] ? +ngMap[id].countries : new Set(allM.map(i => S[i].country)).size;
          s += `<g class="rl" data-r="${id}"><text class="t" x="${lx.toFixed(1)}" y="${(cy - 8).toFixed(1)}" text-anchor="end">${netName(id)}</text><text x="${lx.toFixed(1)}" y="${(cy + 8).toFixed(1)}" text-anchor="end">${totStores} stores,</text><text x="${lx.toFixed(1)}" y="${(cy + 23).toFixed(1)}" text-anchor="end">${countries} countries</text></g>`;
        } else {
          const dx = cx - cx0, dy = cy - cy0, dd = Math.hypot(dx, dy) || 1;
          const lx = cx + (dx / dd) * (r + 14);
          let ly = cy + (dy / dd) * (r + 14);
          const anchor = dx / dd > 0.35 ? 'start' : dx / dd < -0.35 ? 'end' : 'middle';
          if (dy / dd > 0.35) ly += 10;
          s += `<g class="rl" data-r="${id}"><text class="t" x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" text-anchor="${anchor}">${netName(id)}</text><text x="${lx.toFixed(1)}" y="${(ly + 15).toFixed(1)}" text-anchor="${anchor}">${totStores} stores</text></g>`;
        }
      }
    }
    s += `</svg>`;
    box.innerHTML = s;
    const svg = box.firstElementChild;
    const tmp = $('.tmp', svg);
    const nodeEl = new Map($$('.n', svg).map(el => [+el.dataset.i, el]));
    const edgeEl = $$('.e', svg);
    const elabel = $$('.el', svg);
    const nlabel = new Map($$('.nl', svg).map(el => [+el.dataset.i, el]));
    const focus = i => {
      svg.classList.add('hl');
      const on = new Set([i]);
      edges.forEach(([a, b], j) => {
        if (a === i || b === i) {
          edgeEl[j].classList.add('on');
          if (elabel[j]) elabel[j].classList.add('on');
          on.add(a === i ? b : a);
        }
      });
      if (!S[i].core) {
        const ps = ALONG.get(i).filter(([p]) => S[p].core && set.has(p));
        tmp.innerHTML = ps.map(([p]) => `<line x1="${px(i)}" y1="${py(i)}" x2="${px(p)}" y2="${py(p)}"/>`).join('');
        ps.forEach(([p]) => on.add(p));
      }
      on.forEach(j => {
        nodeEl.get(j)?.classList.add('on');
        nlabel.get(j)?.classList.add('on');
      });
    };
    const unfocus = () => {
      svg.classList.remove('hl');
      $$('.on', svg).forEach(el => el.classList.remove('on'));
      tmp.innerHTML = '';
    };
    svg.addEventListener('mouseover', e => {
      const n = e.target.closest('.n');
      if (!n) return;
      focus(+n.dataset.i);
      showTip(e, storeTip(+n.dataset.i));
    });
    svg.addEventListener('mousemove', e => e.target.closest('.n') && placeTip(e));
    svg.addEventListener('mouseout', e => {
      if (e.target.closest('.n')) {
        unfocus();
        hideTip();
      }
    });
    svg.addEventListener('click', e => {
      const n = e.target.closest('.n');
      if (n) location.hash = '#/store/' + n.dataset.i;
      const rl = e.target.closest('.rl');
      if (rl) location.hash = '#/network/' + netNo(+rl.dataset.r);
    });
  }

  // ================================================================== NETWORK DETAIL
  function pageNetwork(id) {
    if (!NET_IDS.includes(id)) {
      location.hash = '#/networks';
      return;
    }
    const st = groupStats(id);
    const where = st.countries.length === 1 ? `all claiming to be in ${theC(st.countries[0][0])}` : `claiming to be in ${st.countries.length} countries`;
    const big = st.n > 25;
    const members = st.idx.slice().sort((p, q) => S[q].reviews - S[p].reviews || p - q);
    const memberRows = list =>
      list
        .map(i => `<tr class="go" data-href="#/store/${i}"><td><span class="nm">${esc(sN(i))}</span>${S[i].paid ? '<span class="badge red">said it wasn’t paid</span>' : ''}</td><td class="muted">${esc(S[i].country)}</td><td class="r">${S[i].reviews}</td><td class="r">${LINKS.get(i).length}</td></tr>`)
        .join('');
    const table = list => `<table class="t dense"><thead><tr><th>Store</th><th>Claimed country</th><th class="r">Reviews</th><th class="r">Connected stores</th></tr></thead><tbody>${memberRows(list)}</tbody></table>`;
    const ngInfo = (SFR.networkGroups || []).find(g => +g.network_id === id);
    main.innerHTML = `
      <header class="ph">
        <div class="crumb"><a href="#/networks">All ${T.networks} networks</a> / ${netName(id)}</div>
        <h1>${netName(id)}</h1>
        <p>${st.n} core Shopify stores${ngInfo && +ngInfo.synced_stores ? ` (plus ${ngInfo.synced_stores} quieter stores moving with this network)` : ''}, ${where}. Between ${dL(st.first)} and ${dL(st.last)} they posted ${fmt(st.reviews)} live reviews across ${plural(st.apps, 'app')} from ${plural(st.devs, 'developer')}.</p>
        ${ngInfo && ngInfo.note ? `<div class="callout-bar" style="margin-top:12px"><b>What this network looks like:</b> ${esc(ngInfo.note)}</div>` : ''}
        <div class="stats">
          <div><b>${pc(st.five, st.reviews)}</b><span>gave 5 stars</span></div>
          <div><b>${pc(st.tog, st.reviews)}</b><span>posted within a week of another<br>store in this network, on the same app</span></div>
          <div><b>${pc(st.week, st.withH)}</b><span>posted less than 7 days<br>after installing the app</span></div>
          <div><b class="${st.paid ? 'red' : ''}">${st.paid}</b><span>${st.paid === 1 ? 'store complained it wasn’t' : 'stores complained they weren’t'}<br>paid for reviews</span></div>
        </div>
      </header>
      ${big
        ? `<section class="block"><h3 class="fig-t">How these stores connect</h3><p class="fig-s">Every dot is a core store in ${netName(id)}. A line connects two stores that reviewed 3+ of the same developers at less than 1-in-30-million random odds. Hover a dot to highlight its partners, or click to inspect that store.</p><div id="rnet"></div></section>
           <section class="block"><h3 class="fig-t">Stores in ${netName(id)}</h3><div id="mem">${table(members.slice(0, 15))}</div>${members.length > 15 ? `<button class="more-btn" id="memMore">Show all ${members.length} stores</button>` : ''}</section>`
        : `<div class="net-top"><div><h3 class="fig-t">How these stores connect</h3><p class="fig-s">A line connects two stores that reviewed 3+ of the same developers at less than 1-in-30-million random odds — the number on the line is how many developers they shared. Click any dot to open that store.</p><div id="rnet"></div></div><div><h3 class="fig-t">Stores in ${netName(id)}</h3>${table(members)}</div></div>`}
      <section class="block"><h3 class="fig-t">Who reviewed what</h3><p class="fig-s" id="mxcap"></p><div id="matrix" class="mx"></div></section>
      <section class="block"><h3 class="fig-t">Reviews, app by app</h3><p class="fig-s">Apps reviewed by the most stores in ${netName(id)} appear first. <span class="red">Red dates</span> mean another store in this network reviewed the same app within 7 days. Click any row to expand the full review.</p><div id="bya" class="bya"></div></section>
      ${pageFoot()}`;
    const mm = $('#memMore');
    if (mm)
      mm.onclick = () => {
        $('#mem').innerHTML = table(members);
        mm.remove();
      };
    const draw = () => {
      drawNetwork($('#rnet'), { mode: 'network', network: id });
      drawMatrix($('#matrix'), st);
    };
    draw();
    redraw = draw;
    renderByApp($('#bya'), st, 12);
  }

  function drawMatrix(box, st) {
    const W = box.clientWidth;
    const first = new Map();
    for (const r of st.rv) {
      const k = r.s + ':' + r.a;
      const f = first.get(k);
      if (!f || r.day < f.day) first.set(k, r);
    }
    const byA = by([...first.values()], r => r.a);
    const sFirst = new Map();
    for (const r of first.values()) sFirst.set(r.s, Math.min(sFirst.get(r.s) ?? 1e9, r.day));
    const many = st.n > 40;
    const labelW = many ? 0 : Math.min(190, W * 0.2);
    let minStores = 2, cols;
    for (;;) {
      cols = [...byA.entries()].filter(([, l]) => new Set(l.map(r => r.s)).size >= minStores);
      if (cols.length * 4 <= W - labelW || minStores >= 8) break;
      minStores++;
    }
    cols.sort((p, q) => Math.min(...p[1].map(r => r.day)) - Math.min(...q[1].map(r => r.day)));
    const rows = st.idx.filter(i => sFirst.has(i)).sort((p, q) => sFirst.get(p) - sFirst.get(q) || p - q);
    const cw = clamp(Math.floor((W - labelW) / Math.max(1, cols.length)), 3, 36);
    const rh = many ? clamp(Math.floor(640 / rows.length), 3, 8) : 22;
    const showCols = cw >= 15 && cols.length <= 60;
    const top = showCols ? 150 : 8, bot = 24;
    const H = top + rows.length * rh + bot;
    const cell = new Map();
    for (const [a, list] of cols) {
      for (const r of list) {
        const near = list.some(o => o.s !== r.s && Math.abs(o.day - r.day) <= 7);
        cell.set(r.s + ':' + a, [r, near]);
      }
    }
    const left = labelW;
    let s = `<svg width="${Math.max(W, left + cols.length * cw)}" height="${H}">`;
    s += `<rect class="col-hl" id="colhl" x="-100" y="${top}" width="${cw}" height="${rows.length * rh}"/>`;
    if (!many) rows.forEach((i, y) => (s += `<rect class="cell-bg" x="${left}" y="${top + y * rh + 1}" width="${cols.length * cw}" height="${rh - 2}" opacity="${y % 2 ? 0 : 0.55}"/>`));
    rows.forEach((i, y) => {
      if (!many) s += `<text class="rlab" x="${left - 12}" y="${top + y * rh + rh / 2 + 4}" text-anchor="end">${esc(sN(i).length > 24 ? sN(i).slice(0, 23) + '…' : sN(i))}</text>`;
      cols.forEach(([a], x) => {
        const c = cell.get(i + ':' + a);
        if (!c) return;
        const cx = left + x * cw, cy = top + y * rh;
        if (many || cw < 9) s += `<rect class="${c[1] ? 'm-r' : 'm-g'}" data-c="${i}:${a}" x="${cx + 0.5}" y="${cy + 0.5}" width="${Math.max(1, cw - 1)}" height="${Math.max(1, rh - 1)}"/>`;
        else s += `<circle class="${c[1] ? 'm-r' : 'm-g'}" data-c="${i}:${a}" cx="${cx + cw / 2}" cy="${cy + rh / 2}" r="${Math.min(cw, rh) / 2 - 2.5}"/>`;
      });
    });
    if (showCols) cols.forEach(([a], x) => (s += `<text class="clab" transform="translate(${left + x * cw + cw / 2 + 3},${top - 8}) rotate(-55)">${esc(aN(a).length > 26 ? aN(a).slice(0, 25) + '…' : aN(a))}</text>`));
    let lastM = '', lastY = '', lastX = -1e9;
    cols.forEach(([, list], x) => {
      const m = isoOf(Math.min(...list.map(r => r.day))).slice(0, 7);
      const px0 = left + x * cw;
      if (m !== lastM && px0 - lastX >= 64) {
        const yr = m.slice(0, 4);
        s += `<text class="ax" x="${px0}" y="${H - 6}">${MON[+m.slice(5, 7) - 1]}${yr !== lastY ? ' ' + yr : ''}</text>`;
        lastM = m;
        lastY = yr;
        lastX = px0;
      }
    });
    s += `</svg>`;
    box.innerHTML = s;
    const svg = box.firstElementChild;
    const skipped = byA.size - cols.length;
    $('#mxcap').innerHTML = `Each row is a store in this network; each column is an app, ordered oldest first. A dot means that store reviewed that app. <span class="red">Red</span> means another store in this network reviewed the same app within 7 days. Hover any dot for details, or click to open the app.${skipped ? ` Showing the ${cols.length} apps reviewed by at least ${minStores} stores in this network (${skipped} more were reviewed by fewer).` : ''}`;
    const hl = $('#colhl', svg);
    svg.addEventListener('mouseover', e => {
      const el = e.target.closest('[data-c]');
      if (!el) return;
      const [i, a] = el.dataset.c.split(':').map(Number);
      const [r, near] = cell.get(i + ':' + a);
      const x = cols.findIndex(c => c[0] === a);
      hl.setAttribute('x', left + x * cw);
      const others = cols[x][1].filter(o => o.s !== i).sort((p, q) => p.day - q.day);
      showTip(e, `<div class="tt">${esc(aN(a))}</div>${esc(sN(i))}: ${dL(r.d)}, ${esc(r.u || 'install time not shown')}${near ? '<br><span class="r">within 7 days of another store in this network</span>' : ''}<hr>${plural(others.length, 'other store')} in this network reviewed it${others.length ? ': ' + others.slice(0, 6).map(o => `${esc(sN(o.s))} (${dS(o.d)})`).join(', ') + (others.length > 6 ? ' …' : '') : ''}`);
    });
    svg.addEventListener('mousemove', e => e.target.closest('[data-c]') && placeTip(e));
    svg.addEventListener('mouseout', e => {
      if (e.target.closest('[data-c]')) {
        hideTip();
        hl.setAttribute('x', -100);
      }
    });
    svg.addEventListener('click', e => {
      const el = e.target.closest('[data-c]');
      if (el) location.hash = '#/app/' + encodeURIComponent(A[+el.dataset.c.split(':')[1]].h);
    });
  }

  function renderByApp(box, st, limit) {
    const groups = [...by(st.rv, r => r.a).entries()]
      .map(([a, list]) => ({ a, list: list.slice().sort((p, q) => p.day - q.day || p.s - q.s), stores: new Set(list.map(r => r.s)).size }))
      .sort((p, q) => q.stores - p.stores || p.list[0].day - q.list[0].day);
    const shown = groups.slice(0, limit);
    box.innerHTML =
      shown
        .map(g => {
          const a = A[g.a];
          return `<div class="bya-g"><div class="bya-h">${appA(g.a, '')}<span>${esc(dN(a.dev))} · ${g.stores} stores from this network · ${pc(a.net, a.total, 0)} of all its reviews come from these ${T.stores} stores</span></div>${g.list
            .map(r => {
              const near = g.list.some(o => o.s !== r.s && Math.abs(o.day - r.day) <= 7);
              return `<div class="bya-r${near ? ' near' : ''}"><span class="d">${dL(r.d)}</span><span class="s">${storeA(r.s, '')}</span><span class="u">${esc(r.u || '')}</span><span class="st">${stars(r.r)}</span><span class="x">${r.b.trim() ? rich(r.b) : '<i class="faint">No text</i>'}<a href="${onShopify(r.id)}" target="_blank" rel="noopener">View on Shopify ↗</a></span></div>`;
            })
            .join('')}</div>`;
        })
        .join('') + (groups.length > limit ? `<button class="more-btn" id="byaMore">Show all ${groups.length} apps</button>` : '');
    box.onclick = e => {
      if (e.target.id === 'byaMore') return renderByApp(box, st, groups.length);
      if (e.target.closest('a')) return;
      const row = e.target.closest('.bya-r');
      if (row) row.classList.toggle('open');
    };
  }

  // ================================================================== APPS
  const appsDefault = { f: 'all', q: '', sort: 'net', dir: -1, n: 60 };
  let appsState = { ...appsDefault };
  const APP_FILTERS = [
    ['all', 'All apps', () => true],
    ['bfs', 'Built for Shopify', a => a.bfs],
    ['new', 'New in 2026 (10+ reviews)', a => a.new10],
    ['lean', '30%+ from these networks', a => a.net >= 5 && a.net >= 0.3 * a.total],
    ['gone', 'Removed from Shopify', a => !a.listed],
  ];
  function pageApps(q) {
    appsState = { ...appsDefault, f: q.get('f') || 'all' };
    const LA = A.filter(a => !a.onlyRemoved);
    main.innerHTML = `
      <header class="ph">
        <div class="sec-k"><b>Apps</b><span class="sep">·</span>Shopify App Store</div>
        <h1>${fmt(LA.length)} apps reviewed by these networks</h1>
        <p>Every Shopify app that received at least one review from the ${T.stores} coordinated stores we found (Jan 2025 – ${mS(SUM.corpus.last)}). Click any app to see its review timeline and read every review.</p>
        <div class="note"><b>To be fair:</b> Getting reviews from these ${T.stores} stores doesn’t prove the app owner paid for them — an agency, marketer, or competitor could have.</div>
      </header>
      <div class="toolbar">
        <div class="seg" id="seg">${APP_FILTERS.map(([k, l, f]) => `<button data-f="${k}" class="${appsState.f === k ? 'on' : ''}">${l}<small>${LA.filter(f).length}</small></button>`).join('')}</div>
        <input class="search" id="q" placeholder="Search apps or developers" autocomplete="off">
      </div>
      <div id="list"></div>
      ${pageFoot()}`;
    const list = $('#list');
    const update = () => {
      const f = (APP_FILTERS.find(x => x[0] === appsState.f) || APP_FILTERS[0])[2];
      const qq = appsState.q.trim().toLowerCase();
      const rows = LA.filter(f).filter(a => !qq || aN(a.i).toLowerCase().includes(qq) || dN(a.dev).toLowerCase().includes(qq));
      const key = { name: a => aN(a.i).toLowerCase(), launched: a => a.launched || '', total: a => a.total, net: a => a.net, pct: a => a.pct }[appsState.sort];
      rows.sort((p, q2) => (key(p) > key(q2) ? 1 : key(p) < key(q2) ? -1 : q2.net - p.net) * appsState.dir);
      const th = (k, l, cls = '') => `<th class="s ${cls}${appsState.sort === k ? ' on' + (appsState.dir > 0 ? ' asc' : '') : ''}" data-s="${k}">${l}</th>`;
      list.innerHTML = `
        <p class="count">Showing ${plural(rows.length, 'app')}</p>
        <table class="t"><thead><tr>${th('name', 'App')}${th('launched', 'Launched')}${th('total', 'Total reviews', 'r')}${th('net', `From these ${T.stores} stores`, 'r')}${th('pct', 'Share of reviews', 'r')}</tr></thead>
        <tbody>${rows
          .slice(0, appsState.n)
          .map(
            a => `<tr class="go" data-href="#/app/${encodeURIComponent(a.h)}"><td><span class="nm">${esc(aN(a.i))}</span>${a.bfs ? '<span class="badge">Built for Shopify</span>' : ''}${a.listed ? '' : '<span class="badge">removed from Shopify</span>'}<span class="sb">${esc(dN(a.dev))}</span></td><td class="muted num">${a.launched ? dL(a.launched) : '—'}</td><td class="r">${fmt(a.total)}</td><td class="r">${fmt(a.net)}</td><td class="r"><span class="share"><i><b style="width:${Math.min(100, a.pct)}%"></b></i><span>${a.pct.toFixed(0)}%</span></span></td></tr>`
          )
          .join('')}</tbody></table>
        ${rows.length > appsState.n ? `<button class="more-btn showmore" id="more">Show more</button>` : ''}`;
    };
    update();
    $('#seg').onclick = e => {
      const b = e.target.closest('button');
      if (!b) return;
      appsState.f = b.dataset.f;
      appsState.n = 60;
      $$('#seg button').forEach(x => x.classList.toggle('on', x === b));
      update();
    };
    $('#q').oninput = e => {
      appsState.q = e.target.value;
      appsState.n = 60;
      update();
    };
    list.onclick = e => {
      const th = e.target.closest('th[data-s]');
      if (th) {
        const k = th.dataset.s;
        appsState.dir = appsState.sort === k ? -appsState.dir : k === 'name' ? 1 : -1;
        appsState.sort = k;
        update();
      }
      if (e.target.id === 'more') {
        appsState.n += 100;
        update();
      }
    };
  }

  // ================================================================== APP DETAIL
  function pageApp(h) {
    const ai = A.findIndex(a => a.h === h);
    if (ai < 0) {
      location.hash = '#/apps';
      return;
    }
    const a = A[ai];
    const rv = (revByApp.get(ai) || []).slice().sort((p, q) => q.day - p.day || q.id - p.id);
    const meta = [
      `by ${esc(dN(a.dev))}`,
      a.launched ? `Launched ${dL(a.launched)}` : '',
      a.bfs ? 'Built for Shopify quality badge' : '',
      a.listed ? '' : '<span class="red">Removed from Shopify</span>',
      `<a href="https://apps.shopify.com/${encodeURIComponent(a.h)}/reviews" target="_blank" rel="noopener">Live reviews on Shopify ↗</a>`,
    ]
      .filter(Boolean)
      .join(' · ');
    main.innerHTML = `
      <header class="ph">
        <div class="crumb"><a href="#/apps">Apps</a> / ${esc(aN(ai))}</div>
        <h1>${esc(aN(ai))}</h1>
        <div class="meta">${meta}</div>
        <div class="note"><b>To be fair:</b> Having reviews from these ${T.stores} coordinated stores does not prove the app owner paid for them — an agency, marketer, or competitor could have.</div>
        <div class="stats">
          <div><b>${fmt(a.total)}</b><span>total live reviews<br>on Shopify</span></div>
          <div><b class="red">${fmt(a.net)}</b><span>from the ${T.stores}<br>coordinated stores</span></div>
          <div><b>${a.pct.toFixed(1)}%</b><span>share of all<br>live reviews</span></div>
          <div><b>${a.netStores}</b><span>different stores<br>from these networks</span></div>
        </div>
      </header>
      <section class="block">
        <h3 class="fig-t">Every live review over time</h3>
        <p class="fig-s">${a.series.kind === 'points' ? `Each dot is one live review on Shopify. Red dots came from the ${T.stores} coordinated stores; gray dots are normal stores. Hover any dot for details.` : `Reviews posted per month. Red bars came from the ${T.stores} coordinated stores; gray bars are all other stores.`}</p>
        <div id="tl" class="chart"></div>
        <div class="legend"><span><i class="sw-dot"></i>From these ${T.stores} stores</span><span><i class="sw-dot gray"></i>From normal stores</span>${a.series.kind === 'points' ? '<span><i class="sw-dot hollow"></i>1 or 2 stars</span>' : ''}</div>
      </section>
      <section class="block">
        <h3 class="fig-t">Reviews from the ${T.stores} coordinated stores</h3>
        <p class="fig-s">${plural(rv.length, 'review')} since January 2025, newest first${rv.some(r => r.x) ? ', including reviews deleted since' : ''}.</p>
        <div>${rv.map(r => reviewItem(r, { hideApp: true })).join('')}</div>
      </section>
      ${pageFoot()}`;
    const draw = () => drawAppTimeline($('#tl'), ai, { maxH: 240 });
    draw();
    redraw = draw;
  }

  function reviewItem(r, o = {}) {
    const s = S[r.s];
    const flags = [
      r.paid ? '<span class="red">Complained it wasn’t paid</span>' : '',
      r.copy === 2 ? '<span class="red">Word‑for‑word copy of another store’s review</span>' : r.copy === 1 ? '<span>Shared wording with another store’s review</span>' : '',
      r.x ? '<span class="red">Deleted from Shopify since</span>' : '',
      r.gone ? '<span>App removed from Shopify</span>' : '',
      r.e ? '<span>Edited</span>' : '',
    ].join('');
    return `<article class="rev">
      <div class="rev-side">${o.hideStore ? '' : `<a class="st" href="#/store/${r.s}">${esc(sN(r.s))}</a>${esc(s.country)} · ${groupName(r.s)}<br>`}${dL(r.d)}</div>
      <div>
        <div class="rev-head">${stars(r.r)}${o.hideApp ? '' : `<span>on ${appA(r.a, '')}</span>`}</div>
        ${r.b.trim() ? `<p class="rev-text">${rich(r.b)}</p>` : '<p class="rev-text empty">No text</p>'}
        <div class="rev-foot"><span>${esc(r.u || 'Install time not shown')}</span>${flags}<a href="${onShopify(r.id)}" target="_blank" rel="noopener">View on Shopify ↗</a></div>
      </div>
    </article>`;
  }

  // ================================================================== STORES
  const netOptions = sel =>
    `<option value="all">All groups</option>${NET_IDS.map(id => `<option value="${netNo(id)}"${sel === String(netNo(id)) ? ' selected' : ''}>${netName(id)}</option>`).join('')}<option value="tag"${sel === 'tag' ? ' selected' : ''}>Moves alongside networks</option>`;
  const inGroup = (s, g) => g === 'all' || (g === 'tag' ? !s.core : s.core && String(netNo(s.net)) === g);
  const storesDefault = { net: 'all', country: 'all', paid: false, hop: false, q: '', sort: 'reviews', dir: -1, n: 80 };
  let storesState = { ...storesDefault };
  function pageStores(q) {
    storesState = { ...storesDefault, net: q.get('network') || q.get('ring') || 'all', paid: q.get('paid') === '1' };
    const countries = [...new Set(S.map(s => s.country))].sort();
    main.innerHTML = `
      <header class="ph">
        <div class="sec-k"><b>Stores</b><span class="sep">·</span>The ${T.stores} coordinated accounts</div>
        <h1>${T.stores} coordinated stores</h1>
        <p>Every Shopify store caught by our high-confidence network rules: ${T.core_stores} core stores across ${T.networks} networks, plus ${T.synced_stores} quieter stores moving with them. Click any store to see its timeline, partners, and reviews.</p>
        <div class="note">Shopify doesn’t show public account IDs on reviews, so each row below is a store name + the country listed on its reviews. Generic names like “My Store” were excluded.</div>
      </header>
      <div class="toolbar">
        <div class="filters">
          <input class="search" id="q" placeholder="Search store name or country" autocomplete="off">
          <select class="sel" id="g">${netOptions(storesState.net)}</select>
          <select class="sel" id="c"><option value="all">All claimed countries</option>${countries.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join('')}</select>
          <label class="chk"><input type="checkbox" id="p"> Complained it wasn’t paid</label>
          <label class="chk"><input type="checkbox" id="h"> Same name in multiple countries</label>
        </div>
      </div>
      <div id="list"></div>
      ${pageFoot()}`;
    $('#p').checked = storesState.paid;
    const list = $('#list');
    const update = () => {
      const st = storesState;
      const qq = st.q.trim().toLowerCase();
      const rows = S.filter(s => inGroup(s, st.net) && (st.country === 'all' || s.country === st.country) && (!st.paid || s.paid) && (!st.hop || s.hop) && (!qq || sN(s.i).toLowerCase().includes(qq) || s.country.toLowerCase().includes(qq)));
      const key = {
        name: s => sN(s.i).toLowerCase(),
        country: s => s.country,
        group: s => (s.core ? s.net : 99),
        reviews: s => s.reviews,
        five: s => s.five / s.reviews,
        first: s => s.first,
        links: s => (s.core ? LINKS.get(s.i).length : ALONG.get(s.i).filter(([p]) => S[p].core).length),
      }[st.sort];
      rows.sort((a, b) => (key(a) > key(b) ? 1 : key(a) < key(b) ? -1 : a.i - b.i) * st.dir);
      const th = (k, l, cls = '') => `<th class="s ${cls}${st.sort === k ? ' on' + (st.dir > 0 ? ' asc' : '') : ''}" data-s="${k}">${l}</th>`;
      list.innerHTML = `
        <p class="count">Showing ${plural(rows.length, 'store')}</p>
        <table class="t"><thead><tr>${th('name', 'Store')}${th('country', 'Claimed country')}${th('group', 'Network')}${th('reviews', 'Reviews', 'r')}${th('five', '5 stars', 'r')}${th('first', 'Active')}${th('links', 'Connected stores', 'r')}</tr></thead>
        <tbody>${rows
          .slice(0, st.n)
          .map(
            s => `<tr class="go" data-href="#/store/${s.i}"><td><span class="nm">${esc(sN(s.i))}</span>${s.paid ? '<span class="badge red">said it wasn’t paid</span>' : ''}${s.hop ? '<span class="badge">multiple countries</span>' : ''}</td><td class="muted">${esc(s.country)}</td><td>${groupName(s.i)}</td><td class="r">${s.reviews}</td><td class="r">${pc(s.five, s.reviews, 0)}</td><td class="muted num">${dS(s.first)} – ${dL(s.last)}</td><td class="r">${s.core ? LINKS.get(s.i).length : `${ALONG.get(s.i).filter(([p]) => S[p].core).length}<span class="k"> network stores</span>`}</td></tr>`
          )
          .join('')}</tbody></table>
        ${rows.length > st.n ? `<button class="more-btn showmore" id="more">Show more</button>` : ''}`;
    };
    update();
    $('#g').onchange = e => ((storesState.net = e.target.value), update());
    $('#c').onchange = e => ((storesState.country = e.target.value), update());
    $('#p').onchange = e => ((storesState.paid = e.target.checked), update());
    $('#h').onchange = e => ((storesState.hop = e.target.checked), update());
    $('#q').oninput = e => ((storesState.q = e.target.value), update());
    list.onclick = e => {
      const th = e.target.closest('th[data-s]');
      if (th) {
        const k = th.dataset.s;
        storesState.dir = storesState.sort === k ? -storesState.dir : ['name', 'country', 'group', 'first'].includes(k) ? 1 : -1;
        storesState.sort = k;
        update();
      }
      if (e.target.id === 'more') {
        storesState.n += 120;
        update();
      }
    };
  }

  // ================================================================== STORE DETAIL
  function pageStore(i) {
    if (!(i >= 0 && i < S.length)) {
      location.hash = '#/stores';
      return;
    }
    const s = S[i];
    const rv = (revByStore.get(i) || []).slice().sort((p, q) => q.day - p.day || q.id - p.id);
    const live = rv.filter(r => !r.x);
    const tog = live.filter(r => r.tog).length;
    const partners = ALONG.get(i).slice(0, 14);
    const linked = new Set(LINKS.get(i).map(([p]) => p));
    const sameName = S.filter(o => o.name === s.name && o.i !== i);
    main.innerHTML = `
      <header class="ph">
        <div class="crumb"><a href="#/stores">Stores</a> / ${esc(sN(i))}</div>
        <h1>${esc(sN(i))}</h1>
        <div class="meta">Claimed country: ${esc(s.country)} · ${groupA(i)} · First review on Shopify: ${dL(s.firstEver)}${s.paid ? ' · <span class="red">Complained it wasn’t paid for reviews</span>' : ''}${sameName.length ? ` · Same name also listed in ${sameName.map(o => `<a href="#/store/${o.i}">${esc(o.country)}</a>`).join(', ')}` : ''}</div>
        <div class="stats">
          <div><b>${live.length}</b><span>live reviews<br>since Jan 2025</span></div>
          <div><b>${pc(live.filter(r => r.r === 5).length, live.length)}</b><span>gave 5 stars</span></div>
          <div><b>${pc(tog, live.length)}</b><span>posted within 7 days of another<br>of the ${T.stores} stores, on the same app</span></div>
          <div><b>${rv.length - live.length}</b><span>deleted from<br>Shopify since</span></div>
        </div>
      </header>
      <section class="block"><h3 class="fig-t">Reviews over time</h3><p class="fig-s">Each dot is one live review. <span class="red">Red</span> means another of the ${T.stores} coordinated stores reviewed the same app within 7 days. Click any dot to open the app.</p><div id="strip" class="chart"></div></section>
      <section class="block"><h3 class="fig-t">Stores it shares developers with</h3><p class="fig-s">Other stores from the ${T.stores} caught stores that reviewed the same developers, most shared developers first.${s.core ? ' Sharing 3+ developers at odds worse than 1 in 30 million creates a direct connection.' : ''}</p>
        <ul class="partners">${partners.map(([p, n]) => `<li><span>${storeA(p, '')} <span class="faint">· ${groupName(p)}</span></span><span>${plural(n, 'shared developer')}${linked.has(p) ? ' · connected' : ''}</span></li>`).join('')}</ul>
        ${ALONG.get(i).length > partners.length ? `<p class="foot">And ${ALONG.get(i).length - partners.length} more stores.</p>` : ''}
      </section>
      <section class="block"><h3 class="fig-t">Every review by ${esc(sN(i))}</h3><p class="fig-s">${plural(rv.length, 'review')} since January 2025, newest first.</p><div>${rv.map(r => reviewItem(r, { hideStore: true })).join('')}</div></section>
      ${pageFoot()}`;
    const draw = () => {
      const items = live.map((r, k) => ({ day: r.day, cls: r.tog ? 'g' : 'o', order: 0, k }));
      if (!items.length) return;
      const d0 = Math.min(...items.map(x => x.day)) - 14;
      dotTimeline($('#strip'), items, {
        d0, d1: SNAP_DAY + 2, maxH: 150, top: 12, minH: 40,
        tip: k => {
          const r = live[k];
          return `<div class="tt">${esc(aN(r.a))}</div>${dL(r.d)} · ${stars(r.r)}<br>${esc(r.u || '')}${r.tog ? `<br><span class="r">another of the ${T.stores} stores reviewed it within 7 days</span>` : ''}`;
        },
      });
      const svg = $('#strip svg');
      if (svg)
        svg.addEventListener('click', e => {
          const c = e.target.closest('circle[data-k]');
          if (c) location.hash = '#/app/' + encodeURIComponent(A[live[+c.dataset.k].a].h);
        });
    };
    draw();
    redraw = draw;
  }

  // ================================================================== REVIEWS
  const revDefault = { q: '', net: 'all', stars: 'all', inst: 'all', status: 'live', flag: 'all', month: 'all', n: 40 };
  let revState = { ...revDefault };
  const INST = { lt1: [0, 1], h: [1, 24], d: [24, 168], w: [168, 720], m: [720, Infinity] };
  function pageReviews(q) {
    revState = { ...revDefault, flag: q.get('flag') || 'all', month: q.get('month') || 'all', net: q.get('network') || q.get('ring') || 'all' };
    const months = [...new Set(R.map(r => r.d.slice(0, 7)))].sort().reverse();
    main.innerHTML = `
      <header class="ph">
        <div class="sec-k"><b>Reviews</b><span class="sep">·</span>Direct links to Shopify</div>
        <h1>Every review from these ${T.stores} stores</h1>
        <p>All ${fmt(R.length)} reviews posted by the ${T.stores} coordinated stores between Jan 2025 and ${mS(SUM.corpus.last)}. Filter by star rating, time after install, or red flags — and click “View on Shopify” on any review to verify it live.</p>
      </header>
      <div class="toolbar">
        <div class="filters">
          <input class="search" id="q" placeholder="Search review text, stores, apps" autocomplete="off">
          <select class="sel" id="g">${netOptions(revState.net)}</select>
          <select class="sel" id="st"><option value="all">Any rating</option><option value="5">5 stars</option><option value="4">4 stars</option><option value="low">1–3 stars</option></select>
          <select class="sel" id="in"><option value="all">Any install time</option><option value="lt1">Under 1 hour</option><option value="h">1–23 hours</option><option value="d">1–6 days</option><option value="w">7–29 days</option><option value="m">30+ days</option></select>
          <select class="sel" id="mo"><option value="all">Any month</option>${months.map(m => `<option value="${m}">${mS(m + '-01')}</option>`).join('')}</select>
          <select class="sel" id="fl"><option value="all">All reviews</option><option value="paid">Complained it wasn’t paid</option><option value="copy">Word‑for‑word copy</option><option value="share">Shared wording</option></select>
          <select class="sel" id="ss"><option value="live">Still live on Shopify</option><option value="removed">Deleted since</option><option value="gone">App removed from Shopify</option><option value="all">All (live + deleted)</option></select>
        </div>
      </div>
      <div id="list"></div>
      ${pageFoot()}`;
    const bind = (id, key) => {
      const el = $('#' + id);
      el.value = revState[key];
      el.onchange = () => {
        revState[key] = el.value;
        revState.n = 40;
        update();
      };
    };
    const list = $('#list');
    const update = () => {
      const st = revState;
      const qq = st.q.trim().toLowerCase();
      const rows = R.filter(r => {
        if (st.status === 'live' && r.x) return false;
        if (st.status === 'removed' && !r.x) return false;
        if (st.status === 'gone' && !r.gone) return false;
        if (!inGroup(S[r.s], st.net)) return false;
        if (st.stars === '5' && r.r !== 5) return false;
        if (st.stars === '4' && r.r !== 4) return false;
        if (st.stars === 'low' && r.r > 3) return false;
        if (st.inst !== 'all' && !(r.h != null && r.h >= INST[st.inst][0] && r.h < INST[st.inst][1])) return false;
        if (st.month !== 'all' && !r.d.startsWith(st.month)) return false;
        if (st.flag === 'paid' && !r.paid) return false;
        if (st.flag === 'copy' && r.copy !== 2) return false;
        if (st.flag === 'share' && !r.copy) return false;
        if (qq && !(r.b.toLowerCase().includes(qq) || sN(r.s).toLowerCase().includes(qq) || aN(r.a).toLowerCase().includes(qq))) return false;
        return true;
      }).sort((p, q2) => q2.day - p.day || q2.id - p.id);
      list.innerHTML = `<p class="count">Showing ${plural(rows.length, 'review')}</p><div>${rows.slice(0, st.n).map(r => reviewItem(r)).join('')}</div>${rows.length > st.n ? `<button class="more-btn showmore" id="more">Show more</button>` : ''}`;
    };
    bind('g', 'net');
    bind('st', 'stars');
    bind('in', 'inst');
    bind('mo', 'month');
    bind('fl', 'flag');
    bind('ss', 'status');
    $('#q').oninput = e => {
      revState.q = e.target.value;
      revState.n = 40;
      update();
    };
    list.onclick = e => {
      if (e.target.id === 'more') {
        revState.n += 60;
        update();
      }
    };
    update();
  }

  // ================================================================== METHOD
  const PLAIN_SETTINGS = {
    baseline: 'Main rules used across this website (odds < 1 in 30M core, < 1 in 1M moving with them)',
    no_merge: 'Without merging clusters that target mostly the same developers',
    core_only: 'Core networks only (excluding quieter stores moving with them)',
    core_70: 'Looser core odds: < 1 in 10 million',
    core_80: 'Stricter core odds: < 1 in 100 million',
    core_90: 'Strictest core odds: < 1 in 1 billion',
    devs_4: 'Stricter match: 4+ shared developers instead of 3+',
    strict_core_4_80: 'Strictest core only: 4+ shared developers & odds < 1 in 100M',
    follow_55: 'Looser “moving with network” odds: < 1 in 300k',
    follow_65: 'Stricter “moving with network” odds: < 1 in 3 million',
    follow_3devs: 'Stricter “moving with network”: 3+ developers instead of 2+',
    group_min_8: 'Larger minimum network size: 8+ stores instead of 5+',
    since_2026: 'Only look at reviews from 2026',
    all_years: 'Look at all years (2012–2026)',
    with_removed: 'Include reviews that were later deleted',
  };

  function pageMethod() {
    const N = SFR.nulls, C = SUM.corpus, cap2 = SUM.captured;
    const cats = {
      paid_review_confession: 'Explicitly complained it wasn’t paid for reviews',
      coordinated_1star_raid: 'Coordinated 1‑star attack (several network stores gave 1 star within days)',
      related_dispute: 'On an app tied to a payment complaint',
      other: 'Normal complaint, or unclear',
    };
    const oneStarGroups = by(SFR.oneStar, o => o.cat);
    const totRuns = N.shuffled.runs + N.shuffled_same_kind.runs + N.shuffled_same_country.runs + N.shuffled_same_country_cat.runs;
    const nullRows = [
      ['Randomly scrambled across the whole App Store', N.shuffled, N.shuffled_follow],
      ['Only swapped within the same app type (e.g. SEO with SEO)', N.shuffled_same_kind, N.shuffled_follow_same_kind],
      ['Only swapped among stores in the same country', N.shuffled_same_country, N.shuffled_follow_same_country],
      ['Only swapped inside the exact same country AND app type', N.shuffled_same_country_cat, N.shuffled_follow_same_country_cat],
    ];
    main.innerHTML = `
      <header class="ph">
        <div class="sec-k"><b>Method, checks &amp; watchlists</b></div>
        <h1>How we found them — what is high confidence vs. what is less certain</h1>
        <p>Everything on the rest of this site uses only our <b>high-confidence networks</b> (${T.stores} stores — near-zero chance of luck across ${fmt(totRuns)} random scrambles). Below you can read the exact rules in plain English, see all ${T.networks} networks with notes, and inspect our <b>separate lower-confidence watchlists</b> that we deliberately leave out of the headline numbers. Full technical write-up: ${repoLink('METHODOLOGY.md')}.</p>
      </header>
      <div class="prose">
        <h2>1. What data we looked at</h2>
        <table class="kv">
          <tr><td>Collected up to</td><td>${dL(SNAP)}, ${SFR.snapshot.slice(11, 16)} UTC, from public review pages on apps.shopify.com</td></tr>
          <tr><td>Total reviews collected</td><td>${fmt(C.total_reviews_incl_removed)} reviews written between ${dL(C.first)} and ${dL(C.last)}. ${fmt(C.reviews)} of them were still live on Shopify when we last checked.</td></tr>
          <tr><td>Reviews we searched</td><td>All live reviews from January 2025 onward: <b>${fmt(C.period_reviews)} reviews</b> from ${fmt(C.period_stores)} stores (${fmt(C.period_store_dev_edges)} unique store–developer pairs across ${fmt(C.period_developers)} developers).</td></tr>
          <tr><td>How we identify a store</td><td>Store name + the country shown on its reviews (Shopify doesn’t show public account IDs). Generic names like “My Store” are left out so unrelated shops aren’t merged.</td></tr>
          <tr><td>Re‑checked in Dec 2026</td><td>Every review by these ${T.stores} stores was checked again between ${cap2.rechecked_since.slice(0, 10)} and ${dS(SNAP)}: ${fmt(cap2.published_set.seen_up)} were still live, ${fmt(cap2.published_set.seen_removed)} had been deleted, ${fmt(cap2.published_set.app_removed)} were on removed apps${cap2.published_set.not_requested_again ? `, and ${fmt(cap2.published_set.not_requested_again)} were not re-requested` : ''}.</td></tr>
        </table>

        <h2>2. High-confidence rules — two facts only (counted everywhere on this site)</h2>
        ${paperBanner(true)}
        <table class="kv">
          <tr><td>Only two facts used</td><td><b>Which store</b> wrote the review and <b>which developer</b> made the app. Reviewing multiple apps from the same developer counts once per store, so loyal customers of one developer never link two stores together.</td></tr>
          <tr><td>Connecting two stores</td><td>We connect two stores when they reviewed at least <b>${P.min_shared_devs} of the same developers</b> and the chance of that overlap happening by pure luck — taking into account how active each store is and how popular each developer is — is <b>less than 1 in 30 million</b>.</td></tr>
          <tr><td>Forming networks</td><td>Connected clusters of <b>${P.group_min}+ stores</b> form a network. If two clusters share at least ${Math.round(P.group_merge_overlap * 100)}% of the smaller cluster’s repeated developers, we merge them so separate waves of the same operation stay in one network.</td></tr>
          <tr><td>Quieter stores moving with a network</td><td>We also include stores outside the core networks that reviewed at least <b>${P.follow_min_devs} developers</b> heavily targeted by one network (reviewed by ${P.target_core_hits}+ core stores in that network), when the random chance of landing on them is <b>less than 1 in 1 million</b>.</td></tr>
          <tr><td>Never used to pick anyone</td><td>Star ratings, review text, install time, posting dates, country switches and deleted reviews. All of those stay untouched so they work as an honest blind test afterward.</td></tr>
        </table>

        <h2>3. Could this be coincidence? (${fmt(totRuns)} random scrambles)</h2>
        <p>We kept every store’s real review count and every developer’s real popularity, then randomly scrambled who reviewed whom across four progressively tougher tests. Even in the harshest test — forcing every swap to stay inside the exact same country AND app type — luck almost never creates a single 5-store network:</p>
        <table class="t dense">
          <thead><tr><th>Random scramble test</th><th class="r">Tries</th><th class="r">Linked store pairs<br><span class="k">avg (highest ever)</span></th><th class="r">Networks of 5+ stores<br><span class="k">tries with any (max stores)</span></th><th class="r">Moving-alongside stores<br><span class="k">avg (highest ever)</span></th></tr></thead>
          <tbody>
            <tr class="base"><td><b>Real Shopify reviews</b></td><td class="r">—</td><td class="r"><b>${fmt(N.real.pairs)}</b></td><td class="r"><b>${T.networks} networks (${fmt(T.core_stores)} core stores)</b></td><td class="r"><b>${fmt(T.synced_stores)}</b></td></tr>
            ${nullRows.map(([lbl, c, f]) => `<tr><td>${lbl}</td><td class="r">${c.runs}</td><td class="r">${c.mean.toFixed(2)} <span class="k">(max ${c.max})</span></td><td class="r"><b>${c.groups_runs_with_any}/${c.runs}</b> <span class="k">(max ${c.group_stores_max})</span></td><td class="r">${f.mean.toFixed(2)} <span class="k">(max ${f.max})</span></td></tr>`).join('')}
          </tbody>
        </table>

        <h2>4. All ${T.networks} high-confidence networks (nothing hidden)</h2>
        <p>Every network returned by the exact rule above is shown below — none were hand-picked or silently deleted. Notice that <b>Network 1</b> and <b>Network 2</b> account for nearly 90% of all stores, and <b>Network 4</b> is openly flagged with a caution note because three separate developer accounts belong to one Hanoi studio:</p>
      </div>
      <table class="t dense">
        <thead><tr><th>Network</th><th class="r">Stores<br><span class="k">core+alongside</span></th><th class="r">Reviews</th><th class="r">Developers</th><th class="r">5★</th><th class="r">≤7d</th><th class="r">≥4w</th><th>Top developers</th><th>Plain-English note</th></tr></thead>
        <tbody>${(SFR.networkGroups || []).map(g => `<tr><td><b>Network ${+g.network_id + 1}</b></td><td class="r"><b>${g.total_stores}</b> <span class="k">(${g.core_stores}+${g.synced_stores})</span></td><td class="r">${fmt(+g.reviews)}</td><td class="r">${g.developers}</td><td class="r">${g.pct_five_star}%</td><td class="r">${g.pct_le_7d}%</td><td class="r">${g.pct_ge_4w}%</td><td>${esc(g.top_developers)}</td><td class="muted">${esc(g.note || '')}</td></tr>`).join('')}</tbody>
      </table>
      <div class="prose">
        <h2>5. What if we change the rules?</h2>
        <p>We re‑ran the exact same search changing one setting at a time — stricter odds up to 1 in 1 billion, 4+ shared developers, core networks only, 2026 only, or counting deleted reviews. The same pattern holds every time, and ~99% of reviews are still 5 stars.</p>
      </div>
      <table class="t dense">
        <thead><tr><th>Rule variation</th><th class="r">Networks</th><th class="r">Stores</th><th class="r">Reviews</th><th class="r">5 stars</th><th class="r">New “Built for Shopify” apps (30%+)</th><th class="r">All new 2026 apps (30%+)</th></tr></thead>
        <tbody>${SFR.sensitivity
          .map(v => `<tr class="${v.scenario === 'baseline' ? 'base' : ''}"><td>${esc(PLAIN_SETTINGS[v.scenario] || v.description)}</td><td class="r">${v.core_networks}</td><td class="r">${fmt(+v.total_stores)}</td><td class="r">${fmt(+v.reviews)}</td><td class="r">${(+v.pct_five_star).toFixed(1)}%</td><td class="r">${v.bfs_2026_leaning} of ${v.bfs_2026_apps}</td><td class="r">${v.new_2026_leaning} of ${v.new_2026_apps}</td></tr>`)
          .join('')}</tbody>
      </table>
      <div class="prose">
        <h2 id="watchlists">6. Less certain watchlists (NOT counted in our ${T.stores} stores)</h2>
        <div class="callout-bar red-edge"><b>Warning — lower confidence:</b> Unlike the ${T.networks} networks above, the two tables below <b>cannot be proved to be fake</b> from public data alone. Legitimate Shopify agencies, cross-promoted app suites, real community launches, email blasts, and aggressive in-app review pop-ups can create the exact same patterns. <b>Zero stores or apps from these watchlists are included in any headline number on this site.</b></div>
        <h3>Watchlist 1: One developer’s own apps</h3>
        <p>Because our main rules count only once per developer, a developer faking reviews purely across its <em>own</em> apps won’t show up in our main networks. Below are developers where an unusually large share of reviewers reviewed 3+ of their small apps (compared to 1-app reviewers). Normal multi-app developers sit around 0.01–0.04× — but a real agency installing its tools across a few multi-region client stores (like <code>DigiHyper</code>) also scores high here, which is why we keep this list strictly separate (${repoLink('results/watchlist_single_dev.csv')}).</p>
      </div>
      <table class="t dense">
        <thead><tr><th>Developer</th><th>Country</th><th class="r">Small apps</th><th class="r">BFS</th><th class="r">1-app stores</th><th class="r">2-app</th><th class="r">3+-app</th><th class="r">3+ / 1 ratio</th><th class="r">5★ (1→3+)</th><th class="r">≤7d (3+)</th><th class="r">Already in networks</th></tr></thead>
        <tbody>${(SFR.watchlistSingleDev || []).map(x => `<tr><td>${esc(dN(x.developer_name))} <span class="k">${esc(x.developer_handle)}</span></td><td>${esc(x.developer_country)}</td><td class="r">${x.small_apps_reviewed}</td><td class="r">${x.bfs_apps}</td><td class="r">${x.stores_1app}</td><td class="r">${x.stores_2apps}</td><td class="r"><b>${x.stores_3p_apps}</b></td><td class="r">${(+x.ratio_3p_to_1).toFixed(2)}×</td><td class="r">${x.pct_5star_1app}% → ${x.pct_5star_3p}%</td><td class="r">${x.pct_le7d_3p}%</td><td class="r">${x.tier1_overlap_stores}</td></tr>`).join('')}</tbody>
      </table>
      <div class="prose">
        <h3>Watchlist 2: Sudden 1-week review spikes on a single app</h3>
        <p>If fake accounts only ever review <em>one</em> app, no co-review network algorithm can see them. Below are live apps whose busiest week jumped 7× or more above their normal pace (with 95%+ 5 stars and either very short install times or reviews clustered in one non-US country). Holiday apps, onboarding review pop-ups, and real local promo launches appear right next to suspicious single-app dumps — inspect the raw columns yourself (${repoLink('results/watchlist_surges.csv')}).</p>
      </div>
      <table class="t dense">
        <thead><tr><th>App</th><th>Developer</th><th>BFS</th><th>Peak week</th><th class="r">Peak / Total</th><th class="r">Spike</th><th class="r">5★</th><th class="r">≤7d</th><th class="r">≤30m</th><th class="r">1-app stores</th><th>Top country</th><th class="r">Blank text</th><th class="r">Exact copies</th></tr></thead>
        <tbody>${(SFR.watchlistSurges || []).map(x => `<tr><td><code>${esc(x.app_handle)}</code></td><td>${esc(dN(x.developer_name))}</td><td>${x.built_for_shopify === 'True' ? 'Yes' : ''}</td><td>${esc(x.peak_week)}</td><td class="r"><b>${x.peak_week_reviews}</b> / ${x.reviews_2025_plus}</td><td class="r">${x.burst_ratio}×</td><td class="r">${x.pct_5star_peak}%</td><td class="r">${x.pct_le7d_peak}%</td><td class="r">${x.pct_le30m_peak}%</td><td class="r">${x.pct_one_app_stores}%</td><td>${esc(x.top_country)} (${x.top_country_pct}%)</td><td class="r">${x.pct_empty_body}%</td><td class="r">${x.identical_copy_pairs}</td></tr>`).join('')}</tbody>
      </table>
      <div class="prose">
        <h2>7. How many reviews were later deleted?</h2>
        <p>Out of ${fmt(cap2.published_set.reviews)} reviews these ${T.stores} stores posted since Jan 2025, ${cap2.published_set.seen_removed} were deleted by early December and ${cap2.published_set.app_removed} vanished with apps removed from Shopify — meaning <b>${p0(pct(cap2.published_set.seen_up, cap2.published_set.reviews))} are still live</b>.</p>
        <p>Because our main search only uses reviews that are still live, a store drops out once enough of its reviews get deleted. Running the same search with deleted reviews included finds <b>${cap2.with_removed.stores} stores</b> (${fmt(cap2.with_removed.reviews)} reviews, ${cap2.with_removed.seen_removed} deleted). Comparing like with like on the exact same ${cap2.same_apps.apps} apps we re‑checked completely, <b>${pc(cap2.same_apps.network_removed, cap2.same_apps.network_reviews)}</b> of these stores’ reviews were deleted (${cap2.same_apps.network_removed} of ${fmt(cap2.same_apps.network_reviews)}), vs <b>${pc(cap2.same_apps.other_removed, cap2.same_apps.other_reviews)}</b> for normal stores (${cap2.same_apps.other_removed} of ${fmt(cap2.same_apps.other_reviews)}).</p>

        <h2 id="hops">8. Store names that switched countries</h2>
        <p>${SUM.country_hops_count} names from these ${T.stores} stores appear under more than one country since January 2025. Two unrelated shops could share a name, so treat this as a clue rather than proof on its own.</p>
      </div>
      <table class="t dense">
        <thead><tr><th>Store name</th><th>Claimed countries, in order</th></tr></thead>
        <tbody>${SFR.hops
          .map(h => `<tr><td class="nm">${esc(h.name)}</td><td>${h.countries.slice().sort((p, q) => p.first.localeCompare(q.first)).map(c => `${esc(c.country)} <span class="k">${plural(c.n, 'review')} from ${dS(c.first)}</span>`).join(' · ')}</td></tr>`)
          .join('')}</tbody>
      </table>
      <div class="prose">
        <h2>9. Every 1‑star review these stores wrote</h2>
        <p>Almost all of their reviews are 5 stars — they wrote only ${SFR.oneStar.length} one‑star reviews since January 2025 (including deleted ones). Here is every single one.</p>
      </div>
      ${Object.entries(cats)
        .filter(([k]) => oneStarGroups.has(k))
        .map(
          ([k, label]) => `<section class="block" style="margin-top:32px"><h3 class="fig-t">${label} <span class="faint">(${oneStarGroups.get(k).length})</span></h3>${oneStarGroups
            .get(k)
            .map(o => `<article class="rev"><div class="rev-side">${o.s >= 0 ? storeA(o.s, 'st') : ''}${o.s >= 0 ? `${esc(S[o.s].country)} · ${groupName(o.s)}<br>` : ''}${dL(o.d)}</div><div><div class="rev-head">${stars(1)}<span>on ${o.a >= 0 ? appA(o.a, '') : esc(o.app)}</span></div><p class="rev-text">${rich(o.b)}</p><div class="rev-foot">${o.removed ? '<span class="red">Deleted from Shopify since</span>' : ''}<a href="${onShopify(o.id)}" target="_blank" rel="noopener">View on Shopify ↗</a></div></div></article>`)
            .join('')}</section>`
        )
        .join('')}
      <div class="prose">
        <h2>10. Reproduce every number yourself</h2>
        <p>All code and public review data are open‑source. From the repository root:</p>
        <div class="codeblock">python3 scripts/verify_live.py               # compare our rows with live pages on apps.shopify.com
python3 scripts/verify_live.py --sample 20   # plus 20 random reviews by these stores
python3 scripts/verify.py                    # rebuild every result from data/ and compare
python3 scripts/verify.py --full             # also redo the coincidence test (400 random scrambles across 4 null models)
python3 explorer/build.py                    # rebuild this website's data from data/ and results/</div>
        <h2>11. What this doesn’t prove</h2>
        ${LIMITS().map(([h, p]) => `<p><b>${h}</b> ${p}</p>`).join('')}
      </div>
      ${pageFoot()}`;
    if (view.anchor && $('#' + view.anchor)) setTimeout(() => $('#' + view.anchor).scrollIntoView(), 0);
  }

  route();
})();

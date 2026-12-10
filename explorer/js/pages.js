/* Data pages: networks, network, apps, app, stores, store, reviews, method. */
'use strict';

const pageHead = ({ crumb = '', eyebrow = '', title, lede = '', extra = '', cls = '' }) => `
  <header class="ph ${cls}">
    <div class="wrap">
      ${crumb ? `<div class="crumb">${crumb}</div>` : ''}
      ${eyebrow ? `<p class="eyebrow">${eyebrow}</p>` : ''}
      ${title ? `<h1 class="h1">${title}</h1>` : ''}
      ${lede ? `<div class="ph-lede">${lede}</div>` : ''}
      ${extra}
    </div>
  </header>`;
const thS = (state, k, l, cls = '') => `<th class="s ${cls}${state.sort === k ? ' on' + (state.dir > 0 ? ' asc' : '') : ''}" data-s="${k}">${l}</th>`;
const shareBar = (p, c = 'var(--red)') => `<span class="share"><i><b style="width:${Math.min(100, p)}%;background:${c}"></b></i><span>${p.toFixed(0)}%</span></span>`;

// ================================================================== NETWORKS
PAGES.networks = PAGES.rings = function pageNetworks() {
  const excl = SUM.all_groups.excluded_groups || [];
  main.innerHTML = `
    ${pageHead({
      eyebrow: 'Networks',
      title: `The ${numWord(T.networks)} validated networks`,
      lede: `<p>Stage 1 links stores on store–developer overlap alone (Jan 2025 – ${mS(SUM.corpus.last)}) into ${SUM.all_groups.stage1_groups} groups; our non-timing Stage-2 gate keeps <b>${T.networks} validated networks</b> (${T.core_stores} core stores and ${T.synced_stores} peripheral stores, <b>${fmt(T.stores)} in all</b>) and excludes ${excl.length} Stage-1 clusters (${sum(excl.map(x => x.total_stores))} stores) without naming their stores or developers.</p><p><b>Core stores</b> have at least one link: ${P.min_shared_devs} or more shared developers with rarity-weighted score S ≥ ${P.core_surprise_min}. <b>Peripheral stores</b> (hollow rings) have none, but review a network’s main developers at S ≥ ${P.follow_surprise_min}.</p>`,
    })}
    <section class="block">
      <div class="wrap">
        <div class="map-legend">${NET_IDS.map(id => `<a class="ml" href="#/network/${netNo(id)}" data-r="${id}" style="--c:${netColor(id)}"><i></i>${netName(id)}</a>`).join('')}<span class="ml-hint">Hover over a store to see its links · click a store or a label to open it</span></div>
        <div id="net" class="netbox"></div>
      </div>
    </section>
    <section class="block">
      <div class="wrap">
        <h2 class="h3">At a glance</h2>
        <p class="muted">Core stores only, so figures add up across networks. Click a row for that network’s stores and every review, app by app.</p>
        <div class="tbl-wrap"><table class="t">
          <thead><tr><th>Network</th><th class="r">Core stores</th><th class="r">Reviews</th><th class="r">Apps</th><th class="r">Developers</th><th class="r">5 stars</th><th>Listed countries</th><th>Active</th><th>Reviews per month, 2025–26</th></tr></thead>
          <tbody>${NET_IDS.map(id => netRow(id)).join('')}${netRow(-1)}</tbody>
        </table></div>
      </div>
    </section>
    ${pageFoot()}`;
  const draw = () => drawNetMap($('#net'));
  draw();
  redraw = draw;
  const box = $('#net');
  $$('.ml').forEach(el => {
    el.addEventListener('mouseenter', () => box._focusNet && box._focusNet(+el.dataset.r));
    el.addEventListener('mouseleave', () => box._focusNet && box._focusNet(null));
  });
};
function netRow(id) {
  const st = groupStats(id);
  return `<tr class="go" data-href="${id < 0 ? '#/stores?network=tag' : '#/network/' + netNo(id)}">
    <td>${id < 0 ? '<span class="nm">Peripheral stores</span><span class="sb">All networks; no direct link of their own</span>' : `<span class="nm">${netChip(id, { link: false })}</span><span class="sb">${esc(netTitle(id))}</span>`}</td>
    <td class="r">${st.n}</td><td class="r">${fmt(st.reviews)}</td><td class="r">${st.apps}</td><td class="r">${st.devs}</td><td class="r">${pc(st.five, st.reviews)}</td>
    <td>${st.countries.slice(0, 2).map(([c, n]) => `${esc(shortC(c))} <span class="k">${n}</span>`).join(', ')}${st.countries.length > 2 ? `<span class="k">, +${st.countries.length - 2}</span>` : ''}</td>
    <td class="num nowrap">${mS(st.first)} – ${mS(st.last)}</td>
    <td>${spark(st.months, id >= 0 ? netColor(id) : C_GRAY_D)}</td></tr>`;
}

// ================================================================== NETWORK DETAIL
PAGES.network = PAGES.ring = function pageNetwork(v) {
  const id = Number(v.parts[1]) - 1;
  if (!NET_IDS.includes(id)) {
    location.hash = '#/networks';
    return;
  }
  const st = groupStats(id);
  const ng = netGroupRow(id);
  const where = st.countries.length === 1 ? `All of them list ${theC(st.countries[0][0])}` : `Together they list ${st.countries.length} countries`;
  const members = st.idx.slice().sort((p, q) => S[q].reviews - S[p].reviews || p - q);
  const peri = S.filter(s => !s.core && s.syncedNet === id).map(s => s.i).sort((p, q) => S[q].reviews - S[p].reviews);
  const big = st.n > 25;
  const memberRows = list =>
    list
      .map(i => `<tr class="go" data-href="#/store/${i}"><td><span class="nm">${esc(sN(i))}</span>${S[i].hms ? S[i].hms.slice(0, 3).map(markerBadge).join('') : ''}${S[i].hms && S[i].hms.length > 3 ? `<span class="badge">+${S[i].hms.length - 3}</span>` : ''}${S[i].hop ? hopBadge() : ''}</td><td class="muted">${esc(S[i].country)}</td><td class="r">${S[i].reviews}</td><td class="r">${S[i].core ? LINKS.get(i).length : '—'}</td></tr>`)
      .join('');
  const table = list => `<div class="tbl-wrap"><table class="t dense"><thead><tr><th>Store</th><th>Listed country</th><th class="r">Reviews</th><th class="r">Linked stores</th></tr></thead><tbody>${memberRows(list)}</tbody></table></div>`;
  const prev = NET_IDS[NET_IDS.indexOf(id) - 1], next = NET_IDS[NET_IDS.indexOf(id) + 1];
  main.innerHTML = `
    ${pageHead({
      cls: 'net-ph',
      crumb: `<a href="#/networks">Networks</a><span>/</span>${netName(id)}`,
      eyebrow: `<span class="net-dot" style="--c:${netColor(id)}"></span>${netName(id)}`,
      title: esc(netTitle(id)),
      lede: `<p>${netName(id)} has ${plural(st.n, 'core store')}${peri.length ? ` and ${plural(peri.length, 'peripheral store')}` : ''}; the figures below cover the core stores. ${where}. Between ${dL(st.first)} and ${dL(st.last)} they posted ${fmt(st.reviews)} reviews still live on Shopify, on ${plural(st.apps, 'app')} from ${plural(st.devs, 'developer')}.</p>`,
      extra: `${noteBox(`<b>Profile.</b> ${esc(netNote(id))}${id === 1 ? ` Developers in Shopify’s ${ext(CITE.devThread, 'community thread on fake reviews')} documented paid-review sellers pitching this exact slow-dripped, aged-install playbook to evade spike detectors.` : ''}`)}
        ${statCards([
          [pc(st.five, st.reviews), 'of their reviews are five stars'],
          [pc(st.tog, st.reviews), 'posted within 7 days of another store in this network reviewing the same app'],
          [pc(st.week, st.withH), 'posted within 7 days of installing the app'],
          [String(st.paid), st.paid === 1 ? 'store complained it was not paid for reviews' : 'stores complained they were not paid for reviews', st.paid ? 'red' : ''],
        ])}`,
    })}
    <section class="block">
      <div class="wrap">
        <h2 class="h3">How these stores are linked</h2>
        <p class="muted">Each line is a link: ${P.min_shared_devs} or more shared developers at rarity-weighted score S ≥ ${P.core_surprise_min}.${big ? '' : ' The number on a line is how many developers the two stores share.'} Hollow rings are peripheral stores. Hover over a store to highlight its links; click to open it.</p>
        <div id="rnet" class="netbox framed"></div>
      </div>
    </section>
    <section class="block">
      <div class="wrap two">
        <div>
          <h2 class="h3">Stores in ${netName(id)}</h2>
          <div id="mem">${table(members.slice(0, big ? 15 : members.length))}</div>
          ${big ? `<button class="btn ghost" id="memMore">Show all ${members.length} core stores</button>` : ''}
        </div>
        <div>
          <h2 class="h3">Most-reviewed developers</h2>
          <p class="muted small">Share of the network’s reviews (core and peripheral stores).</p>
          <ul class="devlist">${String(ng.top_developers || '')
            .split(/,\s(?=[^,]+\(\d)/)
            .filter(Boolean)
            .map(x => {
              const m = /^(.*)\s\((\d+)%\)$/.exec(x.trim());
              return m ? `<li><span>${esc(m[1])}</span><span class="share"><i><b style="width:${Math.min(100, +m[2] * 2)}%;background:${netColor(id)}"></b></i><span>${m[2]}%</span></span></li>` : '';
            })
            .join('')}</ul>
          ${peri.length ? `<h2 class="h3 mt">Peripheral stores <span class="muted">(${peri.length})</span></h2><p class="muted small">No direct link, but each reviewed ${P.follow_min_devs}+ of this network’s main developers at a binomial shell score ≥ ${P.follow_surprise_min}.</p><div class="chips-list">${peri.slice(0, 40).map(i => `<a class="chip" href="#/store/${i}">${esc(sN(i))}</a>`).join('')}${peri.length > 40 ? `<span class="muted small">+${peri.length - 40} more</span>` : ''}</div>` : ''}
        </div>
      </div>
    </section>
    <section class="block">
      <div class="wrap">
        <h2 class="h3">Who reviewed what</h2>
        <p class="muted" id="mxcap"></p>
        <div id="matrix" class="mx"></div>
      </div>
    </section>
    <section class="block">
      <div class="wrap">
        <h2 class="h3">Reviews, app by app</h2>
        <p class="muted">Apps reviewed by the most stores in ${netName(id)} first. A <b class="red">red date</b> means another store in this network reviewed the same app within 7 days. Click a row to read the whole review.</p>
        <div id="bya" class="bya"></div>
      </div>
    </section>
    <section class="block">
      <div class="wrap pager">${prev != null ? `<a class="btn ghost" href="#/network/${netNo(prev)}">← ${netName(prev)}</a>` : '<span></span>'}${next != null ? `<a class="btn ghost" href="#/network/${netNo(next)}">${netName(next)} →</a>` : ''}</div>
    </section>
    ${pageFoot()}`;
  const mm = $('#memMore');
  if (mm)
    mm.onclick = () => {
      $('#mem').innerHTML = table(members);
      mm.remove();
    };
  const draw = () => {
    drawNetMap($('#rnet'), { network: id });
    drawMatrix($('#matrix'), st, $('#mxcap'));
  };
  draw();
  redraw = draw;
  renderByApp($('#bya'), st, 12);
};

function renderByApp(box, st, limit) {
  const groups = [...by(st.rv, r => r.a).entries()]
    .map(([a, list]) => ({ a, list: list.slice().sort((p, q) => p.day - q.day || p.s - q.s), stores: new Set(list.map(r => r.s)).size }))
    .sort((p, q) => q.stores - p.stores || p.list[0].day - q.list[0].day);
  const shown = groups.slice(0, limit);
  box.innerHTML =
    shown
      .map(g => {
        const a = A[g.a];
        return `<div class="bya-g"><div class="bya-h">${appIcon(a.name, 34)}<div>${appA(g.a, 'lnk strong')}<span>${esc(dN(a.dev))} · ${plural(g.stores, 'store')} from this network · ${pc(a.net, a.total, 0)} of all its live reviews are from network stores</span></div></div>${g.list
          .map(r => {
            const near = g.list.some(o => o.s !== r.s && Math.abs(o.day - r.day) <= 7);
            return `<div class="bya-r${near ? ' near' : ''}"><span class="d">${dL(r.d)}</span><span class="s">${storeA(r.s, '')}</span><span class="u">${esc(r.u || '')}</span><span class="st">${starsSVG(r.r, 11)}</span><span class="x">${r.b.trim() ? rich(r.b) : '<i class="muted">No text</i>'}<a href="${onShopify(r.id)}" target="_blank" rel="noopener">View on Shopify ↗</a></span></div>`;
          })
          .join('')}</div>`;
      })
      .join('') + (groups.length > limit ? `<button class="btn ghost" id="byaMore">Show all ${groups.length} apps</button>` : '');
  box.onclick = e => {
    if (e.target.id === 'byaMore') return renderByApp(box, st, groups.length);
    if (e.target.closest('a')) return;
    const row = e.target.closest('.bya-r');
    if (row) row.classList.toggle('open');
  };
}

// ================================================================== CAMPAIGNS
const CAMP_FILTERS = [
  ['all', 'All', () => true],
  ['drip_feed', 'Drip-feed', c => c.style === 'drip_feed'],
  ['short_blast', 'Short blast', c => c.style === 'short_blast'],
  ['bursty', 'Bursty', c => c.style === 'bursty'],
  ['multi', 'Multi-wave', c => c.totW >= 2],
  ['ramp', 'Install ramp', c => c.n >= 8 && c.days >= 8 && c.rRu != null && c.rRu > 0.5],
  ['n1', 'Net 1', c => c.net === 0],
  ['n2', 'Net 2', c => c.net === 1],
];
PAGES.campaigns = function pageCampaigns(v) {
  const camp = SUM.campaigns;
  const cat = camp ? camp.catalog : null;
  const sp = camp ? camp.local_spillover_mature : null;
  const st = { f: v.q.get('f') || 'all', q: '', sort: 'n', dir: -1, n: 60 };
  const multiApps = cat ? cat.by_network['0'].multi_wave_apps + cat.by_network['1'].multi_wave_apps : 0;
  main.innerHTML = `
    ${pageHead({
      eyebrow: 'Campaigns',
      title: `${fmt(CAMPS.length)} bounded review campaigns`,
      lede: `<p>Splitting each app’s validated Tier 1 timeline on quiet gaps of ≥${camp ? camp.params.gap_days : 14} days (using ID-recovered original posting dates) groups <b>${cat ? cat.total_campaign_reviews_pct + '%' : ''}</b> (${fmt(cat ? cat.total_campaign_reviews : 0)}) of all live network reviews into discrete waves of ≥${camp ? camp.params.min_reviews : 5} reviews. Click any row to open the app’s full timeline and reviews.</p>`,
      extra: `${statCards([
        [fmt(CAMPS.length), `app campaigns (${cat ? cat.by_network['0'].campaigns : 0} Net 1 · ${cat ? cat.by_network['1'].campaigns : 0} Net 2)`, 'red'],
        [cat ? cat.total_campaign_reviews_pct + '%' : '—', `of live Tier 1 reviews (${fmt(cat ? cat.total_campaign_reviews : 0)}) fall inside ≥5-review waves`],
        [fmt(multiApps), 'apps show 2–4 distinct waves separated by ≥14-day pauses'],
        [sp ? sp.spillover_ratio.toFixed(2) + '×' : '—', 'non-Tier-1 review surge inside campaign dates vs. local ±60d flank (mature Net 1 apps)', 'red'],
      ])}${noteBox(`<b>Post-network forensic layer.</b> ${NOT_PROOF} Daily Fano = Var/Mean of daily Tier 1 review counts across the wave window (&lt;0.75 = even drip-feed, ~1.0 = Poisson random, &gt;1.25 = bursty dump). See <a class="lnk" href="#/method#campaigns">Method §8</a>.`)}`,
    })}
    <section class="block tight">
      <div class="wrap">
        <div class="toolbar">
          <div class="seg" id="cseg">${CAMP_FILTERS.map(([k, l, fn]) => `<button data-f="${k}" class="${st.f === k ? 'on' : ''}">${l}<small>${CAMPS.filter(fn).length}</small></button>`).join('')}</div>
          <label class="search">${ic('search')}<input id="cq" placeholder="Search apps, devs, ID" autocomplete="off"></label>
        </div>
        <div id="clist"></div>
      </div>
    </section>
    ${pageFoot()}`;
  const list = $('#clist');
  const update = () => {
    const fn = (CAMP_FILTERS.find(x => x[0] === st.f) || CAMP_FILTERS[0])[2];
    const qq = st.q.trim().toLowerCase();
    const rows = CAMPS.filter(fn).filter(c => {
      if (!qq) return true;
      const a = A[c.a];
      return c.id.toLowerCase().includes(qq) || a.name.toLowerCase().includes(qq) || a.h.toLowerCase().includes(qq) || dN(a.dev).toLowerCase().includes(qq);
    });
    const key = {
      app: c => A[c.a].name.toLowerCase(),
      d0: c => c.d0,
      days: c => c.days,
      n: c => c.n,
      fano: c => (c.fano == null ? 99 : c.fano),
      wknd: c => c.wknd,
      rRu: c => (c.rRu == null ? -9 : c.rRu),
    }[st.sort];
    rows.sort((p, q2) => (key(p) > key(q2) ? 1 : key(p) < key(q2) ? -1 : q2.n - p.n) * st.dir);
    list.innerHTML = `
      <p class="count">${plural(rows.length, 'campaign')}</p>
      <div class="tbl-wrap"><table class="t dense"><thead><tr>${thS(st, 'app', 'App & wave')}${thS(st, 'd0', 'Window', 'hide-m')}<th>Daily cadence</th>${thS(st, 'n', 'Reviews', 'r')}${thS(st, 'days', 'Days', 'r hide-m')}${thS(st, 'fano', 'Fano · style', 'r')}${thS(st, 'wknd', 'Wknd', 'r hide-m')}${thS(st, 'rRu', 'Usage r', 'r hide-m')}</tr></thead>
      <tbody>${rows
        .slice(0, st.n)
        .map(c => {
          const a = A[c.a];
          return `<tr class="go" data-href="#/app/${encodeURIComponent(a.h)}">
            <td><div class="app-cell">${appIcon(a.name, 28)}<div><span class="nm">${esc(a.name)}</span>${c.totW > 1 ? `<span class="badge">wave ${c.w}/${c.totW}${c.gap ? ` · +${c.gap}d gap` : ''}</span>` : ''}<span class="sb">${netChip(c.net, { short: true, link: false })} · ${esc(dN(a.dev))} <span class="k">· ${esc(c.id)}</span></span></div></div></td>
            <td class="muted num nowrap hide-m">${dS(c.d0)}–${dS(c.d1)}, ${c.d1.slice(0, 4)}</td>
            <td>${campaignSparkSVG(c)}</td>
            <td class="r nowrap"><b>${c.n}</b>${c.non ? `<span class="k"> (+${c.non})</span>` : ''}<span class="sb">max ${c.maxD}/d</span></td>
            <td class="r num hide-m">${c.days}d<span class="sb">${c.ad} active</span></td>
            <td class="r nowrap">${c.fano != null ? `<b>${c.fano.toFixed(2)}</b> ` : ''}${cadenceBadge(c.style)}</td>
            <td class="r num hide-m">${c.wknd.toFixed(0)}%</td>
            <td class="r num hide-m">${c.rRu != null ? `<span class="${c.rRu > 0.5 ? 'red' : 'muted'}">${c.rRu >= 0 ? '+' : ''}${c.rRu.toFixed(2)}</span>` : '<span class="k">—</span>'}</td>
          </tr>`;
        })
        .join('')}</tbody></table></div>
      ${rows.length > st.n ? `<button class="btn ghost center" id="cmore">Show more</button>` : ''}`;
  };
  update();
  $('#cseg').onclick = e => {
    const b = e.target.closest('button');
    if (!b) return;
    st.f = b.dataset.f;
    st.n = 60;
    $$('#cseg button').forEach(x => x.classList.toggle('on', x === b));
    update();
  };
  $('#cq').oninput = e => {
    st.q = e.target.value;
    st.n = 60;
    update();
  };
  list.onclick = e => {
    const th = e.target.closest('th[data-s]');
    if (th) {
      const k = th.dataset.s;
      st.dir = st.sort === k ? -st.dir : k === 'app' || k === 'fano' ? 1 : -1;
      st.sort = k;
      update();
    }
    if (e.target.id === 'cmore') {
      st.n += 80;
      update();
    }
  };
};

// ================================================================== APPS
const APP_FILTERS = [
  ['all', 'All apps', () => true],
  ['priority', 'Priority for audit (50%+ & corroborated)', a => a.prio],
  ['bfs', 'Built for Shopify', a => a.bfs],
  ['new', 'Launched in 2026, 10+ reviews', a => a.new10],
  ['lean', '30%+ & ≥5 network reviews', a => a.net >= 5 && a.net >= 0.3 * a.total],
  ['gone', 'Removed from Shopify', a => !a.listed],
];
PAGES.apps = function pageApps(v) {
  const st = { f: v.q.get('f') || 'all', q: '', sort: 'net', dir: -1, n: 60 };
  const ac = SUM.apps_counts, act = SUM.actionable;
  main.innerHTML = `
    ${pageHead({
      eyebrow: 'Apps',
      title: `${fmt(LIVE_APPS.length)} apps reviewed by network stores`,
      lede: `<p>Every app that received at least one review from the ${fmt(T.stores)} network stores between Jan 2025 and ${mS(SUM.corpus.last)}. ${act ? `<b>${fmt(act.incidental_1_2_review_apps)}</b> received only 1 or 2 incidental or camouflage reviews, while <b>${act.priority_audit_apps} listed apps</b> (${act.priority_audit_bfs_apps} Built for Shopify) get half or more of their reviews from these networks (≥5 network reviews, ≥3 from corroborated stores).` : ''} Open an app to see all of its reviews over time.</p>`,
      extra: `${statCards([
        [fmt(act ? act.priority_audit_apps : ac.majority), 'priority listed apps (≥50% volume, ≥5 net, ≥3 named-store)', 'red'],
        [fmt(ac.leaning), 'got ≥30% and ≥5 reviews from network stores', 'red'],
        [fmt(ac.bfs_any), `are “Built for Shopify” (${act ? act.priority_audit_bfs_apps : ac.majority_bfs} in priority audit)`],
        [fmt(act ? act.incidental_1_2_review_apps : ac.any_network - ac.five_plus), 'apps got only 1–2 incidental or cover reviews'],
      ])}${noteBox(`<b>Note.</b> ${NOT_PROOF} “Priority for audit” flags review volume concentration only — it does not prove rating inflation, improper badge acquisition, or developer involvement.`)}`,
    })}
    <section class="block tight">
      <div class="wrap">
        <div class="toolbar">
          <div class="seg" id="seg">${APP_FILTERS.map(([k, l, f]) => `<button data-f="${k}" class="${st.f === k ? 'on' : ''}">${l}<small>${LIVE_APPS.filter(f).length}</small></button>`).join('')}</div>
          <label class="search">${ic('search')}<input id="q" placeholder="Search apps or developers" autocomplete="off"></label>
        </div>
        <div id="list"></div>
      </div>
    </section>
    ${pageFoot()}`;
  const list = $('#list');
  const update = () => {
    const f = (APP_FILTERS.find(x => x[0] === st.f) || APP_FILTERS[0])[2];
    const qq = st.q.trim().toLowerCase();
    const rows = LIVE_APPS.filter(f).filter(a => !qq || aN(a.i).toLowerCase().includes(qq) || dN(a.dev).toLowerCase().includes(qq));
    const key = { name: a => aN(a.i).toLowerCase(), launched: a => a.launched || '', total: a => a.total, net: a => a.net, pct: a => a.pct }[st.sort];
    rows.sort((p, q2) => (key(p) > key(q2) ? 1 : key(p) < key(q2) ? -1 : q2.net - p.net) * st.dir);
    list.innerHTML = `
      <p class="count">${plural(rows.length, 'app')}</p>
      <div class="tbl-wrap"><table class="t"><thead><tr>${thS(st, 'name', 'App')}${thS(st, 'launched', 'Launched', 'hide-m')}${thS(st, 'total', 'Live reviews', 'r hide-m')}${thS(st, 'net', 'From network stores', 'r')}${thS(st, 'pct', 'Share from network stores', 'r w-share')}</tr></thead>
      <tbody>${rows
        .slice(0, st.n)
        .map(
          a => `<tr class="go" data-href="#/app/${encodeURIComponent(a.h)}"><td><div class="app-cell">${appIcon(a.name, 32)}<div><span class="nm">${esc(aN(a.i))}</span>${a.prio ? '<span class="badge red" title="Listed app with ≥50% network share, ≥5 network reviews, and ≥3 from corroborated stores">priority audit</span>' : ''}${a.bfs ? '<span class="badge bfs">Built for Shopify</span>' : ''}${a.listed ? '' : '<span class="badge">removed</span>'}<span class="sb">${esc(dN(a.dev))}</span></div></div></td><td class="muted num nowrap hide-m">${a.launched ? dL(a.launched) : '—'}</td><td class="r hide-m">${fmt(a.total)}</td><td class="r"><b>${fmt(a.net)}</b>${a.ccRevs ? `<span class="k" title="Reviews from corroborated stores"> (${a.ccRevs} corroborated)</span>` : ''}</td><td class="r">${shareBar(a.pct)}</td></tr>`
        )
        .join('')}</tbody></table></div>
      ${rows.length > st.n ? `<button class="btn ghost center" id="more">Show more</button>` : ''}`;
  };
  update();
  $('#seg').onclick = e => {
    const b = e.target.closest('button');
    if (!b) return;
    st.f = b.dataset.f;
    st.n = 60;
    $$('#seg button').forEach(x => x.classList.toggle('on', x === b));
    update();
  };
  $('#q').oninput = e => {
    st.q = e.target.value;
    st.n = 60;
    update();
  };
  list.onclick = e => {
    const th = e.target.closest('th[data-s]');
    if (th) {
      const k = th.dataset.s;
      st.dir = st.sort === k ? -st.dir : k === 'name' ? 1 : -1;
      st.sort = k;
      update();
    }
    if (e.target.id === 'more') {
      st.n += 100;
      update();
    }
  };
};

// ================================================================== APP DETAIL
PAGES.app = function pageApp(v) {
  const ai = A.findIndex(a => a.h === v.parts[1]);
  if (ai < 0) {
    location.hash = '#/apps';
    return;
  }
  const a = A[ai];
  const rv = (revByApp.get(ai) || []).slice().sort((p, q) => q.day - p.day || q.id - p.id);
  const nets = by(rv.filter(r => !r.x), r => netOf(r.s));
  const appCamps = campByApp.get(ai) || [];
  main.innerHTML = `
    ${pageHead({
      crumb: `<a href="#/apps">Apps</a><span>/</span>${esc(aN(ai))}`,
      title: '',
      extra: `
        <div class="listing big">
          ${appIcon(a.name, 72)}
          <div>
            <h1 class="h1">${esc(aN(ai))}</h1>
            <div class="listing-meta"><span>by ${esc(dN(a.dev))}</span>${a.launched ? `<span>Launched ${dL(a.launched)}</span>` : ''}${a.prio ? '<span class="badge red">Priority for audit</span>' : ''}${a.bfs ? '<span class="badge bfs">Built for Shopify</span>' : ''}${a.listed ? '' : '<span class="badge red">Removed from Shopify</span>'}<a class="lnk" href="https://apps.shopify.com/${encodeURIComponent(a.h)}/reviews" target="_blank" rel="noopener">Its reviews on Shopify ↗</a></div>
          </div>
        </div>
        ${statCards([
          [fmt(a.total), 'reviews live on Shopify'],
          [fmt(a.net), `of them from network stores${a.ccRevs ? ` (${a.ccRevs} from corroborated stores)` : ''}`, 'red'],
          [a.pct.toFixed(1) + '%', 'of its live reviews are from network stores', a.pct >= 30 ? 'red' : ''],
          [String(a.netStores), `network stores reviewed it${nets.size ? `, from ${[...nets.keys()].filter(k => k >= 0).map(k => 'N' + netNo(k)).join(', ')}` : ''}`],
        ])}
        ${noteBox(`<b>Note.</b> ${NOT_PROOF}`)}`,
    })}
    <section class="block">
      <div class="wrap">
        <h2 class="h3">Every live review over time</h2>
        <p class="muted">${a.series.kind === 'points' ? 'Each dot is one review still live on Shopify: red from network stores, grey from all other stores. Hover a dot for details.' : 'Reviews per month: red from network stores, grey from all other stores.'}</p>
        <div class="chart-card"><div id="tl"></div>
        <div class="legend"><span><i class="sw dot red"></i>From network stores</span><span><i class="sw dot gray"></i>From all other stores</span>${a.series.kind === 'points' ? '<span><i class="sw dot hollow"></i>1 or 2 stars</span>' : ''}</div></div>
        ${appCamps.length ? `<div class="camp-app-box">
          <p class="hm-t">Detected network ${appCamps.length === 1 ? 'campaign' : `campaigns (${appCamps.length} waves)`} · ≥14-day quiet-gap split</p>
          <div class="camp-app-list">${appCamps
            .map(
              c => `<div class="camp-app-row">
                <div class="camp-app-meta">${netChip(c.net, { short: true })} <b>${dL(c.d0)} – ${dL(c.d1)}</b> <span class="muted">(${c.days}d${c.gap ? ` · after ${c.gap}d silence` : ''})</span> ${cadenceBadge(c.style)}</div>
                <div class="camp-app-stat">${campaignSparkSVG(c, { W: 130, H: 22 })}<span><b>${c.n}</b> network${c.non ? ` + ${c.non} other` : ''} · ${c.ad} active d (max ${c.maxD}/d)${c.fano != null ? ` · Fano ${c.fano.toFixed(2)}` : ''} · ${c.wknd.toFixed(0)}% wknd${c.rRu != null && c.rRu > 0.5 ? ` · <b class="red">batch-install ramp r = +${c.rRu.toFixed(2)}</b>` : ''}</span></div>
              </div>`
            )
            .join('')}</div>
        </div>` : ''}
      </div>
    </section>
    <section class="block">
      <div class="wrap narrow">
        <h2 class="h3">Reviews from network stores</h2>
        <p class="muted">${plural(rv.length, 'review')} since January 2025, newest first${rv.some(r => r.x) ? ', including reviews that have since been deleted' : ''}.</p>
        <div class="rlist">${rv.map(r => reviewCard(r, { hideApp: true })).join('')}</div>
      </div>
    </section>
    ${pageFoot()}`;
  const draw = () => drawAppTimeline($('#tl'), ai, { maxH: 240 });
  draw();
  redraw = draw;
};

// ================================================================== STORES
const STORE_TIERS = [
  ['all', 'All stores', () => true],
  ['clear', 'Strongest evidence', s => s.cc],
  ['any_m', 'Any ID/timing signal', s => (s.fam || 0) >= 1],
  ['strong', '2+ signal families', s => (s.fam || 0) >= 2],
  ['pod', 'Co-firing pair', s => s.hms && s.hms.includes('cofiring_pair')],
  ['offhours', 'Off-hours US days', s => s.hms && s.hms.includes('off_hours_us')],
];
const netOptions = sel =>
  `<option value="all">All ${fmt(T.stores)} network stores</option>${NET_IDS.map(id => `<option value="${netNo(id)}"${sel === String(netNo(id)) ? ' selected' : ''}>${netName(id)}: ${esc(netTitle(id))}</option>`).join('')}<option value="tag"${sel === 'tag' ? ' selected' : ''}>Peripheral stores</option>`;
const inGroup = (s, g) => g === 'all' || (g === 'tag' ? !s.core : s.core && String(netNo(s.net)) === g);
PAGES.stores = function pageStores(v) {
  const st = { tier: v.q.get('tier') || 'all', net: v.q.get('network') || v.q.get('ring') || 'all', country: 'all', paid: v.q.get('paid') === '1', hop: false, q: '', sort: 'reviews', dir: -1, n: 80 };
  const countries = [...new Set(S.map(s => s.country))].sort();
  const act = SUM.actionable;
  const lflAll = act && act.like_for_like_3m_by_degree.find(b => b.bucket === 'All 3+');
  main.innerHTML = `
    ${pageHead({
      eyebrow: 'Stores',
      title: `The ${fmt(T.stores)} stores in validated networks`,
      lede: `<p>All ${fmt(T.stores)} stores in the two networks (${T.core_stores} core and ${T.synced_stores} peripheral).${act ? ` <b>${fmt(act.corroborated_stores)} stores</b> (${fmt(act.corroborated_live_reviews)} live reviews) carry the strongest individual evidence: an unpaid-review complaint, identical 5★ copy, or Network 1 co-firing pair.` : ''} Open any store to see its signals and clickable Shopify review links.</p>`,
      extra: `${noteBox(`<b>Display-name caveat.</b> ${STORE_IDENTITY_NOTE}`, 'warn')}${noteBox(`<b>How to read the filters.</b> “Strongest evidence” marks stores with an unpaid-review complaint, word-for-word identical copy within 14 days, or Network 1 co-firing on 3+ days.${lflAll ? ` On the 3 broader ID/clock markers across 3+-developer stores, network stores trigger at <b>${lflAll.tier1_1p_pct}% vs ${lflAll.ordinary_1p_pct}%</b> (≥1) and <b>${lflAll.tier1_2p_pct}% vs ${lflAll.ordinary_2p_pct}%</b> (≥2).` : ''}`)}`,
    })}
    <section class="block tight">
      <div class="wrap">
        <div class="toolbar col">
          <div class="seg" id="tseg">${STORE_TIERS.map(([k, l, fn]) => `<button data-t="${k}" class="${st.tier === k ? 'on' : ''}">${l}<small>${S.filter(fn).length}</small></button>`).join('')}</div>
          <div class="filters">
            <label class="search">${ic('search')}<input id="q" placeholder="Search store name or country" autocomplete="off"></label>
            <select class="sel" id="g">${netOptions(st.net)}</select>
            <select class="sel" id="c"><option value="all">All listed countries</option>${countries.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join('')}</select>
            <label class="chk"><input type="checkbox" id="p"> Complained it was not paid</label>
            <label class="chk"><input type="checkbox" id="h"> Same name, several countries</label>
          </div>
        </div>
        <div id="list"></div>
      </div>
    </section>
    ${pageFoot()}`;
  $('#p').checked = st.paid;
  const list = $('#list');
  const update = () => {
    const tf = (STORE_TIERS.find(x => x[0] === st.tier) || STORE_TIERS[0])[2];
    const qq = st.q.trim().toLowerCase();
    const rows = S.filter(tf).filter(s => inGroup(s, st.net) && (st.country === 'all' || s.country === st.country) && (!st.paid || s.paid) && (!st.hop || s.hop) && (!qq || sN(s.i).toLowerCase().includes(qq) || s.country.toLowerCase().includes(qq)));
    const key = {
      name: s => sN(s.i).toLowerCase(),
      country: s => s.country,
      group: s => (s.core ? s.net : 50 + s.syncedNet),
      hm: s => s.hm || 0,
      reviews: s => s.reviews,
      five: s => s.five / s.reviews,
      first: s => s.first,
      links: s => (s.core ? LINKS.get(s.i).length : ALONG.get(s.i).filter(([p]) => S[p].core).length),
    }[st.sort];
    rows.sort((a, b) => (key(a) > key(b) ? 1 : key(a) < key(b) ? -1 : a.i - b.i) * st.dir);
    list.innerHTML = `
      <p class="count">${plural(rows.length, 'store')}</p>
      <div class="tbl-wrap"><table class="t"><thead><tr>${thS(st, 'name', 'Store')}${thS(st, 'country', 'Listed country', 'hide-m')}${thS(st, 'group', 'Network')}${thS(st, 'hm', 'Markers', 'r')}${thS(st, 'reviews', 'Reviews', 'r')}${thS(st, 'five', '5 stars', 'r hide-m')}${thS(st, 'first', 'Active', 'hide-m')}${thS(st, 'links', 'Linked stores', 'r hide-m')}</tr></thead>
      <tbody>${rows
        .slice(0, st.n)
        .map(
          s => `<tr class="go" data-href="#/store/${s.i}"><td><span class="nm">${esc(sN(s.i))}</span>${s.hms ? s.hms.slice(0, 2).map(markerBadge).join('') : ''}${s.hms && s.hms.length > 2 ? `<span class="badge red">+${s.hms.length - 2}</span>` : ''}${s.hop ? hopBadge() : ''}</td><td class="muted hide-m">${esc(s.country)}</td><td>${storeNetChip(s.i, { short: true })}</td><td class="r">${s.hm ? `<b class="red">${s.hm}</b>` : '<span class="muted">0</span>'}</td><td class="r">${s.reviews}</td><td class="r hide-m">${pc(s.five, s.reviews, 0)}</td><td class="muted num nowrap hide-m">${dS(s.first)} – ${dL(s.last)}</td><td class="r hide-m">${s.core ? LINKS.get(s.i).length : `<span class="k">shares with</span> ${ALONG.get(s.i).filter(([p]) => S[p].core).length}`}</td></tr>`
        )
        .join('')}</tbody></table></div>
      ${rows.length > st.n ? `<button class="btn ghost center" id="more">Show more</button>` : ''}`;
  };
  update();
  $('#tseg').onclick = e => {
    const b = e.target.closest('button');
    if (!b) return;
    st.tier = b.dataset.t;
    st.n = 80;
    $$('#tseg button').forEach(x => x.classList.toggle('on', x === b));
    update();
  };
  $('#g').onchange = e => ((st.net = e.target.value), update());
  $('#c').onchange = e => ((st.country = e.target.value), update());
  $('#p').onchange = e => ((st.paid = e.target.checked), update());
  $('#h').onchange = e => ((st.hop = e.target.checked), update());
  $('#q').oninput = e => ((st.q = e.target.value), update());
  list.onclick = e => {
    const th = e.target.closest('th[data-s]');
    if (th) {
      const k = th.dataset.s;
      st.dir = st.sort === k ? -st.dir : ['name', 'country', 'group', 'first'].includes(k) ? 1 : -1;
      st.sort = k;
      update();
    }
    if (e.target.id === 'more') {
      st.n += 120;
      update();
    }
  };
};

// ================================================================== STORE DETAIL
PAGES.store = function pageStore(v) {
  const i = Number(v.parts[1]);
  if (!(i >= 0 && i < S.length)) {
    location.hash = '#/stores';
    return;
  }
  const s = S[i];
  const rv = (revByStore.get(i) || []).slice().sort((p, q) => q.day - p.day || q.id - p.id);
  const live = rv.filter(r => !r.x);
  const tog = live.filter(r => r.tog).length;
  const partners = ALONG.get(i).slice(0, 16);
  const linked = new Set(LINKS.get(i).map(([p]) => p));
  const sameName = S.filter(o => o.name === s.name && o.i !== i);
  const id = netOf(i);
  main.innerHTML = `
    ${pageHead({
      crumb: `<a href="#/stores">Stores</a><span>/</span>${esc(sN(i))}`,
      eyebrow: 'Store',
      title: esc(sN(i)),
      lede: `<div class="meta-row"><span>Listed in <b>${esc(s.country)}</b></span>${storeNetChip(i)}${s.cc ? `<span class="badge red">Strong evidence (${plural(s.sm || 1, 'marker')})</span>` : ''}${s.hop ? hopBadge() : ''}<span>Active: ${dL(s.first)} – ${dL(s.last)}</span>${s.paid ? '<span class="badge red">Unpaid-review complaint</span>' : ''}${sameName.length ? `<span>Same name also listed under ${sameName.map(o => `<a class="lnk" href="#/store/${o.i}">${esc(o.country)}</a>`).join(', ')}</span>` : ''}</div>`,
      extra: `${noteBox(`<b>Store-identity caveat.</b> ${STORE_IDENTITY_NOTE}`, 'warn')}${statCards([
        [String(live.length), 'reviews live on Shopify, since Jan 2025'],
        [pc(live.filter(r => r.r === 5).length, live.length), 'of them are five stars'],
        [pc(tog, live.length), 'posted within 7 days of another network store reviewing the same app', 'red'],
        [String(s.fam || 0), 'evidence families triggered (out of 4)', s.fam ? 'red' : ''],
      ])}${s.hms && s.hms.length ? `<div class="hm-box"><p class="hm-t">Behavioral &amp; ID signals triggered by this store</p><ul class="hm-list">${s.hms.map(k => `<li>${markerBadge(k)}<span>${esc(HARD_MARKER_META[k] ? HARD_MARKER_META[k].desc : k)}</span></li>`).join('')}</ul></div>` : ''}`,
    })}
    ${s.pods && s.pods.length ? `
    <section class="block">
      <div class="wrap">
        <h2 class="h3">Co-firing store partners</h2>
        <p class="muted">Other stores in the same network that posted within <b>15 global review IDs (~15 minutes on average)</b> of ${esc(sN(i))} on <b>3 or more separate days</b> (consistent with one operator or a shared task list).</p>
        <ul class="partners">${s.pods.map(([p, dd, avg, ddd]) => `<li><a href="#/store/${p}"><span class="pt-n" style="--c:${netColor(netOf(p))}"><i></i>${esc(sN(p))}</span><span class="pt-m">${esc(shortC(S[p].country))} · <b>${dd} separate days</b> · avg Δid ${avg}${ddd ? ` · ${ddd}d on different devs` : ''}</span></a></li>`).join('')}</ul>
      </div>
    </section>` : ''}
    <section class="block">
      <div class="wrap">
        <h2 class="h3">Reviews over time</h2>
        <p class="muted">Each dot is one live review. A <b class="red">red</b> dot means another network store reviewed the same app within 7 days. Click a dot to open the app.</p>
        <div class="chart-card"><div id="strip"></div></div>
      </div>
    </section>
    <section class="block">
      <div class="wrap">
        <h2 class="h3">Stores it shares developers with</h2>
        <p class="muted">Other network stores that reviewed the same developers, most developers in common first.${s.core ? ` “Linked” means ${P.min_shared_devs}+ shared developers at rarity-weighted score S ≥ ${P.core_surprise_min}.` : ''}</p>
        <ul class="partners">${partners.map(([p, n]) => `<li><a href="#/store/${p}"><span class="pt-n" style="--c:${netColor(netOf(p))}"><i></i>${esc(sN(p))}</span><span class="pt-m">${esc(shortC(S[p].country))} · ${plural(n, 'shared developer')}${linked.has(p) ? ' · <b>linked</b>' : ''}</span></a></li>`).join('')}</ul>
        ${ALONG.get(i).length > partners.length ? `<p class="muted small">And ${ALONG.get(i).length - partners.length} more stores.</p>` : ''}
      </div>
    </section>
    <section class="block">
      <div class="wrap narrow">
        <h2 class="h3">Every review by ${esc(sN(i))}</h2>
        <p class="muted">${plural(rv.length, 'review')} since January 2025, newest first.</p>
        <div class="rlist">${rv.map(r => reviewCard(r, { hideStore: true })).join('')}</div>
      </div>
    </section>
    ${pageFoot()}`;
  const draw = () => drawStoreStrip($('#strip'), live);
  draw();
  redraw = draw;
};

// ================================================================== REVIEWS
const INST = { lt1: [0, 1], h: [1, 24], d: [24, 168], w: [168, 720], m: [720, Infinity] };
PAGES.reviews = function pageReviews(v) {
  const st = { q: '', net: v.q.get('network') || v.q.get('ring') || 'all', stars: 'all', inst: 'all', status: 'live', flag: v.q.get('flag') || 'all', month: v.q.get('month') || 'all', n: 40 };
  const months = [...new Set(R.map(r => r.d.slice(0, 7)))].sort().reverse();
  const act = SUM.actionable;
  const revQuick = [
    ['all', 'Live on listed apps', r => !r.x && !r.gone],
    ['clear', 'From strongest-evidence stores', r => !r.x && !r.gone && r.ccStore],
    ['smoking', 'Direct review hits (paid / copy / Δid ≤ 5)', r => !r.x && !r.gone && (r.paid || r.copy === 2 || r.cDid || r.iDid)],
  ];
  main.innerHTML = `
    ${pageHead({
      eyebrow: 'Reviews',
      title: 'Every review by network stores',
      lede: `<p>All ${fmt(R.length)} reviews the ${fmt(T.stores)} network stores posted between Jan 2025 and ${mS(SUM.corpus.last)}, deleted ones and delisted apps included.${act ? ` <b>${fmt(act.corroborated_live_reviews)} live reviews</b> (${p0(pct(act.corroborated_live_reviews, T.reviews))}) come from the ${fmt(act.corroborated_stores)} stores with the strongest individual evidence.` : ''} Filter by rating, time using the app, month, or signal. “View on Shopify” opens the original.</p>`,
    })}
    <section class="block tight">
      <div class="wrap narrow-wide">
        <div class="toolbar col">
          <div class="seg" id="rseg">${revQuick.map(([k, l, fn]) => `<button data-f="${k}" class="${(k === 'all' && st.flag === 'all') || st.flag === k ? 'on' : ''}">${l}<small>${fmt(R.filter(fn).length)}</small></button>`).join('')}</div>
          <label class="search wide">${ic('search')}<input id="q" placeholder="Search review text, stores, apps" autocomplete="off"></label>
          <div class="filters">
            <select class="sel" id="g">${netOptions(st.net)}</select>
            <select class="sel" id="st"><option value="all">Any rating</option><option value="5">5 stars</option><option value="4">4 stars</option><option value="low">1–3 stars</option></select>
            <select class="sel" id="in"><option value="all">Any time using the app</option><option value="lt1">Under 1 hour</option><option value="h">1–23 hours</option><option value="d">1–6 days</option><option value="w">7–29 days</option><option value="m">30+ days</option></select>
            <select class="sel" id="mo"><option value="all">Any month</option>${months.map(m => `<option value="${m}">${mS(m + '-01')}</option>`).join('')}</select>
            <select class="sel" id="fl"><option value="all">Any warning sign or none</option><option value="clear">Strongest-evidence store</option><option value="smoking">Direct review hit (paid / copy / Δid ≤ 5)</option><option value="paid">Complains it was not paid</option><option value="copy">Word‑for‑word copy</option><option value="share">Shares long passages with another review</option><option value="b2b">Back-to-back ID on same app (Δid ≤ 5)</option><option value="rapid">Rapid-fire across developers (Δid ≤ 5)</option><option value="edited_delay">Delayed edit (≥2 days after creation)</option></select>
            <select class="sel" id="ss"><option value="live">Live on listed apps</option><option value="all_live">All not seen deleted (incl. delisted apps)</option><option value="gone">App removed from Shopify</option><option value="removed">Since deleted (404)</option><option value="all">All captured (live + deleted)</option></select>
          </div>
        </div>
        <div id="list"></div>
      </div>
    </section>
    ${pageFoot()}`;
  const list = $('#list');
  const update = () => {
    const qq = st.q.trim().toLowerCase();
    const rows = R.filter(r => {
      if (st.status === 'live' && (r.x || r.gone)) return false;
      if (st.status === 'all_live' && r.x) return false;
      if (st.status === 'removed' && !r.x) return false;
      if (st.status === 'gone' && !r.gone) return false;
      if (!inGroup(S[r.s], st.net)) return false;
      if (st.stars === '5' && r.r !== 5) return false;
      if (st.stars === '4' && r.r !== 4) return false;
      if (st.stars === 'low' && r.r > 3) return false;
      if (st.inst !== 'all' && !(r.h != null && r.h >= INST[st.inst][0] && r.h < INST[st.inst][1])) return false;
      if (st.month !== 'all' && !r.d.startsWith(st.month)) return false;
      if (st.flag === 'clear' && !r.ccStore) return false;
      if (st.flag === 'smoking' && !(r.paid || r.copy === 2 || r.cDid || r.iDid)) return false;
      if (st.flag === 'paid' && !r.paid) return false;
      if (st.flag === 'copy' && r.copy !== 2) return false;
      if (st.flag === 'share' && !r.copy) return false;
      if (st.flag === 'b2b' && !r.cDid) return false;
      if (st.flag === 'rapid' && !r.iDid) return false;
      if (st.flag === 'edited_delay' && !(r.edDelay >= 2)) return false;
      if (qq && !(r.b.toLowerCase().includes(qq) || sN(r.s).toLowerCase().includes(qq) || aN(r.a).toLowerCase().includes(qq))) return false;
      return true;
    }).sort((p, q2) => q2.day - p.day || q2.id - p.id);
    list.innerHTML = `<p class="count">${plural(rows.length, 'review')}</p><div class="rlist">${rows.slice(0, st.n).map(r => reviewCard(r)).join('')}</div>${rows.length > st.n ? `<button class="btn ghost center" id="more">Show more</button>` : ''}`;
  };
  const bind = (id, key) => {
    const el = $('#' + id);
    el.value = st[key];
    el.onchange = () => {
      st[key] = el.value;
      st.n = 40;
      update();
    };
  };
  bind('g', 'net');
  bind('st', 'stars');
  bind('in', 'inst');
  bind('mo', 'month');
  bind('fl', 'flag');
  bind('ss', 'status');
  const syncRseg = () => $$('#rseg button').forEach(b => b.classList.toggle('on', b.dataset.f === st.flag));
  $('#fl').addEventListener('change', syncRseg);
  $('#rseg').onclick = e => {
    const b = e.target.closest('button');
    if (!b) return;
    st.flag = b.dataset.f;
    $('#fl').value = st.flag;
    st.n = 40;
    syncRseg();
    update();
  };
  $('#q').oninput = e => {
    st.q = e.target.value;
    st.n = 40;
    update();
  };
  list.onclick = e => {
    if (e.target.id === 'more') {
      st.n += 60;
      update();
    }
  };
  update();
};

// ================================================================== METHOD
function timingPlainNote(r) {
  const isVal = r.validated === 'True';
  const d = (+r.intra_core_median_days).toFixed(1), sd = (+r.intra_core_sameday_pct).toFixed(0);
  const ng = (SFR.networkGroups || []).find(g => String(g.stage1_group_id) === String(r.stage1_group_id)) || {};
  if (!isVal) {
    return ng.note || `Excluded: failed Stage-2 validation (median ${d}-day intra-store gap, ${sd}% same day).`;
  }
  const id = +r.network_id;
  const tz = SUM.id_forensics && SUM.id_forensics.timezone_us_by_network && SUM.id_forensics.timezone_us_by_network[id];
  if (id === 0) return `Same-week bursts across linked stores (${(+r.cross_ratio_vs_null).toFixed(2)}× null) and within each store (${d}-day median gap).`;
  if (id === 1) return `Mostly waits 4+ weeks after install (${ng.pct_ge_4w || ''}%), then posts within ~${(+r.intra_core_median_days).toFixed(0)} days (${sd}% same day${tz ? `; ${tz.sd_pct_asia_window.toFixed(0)}% of US store-days in Asia window` : ''}).`;
  return `Same-week bursts across linked stores (${(+r.cross_ratio_vs_null).toFixed(2)}× null) and within each store (${d}-day median gap).`;
}
function evolutionCards() {
  const L = SUM.legacy_comparison, TM = SUM.timing;
  if (!L || !TM) return '';
  return `
    <div class="evo">
      <div class="evo-c"><span class="evo-k">Version 1 · Retired</span><h4>Co-timing rule</h4><div class="evo-n">${fmt(L.legacy_total_stores)} stores<small>${L.legacy_kept_groups} groups: ${L.legacy_core_stores} core + ${L.legacy_synced_stores} peripheral</small></div><p>Linked two stores that reviewed the same ${L.params.min_shared_apps}+ small apps (${L.params.small_app} reviews or fewer) within <b>${L.params.window_days} days</b> of each other, and discarded any group in which one developer had more than ${Math.round(L.params.top_dev_share * 100)}% of the reviews. Easy to check by hand, but the fixed window split one marketplace into weekly fragments and missed operations that wait months (Network 2); the cap discarded ${L.bicm_in_legacy_excluded} stores; the size cutoff was arbitrary.</p></div>
      <div class="evo-c on"><span class="evo-k">Version 2 · Current</span><h4>Rarity-weighted BiCM</h4><div class="evo-n">${fmt(T.stores)} stores<small>${T.networks} networks: ${T.core_stores} core + ${T.synced_stores} peripheral</small></div><p>Drops the time window, the size cutoff and the cap, and scores every overlap with a rarity-weighted configuration-model score instead. Without using a single date or review ID, it recovers <b>${L.overlap_stores} of version 1’s ${L.legacy_total_stores} stores (${L.overlap_pct_of_legacy}%)</b> and adds <b>${L.bicm_only_stores}</b>, Network 2 among them.</p></div>
      <div class="evo-c"><span class="evo-k">Timing · Validation only</span><h4>Dates stay out of detection</h4><div class="evo-n">${TM.intra_tier1.median_days.toFixed(0)} vs ${TM.intra_others.median_days.toFixed(0)} days<small>median gap between a store’s reviews</small></div><p>Adding version 1’s ${L.legacy_only_stores} remaining stores would give ${fmt(L.union_stores)} and change no headline figure (still ${L.union_bfs_2026_leaning} of ${L.union_bfs_2026_apps} and ${L.union_new_2026_leaning} of ${L.union_new_2026_apps}). It would, however, put dates into detection and spoil timing as a test.</p></div>
    </div>`;
}

// The BiCM overlap bound in MathML (native in current browsers; no library needed). Mirrors compute_bicm_core in scripts/analyze.py.
function formulaHTML() {
  const M = SUM.corpus.period_store_dev_edges;
  const AB = '<mrow><mi>A</mi><mi>B</mi></mrow>';
  const pAB = `<msub><mi>p</mi>${AB}</msub>`;
  const pABr = `${pAB}<mo stretchy="false">(</mo><mi>r</mi><mo stretchy="false">)</mo>`;
  const sp = '<mspace width="0.3em"/>';
  const f1 = '<mfrac><mn>1</mn><mrow><mi>r</mi><mo>!</mo></mrow></mfrac>';
  const fk = X => `<mfrac><mrow><msub><mi>k</mi><mi>${X}</mi></msub><mo>!</mo></mrow><mrow><mo stretchy="false">(</mo><msub><mi>k</mi><mi>${X}</mi></msub><mo>\u2212</mo><mi>r</mi><mo stretchy="false">)</mo><mo>!</mo></mrow></mfrac>`;
  const prod = '<munderover><mo movablelimits="false">\u220f</mo><mrow><mi>t</mi><mo>=</mo><mn>1</mn></mrow><mi>r</mi></munderover><mfrac><mrow><msub><mi>n</mi><mi>t</mi></msub><mo>\u2212</mo><mn>1</mn></mrow><mi>M</mi></mfrac>';
  const label = 'p sub A B of r equals: one over r factorial, times k A factorial over the factorial of k A minus r, times k B factorial over the factorial of k B minus r, times the product for t from 1 to r of n t minus 1, over M';
  const v = Math.pow(39 / M, 3);
  const e = Math.floor(Math.log10(v));
  const mant = Math.round(v / Math.pow(10, e));
  const m = x => `<math>${x}</math>`;
  return `
        <div class="formula">
          <math display="block" class="m-wide" aria-label="${label}">${pABr}<mo>=</mo>${f1}${sp}${fk('A')}${sp}${fk('B')}${sp}${prod}</math>
          <math display="block" class="m-narrow" aria-label="${label}"><mtable columnalign="right left" rowspacing="0.6em"><mtr><mtd>${pABr}</mtd><mtd><mrow displaystyle="true"><mo>=</mo>${f1}${sp}${fk('A')}${sp}${fk('B')}</mrow></mtd></mtr><mtr><mtd></mtd><mtd><mrow displaystyle="true"><mo>\u00d7</mo>${prod}</mrow></mtd></mtr></mtable></math>
          <math display="block" aria-label="S sub A B equals the maximum, over r from ${P.min_shared_devs} to m, of minus log base 10 of p sub A B of r"><msub><mi>S</mi>${AB}</msub><mo>=</mo><munder><mo movablelimits="false">max</mo><mrow><mn>${P.min_shared_devs}</mn><mo>\u2264</mo><mi>r</mi><mo>\u2264</mo><mi>m</mi></mrow></munder><mrow><mo>(</mo><mrow><mo form="prefix">\u2212</mo><msub><mi>log</mi><mn>10</mn></msub><mo>\u2061</mo>${pABr}</mrow><mo>)</mo></mrow></math>
          <p class="f-rule">Two stores are linked when ${m(`<msub><mi>S</mi>${AB}</msub><mo>\u2265</mo><mn>${P.core_surprise_min}</mn>`)} (a heuristic overlap score checked against 400 randomised copies of the App Store, not an exact pair probability).</p>
          <p class="f-key">${m('<msub><mi>k</mi><mi>A</mi></msub>')}, ${m('<msub><mi>k</mi><mi>B</mi></msub>')}: developers reviewed by stores A and B. ${m('<mi>m</mi>')}: developers they share. ${m('<msub><mi>n</mi><mn>1</mn></msub><mo>\u2264</mo><msub><mi>n</mi><mn>2</mn></msub><mo>\u2264</mo><mo>\u22ef</mo><mo>\u2264</mo><msub><mi>n</mi><mi>m</mi></msub>')}: for each shared developer, the number of stores that reviewed it, rarest first, so the product runs over the pair\u2019s ${m('<mi>r</mi>')} rarest shared developers. ${m('<mi>M</mi>')} = ${fmt(M)}, the number of store\u2013developer pairs. Sharing a developer reviewed by tens of thousands of stores adds almost nothing; three shared developers reviewed by 40 stores each contribute a factor of ${m(`<msup><mrow><mo>(</mo><mn>39</mn><mo lspace="0" rspace="0">/</mo><mi>M</mi><mo>)</mo></mrow><mn>3</mn></msup><mo>\u2248</mo><mn>${mant}</mn><mo>\u00d7</mo><msup><mn>10</mn><mrow><mo>\u2212</mo><mn>${-e}</mn></mrow></msup>`)}. Stores that reviewed many developers are penalised through ${m('<mi>k</mi>')}.</p>
        </div>`;
}

PAGES.method = function pageMethod() {
  const N = SFR.nulls, C = SUM.corpus, cap2 = SUM.captured, L = SUM.legacy_comparison, TM = SUM.timing;
  const tcRows = SFR.timingCheck || [];
  const valTcRows = tcRows.filter(r => r.validated === 'True');
  const rb = robustness();
  const cats = {
    paid_review_confession: 'Explicitly state promised payment for reviews went unpaid',
    coordinated_1star_raid: 'Several network stores giving the same app 1 or 2 stars within days',
    related_dispute: 'On apps tied to a payment complaint',
    unpaid_install_or_incentive: 'Unpaid bulk-install disputes, offered incentives, or solicitation reports',
    other: 'Ordinary complaints, or unclear',
  };
  const oneStarGroups = by(SFR.oneStar, o => o.cat);
  const nullRows = [
    ['Whole App Store', N.shuffled, N.shuffled_follow],
    ['Within each app category <span class="k">(e.g. SEO apps only with SEO apps)</span>', N.shuffled_same_kind, N.shuffled_follow_same_kind],
    ['Within each country', N.shuffled_same_country, N.shuffled_follow_same_country],
    ['Within each country and app category', N.shuffled_same_country_cat, N.shuffled_follow_same_country_cat],
  ];
  const toc = [
    ['data', 'Data'], ['detection', 'Detection'], ['evolution', 'How it developed'], ['null', 'Null-model test'], ['networks', 'All networks'],
    ['timing', 'Timing test'], ['idclock', 'Review-ID clock & triage'], ['campaigns', 'Campaigns & cadence'], ['robustness', 'Alternative settings'], ['omitted', 'Left out by design'], ['deletions', 'Deletions'],
    ['hops', 'Country changes'], ['onestar', 'One-star reviews'], ['reproduce', 'Reproduce'], ['limits', 'Limitations'],
  ];
  const IDF = SUM.id_forensics, ACT = SUM.actionable, BC = SUM.bicm_crosscheck, CAMP = SUM.campaigns;
  const H = (n, id, t) => `<h2 class="mh" id="${id}"><span>${n}</span>${t}</h2>`;
  main.innerHTML = `
    ${pageHead({
      eyebrow: 'Method',
      title: `How the ${fmt(T.stores)} stores were found, and how we tested the result`,
      lede: `<p>One documented two-stage procedure selects the ${T.networks} validated networks (${fmt(T.stores)} stores): graph-only Stage 1 detection followed by a strict non-timing Stage-2 network gate (explicit unpaid-review complaints, identical 5★ copies, or ≥30 off-hours US store-days). This page specifies every step and test. Full technical write-up: ${repoLink('METHODOLOGY.md')}.</p>`,
    })}
    <div class="wrap method">
      <nav class="mtoc" aria-label="On this page"><p class="eyebrow small">On this page</p>${toc.map(([id, l], k) => `<a href="#/method#${id}" data-jump="${id}"><span>${k + 1}</span>${l}</a>`).join('')}</nav>
      <article class="mbody">
        ${H(1, 'data', 'Data')}
        <table class="kv">
          <tr><td>Snapshot</td><td>${dL(SNAP)}, ${SFR.snapshot.slice(11, 16)} UTC, from public review pages on apps.shopify.com.</td></tr>
          <tr><td>Reviews collected</td><td>${fmt(C.total_reviews_incl_removed)} reviews on ${fmt(C.total_apps_with_reviews)} apps from ${fmt(C.total_stores_incl_removed)} stores, dated ${dL(C.first)} to ${dL(C.last)}. ${fmt(C.reviews)} reviews on ${fmt(C.apps)} apps from ${fmt(C.stores)} stores had not been seen deleted (“live”).</td></tr>
          <tr><td>Analysis window</td><td>Live reviews from January 2025 onward: <b>${fmt(C.period_reviews)} reviews</b> by ${fmt(C.period_stores)} stores on apps from ${fmt(C.period_developers)} developers. Excluding default names and ${C.self_review_edges_excluded} developer self-reviews leaves ${fmt(C.period_store_dev_edges)} distinct store–developer pairs.</td></tr>
          <tr><td>Store</td><td><code>store_name @ country</code> from the public review card (unverified display name, not a verified business). Default names and developer self-reviews are excluded; all ${fmt(T.stores)} validated network stores keep their public display names.</td></tr>
          <tr><td>Developer</td><td>Apps that share a developer handle or developer name are treated as one developer, so a company whose accounts share a handle or name counts once.</td></tr>
          <tr><td>Recent sightings</td><td>Every live listed-app review by the ${fmt(T.stores)} stores was last seen live on or after ${dL(cap2.rechecked_since.slice(0, 10))} (${cap2.published_set.first_seen_in_recheck_window} were first captured inside that window): ${fmt(cap2.published_set.seen_up)} live, ${fmt(cap2.published_set.seen_removed)} seen deleted, and ${fmt(cap2.published_set.app_removed)} on delisted apps.</td></tr>
        </table>

        ${H(2, 'detection', 'Detection')}
        ${paperBanner(true)}
        <p>Stores and developers form a bipartite network. For two stores A and B that share at least ${P.min_shared_devs} developers, we score how unlikely their rarest shared developers are under a sparse rarity-weighted configuration model where every store keeps its number of developers, every developer keeps its number of stores, and pairings are random:</p>
        ${formulaHTML()}
        <table class="kv">
          <tr><td>Links</td><td>Stores A and B are linked when they share ${P.min_shared_devs} or more developers and S<sub>AB</sub> ≥ ${P.core_surprise_min}. This gives <b>${fmt(N.real.pairs)} links</b> (stores outside the two validated networks use <code>x-…</code> pseudonyms in <code>network_edges.csv</code>). 46 giant developers with &gt;${fmt(P.max_dev_deg)} period stores (~44% of edges) are excluded from overlap pairs while still counted in k and M.</td></tr>
          <tr><td>Stage-1 groups &amp; Stage-2 validation</td><td>Connected groups of ${P.group_min}+ linked stores merged at ≥${Math.round(P.group_merge_overlap * 100)}% core-developer overlap yield <b>${SUM.all_groups.stage1_groups} Stage-1 groups (${SUM.all_groups.stage1_core_stores} core stores)</b>. Because ordinary non-Tier-1 3+-dev pairs pass a simple same-week permutation screen on their own (${TM.ordinary_3p_dev_pairs.ratio_vs_null}×), Stage 2 uses <b>non-timing</b> checks only: an explicit unpaid-review complaint, an identical verbatim 5★ copy, or ≥30 off-hours US store-days. <b>${T.networks} validated networks (${T.core_stores} core + ${T.synced_stores} peripheral = ${fmt(T.stores)} stores)</b> pass; ${EXCL_NET_GROUPS.length} excluded clusters (${SUM.all_groups.stage1_total_stores - T.stores} stores) are shown only as aggregate rows below with both stores and developers omitted.</td></tr>
          <tr><td>Peripheral stores</td><td>A group’s target developers are those reviewed by ${P.target_core_hits} or more of its core stores. A store outside the core that reviewed ${P.follow_min_devs} or more of them is added at binomial shell score S ≥ ${P.follow_surprise_min}. Result: <b>${T.synced_stores} peripheral stores</b> in the ${T.networks} validated networks (${SUM.all_groups.stage1_synced_stores} in Stage 1).</td></tr>
          ${BC ? `<tr><td>Exact BiCM consistency check</td><td>Vanilla unweighted Saracco (2017) BiCM counts mega-apps like Judge.me equally and returns <b>${BC.vanilla_unweighted_at_7_5.edges} edges / ${BC.vanilla_unweighted_at_7_5.networks_5p} networks</b> at 10<sup>−7.5</sup>. Solving the exact BiCM maximum-entropy equations (${BC.solver_iterations} iterations, max degree error ${BC.max_degree_error}) and scoring rarity shells recovers <b>${BC.exact_rarity_stratified_at_7_5 ? BC.exact_rarity_stratified_at_7_5.overlap_pct : '99.4'}%</b> of Stage-1 core stores at S ≥ 7.5 (${BC.exact_rarity_stratified_at_7_5 ? BC.exact_rarity_stratified_at_7_5.networks : 9} groups, ${BC.exact_rarity_stratified_at_7_5 ? BC.exact_rarity_stratified_at_7_5.core_stores : 553} stores) and reproduces <b>${BC.exact_rarity_stratified_at_9_0.networks} groups and ${BC.exact_rarity_stratified_at_9_0.overlap_with_published_core} of ${SUM.all_groups.stage1_core_stores} Stage-1 core stores (${BC.exact_rarity_stratified_at_9_0.overlap_pct}%)</b> at a stricter S ≥ 9.0 cutoff (reflecting that our sparse formula is empirically more conservative by a median +${BC.median_surprise_diff_log10} log10 on ${BC.published_more_conservative_edge_pct}% of links).</td></tr>` : ''}
          <tr><td>Never used in Stage 1</td><td>Star ratings, review text, time using the app, review dates, review IDs, country changes and deletions. None influences Stage-1 graph detection; a subset is used at the network level in Stage 2.</td></tr>
        </table>

        ${H(3, 'evolution', 'How the method developed')}
        <p>The first version used review dates. The current detector does not, and timing is used only to test its output.</p>
        ${evolutionCards()}
        ${L ? `<table class="kv">
          <tr><td>Version 1</td><td>Finds <b>${fmt(L.legacy_total_stores)} stores</b> on this snapshot (${L.legacy_core_stores} core in ${L.legacy_kept_groups} groups, ${L.legacy_synced_stores} peripheral; ${fmt(L.legacy_reviews)} reviews). It also discarded ${L.legacy_excluded_groups} groups (${L.legacy_excluded_stores} stores) because one developer had more than ${Math.round(L.params.top_dev_share * 100)}% of their reviews.</td></tr>
          <tr><td>Version 2 keeps and adds</td><td>Without dates, it recovers <b>${L.overlap_stores} of the ${L.legacy_total_stores} (${L.overlap_pct_of_legacy}%)</b> and adds <b>${L.bicm_only_stores}</b>, including ${L.bicm_in_legacy_excluded} stores that version 1 had discarded under its cap${tcRows.some(r => +r.legacy_excluded_stores > 0) ? ` (${tcRows.filter(r => +r.legacy_excluded_stores > 0).map(r => `${r.legacy_excluded_stores} in Network ${+r.network_id + 1}`).join(', ')})` : ''}.</td></tr>
          <tr><td>Found only by version 1</td><td><b>${L.legacy_only_stores} stores</b> (${L.legacy_only_core} core, ${L.legacy_only_synced} peripheral; ${L.legacy_only_reviews} reviews, ${L.legacy_only_pct_five_star}% 5 stars, ${L.legacy_only_pct_le_7d}% within 7 days of install, ${L.legacy_only_confessions} complaint about unpaid review work). They look like network stores, so version 2 misses some.</td></tr>
          <tr><td>Why the lists are not merged</td><td>The union of both versions has ${fmt(L.union_stores)} stores and changes no headline figure: new Built for Shopify apps stay at <b>${L.union_bfs_2026_leaning} of ${L.union_bfs_2026_apps}</b>, all Built for Shopify apps at <b>${L.union_bfs_all_leaning}</b>, and new apps at <b>${L.union_new_2026_leaning} of ${L.union_new_2026_apps}</b>. Merging would put dates into detection and remove timing as an independent test.</td></tr>
        </table>` : ''}
        ${TM ? noteBox(`<b>Is the timing test fully blind?</b> Not entirely. Version 2 was designed after version 1, which did use dates. The cleanest check therefore looks only at the <b>${TM.net1_bicm_only_edges.core_edges} Network 1 links between stores that version 1 never found</b>. Their shared-developer reviews still fall within 7 days of each other <b>${TM.net1_bicm_only_edges.le7d_pct}%</b> of the time, against <b>${TM.net1_bicm_only_edges.null_le7d_pct}%</b> under date permutation (${TM.net1_bicm_only_edges.ratio_vs_null.toFixed(2)}× as often, z = ${TM.net1_bicm_only_edges.z_score.toFixed(1)}).`, 'warn') : ''}

        ${H(4, 'null', `Null-model test: ${fmt(NULL_RUNS)} randomised networks`)}
        <p>We rewired the store–developer network ${fmt(NULL_RUNS)} times using uncorrelated hash permutations, in four ways (stub pairing with deduplication drops ~0.75% of edges per shuffle, so runs are approximately degree-preserving; Stage 2 is not run). The stratified versions only swap within the same app category, the same country, or both. On each shuffled copy we run <b>Stage-1 Rule 1</b>, and score <b>Rule 2</b> against the <b>real</b> Stage-1 target developers. These counts are conditional on these shuffles and show the large real overlap is far outside chance — not a calibrated false-positive probability for every small group. Figures in brackets are the highest in any single run.</p>
        <div class="tbl-wrap"><table class="t dense">
          <thead><tr><th>Randomisation</th><th class="r">Runs</th><th class="r">Links per run<br><span class="k">mean (max)</span></th><th class="r">Runs with a group of ${P.group_min}+<br><span class="k">(largest)</span></th><th class="r">Rule-2 matches to real targets<br><span class="k">mean (max)</span></th></tr></thead>
          <tbody>
            <tr class="base"><td><b>Real Shopify reviews (Stage 1)</b></td><td class="r">—</td><td class="r"><b>${fmt(N.real.pairs)}</b></td><td class="r"><b>${SUM.all_groups.stage1_groups} groups (${fmt(SUM.all_groups.stage1_core_stores)} core; ${T.networks} validated)</b></td><td class="r"><b>${fmt(SUM.all_groups.stage1_synced_stores)}</b></td></tr>
            ${nullRows.map(([lbl, c, f]) => `<tr><td>${lbl}</td><td class="r">${c.runs}</td><td class="r">${c.mean.toFixed(2)} <span class="k">(${c.max})</span></td><td class="r"><b>${c.groups_runs_with_any} of ${c.runs}</b>${c.group_stores_max ? ` <span class="k">(${c.group_stores_max} stores)</span>` : ''}</td><td class="r">${f.mean.toFixed(2)} <span class="k">(${f.max})</span></td></tr>`).join('')}
          </tbody>
        </table></div>

        ${H(5, 'networks', `All ${SUM.all_groups.stage1_groups} Stage-1 groups (${T.networks} validated + ${EXCL_NET_GROUPS.length} unvalidated)`)}
        <p>Every group returned by Stage 1 is shown below. <b>${T.networks} networks (${fmt(T.stores)} stores)</b> pass Stage-2 validation and form our published Tier 1 set. The other <b>${EXCL_NET_GROUPS.length} groups (${SUM.all_groups.stage1_total_stores - T.stores} stores)</b> did not clear our Stage-2 bar and are shown here as aggregate summary rows only (excluded from all store tables and headline counts, and pseudonymized as <code>x-…</code> in <code>network_edges.csv</code>).</p>
        <div class="tbl-wrap"><table class="t dense">
          <thead><tr><th>Group</th><th>Status</th><th class="r">Core<br><span class="k">+ peripheral</span></th><th class="r">Reviews</th><th class="r">Developers</th><th class="r">5 stars</th><th class="r">≤7 days<br><span class="k">of use</span></th><th class="r">4+ weeks<br><span class="k">of use</span></th><th>Most-reviewed developers</th></tr></thead>
          <tbody>${(SFR.networkGroups || []).map((g, idx) => {
            const isVal = g.validated === 'True';
            const exclNum = (SFR.networkGroups || []).slice(0, idx + 1).filter(x => x.validated !== 'True').length;
            return `<tr class="${isVal ? '' : 'caution'}"><td class="nowrap">${isVal ? netChip(+g.network_id) : `<span class="chip">Excl. ${String.fromCharCode(64 + exclNum)}</span>`}</td><td>${isVal ? 'Validated' : 'Excluded'}</td><td class="r"><b>${g.core_stores}</b> <span class="k">+ ${g.synced_stores}</span></td><td class="r">${fmt(+g.reviews)}</td><td class="r">${g.developers}</td><td class="r">${g.pct_five_star}%</td><td class="r">${g.pct_le_7d}%</td><td class="r">${g.pct_ge_4w}%</td><td class="small">${g.top_developers ? esc(g.top_developers) : '—'}</td></tr>`;
          }).join('')}</tbody>
        </table></div>

        ${TM && tcRows.length ? `
        ${H(6, 'timing', 'Timing test')}
        <p>Stage 1 never reads a review date, so timing tests its output independently.</p>
        <p><b>Do linked stores review the same developer in the same week?</b> Because neither Stage 1 nor Stage 2 uses review dates, this is a strictly independent check. Across all ${fmt(TM.overall_cross.core_edges)} validated core links, <b>${TM.overall_cross.le7d_pct}%</b> of shared-developer reviews fall within ${TM.window_days} days of each other — against <b>${TM.ordinary_3p_dev_pairs.le7d_pct}%</b> for ${fmt(TM.ordinary_3p_dev_pairs.pairs)} ordinary non-Tier-1 store pairs that also share 3+ developers, and <b>${TM.overall_cross.null_le7d_pct}%</b> across ${TM.shuffles} within-developer date permutations (${TM.overall_cross.ratio_vs_null.toFixed(2)}×). Running the same permutation on ordinary pairs gives ${TM.ordinary_3p_dev_pairs.le7d_pct}% vs ${TM.ordinary_3p_dev_pairs.null_le7d_pct}% (${TM.ordinary_3p_dev_pairs.ratio_vs_null.toFixed(2)}×, z=${TM.ordinary_3p_dev_pairs.z_score}), which is why timing is not used as a Stage-2 gate. ${fmt(TM.overall_cross.edges_3p_le7d)} links share 3 or more developers reviewed within the same week, against ${TM.overall_cross.null_edges_3p_le7d_mean.toFixed(0)} expected by chance.</p>
        <p><b>How quickly does each store move from one developer to the next?</b> Other stores that reviewed 3 or more developers have a median gap of <b>${TM.intra_others.median_days.toFixed(0)} days</b>; validated Tier 1 stores have <b>${TM.intra_tier1.median_days.toFixed(0)} days</b> (ranging ${Math.min(...valTcRows.map(r => +r.intra_core_median_days)).toFixed(0)}–${Math.max(...valTcRows.map(r => +r.intra_core_median_days)).toFixed(0)} days across all ${T.networks} validated networks). Data: ${repoLink('results/timing_check.csv')}.</p>
        <div class="tbl-wrap"><table class="t dense">
          <thead><tr><th>Group</th><th class="r">Core<br><span class="k">+ peripheral</span></th><th class="r">Also in<br>version 1</th><th class="r">Linked stores, same week<br><span class="k">real vs permuted</span></th><th class="r">Gap within one store<br><span class="k">median (≤7 days · same day)</span></th><th>Reading</th></tr></thead>
          <tbody>${tcRows
            .map((r, idx) => {
              const isVal = r.validated === 'True';
              const exclNum = tcRows.slice(0, idx + 1).filter(x => x.validated !== 'True').length;
              const ov = +r.legacy_overlap_stores, ex = +r.legacy_excluded_stores;
              const leg = ex ? `${ov} <span class="k">(+${ex} discarded by cap)</span>` : `${ov}`;
              return `<tr class="${isVal ? '' : 'caution'}"><td class="nowrap">${isVal ? netChip(+r.network_id) : `<span class="chip">Excl. ${String.fromCharCode(64 + exclNum)}</span>`}</td><td class="r">${r.core_stores} <span class="k">+ ${+r.total_stores - +r.core_stores}</span></td><td class="r">${leg}</td><td class="r"><b>${(+r.cross_le7d_pct).toFixed(1)}%</b> <span class="k">vs ${(+r.null_le7d_pct).toFixed(1)}% (${(+r.cross_ratio_vs_null).toFixed(2)}×)</span></td><td class="r"><b>${(+r.intra_core_median_days).toFixed(1)} days</b> <span class="k">(${(+r.intra_core_le7d_pct).toFixed(0)}% · ${(+r.intra_core_sameday_pct).toFixed(0)}%)</span></td><td class="muted small">${timingPlainNote(r)}</td></tr>`;
            })
            .join('')}</tbody>
        </table></div>
        <p><b>Controlled for activity.</b> Stores that review more developers naturally have shorter gaps, so we compared stores with the same number of developers reviewed. The difference holds at every level: among stores that reviewed exactly ${TM.intra_by_degree[0].bucket} developers, network stores wait <b>${TM.intra_by_degree[0].network.median_days.toFixed(0)} days</b> between developers and all other stores <b>${TM.intra_by_degree[0].others.median_days.toFixed(0)} days</b>.</p>
        <div class="tbl-wrap"><table class="t dense">
          <thead><tr><th>Developers reviewed</th><th class="r">Network stores</th><th class="r">Median gap<br><span class="k">(within 1 day / 7 days)</span></th><th class="r">All other stores</th><th class="r">Median gap<br><span class="k">(within 1 day / 7 days)</span></th></tr></thead>
          <tbody>${TM.intra_by_degree.map(b => `<tr><td><b>${esc(b.bucket)}</b></td><td class="r">${fmt(b.network.stores)}</td><td class="r"><b>${b.network.median_days.toFixed(1)} days</b> <span class="k">(${b.network.pct_le_1d.toFixed(0)}% / ${b.network.pct_le_7d.toFixed(0)}%)</span></td><td class="r">${fmt(b.others.stores)}</td><td class="r">${b.others.median_days.toFixed(1)} days <span class="k">(${b.others.pct_le_1d.toFixed(0)}% / ${b.others.pct_le_7d.toFixed(0)}%)</span></td></tr>`).join('')}</tbody>
        </table></div>` : ''}

        ${IDF && ACT ? `
        ${H(7, 'idclock', 'Review-ID clock & corroborated triage')}
        <p><b>Daily ID position, DST shift, and publication delay.</b> Shopify displays only the calendar date of each review, and overwrites it if the review is later edited. Every review across the App Store receives one sequential global ID (<code>/reviews/&lt;id&gt;</code>) that rises by roughly one per minute on average (${IDF.calibration.by_year[0].avg_ids_per_min}/min in 2025, ${IDF.calibration.by_year[1].avg_ids_per_min}/min in 2026; ${IDF.calibration.monotonic_unedited_2025_plus.monotonic_pct}% monotonic with date). Winter-vs-summer median <code>day_frac</code> shifts are consistent with a DST-observing date boundary such as midnight <code>America/Toronto</code> (US/UK/Germany flat; India +0.043, HK +0.036, Pakistan +0.055), while crawler <code>first_seen_at</code> timestamps show a ~2-hour publication delay after 05:00 UTC. Every comparison below benchmarks directly against real country baselines on the exact same daily ID-sixth scale (no clock-hour calibration assumed) and collapses each US store’s same-day reviews to <b>distinct store-days</b>.</p>
        <h3 class="h4">Daily ID position for “United States” store-days (overall and strictly on target developers)</h3>
        <div class="tbl-wrap"><table class="t dense">
          <thead><tr><th>Network (US stores)</th><th class="r">US stores<br><span class="k">(store-days)</span></th><th class="r">Early third<br><span class="k">day_frac &lt; 1/3</span></th><th class="r">US midday peak<br><span class="k">day_frac 1/2–5/6</span></th><th class="r">Asia daytime window<br><span class="k">≥5/6 or &lt;1/3</span></th><th>Target-dev control: early third<br><span class="k">net vs other US store-days</span></th></tr></thead>
          <tbody>
            <tr class="base"><td><i>Ordinary US baseline</i></td><td class="r"><i>(${fmt(IDF.timezone_baseline_countries['United States'].store_days)}d)</i></td><td class="r"><i>${IDF.timezone_baseline_countries['United States'].sd_pct_early_third.toFixed(1)}%</i></td><td class="r"><i>${IDF.timezone_baseline_countries['United States'].sd_pct_midday_peak.toFixed(1)}%</i></td><td class="r"><i>${IDF.timezone_baseline_countries['United States'].sd_pct_asia_window.toFixed(1)}%</i></td><td class="muted small">Reference baseline</td></tr>
            ${IDF.timezone_us_by_network.map(r => {
              const tc = r.target_devs_control;
              return `<tr><td class="nowrap">${netChip(r.network_id)}</td><td class="r">${r.us_stores} <span class="k">(${fmt(r.us_store_days)})</span></td><td class="r"><b>${r.sd_pct_early_third.toFixed(1)}%</b></td><td class="r"><b>${r.sd_pct_midday_peak.toFixed(1)}%</b></td><td class="r"><b>${r.sd_pct_asia_window.toFixed(1)}%</b></td><td class="small"><b>${tc.net_pct_early_third.toFixed(1)}%</b> (${tc.net_store_days}d) vs ${tc.other_pct_early_third.toFixed(1)}% (${tc.other_store_days}d, ${tc.other_stores} stores)</td></tr>`;
            }).join('')}
          </tbody>
        </table></div>
        <p class="muted small">Note: Network 2 has no clean within-developer control because the ${IDF.timezone_us_by_network[1].target_devs_control.other_stores} other US stores on its ${IDF.timezone_us_by_network[1].target_devs_control.target_devs_count} target developers post on the same off-hours pattern (${IDF.timezone_us_by_network[1].target_devs_control.other_pct_asia_window}% Asia window, ${IDF.timezone_us_by_network[1].target_devs_control.other_pct_midday_peak}% peak — which is also why individual off-hours flags alone are not used to name stores).</p>
        <h3 class="h4">Minute-level bursts, co-firing store pairs, and high-bar naming triage</h3>
        <table class="kv">
          <tr><td>Within-store rapid fire</td><td>Among 3+-dev stores, <b>${IDF.intra_store_rapid_3p_devs.tier1.pct_le5}%</b> of Tier 1 consecutive multi-developer reviews occur within Δid ≤ 5 vs <b>${IDF.intra_store_rapid_3p_devs.others.pct_le5}%</b> for others. Network 2 hits <b>${IDF.intra_store_rapid_3p_devs.by_network[1].pct_le5}%</b> (same-day median <b>${IDF.intra_store_rapid_3p_devs.by_network[1].med_did_sameday} IDs</b>).</td></tr>
          <tr><td>Back-to-back on same app</td><td>On small apps (≤300 reviews), two different Tier 1 stores receive <b>literally consecutive global IDs (Δid = 1)</b> <b>${IDF.cross_store_b2b_small_apps.both_tier1.eq1} times</b> (${IDF.cross_store_b2b_small_apps.both_tier1.pct_eq1}% vs ${IDF.cross_store_b2b_small_apps.neither_tier1.pct_eq1}% baseline); even on the same day, Δid ≤ 15 is <b>${IDF.cross_store_b2b_small_apps.both_tier1.pct_le15_given_sameday}% vs ${IDF.cross_store_b2b_small_apps.neither_tier1.pct_le15_given_sameday}%</b>.</td></tr>
          <tr><td>Co-firing store pairs</td><td><b>${IDF.operator_pods.real_pairs} store pairs</b> (${IDF.operator_pods.real_stores} stores across ${IDF.operator_pods.real_pods} clusters; ${IDF.operator_pods.real_diff_dev_pairs} on different developers; ${IDF.operator_pods.real_5p_day_pairs} on 5+ days) posted within Δid ≤ ${IDF.operator_pods.max_did} on 3+ separate days vs <b>${IDF.operator_pods.null_pairs_mean}</b> global-pool null. Under <b>schedule-preserving nulls</b> (${IDF.operator_pods.schedule_shuffles} trials holding each network’s exact ID timestamps fixed): Network 1 has <b>${IDF.operator_pods.real_pairs_by_network['0']} pairs</b> (${IDF.operator_pods.real_diff_dev_by_network['0']} on different developers, ${IDF.operator_pods.real_5p_day_by_network['0']} on 5+ days) vs <b>${IDF.operator_pods.sched_intact_by_network['0'].toFixed(1)}–${IDF.operator_pods.sched_slot_by_network['0'].toFixed(1)}</b> null; Network 2 (${IDF.operator_pods.real_pairs_by_network['1']} vs ${IDF.operator_pods.sched_intact_by_network['1'].toFixed(1)}–${IDF.operator_pods.sched_slot_by_network['1'].toFixed(1)}) does not exceed its schedule null. Data: ${repoLink('results/operator_pods.csv')}.</td></tr>
          <tr><td>Edited-review creation date</td><td><b>${IDF.edited_recovery.confessions_shifted_count} of ${IDF.edited_recovery.confessions_total}</b> unpaid-review complaints are currently 1 star and were edited 1–${IDF.edited_recovery.confessions_max_delay_days} days after their ID-implied creation date (requiring <code>edited = True</code>). Among 1-star reviews originally posted in 2025+, Tier 1 is edited ≥14 days later <b>${IDF.edited_recovery.tier1.pct_1star_shift_14p}% (${IDF.edited_recovery.tier1.n_1star_shift_14p} of ${IDF.edited_recovery.tier1.n_1star}) vs ${IDF.edited_recovery.others.pct_1star_shift_14p}%</b>${IDF.edited_recovery.all_2025_plus ? ` (counting pre-2025 reviews edited in 2025+ as well: <b>${IDF.edited_recovery.all_2025_plus.tier1.pct_1star_shift_14p}% vs ${IDF.edited_recovery.all_2025_plus.others.pct_1star_shift_14p}%</b>)` : ''}.</td></tr>
        </table>
        <p><b>${fmt(ACT.corroborated_stores)} of ${fmt(T.stores)} stores</b> (${fmt(ACT.corroborated_live_reviews)} live reviews) carry the strongest individual evidence (an unpaid-review complaint, word-for-word identical copy within 14d, or Network 1 co-firing pair on 3+ days). Across the broader 4 signal families, ${fmt(ACT.any_marker_stores)} stores trigger ≥1 and ${ACT.two_family_stores} trigger ≥2:</p>
        <div class="tbl-wrap"><table class="t dense">
          <thead><tr><th>Network</th><th class="r">Total stores</th><th class="r">Strongest evidence</th><th class="r">Any signal (≥1 of 4)</th><th class="r">2+ families</th><th class="r">Live reviews (strongest evidence)</th></tr></thead>
          <tbody>${ACT.by_network.map(r => `<tr><td class="nowrap">${netChip(r.network_id)}</td><td class="r">${r.total_stores}</td><td class="r"><b>${r.corroborated_stores}</b> <span class="k">(${pc(r.corroborated_stores, r.total_stores)})</span></td><td class="r">${r.any_marker_stores} <span class="k">(${pc(r.any_marker_stores, r.total_stores)})</span></td><td class="r">${r.two_family_stores} <span class="k">(${pc(r.two_family_stores, r.total_stores)})</span></td><td class="r">${fmt(r.corroborated_reviews)} <span class="k">(${pc(r.corroborated_reviews, r.total_reviews)})</span></td></tr>`).join('')}<tr class="base"><td><b>Total</b></td><td class="r"><b>${fmt(T.stores)}</b></td><td class="r"><b>${fmt(ACT.corroborated_stores)} (${pc(ACT.corroborated_stores, T.stores)})</b></td><td class="r">${fmt(ACT.any_marker_stores)} (${pc(ACT.any_marker_stores, T.stores)})</td><td class="r"><b>${fmt(ACT.two_family_stores)} (${pc(ACT.two_family_stores, T.stores)})</b></td><td class="r"><b>${fmt(ACT.corroborated_live_reviews)} (${pc(ACT.corroborated_live_reviews, T.reviews)})</b></td></tr></tbody>
        </table></div>
        <h3 class="h4">Like-for-like benchmark by activity level (3 comparable ID/clock markers)</h3>
        <p>Only three markers (<code>rapid_multi_dev</code>, <code>back_to_back_app</code>, <code>off_hours_us</code> distinct days) are identically defined for ordinary stores, and rates rise with activity. Comparing Tier 1 vs ordinary 3+-dev stores on those exact same three markers by developer count:</p>
        <div class="tbl-wrap"><table class="t dense">
          <thead><tr><th>Developers reviewed</th><th class="r">Tier 1: ≥1 marker</th><th class="r">Ordinary: ≥1 marker</th><th class="r">Tier 1: ≥2 markers</th><th class="r">Ordinary: ≥2 markers</th></tr></thead>
          <tbody>${ACT.like_for_like_3m_by_degree.map(b => `<tr class="${b.bucket === 'All 3+' ? 'base' : ''}"><td><b>${esc(b.bucket)}</b></td><td class="r"><b>${b.tier1_1p_pct.toFixed(1)}%</b> <span class="k">(${b.tier1_1p}/${b.tier1_stores})</span></td><td class="r">${b.ordinary_1p_pct.toFixed(2)}% <span class="k">(${fmt(b.ordinary_1p)}/${fmt(b.ordinary_stores)})</span></td><td class="r"><b>${b.tier1_2p_pct.toFixed(1)}%</b> <span class="k">(${b.tier1_2p}/${b.tier1_stores})</span></td><td class="r">${b.ordinary_2p_pct.toFixed(2)}% <span class="k">(${fmt(b.ordinary_2p)}/${fmt(b.ordinary_stores)})</span></td></tr>`).join('')}</tbody>
        </table></div>` : ''}

        ${CAMP ? (() => {
          const cat = CAMP.catalog, r0 = CAMP.regularity_vs_matched_organic['0'], r1 = CAMP.regularity_vs_matched_organic['1'];
          const cap = CAMP.network2_vs_bernoulli_cap, sp = CAMP.local_spillover_mature, uns = CAMP.unsupervised_boundary_check;
          const i0 = CAMP.install_cohort_mature['0'], i1 = CAMP.install_cohort_mature['1'];
          const regSpecs = [
            ['Daily Fano (Var/Mean, <1 = even)', 'fano_daily', v => v.toFixed(2)],
            ['Weekly Fano (≥14d windows)', 'fano_weekly', v => v.toFixed(2)],
            ['Review-ID gap CV (Δid)', 'cv_id_gap', v => v.toFixed(2)],
            ['Same-day consecutive gaps', 'same_day_gap_pct', v => v.toFixed(1) + '%'],
            ['Unique active days / reviews', 'unique_days_pct', v => v.toFixed(1) + '%'],
            ['Weekend share (Sat + Sun)', 'weekend_pct', v => v.toFixed(1) + '%'],
          ];
          return `
        ${H(8, 'campaigns', 'Bounded campaigns & delivery cadence (post-network)')}
        <p>Using ID-recovered creation dates (never used in Stage 1 or Stage 2), we split each validated <code>(network, app)</code> timeline whenever a quiet gap of ≥${CAMP.params.gap_days} days separates consecutive live Tier 1 reviews, cataloging every wave with ≥${CAMP.params.min_reviews} live reviews (<a class="lnk" href="#/campaigns">browse all ${fmt(cat.total_campaigns)} campaigns</a>; data: ${repoLink('results/campaigns.csv')}). This captures <b>${cat.total_campaign_reviews_pct}%</b> of live Tier 1 reviews (${cat.by_network['0'].reviews_pct}% in Network 1; ${cat.by_network['1'].reviews_pct}% in Network 2; stable from ${cat.gap_sensitivity[0].app_level['0'].reviews_pct}% at 10d to ${cat.gap_sensitivity[2].app_level['0'].reviews_pct}% at 21d) and <b>${cat.developer_level['0'].reviews_pct}%</b> at the developer level.</p>
        <p><b>External boundary check (local ±${sp.flank_days_each_side}-day spillover).</b> Strictly on ${sp.apps_tested} mature Network 1 apps (launched ≥${CAMP.params.mature_app_min_age_days}d before a wave), non-Tier-1 reviews jump <b>${sp.spillover_ratio}×</b> inside the detected campaign dates vs. the same app’s local ±${sp.flank_days_each_side}-day flank (${sp.inside_rate_per_100d} vs ${sp.flank_rate_per_100d} per 100 days; 5★ share ${sp.inside_pct_5star}% vs ${sp.flank_pct_5star}%).</p>
        <h3 class="h4">Within-campaign spacing vs. 5× (N, span)-matched organic waves</h3>
        <div class="tbl-wrap"><table class="t dense">
          <thead><tr><th>Metric (N ≥ ${CAMP.params.regularity_min_n}, span ≥ ${CAMP.params.regularity_min_span_days}d)</th><th class="r">Net 1<br><span class="k">k=${r0.waves}</span></th><th class="r">Matched Org<br><span class="k">k=${r0.matched_organic_waves}</span></th><th class="r">p</th><th class="r">Net 2<br><span class="k">k=${r1.waves}</span></th><th class="r">Matched Org<br><span class="k">k=${r1.matched_organic_waves}</span></th><th class="r">p</th></tr></thead>
          <tbody>${regSpecs.map(([lbl, k, fn]) => `<tr><td>${lbl}</td><td class="r"><b>${fn(r0.metrics[k].net_median)}</b></td><td class="r">${fn(r0.metrics[k].org_median)}</td><td class="r k">${r0.metrics[k].mwu_p}</td><td class="r"><b>${fn(r1.metrics[k].net_median)}</b></td><td class="r">${fn(r1.metrics[k].org_median)}</td><td class="r k">${r1.metrics[k].mwu_p}</td></tr>`).join('')}</tbody>
        </table></div>
        <p class="small"><b>Reading.</b> Network 2 is consistently underdispersed (all ${cap.waves_fano_lt_092}/${cap.waves} stretches have Fano ≤ ${cap.max_fano_observed}), matching a ≤1 review/app/day Bernoulli cap (gap CV ${cap.median_cv_obs} vs ${cap.median_cv_bernoulli_1day} cap vs ${cap.median_cv_uniform} uniform). Network 1 splits between paced drip-feeds (${r0.fano_buckets_net.pct_drip_lt075}% Fano &lt; 0.75 vs ${r0.fano_buckets_org.pct_drip_lt075}% organic) and bursty task dumps (${r0.fano_buckets_net.pct_burst_gt125}% Fano &gt; 1.25). On mature apps, implied install spreads collapse to ${i0.metrics.install_spread_ratio.net_median}× (Net 1) and ${i1.metrics.install_spread_ratio.net_median}× (Net 2) vs ${i0.metrics.install_spread_ratio.org_median}× and ${i1.metrics.install_spread_ratio.org_median}× organic, with Network 2 showing a rising usage–date ramp (median r = +${i1.metrics.usage_date_corr.net_median}).</p>
        <p class="small muted"><b>Why not standalone detection?</b> Applying four temporal/usage filters (≥95% 5★, ≥4× local surge, install spread ≤ 2.0, weekend ≥ 22%) across all ${fmt(uns.eligible_mature_waves)} mature-app waves selects ${uns.four_feature_passing} waves: ${uns.four_feature_known_tier1} (${uns.four_feature_precision_pct}%) are already Tier 1, while the other ${uns.four_feature_non_tier1} include legitimate onboarding prompts, a Black Friday spike, and a regional Fri–Sat-weekend COD app. Campaign segmentation is therefore kept strictly post-network.</p>`;
        })() : ''}

        ${H(9, 'robustness', 'Alternative settings')}
        <p>The same analysis with one setting changed at a time. All ${rb.n} alternatives still find networks (${rb.netLo} to ${rb.netHi}, with ${fmt(rb.stLo)} to ${fmt(rb.stHi)} stores); their five-star share stays between ${rb.lo}% and ${rb.hi}%, and the share of new apps at 30% or more between ${rb.newLo}% and ${rb.newHi}%. Version 1 and the union of both versions are included for comparison. The last two columns count apps launched in 2026 with 10+ reviews that got at least 30% of their reviews from the stores found.</p>
        <div class="tbl-wrap"><table class="t dense">
          <thead><tr><th>Setting</th><th class="r">Networks</th><th class="r">Stores</th><th class="r">Reviews</th><th class="r">5 stars</th><th class="r">Built for Shopify<br><span class="k">2026, at 30%+</span></th><th class="r">All apps<br><span class="k">2026, at 30%+</span></th></tr></thead>
          <tbody>${SFR.sensitivity.map(x => `<tr class="${x.scenario === 'baseline' ? 'base' : ''}"><td>${esc(PLAIN_SETTINGS[x.scenario] || x.description)}</td><td class="r">${x.core_networks}</td><td class="r">${fmt(+x.total_stores)}</td><td class="r">${fmt(+x.reviews)}</td><td class="r">${(+x.pct_five_star).toFixed(1)}%</td><td class="r">${x.bfs_2026_leaning} of ${x.bfs_2026_apps}</td><td class="r">${x.new_2026_leaning} of ${x.new_2026_apps}</td></tr>`).join('')}</tbody>
        </table></div>

        ${H(10, 'omitted', 'Patterns left out by design')}
        <p>Two review patterns cannot be separated reliably from legitimate merchant behavior using public review data alone, so we intentionally omit speculative watchlists rather than name unproven developers or apps:</p>
        <ul>
          <li><b>Single-developer multi-app clusters:</b> because Stage 1 collapses multiple apps by one developer into a single edge, a self-farm limited to one developer’s apps will not enter Tier 1 — but legitimate multi-app studios and multi-store brand agencies produce the exact same funnel shape.</li>
          <li><b>Single-app weekly review surges:</b> one-app burner dumps are star graphs invisible to overlap detection — but holiday/seasonal apps, regulatory compliance deadlines (such as EU withdrawal-button apps in June 2026), local-market apps, and in-app onboarding review prompts also produce sharp 5-star weekly surges.</li>
        </ul>

        ${H(11, 'deletions', 'Deleted reviews')}
        <p>Of the ${fmt(cap2.published_set.reviews)} reviews captured from the ${fmt(T.stores)} live Tier 1 stores since January 2025, ${cap2.published_set.seen_removed} had been deleted by early December 2026, ${cap2.published_set.app_removed} disappeared with delisted apps, and <b>${fmt(cap2.published_set.seen_up)} (${p0(pct(cap2.published_set.seen_up, cap2.published_set.reviews))})</b> were last seen live on or after ${dL(cap2.rechecked_since.slice(0, 10))} (${cap2.published_set.first_seen_in_recheck_window} first captured inside that window). Because live Tier 1 stores drop out once enough of their reviews are deleted (survivorship bias), we evaluate deletion rates on the <b>wider removed-inclusive set</b> — rerunning Stage 1 + Stage 2 with removed reviews included yields <b>${cap2.with_removed.stores} validated stores</b> (${cap2.with_removed.networks} networks, ${fmt(cap2.with_removed.reviews)} reviews, ${cap2.with_removed.seen_removed} removed).</p>
        <p>Across the ${cap2.same_apps.apps} listed apps where every review of the period was last seen since ${dS(cap2.rechecked_since.slice(0, 10))}, removal rates depend strongly on how you stratify:</p>
        <div class="tbl-wrap"><table class="t dense">
          <thead><tr><th>Comparison (wider ${cap2.with_removed.stores}-store set)</th><th>Observed vs baseline</th><th class="r">Ratio / OR</th></tr></thead>
          <tbody>
            <tr><td>Pooled across all ${cap2.same_apps.apps} apps</td><td>${pc(cap2.same_apps.network_removed, cap2.same_apps.network_reviews)} (${cap2.same_apps.network_removed}/${fmt(cap2.same_apps.network_reviews)}) vs ${pc(cap2.same_apps.other_removed, cap2.same_apps.other_reviews)} (${cap2.same_apps.other_removed}/${fmt(cap2.same_apps.other_reviews)})</td><td class="r"><b>${cap2.same_apps.raw_ratio.toFixed(2)}×</b></td></tr>
            <tr><td>Stratified by review month</td><td>${cap2.same_apps.network_removed} vs ${cap2.same_apps.expected_network_removed_month_adj.toFixed(1)} expected</td><td class="r"><b>${cap2.same_apps.month_adjusted_ratio.toFixed(2)}×</b></td></tr>
            <tr><td>Same app (other reviewers of same app as controls)</td><td>${cap2.same_apps.same_app_obs} vs ${cap2.same_apps.same_app_exp.toFixed(1)} (${fmt(cap2.same_apps.same_app_covered)} reviews covered)</td><td class="r"><b>${cap2.same_apps.same_app_ratio.toFixed(2)}×</b></td></tr>
            <tr><td>Mantel–Haenszel odds ratio across apps</td><td>Within-app 2×2 tables</td><td class="r"><b>${cap2.same_apps.mantel_haenszel_or.toFixed(2)}</b></td></tr>
            <tr><td>Same app (apps with 10+ other reviews)</td><td>${cap2.same_apps.same_app_10p_obs} vs ${cap2.same_apps.same_app_10p_exp.toFixed(1)} (${fmt(cap2.same_apps.same_app_10p_covered)} covered)</td><td class="r"><b>${cap2.same_apps.same_app_10p_ratio.toFixed(2)}×</b></td></tr>
            <tr><td>Same app × calendar month</td><td>${cap2.same_apps.same_app_month_obs} vs ${cap2.same_apps.same_app_month_exp.toFixed(1)} (${fmt(cap2.same_apps.same_app_month_covered)} covered)</td><td class="r"><b>${cap2.same_apps.same_app_month_ratio.toFixed(2)}×</b></td></tr>
          </tbody>
        </table></div>
        <p class="small muted">Removal clusters heavily by app: on apps with ≥50% network share, both network (${pc(cap2.same_apps.high_share_ge50.network_removed, cap2.same_apps.high_share_ge50.network_reviews)}) and non-network (${pc(cap2.same_apps.high_share_ge50.other_removed, cap2.same_apps.high_share_ge50.other_reviews)}) reviews are removed at elevated rates; on apps with &lt;10% network share, it is ${pc(cap2.same_apps.low_share_lt10.network_removed, cap2.same_apps.low_share_lt10.network_reviews)} vs ${pc(cap2.same_apps.low_share_lt10.other_removed, cap2.same_apps.low_share_lt10.other_reviews)}. A 404 does not say whether Shopify or the author removed a review, so we treat deletions as attrition context rather than independent confirmation.</p>

        ${H(12, 'hops', 'Tier 1 store names listed under two countries')}
        <p>${SUM.country_hops_count} store names appear under two countries inside Network 1 itself: <b>The Sunnah Store</b> (Bangladesh + UK, 38 shared apps) and <b>Elitesouq</b> (UAE + US). As a raw by-name count across the entire corpus, ${SUM.country_hops_count_all} Tier 1 store names appear under 2–5 countries (non-Tier-1 keys are left out since unrelated shops can share a name).</p>
        <div class="tbl-wrap"><table class="t dense">
          <thead><tr><th>Store name</th><th>Listed countries, in order of first review</th></tr></thead>
          <tbody>${SFR.hops.map(h => `<tr><td class="nm">${esc(h.name)}</td><td>${h.countries.slice().sort((p, q) => p.first.localeCompare(q.first)).map(c => `${esc(c.country)} <span class="k">${plural(c.n, 'review')}, first on ${dL(c.first)}</span>`).join(' · ')}</td></tr>`).join('')}</tbody>
        </table></div>

        ${H(13, 'onestar', 'Every one-star review by network stores')}
        <p>Almost all of their reviews are five stars. Since January 2025 they have written only ${SFR.oneStar.length} one-star reviews, deleted ones included. All of them are below, grouped by what they say.</p>
        ${Object.entries(cats)
          .filter(([k]) => oneStarGroups.has(k))
          .map(
            ([k, label]) => `<h3 class="h4">${label} <span class="muted">(${oneStarGroups.get(k).length})</span></h3><div class="rlist">${oneStarGroups
              .get(k)
              .map(o => {
                const r = reviewById.get(o.id);
                return r ? reviewCard(r, { compact: true }) : `<article class="rcard"><p class="rcard-t">${rich(o.b)}</p><footer class="rcard-f"><a class="rcard-src" href="${onShopify(o.id)}" target="_blank" rel="noopener">View on Shopify ↗</a></footer></article>`;
              })
              .join('')}</div>`
          )
          .join('')}

        ${H(14, 'reproduce', 'Reproduce every number')}
        <p>The code and the review data are public. From the top folder of the repository:</p>
        <pre class="code">python3 scripts/verify_live.py               <span class="c"># compare our data with the live pages on apps.shopify.com</span>
python3 scripts/verify_live.py --sample 20   <span class="c"># the same, plus 20 random reviews by network stores</span>
python3 scripts/verify.py                    <span class="c"># rebuild every result from data/ and compare</span>
python3 scripts/verify.py --full             <span class="c"># also rerun the ${NULL_RUNS} randomisations</span>
python3 explorer/build.py                    <span class="c"># rebuild this site's data from data/ and results/</span></pre>

        ${H(15, 'limits', 'What this analysis does not show')}
        ${LIMITS().map(([h, p]) => `<p><b>${h}.</b> ${p}</p>`).join('')}
      </article>
    </div>
    ${pageFoot()}`;
  // highlight current section in the TOC
  if ('IntersectionObserver' in window) {
    const links = new Map($$('.mtoc a').map(a => [a.dataset.jump, a]));
    const io = new IntersectionObserver(
      entries => {
        for (const en of entries)
          if (en.isIntersecting) {
            links.forEach(a => a.classList.remove('on'));
            links.get(en.target.id)?.classList.add('on');
          }
      },
      { rootMargin: '-20% 0px -75% 0px' }
    );
    $$('.mh').forEach(h => io.observe(h));
    cleanups.push(() => io.disconnect());
  }
};

// ================================================================== COMPARE 2026 (Clean vs. Tier 1)
PAGES.compare = function pageCompare(v) {
  const C26 = SFR.compare2026;
  if (!C26) {
    main.innerHTML = `<div class="wrap" style="padding:80px 0"><p>Comparison data missing. Re-run <code>python explorer/build.py</code>.</p></div>`;
    return;
  }
  const fn = C26.funnel, sg = C26.segments, df = C26.diff, fw = C26.flywheel, rg = C26.regions;
  const ind = C26.archetypes.find(x => x.key === 'indie');
  const initL = v.q.get('l') || C26.pairs[0].clean;
  const initR = v.q.get('r') || C26.pairs[0].net;

  main.innerHTML = `
    ${pageHead({
      eyebrow: '2026 Apps · Side by Side',
      title: 'Clean 2026 apps vs. network-heavy apps',
      lede: `<p>Out of <b>${fmt(fn.listed)}</b> listed Shopify apps launched in 2026, only <b>${fmt(fn.r10p)} (${p1(pct(fn.r10p, fn.listed))})</b> reached 10+ live reviews. <b>${sg.clean.apps} (${p1(pct(sg.clean.apps, fn.r10p))})</b> grew cleanly with zero network reviews — including <b>${sg.clean.r50p} of ${fn.r50p}</b> apps with 50+ reviews and <b>${ind.apps}</b> first-time 2026 developers. Pick a pair or mix and match any two apps below to feel the difference.</p>`,
      extra: `${statCards([
        [`${sg.clean.apps} of ${fn.r10p}`, `clean 2026 apps with 10+ reviews (${sg.clean.r50p} of ${fn.r50p} at 50+)`],
        [String(ind.apps), `first-time 2026 developers growing cleanly (${ind.bfs} Built for Shopify)`],
        [`${df.cleanIndie.medNonT1} vs. ${df.bad30.medNonT1}`, 'typical reviews from outside the networks: clean first-time devs vs. network-heavy apps'],
        [`${p0(fw.badEnded.zeroL30)}`, `of network-heavy apps whose network reviews stopped (${fw.badEnded.n} apps) got zero other reviews over the next 30 days`, 'red'],
      ])}${noteBox(`<b>How apps are grouped.</b> Clean apps have zero reviews from the two validated networks and exclude ${sg.suspect.apps} zero-network apps with other suspicious patterns (which we leave unnamed). Every app on the right gets ≥50% of its reviews from the two networks, with ≥3 from strongest-evidence stores. ${NOT_PROOF}`)}`,
    })}

    <section class="block tight" id="cmp-stage">
      <div class="wrap">
        <h2 class="h3">Side-by-side comparison</h2>
        <p class="muted">Pick a same-category pair or mix and match any clean 2026 app on the left with any network-heavy 2026 app on the right. Both timelines cover Jan–Dec 2026 on the same scale, followed by each app’s six newest live reviews on Shopify.</p>
        <div id="cmp-showcase"></div>
      </div>
    </section>

    <section class="block">
      <div class="wrap">
        <h2 class="h3">How clean and network-heavy 2026 apps differ</h2>
        <p class="muted">None of these signals — review text, time using the app, weekends, bursts, or follow-on reviews — were used to find the networks.</p>
        <div class="chart-card"><div id="cmp-diff"></div></div>
      </div>
    </section>

    <section class="block">
      <div class="wrap two">
        <div>
          <h2 class="h3">Who builds the clean 2026 winners?</h2>
          <p class="muted small">Breakdown of the ${sg.clean.apps} clean 2026 apps with 10+ live reviews, checking whether the developer had any apps or reviews on Shopify before 2026.</p>
          <div class="tbl-wrap"><table class="t dense">
            <thead><tr><th>Developer type</th><th class="r">Apps</th><th class="r">Typical revs</th><th class="r">50+</th><th class="r">BFS</th></tr></thead>
            <tbody>${C26.archetypes.map(a => `<tr><td class="nm">${esc(a.label)}</td><td class="r">${a.apps}</td><td class="r">${a.medRevs}</td><td class="r">${a.r50p}</td><td class="r">${a.bfs} <span class="k">(${p0(pct(a.bfs, a.apps))})</span></td></tr>`).join('')}</tbody>
          </table></div>
        </div>
        <div>
          <h2 class="h3">Developer country does not tell them apart</h2>
          <p class="muted small">Share of 2026 apps (10+ reviews) by the country listed on the developer’s page. Nearly 60% of network-heavy 2026 apps list Western countries — while clean breakout apps come from Germany, India, France, Poland, Bangladesh, and the US alike.</p>
          <div class="tbl-wrap"><table class="t dense">
            <thead><tr><th>Group</th><th class="r">US / EU / UK / CA / AU</th><th class="r">South Asia</th><th class="r">East / SE Asia</th><th class="r">Other</th></tr></thead>
            <tbody>
              <tr><td class="nm">All clean 2026 apps <span class="k">(${rg.cleanAll.n})</span></td><td class="r">${p0(rg.cleanAll.west)}</td><td class="r">${p0(rg.cleanAll.southAsia)}</td><td class="r">${p0(rg.cleanAll.eastSeAsia)}</td><td class="r">${p0(rg.cleanAll.other)}</td></tr>
              <tr><td class="nm">Clean first-time devs <span class="k">(${rg.cleanIndie.n})</span></td><td class="r">${p0(rg.cleanIndie.west)}</td><td class="r">${p0(rg.cleanIndie.southAsia)}</td><td class="r">${p0(rg.cleanIndie.eastSeAsia)}</td><td class="r">${p0(rg.cleanIndie.other)}</td></tr>
              <tr class="base"><td class="nm">Network-heavy (30%+) <span class="k">(${rg.bad30.n})</span></td><td class="r"><b>${p0(rg.bad30.west)}</b></td><td class="r">${p0(rg.bad30.southAsia)}</td><td class="r">${p0(rg.bad30.eastSeAsia)}</td><td class="r">${p0(rg.bad30.other)}</td></tr>
            </tbody>
          </table></div>
        </div>
      </div>
    </section>

    <section class="block">
      <div class="wrap two">
        <div>
          <h2 class="h3">Featured clean 2026 apps <span class="muted">(${C26.cleanApps.length})</span></h2>
          <p class="muted small">Zero network reviews. Click any row to load it on the left.</p>
          <div class="tbl-wrap"><table class="t dense" id="tblClean">
            <thead><tr><th>App</th><th class="r">Reviews</th><th class="r">Last 30d</th><th class="r">Support</th><th class="r">Typical use</th></tr></thead>
            <tbody>${C26.cleanApps.map(a => `<tr class="go" data-load-c="${esc(a.h)}"><td><span class="nm">${esc(a.name)}</span>${a.bfs ? '<span class="badge bfs">BFS</span>' : ''}<span class="sb">${esc(a.dev)} (${esc(a.devC || '?')}) · ${esc(ARCH_LABEL[a.arch] || '')}</span></td><td class="r"><b>${fmt(a.total)}</b></td><td class="r">${a.l30NonT1}</td><td class="r">${a.support.toFixed(0)}%</td><td class="r">${a.medU != null ? a.medU + 'd' : '—'}</td></tr>`).join('')}</tbody>
          </table></div>
        </div>
        <div>
          <h2 class="h3">Network-heavy 2026 apps <span class="muted">(${C26.netApps.length})</span></h2>
          <p class="muted small">≥50% network reviews, ≥3 from strongest-evidence stores. Click any row to load it on the right.</p>
          <div class="tbl-wrap"><table class="t dense" id="tblNet">
            <thead><tr><th>App</th><th class="r">Network</th><th class="r">Other, 30d</th><th class="r">Support</th><th class="r">1st-time</th></tr></thead>
            <tbody>${C26.netApps.map(a => `<tr class="go" data-load-n="${esc(a.h)}"><td><span class="nm">${esc(a.name)}</span>${a.bfs ? '<span class="badge bfs">BFS</span>' : ''}<span class="sb">${esc(a.dev)} (${esc(a.devC || '?')}) · ${esc(a.cat)}</span></td><td class="r"><b class="red">${a.pctNet.toFixed(0)}%</b> <span class="k">(${a.net}/${a.total})</span></td><td class="r">${a.l30NonT1}</td><td class="r">${a.support.toFixed(0)}%</td><td class="r">${a.oneRev != null ? a.oneRev.toFixed(0) + '%' : '—'}</td></tr>`).join('')}</tbody>
          </table></div>
        </div>
      </div>
    </section>
    ${pageFoot()}`;

  const syncUrl = (lH, rH) => {
    const next = `#/compare?l=${encodeURIComponent(lH)}&r=${encodeURIComponent(rH)}`;
    if (location.hash !== next) history.replaceState(null, '', next);
  };
  const widget = mountPairShowcase($('#cmp-showcase'), {
    cleanH: initL,
    netH: initR,
    allowCustom: true,
    onChange: syncUrl,
  });
  drawCleanDiffPanel($('#cmp-diff'));
  redraw = () => widget && widget.redraw();

  $('#tblClean').onclick = e => {
    const tr = e.target.closest('tr[data-load-c]');
    if (!tr) return;
    widget.setPair(tr.dataset.loadC, null);
    $('#cmp-stage').scrollIntoView({ behavior: 'smooth' });
  };
  $('#tblNet').onclick = e => {
    const tr = e.target.closest('tr[data-load-n]');
    if (!tr) return;
    widget.setPair(null, tr.dataset.loadN);
    $('#cmp-stage').scrollIntoView({ behavior: 'smooth' });
  };
};


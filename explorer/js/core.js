/* Fake review networks — interactive report and explorer.
   Core: data indexes, formatting, shared components, tooltip, router, search.
   Reads window.SFR from data.js (built by explorer/build.py from data/ and results/). No dependencies.
   Files share top-level constants (classic scripts): core.js → charts.js → report.js → pages.js */
'use strict';

const SFR = window.SFR;
const main = document.getElementById('main');
if (!SFR) {
  main.innerHTML = '<div class="wrap" style="padding:120px 0"><p>explorer/data.js is missing. From the repository root, run <code>python explorer/build.py</code>.</p></div>';
  throw new Error('SFR data missing');
}
const S = SFR.stores, A = SFR.apps, R = SFR.reviews, SUM = SFR.summary, T = SUM.totals, P = SUM.params;

// ------------------------------------------------------------------ formatting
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
const numWord = n => ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten'][n] || fmt(n);
const cap1 = s => s.charAt(0).toUpperCase() + s.slice(1);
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
const approxOneIn = p => {
  const k = Math.max(1, Math.round(100 / p));
  const exact = 100 / k;
  return `${p < exact - 0.05 ? 'nearly ' : p > exact + 0.5 ? 'over ' : ''}1 in ${k}`;
};
const oneIn = p => {
  if (p >= 50) return `${Math.round(p / 10)} in 10`;
  const k = Math.round(100 / p);
  return `1 in ${fmt(k)}`;
};

// ------------------------------------------------------------------ networks: names, colours, profiles
const NET_COLORS = ['#e5484d', '#f2902f', '#e8b923', '#e05aa6', '#22b5a5'];
const netColor = id => (id >= 0 ? NET_COLORS[id % NET_COLORS.length] : '#9aa0aa');
const netNo = r => r + 1;
const netName = r => `Network ${r + 1}`;
const VAL_NET_GROUPS = (SFR.networkGroups || []).filter(g => g.validated === 'True');
const EXCL_NET_GROUPS = (SFR.networkGroups || []).filter(g => g.validated !== 'True');
const netGroupRow = id => VAL_NET_GROUPS.find(g => +g.network_id === id) || {};
function netTitle(id) {
  const td = String(netGroupRow(id).top_developers || '');
  if (td.includes('Nerd Labs') || td.includes('DropSure')) return 'Large multi-developer network';
  if (td.includes('AccessibilityWay')) return 'Concentrated 5-developer network (off-hours US)';
  return `Validated network ${id + 1}`;
}
const netNote = id => netGroupRow(id).note || '';
const HARD_MARKER_META = {
  confession: { short: 'unpaid-review complaint', red: true, fam: 'confession', desc: 'Posted a 1-star review saying promised payment for reviews never arrived' },
  verbatim_copy: { short: 'identical copy', red: true, fam: 'verbatim_copy', desc: 'Posted word-for-word identical 5-star review text as another network store within 14 days' },
  cofiring_pair: { short: 'co-firing pair', red: true, fam: 'id_proximity', desc: 'Posted within 15 global IDs of another store in the same network on 3+ separate days' },
  rapid_multi_dev: { short: '≤5-ID multi-dev burst', red: false, fam: 'id_proximity', desc: 'Reviewed two unrelated developers within 5 global IDs (~5 minutes)' },
  back_to_back_app: { short: '≤5-ID back-to-back', red: false, fam: 'id_proximity', desc: 'Posted within 5 global IDs of another store in the same network on the same small app' },
  off_hours_us: { short: 'off-hours US days', red: false, fam: 'off_hours_us', desc: 'US-listed store (≥4 active days) posting mostly outside US daytime hours' },
};
const markerBadge = k => {
  const m = HARD_MARKER_META[k];
  return m ? `<span class="badge${m.red ? ' red' : ''}" title="${esc(m.desc)}">${esc(m.short)}</span>` : '';
};
const hopBadge = () => `<span class="badge" title="Same store name appears under 2–5 different countries (supporting evidence, not proof)">several countries</span>`;
const netOf = i => (S[i].core ? S[i].net : S[i].syncedNet);
const netChip = (id, o = {}) =>
  id == null || id < 0
    ? `<span class="chip">Peripheral</span>`
    : `<${o.link === false ? 'span' : `a href="#/network/${netNo(id)}"`} class="chip net" style="--c:${netColor(id)}"><i></i>${o.short ? 'N' + netNo(id) : netName(id)}</${o.link === false ? 'span' : 'a'}>`;
const storeNetChip = (i, o = {}) => {
  const s = S[i];
  const id = netOf(i);
  if (s.core) return netChip(id, o);
  return id >= 0
    ? `<a href="#/network/${netNo(id)}" class="chip net hollow" style="--c:${netColor(id)}" title="Peripheral store: no direct link, but reviews this network’s main developers"><i></i>${o.short ? 'N' + netNo(id) : netName(id)} · peripheral</a>`
    : `<span class="chip">Peripheral</span>`;
};

// ------------------------------------------------------------------ shared UI bits
const STAR_PATH = 'M12 2.6l2.83 5.97 6.52.78-4.83 4.47 1.27 6.45L12 17.07l-5.79 3.2 1.27-6.45-4.83-4.47 6.52-.78z';
const starsSVG = (n, size = 14) =>
  `<svg class="stars${n <= 2 ? ' low' : ''}" width="${size * 5 + 3 * 4}" height="${size}" viewBox="0 0 ${24 * 5 + 5 * 4} 24" role="img" aria-label="${n} out of 5 stars">${[0, 1, 2, 3, 4]
    .map(k => `<path transform="translate(${k * 29} 0)" d="${STAR_PATH}" class="${k < n ? 'on' : 'off'}"/>`)
    .join('')}</svg>`;
const starIcon = (cls = '') => `<svg class="star-i ${cls}" viewBox="0 0 24 24" aria-hidden="true"><path d="${STAR_PATH}"/></svg>`;
const ICON = {
  search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>',
  arrow: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M13 6l6 6-6 6"/></svg>',
  down: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5v14M6 13l6 6 6-6"/></svg>',
  ext: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M7 17L17 7M9 7h8v8"/></svg>',
  check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  x: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  shuffle: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M16 3h5v5M4 20L21 3M21 16v5h-5M15 15l6 6M4 4l5 5"/></svg>',
  quote: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M10 7.5C7 8.6 5.2 10.9 5.2 14.2c0 2.4 1.4 3.9 3.3 3.9 1.7 0 3-1.3 3-3 0-1.6-1.1-2.8-2.6-2.9.3-1.4 1.4-2.6 3.1-3.3L10 7.5zm8.3 0c-3 1.1-4.8 3.4-4.8 6.7 0 2.4 1.4 3.9 3.3 3.9 1.7 0 3-1.3 3-3 0-1.6-1.1-2.8-2.6-2.9.3-1.4 1.4-2.6 3.1-3.3l-2-1.4z"/></svg>',
  clock: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/></svg>',
  copy: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5V6a1.5 1.5 0 0 0-1.5-1.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5"/></svg>',
  trend: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 17l6-6 4 4 8-8M15 7h6v6"/></svg>',
  net: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="5.5" cy="6.5" r="2.5"/><circle cx="18.5" cy="6.5" r="2.5"/><circle cx="12" cy="18" r="2.5"/><path d="M7.8 7.6l2.9 8.2M16.2 7.6l-2.9 8.2M8 6.5h8"/></svg>',
  flag: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 21V4M5 4h11l-2 4 2 4H5"/></svg>',
  store: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M4 9.5V20h16V9.5M3 9.5L5 4h14l2 5.5M3 9.5c0 1.4 1.1 2.5 2.5 2.5S8 10.9 8 9.5c0 1.4 1.1 2.5 2.5 2.5h3c1.4 0 2.5-1.1 2.5-2.5 0 1.4 1.1 2.5 2.5 2.5S21 10.9 21 9.5"/><path d="M10 20v-5h4v5"/></svg>',
  apps: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><rect x="4" y="4" width="7" height="7" rx="2"/><rect x="13" y="4" width="7" height="7" rx="2"/><rect x="4" y="13" width="7" height="7" rx="2"/><rect x="13" y="13" width="7" height="7" rx="2"/></svg>',
  book: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M4 5.5A1.5 1.5 0 0 1 5.5 4H11v16H5.5A1.5 1.5 0 0 1 4 18.5zM20 5.5A1.5 1.5 0 0 0 18.5 4H13v16h5.5a1.5 1.5 0 0 0 1.5-1.5z"/></svg>',
  shield: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M12 3l7.5 3v5.5c0 4.6-3.2 8.3-7.5 9.5-4.3-1.2-7.5-4.9-7.5-9.5V6z"/><path d="M8.8 12.2l2.2 2.2 4.3-4.6" stroke-linecap="round"/></svg>',
  code: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M8.5 7L3.5 12l5 5M15.5 7l5 5-5 5"/></svg>',
  info: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.6v.2"/></svg>',
  warn: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3.5l9.5 16.5h-19z"/><path d="M12 10v4.5M12 17.4v.1"/></svg>',
  phone: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"><rect x="6.5" y="2.5" width="11" height="19" rx="2.5"/><path d="M10.5 18.5h3" stroke-linecap="round"/></svg>',
  dollar: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 3v18M16.5 7.5C16 6 14.3 5 12 5 9.4 5 7.5 6.3 7.5 8.3c0 4.7 9 2.6 9 7.4 0 2-1.9 3.3-4.5 3.3-2.5 0-4.3-1.1-4.8-2.8"/></svg>',
};
const ic = (k, cls = '') => `<span class="ic ${cls}" aria-hidden="true">${ICON[k]}</span>`;

const rich = t =>
  esc(t || '')
    .replace(/\[(PHONE-\d+): ([^\]]+)\]/g, (m, id, v) => `<span class="tok" data-p="${id}">${v}</span>`)
    .replace(/\[(EMAIL-\d+)(?:: ([^\]]+))?\]/g, (m, id, v) => `<span class="tok">${v || 'email hidden'}</span>`)
    .replace(/\[NAME\]/g, '<span class="tok">name hidden</span>')
    .replace(/\[STORE\]/g, '<span class="tok">store hidden</span>')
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
const sN = i => S[i].name;
const aN = i => A[i].name;
const dN = d => d || 'Unknown developer';
const storeA = (i, cls = 'lnk') => `<a class="${cls}" href="#/store/${i}">${esc(sN(i))}</a>`;
const appA = (ai, cls = 'lnk') => `<a class="${cls}" href="#/app/${encodeURIComponent(A[ai].h)}">${esc(aN(ai))}</a>`;
const storeRef = (i, name, cls = 'lnk') => (i >= 0 ? storeA(i, cls) : `<span>${esc(name)}</span>`);
const groupName = i => (S[i].core ? netName(S[i].net) : 'Peripheral store');
const appIcon = (name, size = 56) => {
  const clean = String(name).replace(/[^\p{L}\p{N} ]/gu, ' ').trim();
  const letters = clean.split(/\s+/).slice(0, 2).map(w => w[0]).join('').toUpperCase() || '?';
  let h = 0;
  for (const ch of String(name)) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  const hues = [210, 160, 260, 20, 190, 330, 45, 120];
  const hue = hues[h % hues.length];
  return `<span class="app-ic" style="--h:${hue};width:${size}px;height:${size}px;font-size:${Math.round(size * 0.36)}px">${esc(letters.slice(0, 2))}</span>`;
};
const CITE = {
  saracco17: 'https://doi.org/10.1088/1367-2630/aa6b38',
  saracco17arxiv: 'https://arxiv.org/abs/1607.02481',
  saracco15: 'https://doi.org/10.1038/srep10595',
  tumminello11: 'https://doi.org/10.1371/journal.pone.0017994',
  caldarelli20: 'https://doi.org/10.1038/s42005-020-0340-4',
  bfsRules: 'https://shopify.dev/docs/apps/launch/built-for-shopify/requirements',
  storeRules: 'https://shopify.dev/docs/apps/launch/shopify-app-store/app-store-requirements',
  rating: 'https://shopify.dev/docs/apps/launch/marketing/manage-app-reviews',
  devThread: 'https://community.shopify.dev/t/is-shopify-actually-addressing-the-fake-review-problem/25364',
  jul6Post: 'https://community.shopify.dev/t/strengthening-trust-in-app-store-reviews/35829',
};
const ext = (href, label, cls = 'lnk') => `<a class="${cls}" href="${href}" target="_blank" rel="noopener">${label}<span class="ext-i" aria-hidden="true">↗</span></a>`;
const GH_REPO = (() => {
  const m = /^([^.]+)\.github\.io$/i.exec(location.hostname);
  const seg = location.pathname.split('/').filter(Boolean)[0];
  return m && seg ? `https://github.com/${m[1]}/${seg}/blob/main/` : '';
})();
const repoHref = path => (GH_REPO ? (path.endsWith('/') ? GH_REPO.replace('/blob/', '/tree/') : GH_REPO) + path : `../${path}`);
const repoLink = (path, label) => `<a class="lnk" href="${repoHref(path)}"${GH_REPO ? ' target="_blank" rel="noopener"' : ''}><code>${label || path}</code></a>`;

// ------------------------------------------------------------------ indexes
for (const r of R) {
  r.day = dayOf(r.d);
  r.origDay = r.origD ? dayOf(r.origD) : r.day;
}
const LIVE = R.filter(r => !r.x);
const revByStore = by(R, r => r.s);
const revByApp = by(R, r => r.a);
const reviewById = new Map(R.map(r => [r.id, r]));
const CAMPS = SFR.campaigns || [];
const campByApp = by(CAMPS, c => c.a);
for (const list of campByApp.values()) list.sort((p, q) => p.d0.localeCompare(q.d0));
const CADENCE_META = {
  drip_feed: { label: 'Drip-feed', cls: 'drip', desc: 'Evenly paced across days (daily Fano < 0.75, window ≥ 8d)' },
  steady: { label: 'Steady', cls: '', desc: 'Poisson-like spread across days (daily Fano 0.75–1.25, window ≥ 8d)' },
  bursty: { label: 'Bursty', cls: 'red', desc: 'Clustered multi-review dump days (daily Fano > 1.25, window ≥ 8d)' },
  short_blast: { label: 'Short blast', cls: 'blast', desc: 'Entire wave finished within ≤ 7 calendar days' },
};
const cadenceBadge = style => {
  const m = CADENCE_META[style];
  return m ? `<span class="badge ${m.cls}" title="${esc(m.desc)}">${esc(m.label)}</span>` : '';
};
// "together": another network store reviewed the same app within 7 days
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
const allMembersOf = id => S.filter(s => netOf(s.i) === id).map(s => s.i);
const PERIOD_MONTHS = [];
for (let y = 2025; y <= 2026; y++) for (let m = 1; m <= 12; m++) PERIOD_MONTHS.push(`${y}-${String(m).padStart(2, '0')}`);
const LIVE_APPS = A.filter(a => !a.onlyRemoved);

const statCache = new Map();
function groupStats(id, all = false) {
  const key = id + (all ? 'a' : 'c');
  if (statCache.has(key)) return statCache.get(key);
  const idx = all ? allMembersOf(id) : membersOf(id);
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
    week: withH.filter(r => r.h <= 168).length,
    first: dates[0],
    last: dates[dates.length - 1],
    months: [...months.values()],
    paid: idx.filter(i => S[i].paid).length,
  };
  statCache.set(key, st);
  return st;
}

// Derived, reusable numbers
const NULL_KEYS = ['shuffled', 'shuffled_same_kind', 'shuffled_same_country', 'shuffled_same_country_cat'];
const NULL_RUNS = NULL_KEYS.reduce((s, k) => s + SFR.nulls[k].runs, 0);
const NULL_MAX_PAIRS = Math.max(...NULL_KEYS.map(k => SFR.nulls[k].max));
const NULL_RUNS_WITH_NET = NULL_KEYS.reduce((s, k) => s + SFR.nulls[k].groups_runs_with_any, 0);
const NULL_MAX_NET_STORES = Math.max(...NULL_KEYS.map(k => SFR.nulls[k].group_stores_max));
function robustness() {
  const v = (SFR.sensitivity || []).filter(x => !['baseline', 'legacy_7day', 'bicm_union_legacy'].includes(x.scenario));
  const f = v.map(x => +x.pct_five_star);
  const nw = v.map(x => +x.core_networks), st = v.map(x => +x.total_stores), na = v.map(x => pct(+x.new_2026_leaning, +x.new_2026_apps));
  return {
    rows: v,
    n: v.length, lo: Math.min(...f).toFixed(1), hi: Math.max(...f).toFixed(1),
    netLo: Math.min(...nw), netHi: Math.max(...nw), stLo: Math.min(...st), stHi: Math.max(...st),
    newLo: Math.min(...na).toFixed(0), newHi: Math.max(...na).toFixed(0),
  };
}
function olderRange() {
  const rows = SFR.cohorts.filter(c => c.basis === 'reviews_in_2026' && c.year < 2026 && c.apps);
  const v = rows.map(c => pct(c.lean, c.apps));
  return { lo: Math.min(...v), hi: Math.max(...v), y0: Math.min(...rows.map(c => c.year)), y1: Math.max(...rows.map(c => c.year)) };
}
function complaintStats() {
  const said = SUM.said;
  const stores = said.network_stores + said.other_stores;
  const baseP = pct(T.stores, SUM.corpus.period_stores);
  return {
    stores,
    baseP,
    base: baseP < 1 ? baseP.toFixed(1) + '%' : p0(baseP),
    expected: said.expected_by_chance_matched != null ? said.expected_by_chance_matched : (stores * T.stores) / SUM.corpus.period_stores,
    expectedUniform: said.expected_by_chance_uniform != null ? said.expected_by_chance_uniform : (stores * T.stores) / SUM.corpus.period_stores,
  };
}
const top2Share = () => {
  const top2 = VAL_NET_GROUPS.slice(0, 2).reduce((s, g) => s + (+g.total_stores || 0), 0);
  return top2 ? pct(top2, T.stores) : 0;
};

// ------------------------------------------------------------------ tooltip
const tip = document.createElement('div');
tip.className = 'tip';
tip.setAttribute('role', 'tooltip');
document.body.appendChild(tip);
function placeTip(e) {
  const pad = 14, w = tip.offsetWidth, h = tip.offsetHeight;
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
// Generic hover binding: elements with [data-tip] inside root get tooltips from fn(el)
function bindTips(root, sel, fn, onClick) {
  root.addEventListener('mouseover', e => {
    const el = e.target.closest(sel);
    if (el && root.contains(el)) showTip(e, fn(el));
  });
  root.addEventListener('mousemove', e => e.target.closest(sel) && placeTip(e));
  root.addEventListener('mouseout', e => e.target.closest(sel) && hideTip());
  if (onClick)
    root.addEventListener('click', e => {
      const el = e.target.closest(sel);
      if (el) onClick(el, e);
    });
}

// ------------------------------------------------------------------ components
function reviewCard(r, o = {}) {
  const s = S[r.s];
  const flags = [
    r.paid ? `<span class="flag red">${ic('dollar')}Complains it was not paid</span>` : '',
    r.copy === 2 ? `<span class="flag red">${ic('copy')}Word‑for‑word copy of another store’s review</span>` : r.copy === 1 ? `<span class="flag">${ic('copy')}Shares long passages with another review</span>` : '',
    r.cDid ? `<span class="flag red" title="Global review ID is within ${r.cDid} of another store in the same network on this app (${r.cDid === 1 ? 'consecutive global IDs' : '~' + r.cDid + ' min apart'})">${ic('clock')}${r.cDid === 1 ? 'Consecutive global ID (Δid = 1) on app' : `Back-to-back ID (Δid = ${r.cDid}) on app`}</span>` : '',
    r.iDid ? `<span class="flag red" title="Same store reviewed an unrelated developer within ${r.iDid} global IDs (~${r.iDid} min)">${ic('clock')}Rapid-fire across devs (Δid = ${r.iDid})</span>` : '',
    r.edDelay >= 2 && r.origD ? `<span class="flag" title="Shopify overwrites the displayed date on edit; the review ID places original creation on ${dL(r.origD)}">Originally ${dS(r.origD)} · edited +${r.edDelay}d</span>` : r.e ? `<span class="flag">Edited</span>` : '',
    r.x ? `<span class="flag red">${ic('x')}Since deleted from Shopify</span>` : '',
    r.gone ? `<span class="flag">${ic('x')}App removed from Shopify</span>` : '',
  ].join('');
  return `<article class="rcard${r.x ? ' deleted' : ''}">
    <header class="rcard-h">
      <div class="rcard-who">${o.hideStore ? '' : `<a class="rcard-store" href="#/store/${r.s}">${esc(sN(r.s))}</a><span class="rcard-meta">${esc(s.country)}</span>${storeNetChip(r.s, { short: !!o.compact })}${s.cc ? '<span class="badge red" title="Strongest store-level evidence: unpaid-review complaint, identical 5★ copy, or Network 1 co-firing pair">strong evidence</span>' : ''}`}${o.hideApp ? '' : `<span class="rcard-app">on ${appA(r.a, 'lnk')}</span>`}</div>
      <div class="rcard-r">${starsSVG(r.r, 13)}<span>${dL(r.d)}</span></div>
    </header>
    ${r.b.trim() ? `<p class="rcard-t">${rich(r.b)}</p>` : '<p class="rcard-t empty">No text</p>'}
    <footer class="rcard-f"><span class="muted">${ic('clock')}${esc(r.u || 'Time using the app not shown')}</span>${flags}<a class="rcard-src" href="${onShopify(r.id)}" target="_blank" rel="noopener">View on Shopify ↗</a></footer>
  </article>`;
}
const statCards = items =>
  `<div class="stat-cards">${items.map(([v, l, cls = '']) => `<div class="stat-card ${cls}"><b>${v}</b><span>${l}</span></div>`).join('')}</div>`;
const noteBox = (html, cls = '') => `<div class="note ${cls}">${ic(cls.includes('warn') ? 'warn' : 'info')}<div>${html}</div></div>`;
const NOT_PROOF = 'Receiving reviews from network stores does not show that the app’s developer bought them. An agency, a reseller or a competitor could have arranged them.';
const STORE_IDENTITY_NOTE = 'Store names here are just the unverified display names shown on public Shopify review cards. Anyone can type any name — including famous brands — or post from a client store with staff access. Appearing here says nothing about any real-world company of that name.';

const pageFoot = () => `
  <footer class="site-foot">
    <div class="foot-in">
      <p>Source: public review pages on apps.shopify.com, collected through ${dL(SNAP)} (${SFR.snapshot.slice(11, 16)} UTC). Phone numbers, email addresses, and bank details found by best-effort patterns are masked. Every figure is computed from ${repoLink('data/')} and ${repoLink('results/')}; full specification on the <a class="lnk" href="#/method">Method</a> page and in ${repoLink('METHODOLOGY.md')}. Receiving reviews from network stores does not show an app’s developer bought them, and review-card store names are unverified display names—not verified real-world businesses.</p>
    </div>
  </footer>`;

// ------------------------------------------------------------------ router
const PAGES = {};
let view = { name: 'story', parts: [], anchor: '', q: new URLSearchParams() };
let redraw = null;
const cleanups = [];
function route() {
  const [h, anchor = ''] = location.hash.replace(/^#\/?/, '').split('#');
  const qi = h.indexOf('?');
  const parts = (qi < 0 ? h : h.slice(0, qi)).split('/').filter(Boolean).map(decodeURIComponent);
  view = { name: parts[0] || 'story', parts, anchor, q: new URLSearchParams(qi < 0 ? '' : h.slice(qi + 1)) };
  const navKey = { network: 'networks', ring: 'networks', rings: 'networks', app: 'apps', store: 'stores', overview: 'story' }[view.name] || view.name;
  $$('.nav a').forEach(a => a.classList.toggle('on', a.dataset.v === navKey));
  document.body.dataset.page = navKey;
  render();
}
function render() {
  hideTip();
  redraw = null;
  while (cleanups.length) cleanups.pop()();
  const fn = PAGES[view.name] || PAGES.story;
  fn(view);
  const h1 = $('h1', main);
  document.title = view.name === 'story' || !h1 ? 'Two review networks wrote 16.8% of Oct–Nov reviews on new Shopify apps' : h1.textContent + ' · Shopify review networks';
  if (view.anchor) {
    const t = document.getElementById(view.anchor);
    if (t) setTimeout(() => t.scrollIntoView(), 30);
  }
}
window.addEventListener('hashchange', () => {
  const prev = view.name;
  route();
  if (!view.anchor) window.scrollTo(0, 0);
  else if (prev === view.name) {
    const t = document.getElementById(view.anchor);
    if (t) t.scrollIntoView({ behavior: 'smooth' });
  }
});
let resizeT, lastW = innerWidth;
window.addEventListener('resize', () => {
  clearTimeout(resizeT);
  resizeT = setTimeout(() => {
    if (Math.abs(innerWidth - lastW) < 2) return; // ignore mobile URL-bar height changes
    lastW = innerWidth;
    redraw && redraw();
  }, 140);
});
document.addEventListener('click', e => {
  const jump = e.target.closest('[data-jump]');
  if (jump) {
    e.preventDefault();
    const target = document.getElementById(jump.dataset.jump);
    if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    return;
  }
  const tr = e.target.closest('[data-href]');
  if (tr && !e.target.closest('a,button,input,select,label')) location.hash = tr.dataset.href;
});

// Mobile menu
const menuBtn = document.getElementById('menuBtn');
if (menuBtn) {
  const setMenu = on => {
    document.body.classList.toggle('menu-open', on);
    menuBtn.setAttribute('aria-expanded', on ? 'true' : 'false');
  };
  menuBtn.addEventListener('click', () => setMenu(!document.body.classList.contains('menu-open')));
  window.addEventListener('hashchange', () => setMenu(false));
  document.addEventListener('click', e => {
    if (document.body.classList.contains('menu-open') && !e.target.closest('.top')) setMenu(false);
  });
}
const IS_TOUCH = window.matchMedia && matchMedia('(hover: none)').matches;


/* Interactive charts. Each draw* function renders into a container and wires its own hover/click. */
'use strict';

const C_RED = '#e5484d', C_GRAY = '#c9ccd2', C_GRAY_D = '#9ea3ad';

// ================================================================== Hero: one square per review
// The 5,732 reviews posted in Oct–Nov 2026 on apps launched in 2026, ordered by Shopify review ID.
// Red squares sit at their actual review-ID positions among all 5,732 reviews.
const HERO_REVIEWS = LIVE.filter(r => (r.d.startsWith('2026-10') || r.d.startsWith('2026-11')) && A[r.a].launched && A[r.a].launched.startsWith('2026')).sort((a, b) => a.id - b.id);

// Decode the 5,732-bit review-ID order mask from data.js into a slot -> HERO_REVIEWS index map.
function heroSlotMap(N, nRed) {
  const slotToRed = new Int32Array(N).fill(-1);
  const b64 = SFR.heroGrid && SFR.heroGrid.bits;
  if (b64) {
    const raw = atob(b64);
    let r = 0;
    for (let k = 0; k < N; k++) {
      if ((raw.charCodeAt(k >> 3) >> (k & 7)) & 1) slotToRed[k] = r++;
    }
    if (r === nRed) return slotToRed;
    slotToRed.fill(-1);
  }
  for (let r = 0; r < nRed; r++) slotToRed[r] = r;
  return slotToRed;
}

function drawDotGrid(box, o = {}) {
  const N = SUM.new_app_share.total;
  const red = HERO_REVIEWS;
  const nRed = SUM.new_app_share.network;
  const slotToRed = heroSlotMap(N, nRed);
  const W = box.clientWidth;
  const pitch = W >= 1000 ? 8.6 : W >= 640 ? 6.9 : W >= 480 ? 6.2 : 5.2;
  const size = pitch - (pitch > 7 ? 2.2 : 1.6);
  const colsMax = Math.floor(W / pitch);
  const rows = Math.ceil(N / colsMax);
  const cols = Math.ceil(N / rows);
  const H = Math.ceil(rows * pitch);
  const gridW = Math.round((cols - 1) * pitch + size);
  const nov1 = SFR.heroGrid && SFR.heroGrid.nov1;
  const novX = nov1 != null ? Math.floor(nov1 / rows) * pitch : null;
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const sharePct = p0(pct(nRed, N));
  box.innerHTML = `
    <div class="dg-labels">
      <div class="dg-l red"><b><i class="sw red"></i>${fmt(nRed)} <small>(${sharePct})</small></b><span>from the ${T.stores} network stores</span></div>
      <div class="dg-l"><b><i class="sw dg-gray"></i>${fmt(N - nRed)}</b><span>from every other store</span></div>
    </div>
    <canvas class="dg-c" width="${Math.round(W * dpr)}" height="${Math.round(H * dpr)}" style="width:${W}px;height:${H}px" aria-label="${fmt(N)} squares ordered by Shopify review ID, ${fmt(nRed)} of them red"></canvas>
    ${novX != null ? `<div class="dg-axis" style="width:${gridW}px"><span>Oct 1</span><span class="dg-ax-mid" style="left:${novX.toFixed(1)}px">Nov 1</span><span class="dg-ax-end">Nov 30</span></div>` : ''}`;
  const cv = $('canvas', box), ctx = cv.getContext('2d');
  ctx.scale(dpr, dpr);
  const xy = k => [Math.floor(k / rows) * pitch, (k % rows) * pitch];
  const rr = size > 5 ? 1.3 : 0.8;
  const isRed = k => k >= 0 && k < N && slotToRed[k] >= 0;
  const sq = (k, color) => {
    const [x, y] = xy(k);
    ctx.fillStyle = color;
    ctx.beginPath();
    if (ctx.roundRect) ctx.roundRect(x, y, size, size, rr);
    else ctx.rect(x, y, size, size);
    ctx.fill();
  };
  let hov = -1;
  const restore = k => {
    if (k < 0 || k >= N) return;
    const [x, y] = xy(k);
    ctx.clearRect(x - 1.6, y - 1.6, size + 3.2, size + 3.2);
    sq(k, isRed(k) ? C_RED : '#dcdee3');
  };
  ctx.clearRect(0, 0, W, H);
  for (let k = 0; k < N; k++) sq(k, isRed(k) ? C_RED : '#dcdee3');
  // touch: first tap shows the review, a second tap on the same square opens the app
  let tapK = -1, skipClick = false;
  cv.addEventListener('pointerup', e => {
    if (e.pointerType === 'mouse') return;
    const rc = cv.getBoundingClientRect();
    const k = Math.floor((e.clientX - rc.left) / pitch) * rows + Math.floor((e.clientY - rc.top) / pitch);
    if (k !== tapK) {
      tapK = k;
      skipClick = true;
    }
  });
  cv.addEventListener('mousemove', e => {
    const rc = cv.getBoundingClientRect();
    const cx = e.clientX - rc.left, cy = e.clientY - rc.top;
    const c = Math.floor(cx / pitch), r = Math.floor(cy / pitch);
    const k = c * rows + r;
    if (c < 0 || r < 0 || r >= rows || k >= N) {
      restore(hov);
      hov = -1;
      hideTip();
      return;
    }
    if (k !== hov) {
      restore(hov);
      hov = k;
      const [x, y] = xy(k);
      ctx.strokeStyle = '#111';
      ctx.lineWidth = 1.6;
      ctx.strokeRect(x - 0.6, y - 0.6, size + 1.2, size + 1.2);
    }
    const ri = slotToRed[k];
    if (ri >= 0 && red[ri]) {
      const rv = red[ri];
      const txt = rv.b.trim();
      showTip(e, `<div class="tt-k red">Review from a network store</div><div class="tt">${esc(sN(rv.s))} <span class="muted">· ${esc(S[rv.s].country)}</span></div>${starsSVG(rv.r, 11)} <span class="muted">${dL(rv.d)} · #${rv.id} · on</span> <b>${esc(aN(rv.a))}</b>${txt ? `<p class="tt-q">“${esc(txt.length > 170 ? txt.slice(0, 168) + '…' : txt)}”</p>` : ''}<div class="tt-f">${groupName(rv.s)} · ${IS_TOUCH ? 'tap again' : 'click'} to open the app</div>`);
      cv.style.cursor = 'pointer';
    } else {
      showTip(e, `<div class="tt-k">Review from another store</div>One of the ${fmt(N - nRed)} reviews these new apps received from stores outside the networks.`);
      cv.style.cursor = 'default';
    }
  });
  cv.addEventListener('mouseleave', () => {
    restore(hov);
    hov = -1;
    hideTip();
  });
  cv.addEventListener('click', () => {
    if (skipClick) {
      skipClick = false;
      return;
    }
    const ri = hov >= 0 && hov < N ? slotToRed[hov] : -1;
    if (ri >= 0 && red[ri]) location.hash = '#/app/' + encodeURIComponent(A[red[ri].a].h);
  });
}

// ================================================================== Network map (SVG)
function storeTip(i) {
  const s = S[i];
  const id = netOf(i);
  const partners = s.core
    ? `Linked to ${plural(LINKS.get(i).length, 'store')} (${P.min_shared_devs}+ shared developers each, rarity-weighted score ≥ ${P.core_surprise_min})`
    : `No direct link. Shares developers with ${plural(ALONG.get(i).filter(([p]) => S[p].core).length, 'core store')}`;
  return `<div class="tt-k" style="color:${netColor(id)}">${id >= 0 ? netName(id) : ''}${s.core ? '' : ' · peripheral store'}</div><div class="tt">${esc(sN(i))}</div><span class="muted">${esc(s.country)}</span><hr>${plural(s.reviews, 'review')}, ${pc(s.five, s.reviews)} five stars<br>${partners}${s.paid ? '<br><b class="red">Complained in a review that it was not paid</b>' : ''}`;
}

function drawNetMap(box, o = {}) {
  const W = o.W || box.clientWidth;
  const dark = o.theme === 'dark';
  const ids = o.network != null ? allMembersOf(o.network) : S.map(s => s.i);
  const set = new Set(ids);
  const xs = ids.map(i => S[i].x), ys = ids.map(i => S[i].y);
  const minx = Math.min(...xs), maxx = Math.max(...xs), miny = Math.min(...ys), maxy = Math.max(...ys);
  const small = o.network != null && ids.length <= 30;
  const mobile = W < 640;
  const pad = small ? 70 : mobile ? 16 : 40;
  const padY = o.network != null ? (small ? 50 : 34) : mobile ? 48 : 70;
  const spanX = Math.max(1e-6, maxx - minx), spanY = Math.max(1e-6, maxy - miny);
  const H = o.height || clamp(Math.round(((W - 2 * pad) * spanY) / spanX + 2 * padY), small ? 320 : 360, o.network != null ? 600 : W < 900 ? 620 : 760);
  const sc = Math.min((W - 2 * pad) / spanX, (H - 2 * padY) / spanY);
  const ox = (W - sc * spanX) / 2 - sc * minx, oy = (H - sc * spanY) / 2 - sc * miny;
  const px = i => ox + sc * S[i].x, py = i => oy + sc * S[i].y;
  const k = o.network != null ? (small ? 2.3 : 1.35) : mobile ? 0.75 : 1;
  const rad = i => (1.7 + Math.sqrt(S[i].reviews) * 0.6) * k;
  const edges = SFR.edges.filter(([a, b]) => set.has(a) && set.has(b));
  let s = `<svg class="netmap ${dark ? 'dark' : 'light'}" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">`;
  s += `<g class="edges">${edges
    .map(([a, b, n], j) => `<line class="e" data-j="${j}" x1="${px(a).toFixed(1)}" y1="${py(a).toFixed(1)}" x2="${px(b).toFixed(1)}" y2="${py(b).toFixed(1)}" stroke="${netColor(S[a].net)}" stroke-width="${((0.5 + 0.16 * Math.min(n - 3, 10)) * (small ? 1.8 : 1)).toFixed(2)}"/>`)
    .join('')}</g>`;
  if (small) s += edges.map(([a, b, n], j) => `<text class="el" data-j="${j}" x="${((px(a) + px(b)) / 2).toFixed(1)}" y="${((py(a) + py(b)) / 2 + 3.5).toFixed(1)}" text-anchor="middle">${n}</text>`).join('');
  s += `<g class="tmp"></g>`;
  const order = ids.slice().sort((p, q) => S[p].core - S[q].core || S[p].paid - S[q].paid);
  s += `<g class="nodes">${order
    .map(i => {
      const r = S[i].paid ? Math.max(rad(i) + 1.6, 5.4) : rad(i);
      const c = netColor(netOf(i));
      return S[i].core
        ? `<circle class="n c${S[i].paid ? ' p' : ''}" data-i="${i}" data-r="${netOf(i)}" cx="${px(i).toFixed(1)}" cy="${py(i).toFixed(1)}" r="${r.toFixed(2)}" fill="${c}"/>`
        : `<circle class="n s" data-i="${i}" data-r="${netOf(i)}" cx="${px(i).toFixed(1)}" cy="${py(i).toFixed(1)}" r="${Math.max(2.2, r - 0.6).toFixed(2)}" stroke="${c}"/>`;
    })
    .join('')}</g>`;
  if (small) s += ids.map(i => `<text class="nl" data-i="${i}" x="${px(i).toFixed(1)}" y="${(py(i) - rad(i) - 7).toFixed(1)}" text-anchor="middle">${esc(sN(i).length > 22 ? sN(i).slice(0, 21) + '…' : sN(i))}</text>`).join('');
  if (o.network == null && o.labels !== false && !mobile) {
    const cx0 = W / 2, cy0 = H / 2;
    for (const id of NET_IDS) {
      const m = membersOf(id);
      const allM = allMembersOf(id);
      const cx = sum(m.map(px)) / m.length, cy = sum(m.map(py)) / m.length;
      const r = Math.max(...allM.map(i => Math.hypot(px(i) - cx, py(i) - cy) + rad(i)));
      const countries = new Set(allM.map(i => S[i].country)).size;
      if (id === 0) {
        const bx0 = Math.min(...allM.map(i => px(i) - rad(i))), bx1 = Math.max(...allM.map(i => px(i) + rad(i)));
        const by0 = Math.min(...allM.map(i => py(i) - rad(i)));
        const lx = clamp((bx0 + bx1) / 2, 85, W - 85);
        const ly = Math.max(20, by0 - 24);
        s += `<g class="rl" data-r="${id}"><text class="t" x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" text-anchor="middle" fill="${netColor(id)}">${netName(id)}</text><text x="${lx.toFixed(1)}" y="${(ly + 15).toFixed(1)}" text-anchor="middle">${allM.length} stores · ${countries} countries</text></g>`;
      } else {
            const bx0 = Math.min(...allM.map(i => px(i) - rad(i))), bx1 = Math.max(...allM.map(i => px(i) + rad(i)));
        const by0 = Math.min(...allM.map(i => py(i) - rad(i))), by1 = Math.max(...allM.map(i => py(i) + rad(i)));
        const lx = clamp((bx0 + bx1) / 2, 60, W - 60);
        const ly = Math.max(24, by0 - 26);
        s += `<g class="rl" data-r="${id}"><text class="t" x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" text-anchor="middle" fill="${netColor(id)}">${netName(id)}</text><text x="${lx.toFixed(1)}" y="${(ly + 15).toFixed(1)}" text-anchor="middle">${allM.length} stores · ${countries} ${countries === 1 ? 'country' : 'countries'}</text></g>`;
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
      tmp.innerHTML = ps.map(([p]) => `<line x1="${px(i)}" y1="${py(i)}" x2="${px(p)}" y2="${py(p)}" stroke="${netColor(netOf(i))}"/>`).join('');
      ps.forEach(([p]) => on.add(p));
    }
    on.forEach(j => {
      nodeEl.get(j)?.classList.add('on');
      nlabel.get(j)?.classList.add('on');
    });
  };
  const focusNet = id => {
    svg.classList.add('hl-net');
    $$('.n', svg).forEach(el => el.classList.toggle('on', +el.dataset.r === id));
    edgeEl.forEach((el, j) => el.classList.toggle('on', S[edges[j][0]].net === id));
    $$('.rl', svg).forEach(el => el.classList.toggle('on', +el.dataset.r === id));
  };
  const unfocus = () => {
    svg.classList.remove('hl', 'hl-net');
    $$('.on', svg).forEach(el => el.classList.remove('on'));
    tmp.innerHTML = '';
  };
  box._focusNet = id => (id == null ? unfocus() : focusNet(id));
  svg.addEventListener('mouseover', e => {
    const n = e.target.closest('.n');
    if (n) {
      focus(+n.dataset.i);
      showTip(e, storeTip(+n.dataset.i));
      return;
    }
    const rl = e.target.closest('.rl');
    if (rl) {
      focusNet(+rl.dataset.r);
      const st = groupStats(+rl.dataset.r, true);
      showTip(e, `<div class="tt-k" style="color:${netColor(+rl.dataset.r)}">${netName(+rl.dataset.r)}</div><div class="tt">${esc(netTitle(+rl.dataset.r))}</div>${plural(st.n, 'store')} · ${fmt(st.reviews)} reviews · ${plural(st.apps, 'app')}<div class="tt-f">Click to open this network</div>`);
    }
  });
  svg.addEventListener('mousemove', e => (e.target.closest('.n') || e.target.closest('.rl')) && placeTip(e));
  svg.addEventListener('mouseout', e => {
    if (e.target.closest('.n') || e.target.closest('.rl')) {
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

// Small static thumbnail of the whole map (for the "real App Store" tile)
function miniNetSVG(W, H, o = {}) {
  const xs = S.map(s => s.x), ys = S.map(s => s.y);
  const minx = Math.min(...xs), maxx = Math.max(...xs), miny = Math.min(...ys), maxy = Math.max(...ys);
  const pad = o.pad ?? 10;
  const sc = Math.min((W - 2 * pad) / (maxx - minx), (H - 2 * pad) / (maxy - miny));
  const ox = (W - sc * (maxx - minx)) / 2 - sc * minx, oy = (H - sc * (maxy - miny)) / 2 - sc * miny;
  const px = i => (ox + sc * S[i].x).toFixed(1), py = i => (oy + sc * S[i].y).toFixed(1);
  const k = o.k || 0.5;
  let s = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="100%" class="mini-net" aria-hidden="true">`;
  s += SFR.edges.map(([a, b]) => `<line x1="${px(a)}" y1="${py(a)}" x2="${px(b)}" y2="${py(b)}" stroke="${netColor(S[a].net)}" stroke-opacity=".22" stroke-width=".5"/>`).join('');
  s += S.map(st => `<circle cx="${px(st.i)}" cy="${py(st.i)}" r="${((1.4 + Math.sqrt(st.reviews) * 0.5) * k).toFixed(2)}" fill="${st.core ? netColor(st.net) : 'none'}" stroke="${st.core ? 'none' : netColor(st.syncedNet)}" stroke-width=".6"/>`).join('');
  return s + '</svg>';
}

// ================================================================== 400 shuffled App Stores
function drawShuffles(box) {
  const N = SFR.nulls;
  const blocks = [
    ['shuffled', 'Shuffled across the whole App Store'],
    ['shuffled_same_kind', 'Shuffled within each app category'],
    ['shuffled_same_country', 'Shuffled within each country'],
    ['shuffled_same_country_cat', 'Within each country and category'],
  ];
  const hitSVG = '<svg viewBox="0 0 20 20"><g stroke="#e5484d" stroke-width="1.1" opacity=".75"><line x1="6" y1="7" x2="13" y2="5.5"/><line x1="6" y1="7" x2="8" y2="14"/><line x1="13" y1="5.5" x2="14.5" y2="12.5"/><line x1="8" y1="14" x2="14.5" y2="12.5"/><line x1="6" y1="7" x2="14.5" y2="12.5"/></g><g fill="#e5484d"><circle cx="6" cy="7" r="2"/><circle cx="13" cy="5.5" r="2"/><circle cx="8" cy="14" r="2"/><circle cx="14.5" cy="12.5" r="2"/><circle cx="10.5" cy="9.6" r="1.7"/></g></svg>';
  box.innerHTML = `
    <div class="shuf">
      <div class="shuf-real">
        <div class="shuf-bh"><b>Real reviews (Stage 1)</b><span><em>${SUM.all_groups.stage1_groups} groups, ${fmt(SUM.all_groups.stage1_core_stores)} core (${T.networks} validated)</em></span></div>
        <div class="shuf-real-map">${miniNetSVG(300, 300, { k: 0.55 })}</div>
        <div class="shuf-real-n">${fmt(N.real.pairs)} links between stores</div>
      </div>
      <div class="shuf-grid">${blocks
        .map(([k, label]) => {
          const b = N[k];
          const hits = b.groups_runs_with_any;
          const tiles = Array.from({ length: b.runs }, (_, j) => (j >= b.runs - hits ? `<i class="hit" data-b="${k}" data-h="1">${hitSVG}</i>` : `<i data-b="${k}"></i>`)).join('');
          return `<div class="shuf-b">
            <div class="shuf-bh"><b>${label}</b><span>${b.runs} copies · ${hits ? `<em>${hits === 1 ? 'one' : numWord(hits)} with a network of ${b.group_stores_max} stores</em>` : 'no network in any'}</span></div>
            <div class="shuf-tiles">${tiles}</div>
          </div>`;
        })
        .join('')}</div>
    </div>`;
  bindTips(box, '.shuf-tiles i', el => {
    const b = N[el.dataset.b];
    const label = blocks.find(x => x[0] === el.dataset.b)[1].toLowerCase().replace('within each country and category', 'shuffled within each country and app category');
    return el.dataset.h
      ? `<div class="tt-k red">A shuffled copy (${esc(label)})</div><div class="tt">Found one network of ${b.group_stores_max} stores</div>The largest network chance produced in any of the ${NULL_RUNS} copies. The real data: ${T.networks} networks, ${fmt(T.core_stores)} stores.`
      : `<div class="tt-k">A shuffled copy (${esc(label)})</div><div class="tt">No network found</div>Across these ${b.runs} copies the detector linked ${b.mean.toFixed(1)} pairs of stores on average (at most ${b.max}). Real data: ${fmt(N.real.pairs)}.`;
  });
}

// ================================================================== Robustness: 14 alternative settings
const PLAIN_SETTINGS = {
  baseline: `Published baseline (${T.networks} validated networks; excl. ${EXCL_NET_GROUPS.length} unvalidated clusters)`,
  stage1_all7: `Stage 1 only: all ${SUM.all_groups.stage1_groups} groups before Stage-2 validation`,
  no_merge: 'Don’t merge groups that target the same developers (Stage 1)',
  core_only: 'Leave out peripheral stores (Stage 1)',
  core_70: 'Looser core score: S ≥ 7.0 (Stage 1)',
  core_80: 'Stricter core score: S ≥ 8.0 (Stage 1)',
  core_90: 'Strictest core score: S ≥ 9.0 (Stage 1)',
  devs_4: 'Require 4 shared developers instead of 3 (Stage 1)',
  strict_core_4_80: '4 shared developers and S ≥ 8.0, no peripheral stores (Stage 1)',
  follow_55: 'Looser peripheral score: S ≥ 5.5 (Stage 1)',
  follow_65: 'Stricter peripheral score: S ≥ 6.5 (Stage 1)',
  follow_3devs: 'Peripheral stores need 3 target developers, not 2 (Stage 1)',
  group_min_8: 'Groups need 8 linked stores instead of 5 (Stage 1)',
  since_2026: 'Use 2026 reviews only (Stage 1)',
  all_years: 'Use every review since 2012 (Stage 1)',
  with_removed: 'Include reviews later deleted (Stage 1)',
  legacy_7day: 'Version 1: co-timing rule (retired; uses dates)',
  bicm_union_legacy: 'Union of validated Tier 1 and version 1 (uses dates; not published)',
};
function drawRobust(box) {
  const rb = robustness();
  const rows = [SFR.sensitivity.find(v => v.scenario === 'baseline'), ...rb.rows.slice().sort((a, b) => +b.total_stores - +a.total_stores)];
  const max = Math.max(...rows.map(v => +v.total_stores));
  box.innerHTML = `<div class="rob">${rows
    .map(
      v => `<div class="rob-r${v.scenario === 'baseline' ? ' base' : ''}" data-s="${v.scenario}">
        <span class="rob-l">${esc(PLAIN_SETTINGS[v.scenario] || v.description)}</span>
        <span class="rob-b"><i style="width:${((100 * +v.total_stores) / max).toFixed(1)}%"></i></span>
        <span class="rob-v"><b>${fmt(+v.total_stores)}</b> stores · ${v.core_networks} networks</span>
      </div>`
    )
    .join('')}</div>`;
  bindTips(box, '.rob-r', el => {
    const v = SFR.sensitivity.find(x => x.scenario === el.dataset.s);
    return `<div class="tt">${esc(PLAIN_SETTINGS[v.scenario] || v.description)}</div>${v.core_networks} networks · ${fmt(+v.total_stores)} stores · ${fmt(+v.reviews)} reviews<br>${(+v.pct_five_star).toFixed(1)}% five stars<br>New apps (10+ reviews) at 30%+: ${v.new_2026_leaning} of ${v.new_2026_apps}`;
  });
}

// ================================================================== Gap between a store's reviews (median)
function drawGaps(box) {
  const TM = SUM.timing;
  const a = TM.intra_tier1.median_days, b = TM.intra_others.median_days;
  const W = box.clientWidth, mobile = W < 560;
  const L = mobile ? 6 : 190, Rm = mobile ? 14 : 20, H = mobile ? 250 : 190;
  const span = Math.ceil((b * 2 + 12) / 10) * 10;
  const X = d => L + ((W - L - Rm) * d) / span;
  const y1 = mobile ? 78 : 58, y2 = mobile ? 192 : 132;
  const dotR = mobile ? 4.2 : 6.5;
  let s = `<svg class="gaps" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">`;
  for (let d = 0; d <= span; d += 30) s += `<line class="grid" x1="${X(d)}" x2="${X(d)}" y1="${y1 - 26}" y2="${y2 + 16}"/><text class="lab" x="${X(d)}" y="${H - 6}" text-anchor="${d === 0 ? 'start' : d + 30 > span ? 'end' : 'middle'}">${d === 0 ? 'Day 0' : 'Day ' + d}</text>`;
  const lane = (y, gap, n, cls, title, sub) => {
    let g = `<line class="lane" x1="${L}" x2="${W - Rm}" y1="${y}" y2="${y}"/>`;
    g += mobile ? `<text class="nm" x="0" y="${y - 54}">${title}</text><text class="sub" x="0" y="${y - 39}">${sub}</text>` : `<text class="nm" x="0" y="${y - 3}">${title}</text><text class="sub" x="0" y="${y + 14}">${sub}</text>`;
    for (let k = 0; k < n; k++) {
      const d = k * gap;
      if (d > span) break;
      if (k > 0 && gap >= 10) g += `<path class="br ${cls}" d="M${X(d - gap) + 7},${y - 12} Q${(X(d - gap) + X(d)) / 2},${y - 26} ${X(d) - 7},${y - 12}"/><text class="gl ${cls}" x="${(X(d - gap) + X(d)) / 2}" y="${y - 24}" text-anchor="middle">${gap} days</text>`;
      g += `<circle class="dot ${cls}" cx="${X(d)}" cy="${y}" r="${dotR}"/>`;
    }
    if (gap < 10) g += `<text class="gl ${cls}" x="${X((n - 1) * gap) + 14}" y="${y + 4}">${gap} days apart</text>`;
    return g;
  };
  s += lane(y1, a, 5, 'red', 'A typical network store', 'Median gap between developers');
  s += lane(y2, b, 3, 'gray', 'A typical other store', 'Median gap between developers');
  s += `</svg>`;
  box.innerHTML = s;
}

// ================================================================== How long stores used the app before reviewing it
function installChart() {
  const I = SFR.install;
  const rs = sum(I.net), os = sum(I.others);
  const pr = I.net.map(v => (100 * v) / rs), po = I.others.map(v => (100 * v) / os);
  const max = Math.max(...pr, ...po);
  return `<div class="cols-chart" role="img" aria-label="Share of reviews by time using the app">${I.labels
    .map(
      (l, k) => `<div class="cc-col${k === 2 ? ' hot' : ''}">
        <div class="cc-bars">
          <span class="cc-b red" style="height:${((100 * pr[k]) / max).toFixed(1)}%"><em>${pr[k] >= 10 ? p0(pr[k]) : p1(pr[k])}</em></span>
          <span class="cc-b gray" style="height:${((100 * po[k]) / max).toFixed(1)}%"><em>${po[k] >= 10 ? p0(po[k]) : p1(po[k])}</em></span>
        </div>
        <div class="cc-l">${l}</div>
      </div>`
    )
    .join('')}</div>`;
}

// ================================================================== Three stores in lockstep
function drawTrio(box, o = {}) {
  const W = o.W || box.clientWidth;
  const keys = SFR.trioKeys;
  const mobile = W < 640;
  const L = mobile ? 0 : Math.min(200, W * 0.2), Rm = 8, top = mobile ? 84 : 58, gap = mobile ? 80 : 80, H = top + gap * 2 + 40;
  const d0 = dayOf('2026-07-24'), d1 = dayOf('2026-12-06');
  const X = d => L + ((W - L - Rm) * (d - d0)) / (d1 - d0);
  const Y = k => top + k * gap;
  let s = `<svg class="trio" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">`;
  for (const m of ['2026-08-01', '2026-09-01', '2026-10-01', '2026-11-01', '2026-12-01']) {
    const x = X(dayOf(m));
    s += `<line class="grid" x1="${x}" x2="${x}" y1="${top - 26}" y2="${Y(2) + 14}"/><text class="lab" x="${x + 5}" y="${H - 6}">${mobile ? MON[+m.slice(5, 7) - 1] : MONL[+m.slice(5, 7) - 1]}</text>`;
  }
  let names = '';
  keys.forEach((si, k) => {
    s += `<line class="lane" x1="${L}" x2="${W - Rm}" y1="${Y(k)}" y2="${Y(k)}"/>`;
    if (mobile) names += `<text class="nm halo" x="0" y="${Y(k) - 12}">${esc(sN(si))} <tspan class="sub">· ${S[si].reviews} reviews</tspan></text>`;
    else s += `<text class="nm" x="0" y="${Y(k) - 3}">${esc(sN(si))}</text><text class="sub" x="0" y="${Y(k) + 14}">${esc(shortC(S[si].country))} · ${S[si].reviews} reviews, all 5★</text>`;
  });
  const rank = t => (t.same ? 2 : t.w7 ? 1 : 0);
  const order = SFR.trio.map((t, i) => i).sort((p, q) => rank(SFR.trio[p]) - rank(SFR.trio[q]));
  for (const ti of order) {
    const t = SFR.trio[ti];
    if (!t.all3) continue;
    const pts = t.cells.map((c, k) => `${X(dayOf(c[0])).toFixed(1)},${Y(k)}`).join(' ');
    s += `<polyline class="c ${t.same ? 'same' : t.w7 ? 'w7' : 'far'}" data-t="${ti}" points="${pts}"/>`;
  }
  for (const ti of order) {
    const t = SFR.trio[ti];
    t.cells.forEach((c, k) => {
      if (c) s += `<circle class="d${t.all3 && t.w7 ? ' w7' : ''}" data-t="${ti}" cx="${X(dayOf(c[0])).toFixed(1)}" cy="${Y(k)}" r="${t.all3 && t.w7 ? 4.4 : 3.2}"/>`;
    });
  }
  const sx = SFR.trio.filter(t => t.same).map(t => X(dayOf(t.cells[0][0])));
  if (sx.length) {
    const x0 = Math.min(...sx) - 6, x1 = Math.max(...sx) + 6, y = top - 22;
    const label = mobile ? `${sx.length} apps: same date & install age (2 unedited, 1 sync edit)` : `${sx.length} apps: same displayed date & install age (2 unedited, 1 sync edit)`;
    const yy = mobile ? y - 30 : y;
    s += `<path class="bk" d="M${x0},${y + 6}V${y}H${x1}V${y + 6}"/><text class="ann" x="${mobile ? W - 4 : x1}" y="${yy - 8}" text-anchor="end">${label}</text>`;
  }
  s += names + `</svg>`;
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
    const rows = t.cells.map((c, k) => (c ? `<b>${esc(sN(keys[k]))}</b>: ${dL(c[0])} · ${esc(c[1])}` : `<span class="muted">${esc(sN(keys[k]))}: didn’t review it</span>`)).join('<br>');
    showTip(e, `<div class="tt">${t.a >= 0 ? esc(aN(t.a)) : esc(t.name)}</div><span class="muted">${esc(dN(t.dev))}</span><hr>${rows}${t.a >= 0 ? '<div class="tt-f">Click to open the app</div>' : ''}`);
  });
  svg.addEventListener('mousemove', e => e.target.closest('[data-t]') && placeTip(e));
  svg.addEventListener('mouseout', e => e.target.closest('[data-t]') && clear());
  svg.addEventListener('click', e => {
    const el = e.target.closest('[data-t]');
    if (el && SFR.trio[+el.dataset.t].a >= 0) location.hash = '#/app/' + encodeURIComponent(A[SFR.trio[+el.dataset.t].a].h);
  });
}

// ================================================================== Stacked-dot timeline (one dot per review)
function dotTimeline(box, items, o) {
  const W = o.W || box.clientWidth;
  const maxH = o.maxH || 200;
  const top = o.top ?? 36, bot = 26;
  const span = Math.max(1, o.d1 - o.d0 + 1);
  let D, bins, bw, maxS;
  for (D = 10; D >= 3; D--) {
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
      if (x >= 0 && x <= W - 20 && x - lastX > 36) {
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
  const r = Math.max(1.3, D / 2 - (D >= 6 ? 0.8 : 0.4));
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
      const xa = clamp(xOf(n.span[0]), 0, W), xb = clamp(xOf(n.span[1]), 0, W), yb = base - 3 * D - 16;
      s += `<path class="lead" d="M${xa},${yb + 5}V${yb}H${xb}V${yb + 5}"/><text class="ann" x="${(xa + xb) / 2}" y="${yb - 8}" text-anchor="middle">${n.html}</text>`;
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
  if (o.tip) bindTips(svg, 'circle[data-k]', c => o.tip(+c.dataset.k), o.click ? c => o.click(+c.dataset.k) : null);
  return true;
}

function drawAppTimeline(box, ai, o = {}) {
  const a = A[ai];
  const pts = a.series.v;
  if (!pts.length) {
    box.innerHTML = '<p class="muted">None of this app’s reviews are still live on Shopify.</p>';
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
        html: `<tspan font-weight="700">${(o.W || box.clientWidth) < 600 ? mS(peak[0] + '-01') : mL(peak[0] + '-01')}:</tspan> ${plural(peak[1].length, 'review')}${g ? `, <tspan class="r" font-weight="700">${g} from network stores</tspan>` : ''}`,
      });
    }
    if (o.note) {
      const cut = dayOf('2026-01-01');
      const before = pts.filter(p => p[0] < cut);
      const ones = before.filter(p => p[1] === 1).length;
      if (before.length) {
        const spanStart = a.launched ? dayOf(a.launched) : before[0][0];
        notes.push({ span: [spanStart, cut - 1], html: `${mS(isoOf(spanStart))} to Dec 2025: ${plural(before.length, 'review')}${ones ? ` (${ones} were 1 star)` : ''}` });
      }
    }
    const ok = dotTimeline(box, items, {
      W: o.W, d0, d1: SNAP_DAY + 3, maxH: o.maxH || 230, notes,
      tip: k => {
        const p = pts[k];
        const who = p[2]
          ? (netByDay.get(p[0]) || []).map(r => `${esc(sN(r.s))} <span class="muted">(${groupName(r.s)})</span>`).join('<br>')
          : `<span class="muted">Not a network store</span>`;
        return `<div class="tt">${dL(isoOf(p[0]))}</div>${starsSVG(p[1], 11)}<hr>${who}`;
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
  const W = box.clientWidth, H = 230, top = 22, bot = 26, base = H - bot;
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
  s += `<line class="ax" x1="0" x2="${W}" y1="${base + 0.5}" y2="${base + 0.5}"/><text class="lab" x="0" y="${top - 8}">${fmt(max)} reviews in its busiest month</text></svg>`;
  box.innerHTML = s;
  bindTips(box.firstElementChild, '[data-k]', el => {
    const [k, t, g] = months[+el.dataset.k];
    return `<div class="tt">${mL(k + '-01')}</div>${plural(t, 'review')}<br><b class="red">${g} from network stores</b>`;
  });
}

// ================================================================== New apps by launch year
function drawCohorts(box, o = {}) {
  const rows = SFR.cohorts.filter(c => c.basis === 'reviews_in_2026').sort((a, b) => a.year - b.year);
  const W = o.W || box.clientWidth, H = 290, top = 34, bot = 56, left = 38, base = H - bot;
  const vals = rows.map(c => pct(c.lean, c.apps));
  const ymax = Math.max(25, Math.ceil(Math.max(...vals) / 10) * 10);
  const slot = (W - left) / rows.length, bw = Math.min(84, slot * 0.6);
  const Y = v => base - ((base - top) * v) / ymax;
  let s = `<svg class="bars-v" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">`;
  for (let v = 0; v <= ymax; v += 10) {
    s += `<line class="${v === 0 ? 'ax' : 'grid'}" x1="${left}" x2="${W}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}"/>`;
    s += `<text class="lab" x="${left - 8}" y="${(Y(v) + 4).toFixed(1)}" text-anchor="end">${v}%</text>`;
  }
  rows.forEach((c, k) => {
    const v = vals[k], cx = left + k * slot + slot / 2, hot = c.year === 2026;
    s += `<rect class="bar${hot ? ' hot' : ' gray'}" data-k="${k}" x="${(cx - bw / 2).toFixed(1)}" y="${Y(v).toFixed(1)}" width="${bw.toFixed(1)}" height="${(base - Y(v)).toFixed(1)}" rx="3"/>`;
    s += `<text class="val${hot ? ' red' : ''}" x="${cx.toFixed(1)}" y="${(Y(v) - 9).toFixed(1)}" text-anchor="middle">${v.toFixed(1)}%</text>`;
    s += `<text class="yr${hot ? ' red' : ''}" x="${cx.toFixed(1)}" y="${base + 21}" text-anchor="middle">${c.year}</text>`;
    if (slot >= 64) s += `<text class="sub" x="${cx.toFixed(1)}" y="${base + 38}" text-anchor="middle">${c.lean} of ${c.apps}</text>`;
  });
  s += `</svg>`;
  box.innerHTML = s;
  bindTips(box.firstElementChild, '[data-k]', el => {
    const c = rows[+el.dataset.k];
    return `<div class="tt">Apps launched in ${c.year}</div>${c.apps} had 10+ reviews in 2026.<br><b class="red">${c.lean}</b> got at least 30% of those from network stores; ${c.major} got half or more.`;
  });
}

const waffle = (n, major, lean, cols) =>
  `<div class="waffle" style="grid-template-columns:repeat(${cols},1fr)">${Array.from({ length: n }, (_, k) => `<i${k < major ? ' class="m"' : k < lean ? ' class="l"' : ''}></i>`).join('')}</div>`;

// ================================================================== Monthly output
function drawMonthly(box, o = {}) {
  const partial = SUM.corpus.last.slice(0, 7);
  const m = o.fullOnly ? SFR.monthly.filter(x => x.m < partial) : SFR.monthly;
  const W = o.W || box.clientWidth, H = o.H || 320, top = 54, bot = 32, left = 44, right = 8;
  const base = H - bot;
  const max = Math.max(...m.map(x => x.n));
  const step = max > 600 ? 250 : max > 200 ? 100 : 50;
  const ymax = Math.ceil(max / step) * step;
  const slot = (W - left - right) / m.length, bw = Math.max(3, slot * 0.7);
  const Y = v => base - ((base - top) * v) / ymax;
  const janIdx = m.findIndex(x => x.m === '2026-01');
  const lastIdx = m.length - 1;
  let s = `<svg class="bars-v" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">`;
  for (let v = 0; v <= ymax; v += step) {
    s += `<line class="${v === 0 ? 'ax' : 'grid'}" x1="${left}" x2="${W - right}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}"/>`;
    s += `<text class="lab" x="${left - 8}" y="${(Y(v) + 4).toFixed(1)}" text-anchor="end">${fmt(v)}</text>`;
  }
  m.forEach((x, k) => {
    const bx = left + k * slot + (slot - bw) / 2;
    const cx = bx + bw / 2;
    const cls = x.m === partial ? 'bar part' : x.m >= '2026-09' ? 'bar hot' : x.m >= '2026-01' ? 'bar warm' : 'bar cool';
    s += `<rect class="${cls}" data-k="${k}" x="${bx.toFixed(1)}" y="${Y(x.n).toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(2, base - Y(x.n)).toFixed(1)}" rx="2"/>`;
    if (k === janIdx || (k === lastIdx - 1 && slot >= 26)) s += `<text class="val" x="${cx.toFixed(1)}" y="${(Y(x.n) - 8).toFixed(1)}" text-anchor="middle">${fmt(x.n)}</text>`;
    else if (k === lastIdx) s += `<text class="val red" x="${cx.toFixed(1)}" y="${(Y(x.n) - 8).toFixed(1)}" text-anchor="middle">${fmt(x.n)}</text>`;
    if (x.m.endsWith('-01') || x.m.endsWith('-07') || k === lastIdx) {
      const lbl = x.m.endsWith('-01') ? `Jan ${x.m.slice(0, 4)}` : MON[+x.m.slice(5, 7) - 1];
      s += `<text class="lab${k === lastIdx ? ' hot' : ''}" x="${cx.toFixed(1)}" y="${base + 20}" text-anchor="middle">${lbl}</text>`;
    }
  });
  const julIdx = m.findIndex(x => x.m === '2026-07');
  if (julIdx >= 0 && W > 360) {
    const xj = (left + julIdx * slot + slot * 0.16).toFixed(1);
    s += `<line x1="${xj}" x2="${xj}" y1="${top + 8}" y2="${base}" stroke="#111" stroke-width="1.2" stroke-dasharray="3 3" opacity="0.65"/>`;
    s += `<text class="lab" x="${(+xj - 6).toFixed(1)}" y="${top + 20}" text-anchor="end" style="fill:#111;font-weight:650">Jul 6 update</text>`;
  }
  s += `</svg>`;
  box.innerHTML = s;
  bindTips(
    box.firstElementChild,
    '[data-k]',
    el => {
      const x = m[+el.dataset.k];
      return `<div class="tt">${mL(x.m + '-01')}${x.m === partial ? ` (up to ${dS(SUM.corpus.last)})` : ''}</div><b class="red">${plural(x.n, 'review')}</b><br>from ${plural(x.stores, 'store')}, on ${plural(x.apps, 'app')}<div class="tt-f">Click to read them</div>`;
    },
    el => (location.hash = '#/reviews?month=' + m[+el.dataset.k].m)
  );
}

// ================================================================== Sparkline
const spark = (months, color = C_RED, o = {}) => {
  const max = Math.max(1, ...months);
  const w = o.w || 4, g = 1, h = o.h || 24;
  return `<svg class="spark" width="${months.length * (w + g)}" height="${h}" aria-hidden="true">${months
    .map((v, k) => (v ? `<rect x="${k * (w + g)}" y="${h - Math.max(1.5, (h * v) / max)}" width="${w}" height="${Math.max(1.5, (h * v) / max)}" fill="${color}" rx="0.6"/>` : `<rect x="${k * (w + g)}" y="${h - 1}" width="${w}" height="1" class="spark-0"/>`))
    .join('')}</svg>`;
};

// ================================================================== Who reviewed what (network page)
function drawMatrix(box, st, capEl) {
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
  const labelW = many ? 0 : Math.min(190, W * 0.24);
  let minStores = 2, cols;
  for (;;) {
    cols = [...byA.entries()].filter(([, l]) => new Set(l.map(r => r.s)).size >= minStores);
    if (cols.length * 4 <= W - labelW || minStores >= 8) break;
    minStores++;
  }
  cols.sort((p, q) => Math.min(...p[1].map(r => r.day)) - Math.min(...q[1].map(r => r.day)));
  const rows = st.idx.filter(i => sFirst.has(i)).sort((p, q) => sFirst.get(p) - sFirst.get(q) || p - q);
  const cw = clamp(Math.floor((W - labelW) / Math.max(1, cols.length)), 3, 36);
  const rh = many ? clamp(Math.floor(640 / rows.length), 3, 8) : 24;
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
  let s = `<svg class="mx-svg" width="${Math.max(W, left + cols.length * cw)}" height="${H}">`;
  s += `<rect class="col-hl" x="-100" y="${top}" width="${cw}" height="${rows.length * rh}"/>`;
  if (!many) rows.forEach((i, y) => (s += `<rect class="cell-bg" x="${left}" y="${top + y * rh + 1}" width="${cols.length * cw}" height="${rh - 2}" opacity="${y % 2 ? 0 : 1}"/>`));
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
  if (capEl) capEl.innerHTML = `Each row is a store in this network, each column an app, in the order the apps were first reviewed. A mark means the store reviewed the app; a <b class="red">red</b> mark means another store in this network reviewed it within 7 days. Hover for details, click to open the app.${skipped ? ` Showing the ${cols.length} apps reviewed by at least ${minStores} stores in this network (${skipped} more were reviewed by fewer).` : ''}`;
  const hl = $('.col-hl', svg);
  svg.addEventListener('mouseover', e => {
    const el = e.target.closest('[data-c]');
    if (!el) return;
    const [i, a] = el.dataset.c.split(':').map(Number);
    const [r, near] = cell.get(i + ':' + a);
    const x = cols.findIndex(c => c[0] === a);
    hl.setAttribute('x', left + x * cw);
    const others = cols[x][1].filter(o => o.s !== i).sort((p, q) => p.day - q.day);
    showTip(e, `<div class="tt">${esc(aN(a))}</div>${esc(sN(i))}: ${dL(r.d)}, ${esc(r.u || 'time using the app not shown')}${near ? '<br><b class="red">within 7 days of another store in this network</b>' : ''}<hr>${plural(others.length, 'other store')} in this network reviewed it${others.length ? ': ' + others.slice(0, 6).map(o => `${esc(sN(o.s))} (${dS(o.d)})`).join(', ') + (others.length > 6 ? ' …' : '') : ''}`);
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

// ================================================================== Store activity strip (store page)
function drawStoreStrip(box, live) {
  const items = live.map((r, k) => ({ day: r.day, cls: r.tog ? 'g' : 'o', order: 0, k }));
  if (!items.length) {
    box.innerHTML = '<p class="muted">No live reviews.</p>';
    return;
  }
  const d0 = Math.min(...items.map(x => x.day)) - 14;
  dotTimeline(box, items, {
    d0, d1: SNAP_DAY + 2, maxH: 150, top: 12, minH: 40,
    tip: k => {
      const r = live[k];
      return `<div class="tt">${esc(aN(r.a))}</div>${dL(r.d)} · ${starsSVG(r.r, 11)}<br><span class="muted">${esc(r.u || '')}</span>${r.tog ? `<br><b class="red">another network store reviewed it within 7 days</b>` : ''}<div class="tt-f">Click to open the app</div>`;
    },
    click: k => (location.hash = '#/app/' + encodeURIComponent(A[live[k].a].h)),
  });
}

// ================================================================== Review-ID Clock (24h ET posting curve)
function drawClockChart(box) {
  const idf = SUM.id_forensics;
  if (!box || !idf) return;
  const baseUS = idf.timezone_baseline_countries['United States'];
  const basePK = idf.timezone_baseline_countries['Pakistan'];
  const baseCN = idf.timezone_baseline_countries['China'];
  const n1 = idf.timezone_us_by_network[0];
  const n2 = idf.timezone_us_by_network[1];
  const fracLabels = ['0–1/6', '1/6–2/6', '2/6–3/6', '3/6–4/6', '4/6–5/6', '5/6–1'];
  const approxEt = ['early night', 'late night', 'morning', 'midday', 'afternoon', 'evening'];
  const series = [
    { key: 'us', name: 'Ordinary US stores', sub: `${fmt(baseUS.n)} reviews`, color: '#7a7f8a', dash: '5 4', w: 2.2, vals: baseUS.bins_sixth_day },
    { key: 'cn', name: 'Real China stores (ref.)', sub: `${fmt(baseCN.n)} reviews`, color: '#b4bac6', dash: '2 3', w: 1.8, vals: baseCN.bins_sixth_day },
    { key: 'n1', name: 'Network 1 “US” stores', sub: `${fmt(n1.us_reviews)} reviews`, color: netColor(0), dash: '', w: 2.6, vals: n1.bins_sixth_day },
    { key: 'n2', name: 'Network 2 “US” stores', sub: `${fmt(n2.us_reviews)} reviews`, color: netColor(1), dash: '', w: 2.8, vals: n2.bins_sixth_day },
  ];
  const W = box.clientWidth;
  const mobile = W < 540;
  const padL = 40, padR = 16, padT = 26, padB = 46;
  const H = mobile ? 250 : 275;
  const cw = W - padL - padR, ch = H - padT - padB;
  const maxY = Math.ceil(Math.max(...series.flatMap(s => s.vals), 50) / 10) * 10;
  const xOf = k => padL + ((k + 0.5) / 6) * cw;
  const yOf = v => padT + ch * (1 - v / maxY);

  let s = `<svg class="clock-svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Share of United States reviews across sixths of each day’s global review IDs">`;
  // Shaded zones: first third of daily IDs (early-third window) and 3/6–5/6 (US midday peak window)
  s += `<rect x="${padL}" y="${padT}" width="${(cw * 2) / 6}" height="${ch}" class="ck-night"/>`;
  s += `<rect x="${padL + (cw * 3) / 6}" y="${padT}" width="${(cw * 2) / 6}" height="${ch}" class="ck-day"/>`;
  s += `<text x="${padL + cw / 6}" y="${padT - 8}" text-anchor="middle" class="ck-zone night">Early third (0–2/6)</text>`;
  s += `<text x="${padL + (cw * 4) / 6}" y="${padT - 8}" text-anchor="middle" class="ck-zone day">US peak (3/6–5/6)</text>`;
  // Y gridlines
  for (let v = 0; v <= maxY; v += 10) {
    const y = yOf(v).toFixed(1);
    s += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" class="${v === 0 ? 'ax' : 'grid'}"/>`;
    if (v % 20 === 0 || v === maxY) s += `<text x="${padL - 8}" y="${(+y + 4).toFixed(1)}" text-anchor="end" class="lab">${v}%</text>`;
  }
  // X labels (exact sixths of daily ID span)
  fracLabels.forEach((lbl, k) => {
    const x = xOf(k).toFixed(1);
    s += `<text x="${x}" y="${H - 22}" text-anchor="middle" class="lab">${lbl}</text>`;
  });
  s += `<text x="${padL + cw / 2}" y="${H - 4}" text-anchor="middle" class="ck-axcap">Sixths of each day’s global review-ID span (ordered early to late; compared directly against real country curves)</text>`;
  // Polylines + points
  for (const sr of series) {
    const pts = sr.vals.map((v, k) => `${xOf(k).toFixed(1)},${yOf(v).toFixed(1)}`).join(' ');
    s += `<polyline fill="none" stroke="${sr.color}" stroke-width="${sr.w}"${sr.dash ? ` stroke-dasharray="${sr.dash}"` : ''} stroke-linejoin="round" stroke-linecap="round" points="${pts}"/>`;
    sr.vals.forEach((v, k) => {
      s += `<circle cx="${xOf(k).toFixed(1)}" cy="${yOf(v).toFixed(1)}" r="4.2" fill="${sr.color}" stroke="#fff" stroke-width="1.4" class="ck-pt" data-k="${k}"/>`;
    });
  }
  // Invisible vertical hover columns per 4h bin
  for (let k = 0; k < 6; k++) {
    s += `<rect x="${(padL + (k * cw) / 6).toFixed(1)}" y="${padT}" width="${(cw / 6).toFixed(1)}" height="${ch}" fill="transparent" class="ck-col" data-k="${k}"/>`;
  }
  s += `</svg>`;
  box.innerHTML = s;
  bindTips(box, '.ck-col, .ck-pt', el => {
    const k = +el.dataset.k;
    const rows = series.map(sr => `<div style="display:flex;justify-content:space-between;gap:14px"><span><i style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${sr.color};margin-right:6px"></i>${sr.name}</span><b>${sr.vals[k].toFixed(1)}%</b></div>`).join('');
    return `<div class="tt">Daily ID sixth ${fracLabels[k]} (approx. US ${approxEt[k]})</div>${rows}<hr><span class="muted">Reference real countries in this ID window: Pakistan ${basePK.bins_sixth_day[k].toFixed(1)}% · China ${baseCN.bins_sixth_day[k].toFixed(1)}%</span>`;
  });
}

// ================================================================== Campaign daily sparkline (inline SVG)
function campaignSparkSVG(c, o = {}) {
  const W = o.W || 114, H = o.H || 22;
  const d0 = dayOf(c.d0), d1 = dayOf(c.d1);
  const days = Math.max(1, d1 - d0 + 1);
  const revs = (revByApp.get(c.a) || []).filter(r => !r.x && netOf(r.s) === c.net && r.origDay >= d0 && r.origDay <= d1);
  const nBins = days <= 36 ? days : 36;
  const bins = new Array(nBins).fill(0);
  for (const r of revs) {
    const k = days <= 36 ? r.origDay - d0 : Math.min(nBins - 1, Math.floor(((r.origDay - d0) * nBins) / days));
    if (k >= 0 && k < nBins) bins[k]++;
  }
  const maxV = Math.max(1, ...bins);
  const col = netColor(c.net);
  const step = W / nBins;
  const bw = Math.max(1.4, step - (nBins > 24 ? 0.6 : 1.1));
  let s = `<svg class="camp-spark" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${c.n} reviews across ${days} days">`;
  s += `<line x1="0" y1="${H - 1}" x2="${W}" y2="${H - 1}" stroke="#e4e4e0" stroke-width="1"/>`;
  for (let k = 0; k < nBins; k++) {
    const v = bins[k];
    if (!v) continue;
    const h = Math.max(2.5, ((H - 3) * v) / maxV);
    s += `<rect x="${(k * step).toFixed(1)}" y="${(H - 1 - h).toFixed(1)}" width="${bw.toFixed(1)}" height="${h.toFixed(1)}" rx="0.8" fill="${col}"/>`;
  }
  return s + `</svg>`;
}

// ================================================================== Report fig-campaigns: Day-of-week + Fano scatter
function drawCampaignCadence(box) {
  const camp = SUM.campaigns;
  if (!box || !camp || !CAMPS.length) return;
  const W = box.clientWidth;
  const stack = W < 680;
  const gap = 24;
  const wL = stack ? W : Math.round((W - gap) * 0.45);
  const wR = stack ? W : W - gap - wL;
  const H = 250;

  // --- Panel A: Day-of-week rhythm ---
  const dow = camp.day_of_week;
  const dSeries = [
    { name: 'Ordinary US stores', color: '#7a7f8a', dash: '5 4', w: 2.1, vals: dow.organic_us.pcts, wknd: dow.organic_us.weekend_pct },
    { name: 'Network 1', color: netColor(0), dash: '', w: 2.6, vals: dow.net0.pcts, wknd: dow.net0.weekend_pct },
    { name: 'Network 2', color: netColor(1), dash: '', w: 2.6, vals: dow.net1.pcts, wknd: dow.net1.weekend_pct },
  ];
  const pL = 36, pR = 14, pT = 30, pB = 38;
  const cwL = wL - pL - pR, chL = H - pT - pB;
  const maxY = 26;
  const xD = k => pL + ((k + 0.5) / 7) * cwL;
  const yD = v => pT + chL * (1 - v / maxY);

  let sL = `<svg class="camp-svg" width="${wL}" height="${H}" viewBox="0 0 ${wL} ${H}" role="img" aria-label="Share of reviews by day of week for Network 1, Network 2, and ordinary US stores">`;
  sL += `<text x="${pL}" y="13" class="camp-pt">A · Posting by day of week</text>`;
  // Shade Sat + Sun (bins 5 and 6)
  sL += `<rect x="${(pL + (5 / 7) * cwL).toFixed(1)}" y="${pT}" width="${((2 / 7) * cwL).toFixed(1)}" height="${chL}" class="ck-night"/>`;
  sL += `<text x="${(pL + (6 / 7) * cwL).toFixed(1)}" y="${pT + 13}" text-anchor="middle" class="ck-zone night">Weekend</text>`;
  // Uniform 1/7 reference line (14.3%)
  const yUnif = yD(100 / 7).toFixed(1);
  sL += `<line x1="${pL}" y1="${yUnif}" x2="${wL - pR}" y2="${yUnif}" stroke="#c9ccd2" stroke-dasharray="2 3"/>`;
  for (let v = 0; v <= 25; v += 5) {
    const y = yD(v).toFixed(1);
    sL += `<line x1="${pL}" y1="${y}" x2="${wL - pR}" y2="${y}" class="${v === 0 ? 'ax' : 'grid'}"/>`;
    if (v % 10 === 0) sL += `<text x="${pL - 6}" y="${(+y + 3.5).toFixed(1)}" text-anchor="end" class="lab">${v}%</text>`;
  }
  dow.labels.forEach((lbl, k) => {
    sL += `<text x="${xD(k).toFixed(1)}" y="${H - 18}" text-anchor="middle" class="lab">${lbl}</text>`;
  });
  sL += `<text x="${(pL + cwL / 2).toFixed(1)}" y="${H - 3}" text-anchor="middle" class="ck-axcap">ID-recovered posting day (dashed = flat 14.3%)</text>`;
  for (const sr of dSeries) {
    const pts = sr.vals.map((v, k) => `${xD(k).toFixed(1)},${yD(v).toFixed(1)}`).join(' ');
    sL += `<polyline fill="none" stroke="${sr.color}" stroke-width="${sr.w}"${sr.dash ? ` stroke-dasharray="${sr.dash}"` : ''} stroke-linejoin="round" stroke-linecap="round" points="${pts}"/>`;
    sr.vals.forEach((v, k) => {
      sL += `<circle cx="${xD(k).toFixed(1)}" cy="${yD(v).toFixed(1)}" r="3.6" fill="${sr.color}" stroke="#fff" stroke-width="1.2"/>`;
    });
  }
  for (let k = 0; k < 7; k++) {
    sL += `<rect x="${(pL + (k * cwL) / 7).toFixed(1)}" y="${pT}" width="${(cwL / 7).toFixed(1)}" height="${chL}" fill="transparent" class="dow-col" data-k="${k}"/>`;
  }
  sL += `</svg>`;

  // --- Panel B: Campaign spacing dispersion (Daily Fano vs Window days) ---
  const pts = CAMPS.filter(c => c.n >= 8 && c.days >= 8 && c.fano != null);
  const pL2 = 42, pR2 = 16, pT2 = 30, pB2 = 38;
  const cwR = wR - pL2 - pR2, chR = H - pT2 - pB2;
  const minX = Math.log10(7), maxX = Math.log10(200);
  const maxF = 3.5;
  const xF = d => pL2 + ((Math.log10(clamp(d, 7, 200)) - minX) / (maxX - minX)) * cwR;
  const yF = f => pT2 + chR * (1 - clamp(f, 0, maxF) / maxF);

  let sR = `<svg class="camp-svg" width="${wR}" height="${H}" viewBox="0 0 ${wR} ${H}" role="img" aria-label="Campaign daily Fano dispersion against window duration">`;
  sR += `<text x="${pL2}" y="13" class="camp-pt">B · Spacing inside campaigns (N ≥ 8, ≥ 8d)</text>`;
  // Shaded drip-feed zone (Fano < 0.75) and bursty zone (Fano > 1.25)
  sR += `<rect x="${pL2}" y="${yF(0.75).toFixed(1)}" width="${cwR}" height="${(yF(0) - yF(0.75)).toFixed(1)}" class="camp-drip-z"/>`;
  sR += `<rect x="${pL2}" y="${pT2}" width="${cwR}" height="${(yF(1.25) - pT2).toFixed(1)}" class="camp-burst-z"/>`;
  sR += `<text x="${wR - pR2 - 4}" y="${(yF(0.18)).toFixed(1)}" text-anchor="end" class="camp-zlab drip">Even drip-feed (&lt;0.75)</text>`;
  sR += `<text x="${wR - pR2 - 4}" y="${(pT2 + 12).toFixed(1)}" text-anchor="end" class="camp-zlab burst">Bursty dumps (&gt;1.25)</text>`;
  for (const fv of [0, 0.75, 1.0, 1.25, 2.0, 3.0]) {
    const y = yF(fv).toFixed(1);
    const cls = fv === 0 ? 'ax' : fv === 1.0 ? 'camp-pois' : 'grid';
    sR += `<line x1="${pL2}" y1="${y}" x2="${wR - pR2}" y2="${y}" class="${cls}"/>`;
    if (fv === 0 || fv === 1.0 || fv === 2.0 || fv === 3.0) {
      sR += `<text x="${pL2 - 6}" y="${(+y + 3.5).toFixed(1)}" text-anchor="end" class="lab">${fv.toFixed(0)}</text>`;
    }
  }
  sR += `<text x="${pL2 + 4}" y="${(yF(1.0) - 4).toFixed(1)}" class="camp-zlab">Poisson = 1.0</text>`;
  for (const dv of [10, 20, 40, 80, 160]) {
    const x = xF(dv).toFixed(1);
    sR += `<line x1="${x}" y1="${pT2}" x2="${x}" y2="${pT2 + chR}" class="grid"/>`;
    sR += `<text x="${x}" y="${H - 18}" text-anchor="middle" class="lab">${dv}d</text>`;
  }
  sR += `<text x="${(pL2 + cwR / 2).toFixed(1)}" y="${H - 3}" text-anchor="middle" class="ck-axcap">Campaign window length (days, log scale) · click dot to open app</text>`;

  // Draw dots (largest underneath so small dots stay clickable; Net 2 on top)
  const ordered = pts.slice().sort((p, q) => p.net - q.net || q.n - p.n);
  const callouts = new Map([
    ['N1-027', { lbl: 'Outline (0.24)', dx: 8, dy: 4, anchor: 'start' }],
    ['N1-003', { lbl: 'BuyScout (3.29)', dx: 8, dy: 4, anchor: 'start' }],
    ['N1-019', { lbl: 'Snoopie (0.55)', dx: 7, dy: 4, anchor: 'start' }],
  ]);
  for (const c of ordered) {
    const cx = xF(c.days), cy = yF(c.fano);
    const r = clamp(2.4 + Math.sqrt(c.n) * 0.58, 3.2, 8.2);
    sR += `<circle class="camp-pt-dot" data-cid="${esc(c.id)}" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${r.toFixed(1)}" fill="${netColor(c.net)}" fill-opacity="0.78" stroke="#fff" stroke-width="1"/>`;
  }
  for (const c of ordered) {
    const co = callouts.get(c.id);
    if (!co) continue;
    const cx = xF(c.days), cy = yF(c.fano);
    sR += `<text x="${(cx + co.dx).toFixed(1)}" y="${(cy + co.dy).toFixed(1)}" text-anchor="${co.anchor}" class="camp-callout">${esc(co.lbl)}</text>`;
  }
  // Clean non-overlapping callout for Network 2 cluster in open space above the orange dots
  const n2x = xF(130), n2y = yF(1.38);
  sR += `<line x1="${n2x.toFixed(1)}" y1="${(n2y + 4).toFixed(1)}" x2="${xF(120).toFixed(1)}" y2="${yF(0.96).toFixed(1)}" stroke="${netColor(1)}" stroke-width="1.1"/>`;
  sR += `<text x="${(wR - pR2 - 4).toFixed(1)}" y="${n2y.toFixed(1)}" text-anchor="end" class="camp-callout" style="fill:#b85d00">Net 2 (all 13 ≤ 0.91)</text>`;
  sR += `</svg>`;

  box.innerHTML = `<div class="camp-fig-grid${stack ? ' stack' : ''}">${sL}${sR}</div>`;

  const campById = new Map(pts.map(c => [c.id, c]));
  bindTips(box, '.dow-col', el => {
    const k = +el.dataset.k;
    const rows = dSeries.map(sr => `<div style="display:flex;justify-content:space-between;gap:14px"><span><i style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${sr.color};margin-right:6px"></i>${sr.name}</span><b>${sr.vals[k].toFixed(1)}%</b></div>`).join('');
    const n2Late = dow.net2_by_id_band.late_sixth[k];
    return `<div class="tt">${dow.labels[k]} (ID-recovered posting date)</div>${rows}<hr><span class="muted">Sat+Sun total: Net 1 ${dow.net0.weekend_pct}% · Net 2 ${dow.net1.weekend_pct}% · Ordinary US ${dow.organic_us.weekend_pct}%<br>Net 2 late-day band (≥5/6 = next-morning China/HK): ${n2Late} reviews</span>`;
  });
  bindTips(
    box,
    '.camp-pt-dot',
    el => {
      const c = campById.get(el.dataset.cid);
      if (!c) return '';
      const a = A[c.a];
      return `<div class="tt-k" style="color:${netColor(c.net)}">${netName(c.net)} · ${esc(c.id)}${c.totW > 1 ? ` · wave ${c.w}/${c.totW}` : ''}</div><div class="tt">${esc(a.name)}</div><span class="muted">${esc(dN(a.dev))}</span><hr><b>${c.n} network reviews</b> (+${c.non} other) over <b>${c.days} days</b> (${dS(c.d0)}–${dS(c.d1)})<br>Daily Fano: <b>${c.fano.toFixed(2)}</b> (${CADENCE_META[c.style].label}) · max ${c.maxD}/day · ${c.wknd.toFixed(0)}% weekend${c.rRu != null ? `<br>Usage–date corr r: <b>${c.rRu >= 0 ? '+' : ''}${c.rRu.toFixed(2)}</b>` : ''}<div class="tt-f">Click to open app</div>`;
    },
    el => {
      const c = campById.get(el.dataset.cid);
      if (c) location.hash = '#/app/' + encodeURIComponent(A[c.a].h);
    }
  );
}

// ================================================================== Clean vs. network-heavy 2026 apps
const C_GREEN = '#127a5a';
const ARCH_LABEL = {
  indie: 'First-time 2026 dev',
  studio: 'Existing Shopify studio',
  brand: 'Known brand',
  eu: 'EU compliance',
};
const REVIEW_TAG_META = {
  support: ['Mentions support', 'ok'],
  non_en: ['Other language', 'ok'],
  long_u: ['Used 30+ days', 'ok'],
  star_only: ['Stars only', 'ok'],
  brochure: ['Brochure wording', 'bad'],
  ident: ['Exact copy', 'bad'],
  copy: ['Shared wording', 'bad'],
  b2b: ['Minutes apart', 'bad'],
};

function fmtPval(p) {
  if (p == null) return '';
  if (p < 1e-4) return `p = ${p.toExponential(1)}`;
  return `p = ${p.toFixed(4)}`;
}

// Interactive cohort diff + "do reviews keep coming?" panel
function drawCleanDiffPanel(box, opts = {}) {
  const C26 = SFR.compare2026;
  if (!box || !C26) return;
  let mode = opts.mode || 'indie';
  const MODES = [
    ['indie', `First-time 2026 devs (${C26.diff.cleanIndie.n} vs ${C26.diff.bad30.n})`],
    ['all', `All clean 2026 apps (${C26.diff.cleanAll.n} vs ${C26.diff.bad30.n})`],
    ['redocean', `Same crowded categories (${C26.diff.roClean.n} vs ${C26.diff.roBad.n})`],
  ];
  const renderMode = () => {
    const d = C26.diff;
    const left = mode === 'all' ? d.cleanAll : mode === 'redocean' ? d.roClean : d.cleanIndie;
    const right = mode === 'redocean' ? d.roBad : d.bad30;
    const pmap = mode === 'redocean' ? d.pRoCleanVsBad : d.pIndieVsBad30;
    const leftName = mode === 'all' ? 'Clean 2026 apps' : mode === 'redocean' ? 'Clean apps (same categories)' : 'Clean first-time devs';
    const rightName = mode === 'redocean' ? 'Network-heavy apps (same categories)' : 'Network-heavy apps (30%+)';
    const rows = [
      { k: 'support', l: 'Mention customer support', sub: 'of written reviews', a: left.support, b: right.support, max: 60, unit: '%', p: pmap.support },
      { k: 'short50', l: 'Very short or no text', sub: 'stars only, or under 50 characters', a: left.short50, b: right.short50, max: 40, unit: '%', p: pmap.short50 },
      { k: 'nonEn', l: 'Written in another language', sub: 'French, German, Spanish, Polish, etc.', a: left.nonEn, b: right.nonEn, max: 15, unit: '%', p: pmap.nonEn },
      { k: 'pctGt30', l: 'Used the app for 30+ days', sub: 'still active a month later', a: left.pctGt30, b: right.pctGt30, max: 20, unit: '%', p: pmap.pctGt30 },
      { k: 'oneRev', l: 'Reviewer’s only Shopify review', sub: 'normal shops rarely review many apps', a: left.oneRev, b: right.oneRev, max: 60, unit: '%', p: pmap.oneRev },
      { k: 'pctLe7', l: 'Reviewed within 7 days of install', sub: 'left right after installing', a: left.pctLe7, b: right.pctLe7, max: 100, unit: '%', p: pmap.pctLe7 },
      { k: 'peak14', l: 'Packed into one 2-week burst', sub: 'share of all reviews in busiest 14 days', a: left.peak14, b: right.peak14, max: 65, unit: '%', p: pmap.peak14 },
      { k: 'wknd', l: 'Posted on Saturday or Sunday', sub: 'ordinary apps average ~15% on weekends', a: left.wknd, b: right.wknd, max: 35, unit: '%', p: pmap.wknd },
      { k: 'brochure', l: 'Sales-brochure wording', sub: '“useful option for Shopify stores”', a: left.brochure, b: right.brochure, max: 15, unit: '%', p: pmap.brochure },
      { k: 'b2b', l: 'Posted minutes apart', sub: 'same app, within 5 global review IDs', a: left.b2b, b: right.b2b, max: 15, unit: '%', p: pmap.b2b },
    ];
    const fw = C26.flywheel;
    const fwRows = [
      { l: `Clean 2026 apps (${fw.cleanAll.n} apps)`, zero: fw.cleanAll.zeroL30, med: fw.cleanAll.medL30, cls: 'clean', kind: 'clean' },
      { l: `Clean first-time developers (${fw.cleanIndie.n} apps)`, zero: fw.cleanIndie.zeroL30, med: fw.cleanIndie.medL30, cls: 'clean', kind: 'clean' },
      { l: `Network-heavy, still getting network reviews in Nov (${fw.badActive.n} apps)`, zero: fw.badActive.zeroL30, med: fw.badActive.medL30, cls: 'warn', kind: 'net' },
      { l: `Network-heavy, network reviews stopped before Nov 4 (${fw.badEnded.n} apps)`, zero: fw.badEnded.zeroL30, med: fw.badEnded.medL30, cls: 'bad', kind: 'net' },
    ];
    box.innerHTML = `
      <div class="c26-bar">
        <div class="seg" role="tablist">${MODES.map(([k, lbl]) => `<button type="button" data-m="${k}" class="${mode === k ? 'on' : ''}">${lbl}</button>`).join('')}</div>
        <div class="legend c26-leg">
          <span><i class="sw dot" style="background:${C_GREEN}"></i>${leftName} (typical)</span>
          <span><i class="sw dot red"></i>${rightName} (typical)</span>
        </div>
      </div>
      <div class="c26-diff-grid">
        <div class="c26-dumbbells">
          <p class="c26-subh">A · Typical review profile of a 2026 app</p>
          ${rows.map(r => {
            const pa = clamp((r.a / r.max) * 100, 0, 100);
            const pb = clamp((r.b / r.max) * 100, 0, 100);
            const lo = Math.min(pa, pb), hi = Math.max(pa, pb);
            const aLeft = pa <= pb;
            return `<div class="db-row" title="${esc(r.l)}: ${r.a}${r.unit} clean vs ${r.b}${r.unit} network-heavy${r.p != null ? ' (' + fmtPval(r.p) + ')' : ''}">
              <div class="db-l"><b>${esc(r.l)}</b><span>${esc(r.sub)}</span></div>
              <div class="db-track">
                <span class="db-line" style="left:${lo.toFixed(1)}%;width:${Math.max(1, hi - lo).toFixed(1)}%"></span>
                <span class="db-dot g" style="left:${pa.toFixed(1)}%"><em class="${aLeft ? 'lt' : 'rt'}">${r.a}${r.unit}</em></span>
                <span class="db-dot r" style="left:${pb.toFixed(1)}%"><em class="${aLeft ? 'rt' : 'lt'}">${r.b}${r.unit}</em></span>
              </div>
            </div>`;
          }).join('')}
        </div>
        <div class="c26-flywheel">
          <p class="c26-subh">B · Do reviews keep coming? Share with <b>zero</b> outside reviews in the last 30 days</p>
          <p class="c26-fwnote">When network reviews stop, real reviews almost never pick up. Among 2026 apps whose last network review arrived before Nov 4, <b>${p0(fw.badEnded.zeroL30)}</b> got zero reviews from other stores over the next month.</p>
          <div class="fw-list">
            ${fwRows.map(f => `<div class="fw-row ${f.cls}">
              <div class="fw-top"><span>${esc(f.l)}</span><b>${p0(f.zero)}</b></div>
              <div class="fw-track"><i style="width:${clamp(f.zero, 1, 100).toFixed(1)}%"></i></div>
              <div class="fw-meta">Typical app: <b>${f.med.toFixed(0)}</b> ${f.kind === 'clean' ? (Math.round(f.med) === 1 ? 'review' : 'reviews') : (Math.round(f.med) === 1 ? 'outside review' : 'outside reviews')} in the last 30 days</div>
            </div>`).join('')}
          </div>
          <div class="fw-callout">
            <div><b class="green">${left.medNonT1}</b><span>typical reviews from outside the networks · ${leftName}</span></div>
            <div><b class="red">${right.medNonT1}</b><span>typical reviews from outside the networks · ${rightName}</span></div>
          </div>
        </div>
      </div>`;
    box.querySelectorAll('.seg button').forEach(b => {
      b.onclick = () => {
        mode = b.dataset.m;
        renderMode();
      };
    });
  };
  renderMode();
}

// Identical-scale Jan–Dec 2026 dot timeline for side-by-side app cards
function drawCompareTimeline(box, appObj, side) {
  if (!box || !appObj) return;
  const d0 = dayOf('2026-01-01');
  const d1 = SNAP_DAY + 3;
  const W = Math.max(240, box.clientWidth || 320);
  const H = 104, top = 16, bot = 22, base = H - bot;

  if (appObj.series.kind === 'months') {
    const map = new Map(appObj.series.v.map(r => [r[0], r]));
    const months = [];
    for (let m = 1; m <= 12; m++) {
      const k = `2026-${String(m).padStart(2, '0')}`;
      months.push(map.get(k) || [k, 0, 0]);
    }
    const maxV = Math.max(1, ...months.map(r => r[1]));
    const slot = W / 12, bw = Math.max(4, slot * 0.68);
    const Y = v => base - ((base - top) * v) / maxV;
    let s = `<svg class="tl c26-tl" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">`;
    months.forEach(([k, t, g], i) => {
      const x = i * slot + (slot - bw) / 2;
      if (t) s += `<rect class="${side === 'clean' ? 'bar-c' : 'bar-o'}" data-k="${i}" x="${x.toFixed(1)}" y="${Y(t).toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(1.5, base - Y(t)).toFixed(1)}"/>`;
      if (g) s += `<rect class="bar-g" data-k="${i}" x="${x.toFixed(1)}" y="${Y(g).toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(1.5, base - Y(g)).toFixed(1)}"/>`;
      if (i % 2 === 0) s += `<text class="lab" x="${(i * slot + 2).toFixed(1)}" y="${H - 6}">${MON[i]}</text>`;
    });
    s += `<line class="ax" x1="0" x2="${W}" y1="${base + 0.5}" y2="${base + 0.5}"/><text class="lab" x="0" y="11">${fmt(maxV)} reviews in peak month</text></svg>`;
    box.innerHTML = s;
    bindTips(box.firstElementChild, '[data-k]', el => {
      const [k, t, g] = months[+el.dataset.k];
      return `<div class="tt">${mL(k + '-01')}</div><b>${fmt(t)}</b> reviews${g ? `<br><b class="red">${g} from network stores</b>` : ''}`;
    });
    return;
  }

  const pts = appObj.series.v;
  const span = Math.max(1, d1 - d0 + 1);
  let D = 6.2, bins, bw, maxS;
  for (D = 6.2; D >= 2.8; D -= 0.6) {
    bins = Math.max(24, Math.floor(W / D));
    bw = span / bins;
    const st = new Map();
    for (const p of pts) {
      const b = clamp(Math.floor((p[0] - d0) / bw), 0, bins - 1);
      st.set(b, (st.get(b) || 0) + 1);
    }
    maxS = Math.max(1, ...st.values());
    if (maxS * D <= base - top) break;
  }
  const colW = W / bins;
  const xOf = day => ((day - d0) / bw) * colW;
  const groups = new Map();
  pts.forEach((p, k) => {
    const b = clamp(Math.floor((p[0] - d0) / bw), 0, bins - 1);
    if (!groups.has(b)) groups.set(b, []);
    groups.get(b).push({ day: p[0], r: p[1], net: p[2], k });
  });
  let s = `<svg class="tl c26-tl" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="2026 review timeline for ${esc(appObj.name)}">`;
  // Highlight last 30 days window subtly
  const x30 = clamp(xOf(dayOf('2026-11-04')), 0, W);
  s += `<rect x="${x30.toFixed(1)}" y="${top - 2}" width="${(W - x30).toFixed(1)}" height="${base - top + 2}" class="tl-last30"/>`;
  s += `<text x="${(W - 2).toFixed(1)}" y="${top + 8}" text-anchor="end" class="tl-zlab">Last 30d</text>`;
  // Launch marker
  if (appObj.launched) {
    const lx = clamp(xOf(dayOf(appObj.launched)), 2, W - 2);
    s += `<line x1="${lx.toFixed(1)}" x2="${lx.toFixed(1)}" y1="${top}" y2="${base}" class="tl-launch"/>`;
    s += `<text x="${(lx + (lx > W * 0.78 ? -3 : 3)).toFixed(1)}" y="${top + 8}" text-anchor="${lx > W * 0.78 ? 'end' : 'start'}" class="tl-ltxt">Launched ${dS(appObj.launched)}</text>`;
  }
  for (let m = 1; m <= 12; m += 2) {
    const x = xOf(dayOf(`2026-${String(m).padStart(2, '0')}-01`));
    if (x >= 0 && x <= W - 16) {
      s += `<line class="grid" x1="${x.toFixed(1)}" x2="${x.toFixed(1)}" y1="${base}" y2="${base + 4}"/>`;
      s += `<text class="lab" x="${(x + 2).toFixed(1)}" y="${H - 5}">${MON[m - 1]}</text>`;
    }
  }
  s += `<line class="ax" x1="0" x2="${W}" y1="${base + 0.5}" y2="${base + 0.5}"/>`;
  const rad = Math.max(1.2, Math.min(2.6, D / 2 - 0.5));
  const stepY = Math.min(D, (base - top) / Math.max(1, maxS));
  for (const [b, list] of groups) {
    list.sort((a, q) => a.net - q.net || a.day - q.day);
    const cx = (b + 0.5) * colW;
    list.forEach((it, idx) => {
      const cls = side === 'clean' ? (it.r <= 3 ? 'c-low' : 'c-ok') : it.net ? 'g' : it.r <= 3 ? 'o low' : 'o';
      s += `<circle class="${cls}" data-k="${it.k}" cx="${cx.toFixed(1)}" cy="${(base - (idx + 0.5) * stepY).toFixed(1)}" r="${rad.toFixed(1)}"/>`;
    });
  }
  s += `</svg>`;
  box.innerHTML = s;
  bindTips(box.firstElementChild, 'circle[data-k]', el => {
    const p = pts[+el.dataset.k];
    return `<div class="tt">${dL(isoOf(p[0]))}</div>${starsSVG(p[1], 11)}<br><span class="${p[2] ? 'red' : 'muted'}">${p[2] ? 'From a network store' : 'From a store outside the networks'}</span>`;
  });
}

function renderCompareAppCol(app, side) {
  const isClean = side === 'clean';
  const shopUrl = `https://apps.shopify.com/${encodeURIComponent(app.h)}/reviews`;
  const archPill = isClean
    ? `<span class="badge bfs">${esc(ARCH_LABEL[app.arch] || 'Clean 2026')}</span>`
    : `<span class="badge red">${app.pctNet.toFixed(0)}% from networks (${app.net}/${app.total})</span>`;
  const stats = [
    [isClean ? `${fmt(app.total)}` : `${fmt(app.nonT1)} of ${fmt(app.total)}`, isClean ? 'live reviews (0 network)' : 'from outside networks', isClean ? 'ok' : 'bad'],
    [String(app.l30NonT1), isClean ? 'reviews, last 30 days' : 'outside reviews, last 30d', isClean && app.l30NonT1 >= 5 ? 'ok' : !isClean && app.l30NonT1 === 0 ? 'bad' : ''],
    [app.medU != null ? `${app.medU}d` : '—', 'typical time using app', isClean && app.medU != null && app.medU >= 10 ? 'ok' : ''],
    [`${app.support.toFixed(0)}%`, 'mention support', isClean && app.support >= 30 ? 'ok' : !isClean && app.support <= 10 ? 'bad' : ''],
    [`${app.short50.toFixed(0)}%`, 'short or no text', isClean && app.short50 >= 15 ? 'ok' : !isClean && app.short50 <= 8 ? 'bad' : ''],
    [`${app.nonEn.toFixed(0)}%`, 'other languages', isClean && app.nonEn >= 5 ? 'ok' : ''],
    [`${app.wknd.toFixed(0)}%`, 'posted on weekends', !isClean && app.wknd >= 22 ? 'bad' : isClean && app.wknd <= 16 ? 'ok' : ''],
    [app.oneRev != null ? `${app.oneRev.toFixed(0)}%` : '—', 'first-time reviewers', isClean && app.oneRev != null && app.oneRev >= 30 ? 'ok' : !isClean && app.oneRev != null && app.oneRev <= 10 ? 'bad' : ''],
  ];
  const revHTML = app.recent.map(rv => {
    const netTag = rv.net >= 0 ? `<span class="c26-tag bad">Network ${rv.net + 1}${rv.cc ? ' · strong evidence' : ''}</span>` : '';
    const extraTags = (rv.tags || [])
      .filter(t => REVIEW_TAG_META[t] && (isClean || (t !== 'support' && !(rv.net >= 0 && t === 'long_u'))))
      .slice(0, 2)
      .map(t => `<span class="c26-tag ${REVIEW_TAG_META[t][1]}">${REVIEW_TAG_META[t][0]}</span>`)
      .join('');
    const storeLbl = rv.s >= 0 ? `<a class="c26-st lnk" href="#/store/${rv.s}">${esc(rv.store)}</a>` : `<span class="c26-st">${esc(rv.store || 'Shopify store')}</span>`;
    const bodyTxt = rv.b ? rich(rv.b.length > 260 ? rv.b.slice(0, 258) + '…' : rv.b) : '';
    return `<article class="c26-rev${rv.net >= 0 ? ' is-net' : ''}">
      <div class="c26-rh">
        <div class="c26-who">${storeLbl}${rv.country ? `<span class="muted"> · ${esc(shortC(rv.country))}</span>` : ''}</div>
        <div class="c26-rr">${starsSVG(rv.r, 11)}<span>${dS(rv.d)}</span></div>
      </div>
      ${bodyTxt ? `<p class="c26-rb">${bodyTxt}</p>` : '<p class="c26-rb empty">Star rating only — no written text</p>'}
      <div class="c26-rf">
        <span class="muted">${esc(rv.u || 'Time using app not shown')}</span>
        <span class="c26-tags">${netTag}${extraTags}</span>
        <a class="c26-src" href="${onShopify(rv.id)}" target="_blank" rel="noopener">Shopify ↗</a>
      </div>
    </article>`;
  }).join('');

  return `<div class="c26-col ${side}">
    <div class="c26-ch">
      <div class="c26-ctop">
        <span class="c26-eyebrow">${isClean ? 'Clean 2026 app · 0 network reviews' : 'Network-heavy 2026 app'}</span>
        <div class="c26-clinks">
          ${!isClean && app.ai >= 0 ? `<a class="lnk" href="#/app/${encodeURIComponent(app.h)}">Full profile</a>` : ''}
          <a class="lnk" href="${shopUrl}" target="_blank" rel="noopener">Shopify ↗</a>
        </div>
      </div>
      <div class="c26-app">
        ${appIcon(app.name, 40)}
        <div>
          <h4>${esc(app.name)}</h4>
          <p class="c26-meta">${esc(app.dev)}${app.devC ? ` (${esc(app.devC)})` : ''} · Launched ${dS(app.launched)} · ${esc(app.cat)}</p>
        </div>
      </div>
      <div class="c26-badges">${archPill}${app.bfs ? '<span class="badge bfs">Built for Shopify</span>' : ''}<span class="badge">${app.avgR.toFixed(2)}★ (${app.pct5.toFixed(0)}% 5★)</span><span class="badge">${app.nCountries} ${app.nCountries === 1 ? 'country' : 'countries'}</span></div>
    </div>
    <div class="c26-tl-wrap">
      <div class="c26-tl-box" data-tl="${side}"></div>
    </div>
    <div class="c26-stats">${stats.map(([v, l, cls]) => `<div class="c26-st-i ${cls}"><b>${v}</b><span>${l}</span></div>`).join('')}</div>
    <div class="c26-revs">
      <p class="c26-revh">6 newest live reviews on Shopify <span>(unfiltered, newest first)</span></p>
      ${revHTML}
    </div>
  </div>`;
}

function mountPairShowcase(box, opts = {}) {
  const C26 = SFR.compare2026;
  if (!box || !C26) return null;
  const cleanByH = new Map(C26.cleanApps.map(a => [a.h, a]));
  const netByH = new Map(C26.netApps.map(a => [a.h, a]));
  let curClean = opts.cleanH && cleanByH.has(opts.cleanH) ? opts.cleanH : C26.pairs[0].clean;
  let curNet = opts.netH && netByH.has(opts.netH) ? opts.netH : C26.pairs[0].net;

  const findPair = () => C26.pairs.find(p => p.clean === curClean && p.net === curNet) || null;
  const drawTimelines = () => {
    const ca = cleanByH.get(curClean), na = netByH.get(curNet);
    drawCompareTimeline($('[data-tl="clean"]', box), ca, 'clean');
    drawCompareTimeline($('[data-tl="net"]', box), na, 'net');
  };
  const render = () => {
    const ca = cleanByH.get(curClean), na = netByH.get(curNet);
    const pair = findPair();
    box.innerHTML = `
      <div class="c26-controls">
        <div class="c26-pills" role="tablist" aria-label="Curated same-category 2026 matchups">
          ${C26.pairs.map(p => `<button type="button" class="c26-pill${pair && pair.id === p.id ? ' on' : ''}" data-c="${esc(p.clean)}" data-n="${esc(p.net)}">${esc(p.label)}</button>`).join('')}
        </div>
        ${opts.allowCustom ? `<div class="c26-pickers">
          <label><span>Left · Clean 2026 app (${C26.cleanApps.length})</span><select class="sel" id="pickClean">${C26.cleanApps.map(a => `<option value="${esc(a.h)}"${a.h === curClean ? ' selected' : ''}>${esc(a.name)} (${a.total} reviews · ${esc(a.cat)})</option>`).join('')}</select></label>
          <label><span>Right · Network-heavy 2026 app (${C26.netApps.length})</span><select class="sel" id="pickNet">${C26.netApps.map(a => `<option value="${esc(a.h)}"${a.h === curNet ? ' selected' : ''}>${esc(a.name)} (${a.pctNet.toFixed(0)}% network, ${a.total} reviews · ${esc(a.cat)})</option>`).join('')}</select></label>
        </div>` : ''}
        ${pair ? `<p class="c26-blurb">${esc(pair.blurb)}</p>` : ''}
      </div>
      <div class="c26-side-grid">
        ${renderCompareAppCol(ca, 'clean')}
        ${renderCompareAppCol(na, 'net')}
      </div>
      <div class="legend c26-tl-leg">
        <span><i class="sw dot" style="background:${C_GREEN}"></i>Clean app review</span>
        <span><i class="sw dot red"></i>Network store</span>
        <span><i class="sw dot gray"></i>Other store</span>
        <span><i class="sw dot hollow"></i>1–3 stars</span>
      </div>`;
    drawTimelines();
    box.querySelectorAll('.c26-pill').forEach(b => {
      b.onclick = () => {
        curClean = b.dataset.c;
        curNet = b.dataset.n;
        if (opts.onChange) opts.onChange(curClean, curNet);
        render();
      };
    });
    const pcSel = $('#pickClean', box), pnSel = $('#pickNet', box);
    if (pcSel) pcSel.onchange = () => {
      curClean = pcSel.value;
      if (opts.onChange) opts.onChange(curClean, curNet);
      render();
    };
    if (pnSel) pnSel.onchange = () => {
      curNet = pnSel.value;
      if (opts.onChange) opts.onChange(curClean, curNet);
      render();
    };
  };
  render();
  return {
    setPair(cH, nH) {
      if (cH && cleanByH.has(cH)) curClean = cH;
      if (nH && netByH.has(nH)) curNet = nH;
      if (opts.onChange) opts.onChange(curClean, curNet);
      render();
    },
    redraw: drawTimelines,
  };
}


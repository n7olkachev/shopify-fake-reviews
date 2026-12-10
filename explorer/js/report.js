/* The report (front page). A plain long-form report: masthead, key findings, numbered sections, numbered figures and
   tables with sources, limitations, data and references. Every number is read from data.js. */
'use strict';

const LEAD_QUOTE = 2313613;
const AD_COPY_EXAMPLE = 2451660;
const SECTIONS = [
  ['summary', 'Key findings'],
  ['s-method', '1. How the stores were found'],
  ['s-chance', '2. Could it be chance?'],
  ['s-networks', `3. The ${numWord(T.networks)} validated networks`],
  ['s-evidence', '4. Checks Stage 1 never used'],
  ['s-impact', '5. Who is affected'],
  ['s-limits', '6. Limitations'],
  ['s-data', '7. Data, code and verification'],
  ['s-refs', 'References'],
];
const FIGS = ['fig-reviews', 'fig-link', 'fig-shuffle', 'fig-robust', 'fig-map', 'fig-quote', 'fig-gap', 'fig-compare', 'fig-install', 'fig-trio', 'fig-wording', 'fig-copy', 'fig-clock', 'fig-campaigns', 'fig-cohort', 'fig-badge', 'fig-app', 'fig-monthly', 'fig-clean-diff', 'fig-side-by-side'];
const TABLES = ['tbl-networks', 'tbl-complainers', 'tbl-monthly-share'];
const figNo = id => FIGS.indexOf(id) + 1;
const tblNo = id => TABLES.indexOf(id) + 1;
const figRef = id => `<a class="xref" href="#/#${id}" data-jump="${id}">Figure ${figNo(id)}</a>`;
const secRef = id => `<a class="xref" href="#/#${id}" data-jump="${id}">section ${SECTIONS.findIndex(s => s[0] === id)}</a>`;
function fig(id, title, sub, body, src = '', cls = '') {
  return `<figure class="fig ${cls}" id="${id}">
    <figcaption class="fig-h"><a class="fig-n" href="#/#${id}" title="Link to this figure">Figure ${figNo(id)}</a><span class="fig-t">${title}</span>${sub ? `<span class="fig-s">${sub}</span>` : ''}</figcaption>
    <div class="fig-b">${body}</div>
    ${src ? `<p class="fig-src">${src}</p>` : ''}
  </figure>`;
}
const tblHead = (id, title, sub = '') => `<div class="fig-h"><a class="fig-n" href="#/#${id}">Table ${tblNo(id)}</a><span class="fig-t">${title}</span>${sub ? `<span class="fig-s">${sub}</span>` : ''}</div>`;
const SRC = `Source: apps.shopify.com, reviews collected through ${dL(SNAP)}.`;

PAGES.story = function pageReport() {
  const nas = SUM.new_app_share;
  const nasPct = pct(nas.network, nas.total);
  const nasCorrPct = pct(nas.corroborated, nas.total);
  const baseRevP = pct(T.reviews, SUM.corpus.period_reviews);
  const C = SUM.corpus;
  const c26 = SUM.cohort.find(c => c.year === 2026);
  const c26Non = (SUM.cohort_non_net_10p || []).find(c => c.year === 2026);
  const c26Det = SUM.cohort_2026_detail || {};
  const bfs = SUM.bfs_2026;
  const cs = complaintStats();
  const old = olderRange();
  const TM = SUM.timing, same = SUM.captured.same_apps;
  const monthsListed = Object.fromEntries(SFR.monthly.map(x => [x.m, x.listed != null ? x.listed : x.n]));
  const ag = SUM.all_groups;
  const pods = SUM.id_forensics.operator_pods;
  const tz2 = SUM.id_forensics.timezone_us_by_network[1];

  main.innerHTML = `
    <div class="report">
      <nav class="toc" aria-label="Contents"><p class="toc-h">Contents</p>${SECTIONS.map(([id, l]) => `<a href="#/#${id}" data-jump="${id}" data-c="${id}">${l}</a>`).join('')}</nav>
      <article class="doc">
        <header class="mast">
          <p class="mast-k">Report · Shopify App Store</p>
          <h1>Two review networks wrote ${p1(nasPct)} of Oct–Nov reviews on new Shopify apps</h1>
          <p class="mast-dek">We analyzed ${fmt(C.period_reviews)} public Shopify App Store reviews from 2025–2026 and found two store networks — ${fmt(T.stores)} stores in all — that repeatedly review the same little-known developers. They leave five stars ${pc(T.five_star, T.reviews)} of the time. Across the whole store they write less than 1% of reviews, but on apps launched in 2026 they wrote ${nas.windows.all_2026.share_pct}% of all reviews this year and ${p1(nasPct)} in October and November (${p1(nasCorrPct)} from the ${fmt(SUM.actionable.corroborated_stores)} stores with the strongest individual evidence). ${cap1(numWord(SUM.said.network_stores))} of them posted 1-star reviews saying they were never paid for reviews they wrote.</p>
          <p class="mast-meta">Data: ${fmt(C.total_reviews_incl_removed)} public reviews collected through ${dL(SNAP)}; ${fmt(C.period_reviews)} live reviews from 2025–2026 analyzed. Method: rarity-weighted network model (adapting Saracco et al., 2017). <a class="lnk" href="#/#s-data" data-jump="s-data">Data and code</a>.</p>
        </header>

        ${fig('fig-reviews', `Reviews posted in October and November 2026 on apps launched in 2026`, `Each square is one live review (${fmt(nas.total)} in all), ordered by Shopify review ID from October to November. Red squares are the ${fmt(nas.network)} (${p1(nasPct)}) written by the ${T.stores} stores in the two networks, concentrated on ${nas.apps_2026_network_review} of ${fmt(nas.apps_2026_any_review)} reviewed 2026 apps. ${IS_TOUCH ? 'Tap' : 'Hover over'} a red square to read the review.`, `<div id="dotgrid" class="dotgrid"></div>`, `Oct–Nov is the highest two-month window of 2026; across all of 2026 their share on 2026 apps is ${nas.windows.all_2026.share_pct}% (full monthly table in section 5). ${SRC}`, 'wide-on')}

        <section id="summary" class="findings">
          <h2>Key findings</h2>
          <ol>
            <li><b>${fmt(T.stores)} stores across two networks</b> keep reviewing the same little-known developers far more often than chance allows. They left ${fmt(T.reviews)} live reviews, ${pc(T.five_star, T.reviews)} of them five stars. Five smaller groups from the first pass (${ag.stage1_total_stores - T.stores} stores) did not pass our second check and are left out of the store list.</li>
            <li><b>The overlap did not happen by chance.</b> ${fmt(SFR.nulls.real.pairs)} store pairs clear our overlap score. Across ${NULL_RUNS} shuffled copies of the App Store — including shuffles within the same country and app category — ${NULL_RUNS - NULL_RUNS_WITH_NET} produced no group of 5+ stores, and the other ${numWord(NULL_RUNS_WITH_NET)} produced a single group of ${NULL_MAX_NET_STORES} (compared to 397 core stores in the real data).</li>
            <li><b>Seven caught stores publicly said they were never paid for reviews.</b> Across the whole store, ${cs.stores} stores left ${SUM.said.total_reviews} one-star complaints saying promised payment for reviews never arrived. Our graph step never reads review text, yet it caught ${SUM.said.network_stores} of those ${cs.stores} stores — all in Network 1 — where chance expects <b>${cs.expected.toFixed(2)}</b> given their review counts.</li>
            <li><b>Independent signals point the same way.</b> Review dates were never used to find or pick the networks, yet network stores move to their next developer in a median of ${TM.intra_tier1.median_days.toFixed(0)} days (vs. ${TM.intra_others.median_days.toFixed(0)} days for other stores) and review the same developer in the same week ${TM.overall_cross.le7d_pct.toFixed(1)}% of the time (vs. ${TM.ordinary_3p_dev_pairs.le7d_pct.toFixed(1)}% for ordinary pairs). Across the two networks, ${SUM.copies.network.identical} pairs posted word-for-word identical five-star reviews within two weeks; Network 2’s US-listed stores post ${tz2.sd_pct_asia_window.toFixed(1)}% of active days during Asia daytime hours (just ${tz2.sd_pct_midday_peak.toFixed(1)}% during US midday); and ${pods.real_pairs_by_network['0']} pairs in Network 1 repeatedly post minutes apart on three or more days.</li>
            <li><b>New apps take the biggest hit.</b> On apps launched in 2026, these ${fmt(T.stores)} stores wrote ${nas.windows.all_2026.share_pct}% of live reviews all year and ${p1(nasPct)} in October–November. Among 2026 apps with 10+ reviews, <b>${c26.leaning} of ${c26.apps} (${p1(pct(c26.leaning, c26.apps))})</b> get at least 30% from them — and <b>${c26Det.leaning_lt10_non_net}</b> wouldn’t reach 10 reviews without them (requiring 10+ non-network reviews gives <b>${c26Non.leaning} of ${c26Non.apps}</b>, or ${p1(pct(c26Non.leaning, c26Non.apps))}). For 2026 “Built for Shopify” apps, <b>${bfs.leaning} of ${bfs.total_10p} (${p1(pct(bfs.leaning, bfs.total_10p))})</b> get ≥30% and ≥5 network reviews (<b>${bfs.non_net_10p_leaning} of ${bfs.non_net_10p_total}</b> with 10+ non-network reviews).</li>
            <li><b>Thousands of reviews stayed live after Shopify’s July 6 update.</b> <b>${fmt(T.since_crackdown_listed)}</b> reviews on listed apps were posted after July 6, including ${fmt(monthsListed['2026-10'])} from October and ${fmt(monthsListed['2026-11'])} from November. Because this is one snapshot and Shopify removed older reviews retroactively, earlier months can’t show a trend — and removals are still ongoing (a Dec 10 re-check found 9 of 95 sampled reviews gone in six days).</li>
          </ol>
          <p class="caveat">Receiving reviews from network stores does not show that an app’s developer bought them, and store names are just unverified review-card labels. See ${secRef('s-limits')}.</p>
        </section>

        ${secMethod()}
        ${secChance()}
        ${secNetworks()}
        ${secEvidence()}
        ${secImpact()}
        ${secLimits()}
        ${secData()}
        ${secRefs()}
      </article>
    </div>
    ${pageFoot()}`;

  let pairWidget = null;
  const draw = () => {
    drawDotGrid($('#dotgrid'));
    drawLinkDiagram($('#linkdia'));
    drawShuffles($('#shuffles'));
    drawRobust($('#robust'));
    drawNetMap($('#ovnet'));
    drawGaps($('#gaps'));
    drawTrio($('#trio'));
    drawClockChart($('#clock'));
    drawCampaignCadence($('#campaigns-fig'));
    drawCohorts($('#cohorts'));
    drawAppTimeline($('#exapp'), A.findIndex(a => a.h === SUM.example_app.handle), { maxH: 220, note: true });
    drawMonthly($('#monthly'), { fullOnly: true, H: 300 });
    if ($('#clean-diff') && !$('#clean-diff').dataset.init) {
      drawCleanDiffPanel($('#clean-diff'));
      $('#clean-diff').dataset.init = '1';
    }
    if ($('#side-by-side')) {
      if (!pairWidget) pairWidget = mountPairShowcase($('#side-by-side'));
      else pairWidget.redraw();
    }
  };
  draw();
  redraw = draw;
  bindQuotes();
  bindToc();
  const morePairs = $('#morePairs');
  if (morePairs)
    morePairs.addEventListener('toggle', () => {
      if (morePairs.open && !morePairs.dataset.done) {
        $('.pairs-all', morePairs).innerHTML = sortedIdenticalPairs().slice(1).map(copyCardHTML).join('');
        morePairs.dataset.done = '1';
      }
    });
};

function bindToc() {
  if (!('IntersectionObserver' in window)) return;
  const links = new Map($$('.toc a').map(a => [a.dataset.c, a]));
  const io = new IntersectionObserver(
    entries => {
      for (const en of entries)
        if (en.isIntersecting) {
          links.forEach(a => a.classList.remove('on'));
          links.get(en.target.id)?.classList.add('on');
        }
    },
    { rootMargin: '-15% 0px -80% 0px' }
  );
  SECTIONS.forEach(([id]) => {
    const el = document.getElementById(id);
    if (el) io.observe(el);
  });
  cleanups.push(() => io.disconnect());
}

// ================================================================ 1 · Method
function secMethod() {
  const C = SUM.corpus;
  return `
  <section id="s-method">
    <h2><span class="sn">1</span>How the stores were found</h2>
    <p>Every review on the Shopify App Store shows two basic facts: which store wrote it, and which developer made the app. We took all ${fmt(C.period_reviews)} live reviews from 2025–2026 (dropping default names like “My Store” and ${C.self_review_edges_excluded} developer self-reviews) and turned them into a graph of ${fmt(C.period_stores)} stores, ${fmt(C.period_developers)} developers, and ${fmt(C.period_store_dev_edges)} store–developer links. Star ratings, review text, dates, review IDs, and install age were never used to build or link this graph.</p>
    <p>For any two stores, the question is whether they share more developers than chance allows. That two stores both reviewed a hugely popular app means little: tens of thousands of stores did. That two stores both reviewed the same three obscure developers, each reviewed by only a few dozen stores in total, is very unlikely to be coincidence (${figRef('fig-link')}).</p>
    ${fig('fig-link', 'How two stores get linked', 'Illustration; the store counts are examples.', `<div id="linkdia"></div><div class="legend"><span><i class="sw dot red"></i>Rare developer reviewed by both stores</span><span><i class="sw dot gray"></i>Popular developer, or not shared</span></div>`, `Three or more rare developers in common, clearing our rarity-weighted overlap score (S ≥ ${P.core_surprise_min}): the two stores are linked.`)}
    <p>The detector works in two steps:</p>
    <ol class="steps">
      <li><b>Step 1 — group stores by shared developers.</b> Two stores get linked when they share ${P.min_shared_devs}+ developers (excluding 46 giant developers with &gt;${fmt(P.max_dev_deg)} stores) and clear our rarity-weighted overlap score (S ≥ ${P.core_surprise_min}). That produces ${fmt(SFR.nulls.real.pairs)} links and ${SUM.all_groups.stage1_groups} groups (${SUM.all_groups.stage1_core_stores} core stores), plus ${SUM.all_groups.stage1_synced_stores} peripheral stores reviewing a group’s target developers: ${fmt(SUM.all_groups.stage1_total_stores)} stores in all.</li>
      <li><b>Step 2 — check each group against independent signals.</b> One company using three separate developer accounts can still look like a group in Step 1, and ordinary pairs show mild same-week timing on their own — so timing isn’t used to admit groups. A group enters our main list only if it also has an unpaid-review complaint, word-for-word identical five-star copies, or ≥30 off-hours US store-days. <b>${T.networks} of the ${SUM.all_groups.stage1_groups} groups pass</b> (${fmt(T.stores)} stores: ${T.core_stores} core, ${T.synced_stores} peripheral). The ${SUM.all_groups.excluded_groups.length} excluded clusters (${SUM.all_groups.stage1_total_stores - T.stores} stores) are left out of our store list and developer tables.</li>
    </ol>
    <p><b>Safeguards.</b> Multiple apps from one developer count once, default store names and self-reviews are dropped, and all ${fmt(T.stores)} stores in the two networks keep their public review-card display names so every row matches apps.shopify.com directly (remembering that review-card names are self-chosen and unverified).</p>
    ${paperBanner()}
    <p><b>What is counted.</b> ${fmt(T.stores)} stores in ${T.networks} validated networks (${T.core_stores} core, ${T.synced_stores} peripheral); ${p0(top2Share())} of them are in the two largest networks. Unless explicitly noted otherwise (such as the wider removed-inclusive set in §4.2), figures refer to these ${fmt(T.stores)} stores.</p>
    <p><b>What is left out by design.</b> Single-developer multi-app clusters and single-app weekly surges cannot be separated reliably from legitimate studios, seasonal/compliance spikes, or onboarding prompts using public data alone. Rather than publish speculative watchlists naming unproven developers or apps, we omit them entirely (<a class="lnk" href="#/method#omitted">Method §8</a>).</p>
  </section>`;
}

function paperBanner(onMethod = false) {
  const bc = SUM.bicm_crosscheck;
  return `
    <aside class="box" aria-label="The published research behind the method">
      <p class="box-k">The method adapts published research</p>
      <p>The Bipartite Configuration Model (BiCM) was developed to separate genuine links in two-sided networks from overlaps that popularity alone would produce (Saracco et al., <i>New Journal of Physics</i>, 2017; Saracco et al., <i>Scientific Reports</i>, 2015; Tumminello et al., <i>PLOS ONE</i>, 2011; applied to Twitter bot squads in Caldarelli et al., <i>Communications Physics</i>, 2020). Vanilla unweighted BiCM counts all shared developers equally, which loses power when giant developers like <code>shopify</code> (35,300+ stores) and Judge.me (30,600+ stores) swamp overlap counts (${bc ? `${bc.vanilla_unweighted_at_7_5.networks_5p} networks` : '0 networks'} at our cutoff). We therefore adapt the framework with our own <b>rarity-weighted</b> sparse configuration-model score and check its false-positive rate directly across ${NULL_RUNS} degree-preserving shuffles.${onMethod && bc ? ` As an internal consistency check, solving the exact maximum-entropy BiCM equations on the full graph and testing rarity shells recovers <b>${bc.exact_rarity_stratified_at_7_5 ? bc.exact_rarity_stratified_at_7_5.overlap_pct : '99.4'}%</b> of our Stage-1 core stores at S ≥ 7.5 (${bc.exact_rarity_stratified_at_7_5 ? bc.exact_rarity_stratified_at_7_5.networks : 9} groups, ${bc.exact_rarity_stratified_at_7_5 ? bc.exact_rarity_stratified_at_7_5.core_stores : 553} stores) and reproduces <b>${bc.exact_rarity_stratified_at_9_0.overlap_pct}%</b> (${bc.exact_rarity_stratified_at_9_0.overlap_with_published_core} of ${SUM.all_groups.stage1_core_stores}) across ${bc.exact_rarity_stratified_at_9_0.networks} groups at a stricter S ≥ 9.0 cutoff (reflecting that our sparse formula is empirically more conservative by a median +${bc.median_surprise_diff_log10} log10 on ${bc.published_more_conservative_edge_pct}% of links).` : ''}</p>
      <p class="box-l">${ext(CITE.saracco17, 'Saracco et al. 2017')} · ${ext(CITE.saracco17arxiv, 'free version on arXiv')} · ${ext(CITE.caldarelli20, 'Caldarelli et al. 2020')}${onMethod ? ` · ${ext(CITE.saracco15, 'Saracco et al. 2015')} · ${ext(CITE.tumminello11, 'Tumminello et al. 2011')}` : ` · <a class="lnk" href="#/method#detection">exact formula</a>`}</p>
    </aside>`;
}

// Figure 2: two stores, a popular developer, three rare developers, the link.
function drawLinkDiagram(box) {
  if (!box) return;
  const W = box.clientWidth;
  const narrow = W < 560;
  const H = narrow ? 330 : 340;
  const AX = narrow ? 56 : 200, DX = narrow ? W - 128 : W - 200;
  const AY = narrow ? 112 : 112, BY = narrow ? 262 : 268;
  const dev = [
    { y: 36, cls: 'pop', r: narrow ? 16 : 20, t: 'Popular developer', s: 'tens of thousands of stores' },
    { y: 118, cls: 'rare', r: 7, t: 'Developer #1', s: '41 stores in total' },
    { y: 178, cls: 'rare', r: 7, t: 'Developer #2', s: '55 stores in total' },
    { y: 238, cls: 'rare', r: 7, t: 'Developer #3', s: '33 stores in total' },
    { y: 304, cls: 'other', r: 6, t: 'Not shared', s: 'reviewed by Store A only' },
  ];
  let s = `<svg class="linkdia" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Store A and Store B both reviewed the same three rare developers; a popular developer barely counts.">`;
  for (const d of dev) {
    const both = d.cls !== 'other';
    s += `<line x1="${AX}" y1="${AY}" x2="${DX}" y2="${d.y}" class="ld-l ${d.cls}"/>`;
    if (both) s += `<line x1="${AX}" y1="${BY}" x2="${DX}" y2="${d.y}" class="ld-l ${d.cls}"/>`;
  }
  if (narrow) s += `<line x1="${AX}" y1="${AY + 16}" x2="${AX}" y2="${BY - 16}" class="ld-link"/>`;
  else {
    s += `<path d="M${AX - 4},${AY + 16} C ${AX - 70},${AY + 60} ${AX - 70},${BY - 60} ${AX - 4},${BY - 16}" class="ld-link"/>`;
    const my = (AY + BY) / 2;
    s += `<text x="${AX - 66}" y="${my - 6}" text-anchor="end" class="ld-k">Rarity-weighted</text><text x="${AX - 66}" y="${my + 12}" text-anchor="end" class="ld-b">score S ≥ ${P.core_surprise_min}</text><text x="${AX - 66}" y="${my + 28}" text-anchor="end" class="ld-k">→ linked</text>`;
  }
  for (const d of dev) s += `<circle cx="${DX}" cy="${d.y}" r="${d.r}" class="ld-d ${d.cls}"/><text x="${DX + d.r + 10}" y="${d.y - 2}" class="ld-t">${d.t}</text><text x="${DX + d.r + 10}" y="${d.y + 13}" class="ld-s">${d.s}</text>`;
  const lab = (y, t, below) => `<text x="${AX}" y="${below ? y + 34 : y - 22}" text-anchor="middle" class="ld-t">${t}</text>`;
  s += `<circle cx="${AX}" cy="${AY}" r="14" class="ld-store"/>${lab(AY, 'Store A', false)}<circle cx="${AX}" cy="${BY}" r="14" class="ld-store"/>${lab(BY, 'Store B', true)}`;
  if (narrow) s += `<text x="${AX + 10}" y="${(AY + BY) / 2 + 4}" class="ld-k" transform="rotate(-90 ${AX - 10} ${(AY + BY) / 2})" text-anchor="middle">linked</text>`;
  box.innerHTML = s + '</svg>';
}

// ================================================================ 2 · Chance
function secChance() {
  const N = SFR.nulls;
  const g = N.shuffled, k = N.shuffled_same_kind, c = N.shuffled_same_country, cc = N.shuffled_same_country_cat;
  const rb = robustness();
  return `
  <section id="s-chance">
    <h2><span class="sn">2</span>Could it be chance? Across ${NULL_RUNS} shuffled App Stores, nothing comparable appears</h2>
    <p>To check whether this much overlap could happen by accident, we randomly rewired the store–developer graph ${NULL_RUNS} times — keeping each store’s review count and each developer’s popularity roughly fixed — and ran Step 1’s link rule on every copy. Half of the runs only allowed swaps within the same country, or the same country and app category.</p>
    ${fig('fig-shuffle', `Groups found in the real data vs. ${NULL_RUNS} shuffled copies`, `Each tile is one shuffled copy of the App Store run through Step 1’s link rule. An empty tile means zero groups of 5+ stores.`, `<div id="shuffles"></div>`, `Source: ${repoLink('results/null_simulations.json')}.`)}
    <p>None of the 200 global or same-category shuffles produced a group of 5+ stores (averaging ${g.mean.toFixed(1)} and ${k.mean.toFixed(1)} links, against ${fmt(N.real.pairs)} in the real data). Even within the same country or country + category, only ${numWord(c.groups_runs_with_any + cc.groups_runs_with_any)} of ${c.runs + cc.runs} copies produced a single ${Math.max(c.group_stores_max, cc.group_stores_max)}-store group, compared to ${SUM.all_groups.stage1_groups} groups and 397 stores in the largest raw real component. This doesn’t assign a false-positive rate to every small group, but it confirms the large real overlap isn’t random noise (details in <a class="lnk" href="#/method#null">Method §4</a>).</p>
    <p><b>Alternative settings.</b> We re-ran the detector under ${rb.n} alternative settings, changing one at a time (${figRef('fig-robust')}). Every setting still finds networks: ${rb.netLo} to ${rb.netHi} of them, with ${fmt(rb.stLo)} to ${fmt(rb.stHi)} stores. Their share of five-star reviews stays between ${rb.lo}% and ${rb.hi}%, and the share of new apps with 10+ reviews at 30% or more between ${rb.newLo}% and ${rb.newHi}%.</p>
    ${fig('fig-robust', 'Stores found under each setting', 'The published settings first, then the alternatives, most stores first. Hover over a row for networks, reviews and five-star share.', `<div id="robust"></div>`, `Source: ${repoLink('results/sensitivity.csv')}.`)}
  </section>`;
}

// ================================================================ 3 · Networks
function secNetworks() {
  const g1 = groupStats(0, true), g2 = groupStats(1, true);
  const ng1 = netGroupRow(0), ng2 = netGroupRow(1);
  const excl = SUM.all_groups.excluded_groups || [];
  const exclTotal = sum(excl.map(x => x.total_stores));
  const n2Us = SUM.id_forensics.timezone_us_by_network[1];
  const nas = SUM.new_app_share;
  return `
  <section id="s-networks">
    <h2><span class="sn">3</span>${cap1(numWord(T.networks))} validated networks, two distinct operating styles</h2>
    <p><b>Network 1</b> is by far the largest: ${g1.n} stores listed in ${g1.countries.length} countries, reviewing ${ng1.developers} developers, mostly within a week of installing (${ng1.pct_le_7d}%). Its core is structurally cohesive (324 of 397 raw core stores stay connected if any single store is removed) while spanning several overlapping communities rather than proven to be one single operator; all ${numWord(SUM.said.network_stores)} caught stores that posted unpaid-review complaints live here. <b>Network 2</b> (${g2.n} stores) works completely differently: ${n2Us.us_stores} of its ${g2.n} stores are listed in the US, ${ng2.pct_ge_4w}% wait 4+ weeks after installing before giving five stars across ${n2Us.target_devs_control.target_devs_count} target developer accounts — while posting ${n2Us.sd_pct_asia_window.toFixed(0)}% of their ${n2Us.us_store_days} US store-days in the Asia daytime ID window (vs ${n2Us.sd_pct_midday_peak.toFixed(1)}% during the US midday peak). In Shopify’s ${ext(CITE.devThread, 'developer community thread on fake reviews')}, developers documented pitches advertising slow-dripped, aged-install reviews designed to evade spike filters.</p>
    ${excl.length ? `<p><b>Excluded Stage-1 clusters (${excl.length} groups, ${exclTotal} stores).</b> ${cap1(numWord(excl.length))} smaller Stage-1 groups did not clear our non-timing Stage-2 bar (no unpaid-review complaint, identical 5★ copy, or ≥30 off-hours US store-days) and are excluded from all headline numbers, store lists, and developer lists (and pseudonymized in <code>network_edges.csv</code>): ${excl.map((e, k) => `<b>Excl. ${String.fromCharCode(65 + k)}</b> (${e.total_stores} stores; ${e.target_devs_count} target devs: ${esc(e.target_dev_countries)})`).join('; ')}. Including all ${SUM.all_groups.stage1_groups} Stage-1 groups would bring the Oct–Nov new-app review share from ${p1(pct(nas.network, nas.total))} to ${p1(pct(nas.stage1_all_network, nas.total))}.</p>` : ''}
    ${fig('fig-map', `The ${fmt(T.stores)} stores in the two networks and the links between them`, `Each dot is a store, sized by its number of reviews. Each line connects two stores sharing ${P.min_shared_devs}+ rare developers (S ≥ ${P.core_surprise_min}). Hollow rings are peripheral stores; black outlines mark stores that posted unpaid-review complaints. Hover to see a store’s links; click to open it.`, `<div class="map-legend">${NET_IDS.map(id => `<a class="ml" href="#/network/${netNo(id)}" data-r="${id}" style="--c:${netColor(id)}"><i></i>${netName(id)}</a>`).join('')}</div><div id="ovnet" class="netbox"></div>`, SRC)}
    <div class="tbl" id="tbl-networks">
      ${tblHead('tbl-networks', `The ${numWord(T.networks)} validated networks`, `Core and peripheral stores together. Click a row for the network’s stores and every review. (The ${excl.length} unvalidated Stage-1 clusters are listed as aggregate rows on the Method page.)`)}
      <div class="tbl-wrap"><table class="t dense">
        <thead><tr><th>Network</th><th class="r">Stores</th><th class="r">Reviews</th><th class="r">Countries</th><th class="r">Within 7 days<br>of installing</th><th class="hide-m">Profile</th></tr></thead>
        <tbody>${NET_IDS.map(id => {
          const st = groupStats(id, true);
          const g = netGroupRow(id);
          return `<tr class="go" data-href="#/network/${netNo(id)}"><td class="nowrap">${netChip(id, { link: false })}</td><td class="r">${st.n}</td><td class="r">${fmt(st.reviews)}</td><td class="r">${st.countries.length}</td><td class="r">${g.pct_le_7d ? p0(+g.pct_le_7d) : ''}</td><td class="hide-m small">${esc(netNote(id))}</td></tr>`;
        }).join('')}</tbody>
      </table></div>
      <p class="fig-src">Source: ${repoLink('results/network_groups.csv')}.</p>
    </div>
  </section>`;
}

// ================================================================ 4 · Evidence the detector never used
function secEvidence() {
  const Wov = SUM.writing.app_month_overlap, five = SFR.five, same = SUM.captured.same_apps, TM = SUM.timing;
  const said = SUM.said, cs = complaintStats();
  const delNet = pct(same.network_removed, same.network_reviews), delOther = pct(same.other_removed, same.other_reviews);
  const d3 = TM.intra_by_degree.find(b => b.bucket === '3');
  const C = SFR.confessions.slice().sort((a, b) => (b.s >= 0) - (a.s >= 0) || a.d.localeCompare(b.d));
  const lead = SFR.confessions.find(c => c.id === LEAD_QUOTE) || C[0];
  const leadR = reviewById.get(lead.id);
  const leadPhone = lead.phones.length ? phoneShown(lead.b, lead.phones[lead.phones.length - 1]) : '';
  const leadClean = lead.b.replace(/\s*Contact:.*$/s, '').trim();
  const seen = new Map();
  for (const c of SFR.confessions) if (!seen.has(c.store + '|' + c.country)) seen.set(c.store + '|' + c.country, c);
  const storesAll = [...seen.values()].sort((a, b) => (b.s >= 0) - (a.s >= 0) || a.store.localeCompare(b.store));
  const nComplaints = s => SFR.confessions.filter(c => c.store === s.store && c.country === s.country).length;
  const ad = reviewById.get(AD_COPY_EXAMPLE);
  const dondoIdx = A.findIndex(a => a.h === 'dondo-ai');
  const ovN = Wov.network, ovE = Wov.everyone_weighted;
  const rows = [
    [`Reviewed after 1–6 days of using the app (same app × month, ${fmt(Wov.cells)} cells)`, ovN.pct_1_7_days, ovE.pct_1_7_days, `${(ovN.pct_1_7_days / ovE.pct_1_7_days).toFixed(1)}×`],
    ['Brochure phrasing (“useful option”, “for Shopify stores”… — same app × month)', ovN.pct_brochure, ovE.pct_brochure, `${(ovN.pct_brochure / ovE.pct_brochure).toFixed(1)}×`],
    ['Mentions customer support or the team (same app × month)', ovN.pct_support, ovE.pct_support, `${(ovE.pct_support / ovN.pct_support).toFixed(1)}× less`],
    [`Deleted from Shopify (wider ${SUM.captured.with_removed.stores}-store set, ${same.apps} apps)`, delNet, delOther, `${same.month_adjusted_ratio.toFixed(2)}× by month · ${same.same_app_ratio.toFixed(2)}× same app`],
  ];
  const maxV = Math.max(...rows.flatMap(r => [r[1], r[2]]));
  const fv = v => (v >= 10 ? p0(v) : p1(v));
  return `
  <section id="s-evidence">
    <h2><span class="sn">4</span>Checks Stage 1 never used</h2>
    <p>Ratings, text, timing, review IDs and deletions were never used as linking features in Stage 1. Stage 2 uses explicit unpaid-review complaints, identical 5-star copies, and ≥30 off-hours US store-days at the network level; day-level timing (§4.2) is strictly independent of both Stage 1 and Stage 2 (see <a class="lnk" href="#/method#detection">Method</a>).</p>

    <h3>4.1 Stores state paid-review deals went unpaid in public</h3>
    <p>${cap1(numWord(said.network_stores))} of the Tier 1 stores (all in Network 1) posted 1-star reviews (${said.network_reviews} reviews) explicitly stating that promised payment for completed review work went unpaid (${figRef('fig-quote')}). ${said.numbered_phone_reviews} of all ${said.total_reviews} complaints leave phone numbers (${said.distinct_phone_tokens} distinct numbers): ${said.pakistani_phone_reviews} leave a Pakistani mobile number, including stores listed in the US, the UK and the UAE, and ${numWord(said.shared_phone_tokens.length)} numbers repeat across two different store names (while ${numWord(said.no_phone_reviews)} complaints — on ${dondoIdx >= 0 ? appA(dondoIdx) : 'Dondo'} — leave no phone number). One additional review alleging solicitation without claiming unpaid work (<code>2451419</code>, edited to 5★ on Dec 5) is excluded from this count.</p>
    ${fig('fig-quote', 'A complaint posted as a one-star review', '', `<div class="review-fig">
        <div class="rf-h"><div>${lead.s >= 0 ? `<a href="#/store/${lead.s}">${esc(lead.store)}</a>` : `<b>${esc(lead.store)}</b>`}<span>${esc(lead.country)} · ${esc(lead.u)}</span></div><div class="rf-r">${starsSVG(1, 14)}<span>${leadR && leadR.e ? 'Edited ' : ''}${dL(lead.d)}</span></div></div>
        <blockquote>${markPhrases(rich(leadClean), ['for PKR 6,000', 'If the owner wants a 5-star review again, please clear my payment first.'])}</blockquote>
        <p class="rf-f">Phone number left in the review: <span class="tok">${esc(leadPhone)}</span> (masked)</p>
      </div>`, `Review on ${lead.a >= 0 ? appA(lead.a) : esc(lead.app)}. <a class="lnk" href="${onShopify(lead.id)}" target="_blank" rel="noopener">View it on Shopify ↗</a>`)}
    <p>We found ${said.total_reviews} such explicit unpaid-work complaints across ${cs.stores} stores (${`<a class="xref" href="#/#tbl-complainers" data-jump="tbl-complainers">Table ${tblNo('tbl-complainers')}</a>`}). Stage 1, which never reads review text, flagged ${said.network_stores} of those ${cs.stores} stores, all in Network 1. Because detection requires reviewing multiple developers — and ${said.stores_with_3p_devs} of the ${cs.stores} complaining stores reviewed 3+ developers — matching each complaining store on its exact developer count gives <b>${cs.expected.toFixed(2)} expected by chance</b> (observed is ${(said.network_stores / cs.expected).toFixed(1)}× matched expectation; a naive uniform draw across all ${fmt(SUM.corpus.period_stores)} stores gives ${cs.expectedUniform.toFixed(2)}). Note that any deal described in a 1-star review is solely the reviewer’s unverified claim (and 1-star complaints can also reflect retaliation when a developer refuses a pitch).</p>
    <div class="tbl" id="tbl-complainers">
      ${tblHead('tbl-complainers', 'Stores that posted explicit unpaid-review complaints', 'Display names shown on public Shopify review cards are unverified strings—not verified real-world businesses. Any deal alleged is solely the reviewer’s claim.')}
      <div class="tbl-wrap"><table class="t dense">
        <thead><tr><th>Store (review display name)</th><th>Listed country</th><th class="r">Complaints</th><th>In Tier 1</th></tr></thead>
        <tbody>${storesAll.map(c => `<tr${c.s >= 0 ? ` class="go" data-href="#/store/${c.s}"` : ''}><td class="nm">${esc(c.store)}</td><td>${esc(c.country)}</td><td class="r">${nComplaints(c)}</td><td>${c.s >= 0 ? `<b class="red">Yes</b> · ${groupName(c.s)}` : '<span class="muted">No</span>'}</td></tr>`).join('')}</tbody>
      </table></div>
    </div>
    <details class="more" id="quotes-box">
      <summary>Read all ${said.total_reviews} complaints</summary>
      <p class="muted small">Phone numbers are partly masked. Hover over one to highlight every review that left the same number.</p>
      <div class="quotes" id="quotes">${C.map(
        c => `<figure class="q" data-ph="${c.phones.join(' ')}"><blockquote>${rich(c.b)}</blockquote><figcaption>${storeRef(c.s, c.store, 'lnk strong')} · ${esc(c.country)} · on ${c.a >= 0 ? appA(c.a) : esc(c.app)} · ${dL(c.d)}${c.removed ? ' · since deleted' : ''} · <a class="lnk" href="${onShopify(c.id)}" target="_blank" rel="noopener">View on Shopify ↗</a></figcaption></figure>`
      ).join('')}</div>
      <p class="small">Shared numbers: ${said.shared_phone_tokens
        .map(p => {
          const sample = SFR.confessions.find(c => c.phones.includes(p.token));
          const shown = sample ? phoneShown(sample.b, p.token) : p.token;
          return `<span class="tok" data-p="${p.token}">${esc(shown)}</span> ${p.stores.map(k => esc(k.split(' @ ')[0])).join(' and ')}`;
        })
        .join('; ')}.</p>
    </details>

    <h3>4.2 How they review</h3>
    <p>Because dates played no part in Stage 1 or Stage 2, timing is a strictly independent check (${figRef('fig-gap')}). Among stores that reviewed 3 or more developers, the median gap between consecutive developers is ${TM.intra_tier1.median_days.toFixed(0)} days for network stores and ${TM.intra_others.median_days.toFixed(0)} days for all others.${d3 ? ` The gap holds at equal activity: among stores that reviewed exactly 3 developers, ${d3.network.median_days.toFixed(0)} days against ${d3.others.median_days.toFixed(0)}.` : ''} On validated core links, both stores review the same developer within 7 days <b>${TM.overall_cross.le7d_pct.toFixed(1)}%</b> of the time, against <b>${TM.ordinary_3p_dev_pairs.le7d_pct.toFixed(1)}%</b> for ${fmt(TM.ordinary_3p_dev_pairs.pairs)} ordinary non-Tier-1 store pairs that also share 3+ developers (and ${TM.overall_cross.null_le7d_pct.toFixed(1)}% in a date-shuffled baseline, ${TM.overall_cross.ratio_vs_null.toFixed(2)}×; ordinary pairs themselves show ${TM.ordinary_3p_dev_pairs.ratio_vs_null.toFixed(2)}× under the same permutation, which is why timing is not used as a Stage-2 gate). Because a retired first version of the detector used dates, the <a class="lnk" href="#/method#timing">Method page</a> also tests timing strictly on Network 1 links that version never saw.</p>
    ${fig('fig-gap', 'Median gap between a store’s reviews of one developer and the next', `Stores that reviewed 3 or more developers since January 2025: ${fmt(TM.intra_tier1.stores_k3p)} network stores, ${fmt(TM.intra_others.stores_k3p)} others.`, `<div id="gaps"></div>`, `Source: ${repoLink('results/timing_check.csv')}.`)}
    ${fig('fig-compare', 'Descriptive writing, install-age, and deletion profile (holding app × month fixed)', `Writing & install-age rows compare five-star reviews (≥40 chars) strictly within the ${fmt(Wov.cells)} overlapping (app, calendar-month) cells, weighting ordinary rates to Tier 1 cell counts (${fmt(Wov.network_reviews_covered)} network reviews covered).`, `<div class="cmp">${rows
      .map(
        ([l, a, b, x]) => `<div class="cmp-r"><div class="cmp-l">${l}<span class="cmp-x">${x}</span></div>
          <div class="cmp-b red"><i style="width:${((100 * a) / maxV).toFixed(1)}%"></i><b>${fv(a)}</b></div>
          <div class="cmp-b gray"><i style="width:${((100 * b) / maxV).toFixed(1)}%"></i><b>${fv(b)}</b></div></div>`
      )
      .join('')}</div><div class="legend"><span><i class="sw red"></i>Network stores</span><span><i class="sw gray"></i>Ordinary stores</span></div>`, `Descriptive only: brochure phrases were compiled from recurring wording observed in network reviews, and controlling for exact app and month narrows differences to 1.2–1.6×. Deletions use the wider ${SUM.captured.with_removed.stores}-store removed-inclusive set on ${same.apps} fully checked apps (${fmt(same.network_reviews)} vs ${fmt(same.other_reviews)} reviews): ${same.raw_ratio.toFixed(2)}× pooled, ${same.month_adjusted_ratio.toFixed(2)}× stratified by calendar month, ${same.same_app_ratio.toFixed(2)}× within the same app (MH OR ${same.mantel_haenszel_or.toFixed(2)}), and ${same.same_app_month_ratio.toFixed(2)}× within app × month — removals cluster heavily by app (see <a class="lnk" href="#/method#deletions">Method</a>). A 404 does not say who removed a review.`)}
    <p>Shopify labels every review with how long the store had used the app (${figRef('fig-install')}). Within overlapping app × month cells, network stores post after 1–6 days ${ovN.pct_1_7_days.toFixed(1)}% vs ${ovE.pct_1_7_days.toFixed(1)}% and use brochure phrasing ${ovN.pct_brochure.toFixed(1)}% vs ${ovE.pct_brochure.toFixed(1)}%.${ad && ad.b ? ` A typical example: “${esc(ad.b.trim())}”` : ''} Because these writing differences narrow to ~1.3–1.6× once app and month are held fixed, we treat style purely as descriptive context rather than proof.</p>
    ${fig('fig-install', 'How long stores had used the app before reviewing it', 'Share of five-star reviews (all 2025+ apps), by the time-using-the-app label Shopify shows on each review.', `<div class="legend top"><span><i class="sw red"></i>Network stores</span><span><i class="sw gray"></i>All other stores</span></div>${installChart()}`, SRC)}
    <p><b>Rating and tone.</b> ${pc(T.five_star, T.reviews)} of their reviews are five stars (all other stores: ${pc(five.others[1], five.others[0])}). Within overlapping app × month cells, ${p1(ovN.pct_thanks)} say “thank you” or “thanks” (others: ${p1(ovE.pct_thanks)}), and ${p0(ovN.pct_exclam)} use an exclamation mark (others: ${p0(ovE.pct_exclam)}). They wrote only ${SFR.oneStar.length} one-star reviews: ${SUM.one_star_totals.confessions} are explicit unpaid-review complaints, ${SUM.one_star_totals.raid_or_dispute} hit apps targeted by coordinated low-rating bursts or tied to a payment dispute, and ${SUM.one_star_totals.unpaid_install_or_incentive} report unpaid bulk-install work, an incentive, or solicitation.</p>

    ${secSync()}
  </section>`;
}
const instLate = () => {
  const o = SFR.install.others;
  return pct(o[o.length - 2] + o[o.length - 1], sum(o));
};

function bindQuotes() {
  const sec = $('#quotes-box');
  if (!sec) return;
  const box = $('#quotes', sec);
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
  sec.addEventListener('mouseout', e => e.target.closest('[data-p]') && off());
}

// ---------------------------------------------------------------- 4.3 synchronised and copied
function findRewordedTrio() {
  const cands = SFR.trio.filter(t => t.all3 && t.span != null && t.span <= 1);
  let best = null;
  for (const t of cands) {
    const rv = t.cells.map(c => reviewById.get(c[2]));
    if (rv.some(r => !r || !r.b)) continue;
    const html = sharedWording(rv.map(r => r.b));
    const share = sum(html.map(h => (h.match(/<mark>([^<]*)<\/mark>/g) || []).join('').length));
    if (!best || share > best.share) best = { t, rv, html, share };
  }
  return best;
}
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
  const gap = c.days === 0 ? 'same day' : `${c.days} ${c.days === 1 ? 'day' : 'days'} apart`;
  return `<div class="copy">
    <p class="copy-top">On ${c.a >= 0 ? appA(c.a) : esc(c.app)} · identical text, ${gap}</p>
    <blockquote class="copy-q">${rich(c.sides[0].b.trim())}</blockquote>
    <p class="copy-sides">${c.sides.map(sd => `${sd.s >= 0 ? `<a class="lnk strong" href="#/store/${sd.s}">${esc(sN(sd.s))}</a>` : `<b>${esc(sd.store)}</b>`} (${esc(sd.country)}, ${dL(sd.d)}, ${esc(sd.u || 'time using the app not shown')}, <a class="lnk" href="${onShopify(sd.id)}" target="_blank" rel="noopener">view ↗</a>)`).join(' and ')}</p>
  </div>`;
}
function secSync() {
  const tr = SUM.trio;
  const same = SFR.trio.filter(t => t.same);
  const sameUned = same.filter(t => t.h !== 'thunder-upsells');
  const sameEd = same.filter(t => t.h === 'thunder-upsells');
  const reword = findRewordedTrio();
  const rwDs = reword ? reword.rv.map(r => r.d).sort() : null;
  const rwSame = rwDs && rwDs[0] === rwDs[2];
  const rwRange = rwDs ? (rwSame ? dL(rwDs[0]) : rwDs[0].slice(0, 7) === rwDs[2].slice(0, 7) ? `${dS(rwDs[0])}–${+rwDs[2].slice(8, 10)}, ${rwDs[0].slice(0, 4)}` : `${dS(rwDs[0])}–${dS(rwDs[2])}, ${rwDs[2].slice(0, 4)}`) : '';
  const ident = sortedIdenticalPairs();
  const [a, b, c] = SFR.trioKeys;
  const totalTrio = sum(tr.stores.map(s => s.reviews));
  const sunnah = SFR.hops.find(h => h.name === 'The Sunnah Store');
  return `
    <h3>4.3 Synchronised and copied reviews</h3>
    <p>${storeA(a)}, ${storeA(b)} and ${storeA(c)}, all in ${netName(S[a].net)}, present as three unrelated shops listed in the US. Since mid-2026 they have posted ${totalTrio} reviews between them, every one five stars. They reviewed the same ${tr.shared_by_all} apps, ${tr.all3_within_7_days} of them within a week of each other (${figRef('fig-trio')}). On ${numWord(tr.all3_same_day_unedited)} apps (${sameUned.map(t => (t.a >= 0 ? appA(t.a) : esc(t.name))).join(' and ')}), all three posted unedited reviews on the exact same day reporting identical time using the app; on a third (${sameEd.map(t => (t.a >= 0 ? appA(t.a) : esc(t.name))).join(', ')}), all three originally posted Oct 24–26 and then edited on the exact same day (Oct 30).</p>
    ${fig('fig-trio', `Three stores, the ${tr.shared_by_all} apps they all reviewed`, 'Each line joins the three stores’ reviews of one app. Hover over a line to see the app.', `<div id="trio"></div><div class="legend"><span><i class="sw-line red"></i>All three within 7 days</span><span><i class="sw-line dark"></i>Same displayed date</span><span><i class="sw-line gray"></i>More than 7 days apart</span></div>`, SRC)}
    ${reword
      ? `<p>Their wording overlaps too. On ${rwRange}, all three reviewed ${reword.t.a >= 0 ? appA(reword.t.a) : esc(reword.t.name.split(':')[0])} (${figRef('fig-wording')}).</p>
      ${fig('fig-wording', `Their three reviews of one app, posted ${rwSame ? 'on the same day' : 'within two days'}`, 'Highlighted passages appear word for word in at least one of the other two reviews.', `<div class="reword-grid">${reword.rv
        .map(
          (r, k) => `<div class="rw"><p class="rw-h"><a href="#/store/${r.s}">${esc(sN(r.s))}</a> · ${dS(r.d)} · ${esc(r.u)}</p><blockquote>${reword.html[k]}</blockquote><a class="rw-v" href="${onShopify(r.id)}" target="_blank" rel="noopener">View on Shopify ↗</a></div>`
        )
        .join('')}</div>`, SRC)}`
      : ''}
    <p>In <b>${SUM.copies.network.identical} cases</b> (${SUM.captured.copies.identical} counting deleted reviews), two network stores posted the exact same five-star review on the same app within two weeks, often under different countries (${figRef('fig-copy')}). We show these as concrete examples rather than a pooled multiplier across apps, since app mix skews cross-app ratios (details in <a class="lnk" href="#/method#detection">METHODOLOGY §7.2</a>).</p>
    ${fig('fig-copy', 'The same review, word for word, from two stores in different countries', 'Note: at least two Shopify accounts share the display name “Thrift store” in this snapshot.', `${copyCardHTML(ident[0])}
      <details class="more" id="morePairs"><summary>Show all ${ident.length} identical pairs</summary><div class="pairs-all"></div></details>`, `${SUM.copies.network.identical} identical pairs of reviews between network stores (${SUM.captured.copies.identical} counting deleted reviews). Source: ${repoLink('results/verbatim_copies.csv')}.`)}
    ${sunnah ? `<p><b>Same name, two countries.</b> Two store names appear under two different countries inside Network 1 itself: <b>The Sunnah Store</b> operates simultaneously under Bangladesh (62 reviews) and the UK (50 reviews), reviewing 38 of the exact same apps, often minutes apart; and <b>Elitesouq</b> appears under the UAE (including an unpaid-review complaint) and the US (12 reviews). <a class="lnk" href="#/method#hops">Details</a>.</p>` : ''}
    ${secClock()}`;
}

function secClock() {
  const idf = SUM.id_forensics;
  if (!idf) return '';
  const tz1 = idf.timezone_us_by_network[0];
  const tz2 = idf.timezone_us_by_network[1];
  const usBase = idf.timezone_baseline_countries['United States'];
  const pods = idf.operator_pods;
  const crT = idf.cross_store_b2b_small_apps.both_tier1;
  const crO = idf.cross_store_b2b_small_apps.neither_tier1;
  const inT = idf.intra_store_rapid_3p_devs.tier1;
  const inO = idf.intra_store_rapid_3p_devs.others;
  const inN2 = idf.intra_store_rapid_3p_devs.by_network[1];
  const ed = idf.edited_recovery;
  const edAll = ed.all_2025_plus;
  const topPods = (SFR.operatorPods || []).slice(0, 4);
  return `
    <h3>4.4 What Shopify’s review IDs reveal: daily ID position, bursts, and co-firing pairs</h3>
    <p>Public review pages show only the calendar date, not the time of day — and overwrite that date when a review is edited. Every review across the entire Shopify App Store, however, gets a single sequential ID number (<code>/reviews/&lt;id&gt;</code>) that rises by roughly one per minute on average (${idf.calibration.by_year[1].avg_ids_per_min}/min in 2026; ${idf.calibration.monotonic_unedited_2025_plus.monotonic_pct}% monotonic with date). Winter-vs-summer shifts are consistent with a DST-observing date boundary such as midnight Eastern Time (with a ~2-hour publication delay seen on crawler timestamps; see <a class="lnk" href="#/method#idclock">Method §7</a>). Crucially, every comparison below uses the exact same daily ID-sixth scale against real country baselines, with no assumed clock-hour calibration, and collapses each US store’s same-day reviews to <b>distinct store-days</b>:</p>
    <ul>
      <li><b>“United States” store-days on off-hours schedules (${figRef('fig-clock')}).</b> <b>Network 2</b>’s US stores post only <b>${tz2.sd_pct_midday_peak}%</b> of their ${tz2.us_store_days} US store-days during the US midday peak ID window (3/6–5/6) vs <b>${usBase.sd_pct_midday_peak}%</b> for ordinary US store-days, and <b>${tz2.sd_pct_asia_window}%</b> in the Asia daytime ID window (matching real China store-days at ${idf.timezone_baseline_countries['China'].sd_pct_asia_window}% and Hong Kong at ${idf.timezone_baseline_countries['Hong Kong SAR'].sd_pct_asia_window}%; only ${tz2.target_devs_control.other_stores} other US stores reviewed its ${tz2.target_devs_control.target_devs_count} target developers, following the same off-hours pattern at ${tz2.target_devs_control.other_pct_asia_window}%). Strictly on its ${tz1.target_devs_control.target_devs_count} target developers, <b>Network 1</b>’s US store-days post <b>${tz1.target_devs_control.net_pct_early_third}%</b> vs <b>${tz1.target_devs_control.other_pct_early_third}%</b> in the early-third window (matching Pakistan store-days at ${idf.timezone_baseline_countries['Pakistan'].sd_pct_early_third}%).</li>
      <li><b>Minute-level bursts and back-to-back global IDs.</b> Among stores reviewing 3+ developers, network stores review two unrelated developers within 5 global IDs <b>${(inT.pct_le5 / inO.pct_le5).toFixed(0)}×</b> as often (${inT.pct_le5}% vs ${inO.pct_le5}%). <b>Network 2</b> hits <b>${inN2.pct_le5}%</b> within 5 IDs (same-day median: <b>${inN2.med_did_sameday} IDs</b>). Across different stores on the same small app, two network stores receive <b>literally consecutive global IDs (Δid = 1)</b> — zero other reviews anywhere on Shopify in between — <b>${crT.eq1} times</b> (${crT.pct_eq1}% vs ${crO.pct_eq1}%).</li>
      <li><b>Co-firing store pairs (tested against schedule-preserving nulls).</b> ${pods.real_pairs} pairs of stores (${pods.real_stores} stores in ${pods.real_pods} clusters) posted within 15 global IDs on <b>3 or more separate days</b> (vs ${pods.null_pairs_mean.toFixed(1)} redrawing from the global daily pool). Holding each network’s exact intra-day ID timestamps fixed and shuffling only store identities (${pods.schedule_shuffles} trials each), pairing <i>beyond</i> shared posting hours is established in <b>Network 1</b> (<b>${pods.real_pairs_by_network['0']} pairs</b> — ${pods.real_diff_dev_by_network['0']} on different developers, ${pods.real_5p_day_by_network['0']} on 5+ days — vs <b>${pods.sched_intact_by_network['0'].toFixed(1)}–${pods.sched_slot_by_network['0'].toFixed(1)}</b> null; note conditioning further on exact app absorbs much of the excess, so this establishes pairing beyond the network’s daily schedule rather than proving one human operator per pair). Network 2 (${pods.real_pairs_by_network['1']} vs ${pods.sched_intact_by_network['1'].toFixed(1)}–${pods.sched_slot_by_network['1'].toFixed(1)}) does not exceed its schedule null. ${topPods.length ? `Top Network 1 display-key pairs (note “Thrift store @ US” holds multiple accounts): ${topPods.map(([a, b, dd, , , avg]) => `${storeA(a)} (${esc(shortC(S[a].country))}) ↔ ${storeA(b)} (${esc(shortC(S[b].country))}): ${dd} separate days, avg Δid ${avg}`).join('; ')}.` : ''}</li>
      <li><b>Original dates of edited complaints.</b> Because a review’s ID never changes on edit, it recovers when edited reviews were originally written (requiring <code>edited = True</code>): <b>${ed.confessions_shifted_count} of the ${ed.confessions_total} paid-review complaints</b> are currently 1 star and were edited 1–${ed.confessions_max_delay_days} days after their ID-implied creation date (the snapshot holds only the latest rating, not earlier star history). Among 1-star reviews originally posted in 2025+, Tier 1 1-star reviews are edited 14+ days later ${(ed.tier1.pct_1star_shift_14p / ed.others.pct_1star_shift_14p).toFixed(1)}× as often (${ed.tier1.pct_1star_shift_14p}%, ${ed.tier1.n_1star_shift_14p} of ${ed.tier1.n_1star}, vs ${ed.others.pct_1star_shift_14p}%)${edAll ? `; across all 2025+ live 1-star reviews including pre-2025 edits, ${(edAll.tier1.pct_1star_shift_14p / edAll.others.pct_1star_shift_14p).toFixed(1)}× (${edAll.tier1.pct_1star_shift_14p}% vs ${edAll.others.pct_1star_shift_14p}%)` : ''}.</li>
    </ul>
    ${fig('fig-clock', 'When “United States” stores post across each day’s review-ID span', 'Share of unedited reviews in each sixth of the day’s global review IDs (0–1/6 through 5/6–1). Ordinary US stores peak in 3/6–5/6; Network 1 and Network 2 “US” stores follow off-hours curves closely resembling Pakistan and China.', `<div id="clock"></div><div class="legend"><span><i class="sw-line" style="border-top-style:dashed;border-color:#7a7f8a"></i>Ordinary US stores</span><span><i class="sw-line" style="border-top-style:dotted;border-color:#b4bac6"></i>Real China stores (ref.)</span><span><i class="sw-line" style="border-color:${netColor(0)}"></i>Network 1 “US” stores</span><span><i class="sw-line" style="border-color:${netColor(1)}"></i>Network 2 “US” stores</span></div>`, `Unedited 2025–2026 reviews with valid intra-day ID position; no clock-hour calibration assumed. Store-day and target-developer breakdowns are in <a class="lnk" href="#/method#idclock">Method §7</a>. ${SRC}`)}
    ${secCampaigns()}`;
}

function secCampaigns() {
  const camp = SUM.campaigns;
  if (!camp) return '';
  const cat = camp.catalog, n1 = cat.by_network['0'], n2 = cat.by_network['1'];
  const r1 = camp.regularity_vs_matched_organic['0'], r2 = camp.regularity_vs_matched_organic['1'];
  const cap = camp.network2_vs_bernoulli_cap, dow = camp.day_of_week;
  const sp = camp.local_spillover_mature, inst1 = camp.install_cohort_mature['0'], inst2 = camp.install_cohort_mature['1'];
  const dripEx = camp.examples.net1_drip_feed[0];
  const burstEx = camp.examples.net1_bursty[0];
  const rampEx = camp.examples.net1_batch_install_ramp[0];
  const appLink = h => {
    const idx = A.findIndex(a => a.h === h);
    return idx >= 0 ? appA(idx) : `<code>${esc(h)}</code>`;
  };
  return `
    <h3>4.5 Bounded campaigns: drip-feeds, batch dumps, and flat weekends</h3>
    <p>Given the two validated networks, splitting each app’s Tier 1 timeline on quiet gaps of ≥${camp.params.gap_days} days (using ID-recovered original dates) yields <b>${fmt(cat.total_campaigns)} bounded campaigns</b> of ≥${camp.params.min_reviews} reviews, accounting for <b>${cat.total_campaign_reviews_pct}%</b> (${fmt(cat.total_campaign_reviews)}) of all live Tier 1 reviews (${n1.campaigns} in Network 1 across ${n1.apps} apps; ${n2.campaigns} stretches in Network 2 across ${n2.apps} apps). In Network 1, <b>${n1.short_blast_pct}%</b> finish in ≤7 days (vs ${cat.organic_short_blast_pct}% of organic waves), <b>${n1.multi_wave_apps} apps</b> show 2–${n1.max_waves_on_app} distinct re-order waves separated by quiet gaps of 14–189 days, and <b>${cat.developer_level['0'].multi_app_developers_5p} multi-app developers</b> show coordinated sweeps across multiple apps. Strictly on ${sp.apps_tested} mature Network 1 apps (launched ≥60 days prior), non-Tier-1 reviews jump <b>${sp.spillover_ratio}×</b> inside the detected Tier 1 campaign dates compared with the same app’s local ±${sp.flank_days_each_side}-day flanking window (${sp.inside_rate_per_100d} vs ${sp.flank_rate_per_100d} per 100 days), showing the campaign windows pull in undetected single-app or below-threshold stores too.</p>
    <p><b>Even drip-feed vs. batch dumps (${figRef('fig-campaigns')}).</b> Matching every campaign (N ≥ ${camp.params.regularity_min_n}, span ≥ ${camp.params.regularity_min_span_days}d) against five nearest organic waves of the same size and duration exposes two distinct operating styles:</p>
    <ul>
      <li><b>Network 2 = strict ≤1/day drip-feed.</b> All ${cap.waves_fano_lt_092} of ${cap.waves} stretches have daily Fano ≤ ${cap.max_fano_observed} (median <b>${r2.metrics.fano_daily.net_median.toFixed(2)}</b> vs ${r2.metrics.fano_daily.org_median.toFixed(2)} matched organic, p = ${r2.metrics.fano_daily.mwu_p}; <b>${r2.metrics.unique_days_pct.net_median}%</b> unique days vs ${r2.metrics.unique_days_pct.org_median}%), matching a simulated ≤1 review/app/day Bernoulli cap (gap CV ${cap.median_cv_obs} observed vs ${cap.median_cv_bernoulli_1day} cap vs ${cap.median_cv_uniform} uniform).</li>
      <li><b>Network 1 = bimodal marketplace.</b> Slightly flatter than matched organic bursts overall (median Fano <b>${r1.metrics.fano_daily.net_median.toFixed(2)}</b> vs ${r1.metrics.fano_daily.org_median.toFixed(2)}, p = ${r1.metrics.fano_daily.mwu_p}), it splits between paced drip-feeds (<b>${r1.fano_buckets_net.pct_drip_lt075}%</b> with Fano &lt; 0.75 vs ${r1.fano_buckets_org.pct_drip_lt075}% organic — e.g., ${appLink(dripEx.app_handle)}: ${dripEx.network_reviews} reviews across ${dripEx.window_days} consecutive days, Fano ${dripEx.fano_daily}) and multi-worker task dumps (<b>${r1.fano_buckets_net.pct_burst_gt125}%</b> with Fano &gt; 1.25 — e.g., ${appLink(burstEx.app_handle)}: ${burstEx.network_reviews} reviews in ${burstEx.window_days} days, up to ${burstEx.max_per_day}/day, Fano ${burstEx.fano_daily}).</li>
      <li><b>Weekends &amp; batch-install staircases.</b> Organic merchants drop by half on Sat–Sun (${dow.organic_us.weekend_pct}% overall; ${r1.metrics.weekend_pct.org_median}% median per matched wave). Network 1 posts flat 7 days a week (<b>${dow.net0.weekend_pct}%</b> overall; <b>${r1.metrics.weekend_pct.net_median}%</b> per wave), while Network 2 dips on Friday–Saturday and rebounds Sunday night in the late ID band (${dow.net2_by_id_band.late_sixth[4]} Friday → ${dow.net2_by_id_band.late_sixth[6]} Sunday = Monday morning China/HK). On mature apps, implied install dates (<code>date − usage</code>) collapse to ~1× the review window vs ${inst1.metrics.install_spread_ratio.org_median.toFixed(1)}× organic, with linear batch-install ramps in Network 2 (median r = +${inst2.metrics.usage_date_corr.net_median.toFixed(2)}) and Network 1 drip campaigns like ${appLink(rampEx.app_handle)} (r = +${rampEx.usage_date_corr.toFixed(2)}).</li>
    </ul>
    ${fig('fig-campaigns', 'Day-of-week posting rhythm and within-campaign spacing', 'Left: share of 2025+ live reviews by ID-recovered day of week. Right: daily Fano factor (Var/Mean; <1 = evenly spread, >1 = bursty) vs. window length for all campaigns with N ≥ 8 and ≥ 8 days. Click any dot to open the app.', `<div id="campaigns-fig"></div><div class="legend"><span><i class="sw-line" style="border-top-style:dashed;border-color:#7a7f8a"></i>Ordinary US stores</span><span><i class="sw dot" style="background:${netColor(0)}"></i>Network 1</span><span><i class="sw dot" style="background:${netColor(1)}"></i>Network 2</span></div>`, `Browse all ${fmt(cat.total_campaigns)} campaigns on the <a class="lnk" href="#/campaigns">Campaigns</a> page; full tests and standalone-detection boundary check in <a class="lnk" href="#/method#campaigns">Method §8</a>. Source: ${repoLink('results/campaigns.csv')}.`)}`;
}

// ================================================================ 5 · Who is affected
function secImpact() {
  const ex = SUM.example_app;
  const exi = A.findIndex(a => a.h === ex.handle);
  const a = A[exi];
  const cut = dayOf('2026-01-01');
  const before = a.series.v.filter(p => p[0] < cut).length;
  const years = (cut - dayOf(a.launched)) / 365.25;
  const yN = years % 1 >= 0.5 ? Math.ceil(years) : Math.floor(years);
  const yrStr = `${years % 1 >= 0.5 ? 'nearly ' : ''}${numWord(yN)}`;
  const short = esc(ex.name.split(':')[0]);
  const bfs = SUM.bfs_2026;
  const c26 = SUM.cohort.find(c => c.year === 2026);
  const c26Non = (SUM.cohort_non_net_10p || []).find(c => c.year === 2026);
  const c26Det = SUM.cohort_2026_detail || {};
  const c26Sep = (SUM.cohort_sep_2026 || []).find(c => c.year === 2026);
  const sepOld = (SUM.cohort_sep_2026 || []).filter(c => c.year < 2026 && c.apps).map(c => pct(c.leaning, c.apps));
  const n26 = SFR.new2026 || { listed: 0, listedZero: 0 };
  const old = olderRange();
  const monthsListed = Object.fromEntries(SFR.monthly.map(x => [x.m, x.listed != null ? x.listed : x.n]));
  const monthsDelisted = Object.fromEntries(SFR.monthly.map(x => [x.m, x.delisted || 0]));
  const cap = SUM.captured.published_set;
  const nas = SUM.new_app_share;
  const partialMonth = SUM.corpus.last.slice(0, 7);
  const partialN = (SFR.monthly.find(x => x.m === partialMonth) || {}).n || 0;
  return `
  <section id="s-impact">
    <h2><span class="sn">5</span>New apps are hit hardest — with both cohort cuts side by side</h2>
    <p>${n26.listed ? `Most new apps have no reviews at all: ${p0(pct(n26.listedZero, n26.listed))} of the ${fmt(n26.listed)} launched in 2026. ` : ''}Among the ${c26.apps} apps launched in 2026 with 10+ total live reviews, <b>${c26.leaning} (${p1(pct(c26.leaning, c26.apps))})</b> get at least 30% of their reviews from Tier 1 stores, and ${c26.majority} get half or more — <b>${c26Det.leaning_lt10_non_net} of those ${c26.leaning} apps would not reach 10 reviews without network reviews</b> (${c26Det.leaning_lt5_non_net} have fewer than 5 non-network reviews). Requiring <b>10+ reviews from stores outside Tier 1</b> gives <b>${c26Non.leaning} of ${c26Non.apps} (${p1(pct(c26Non.leaning, c26Non.apps))})</b>. Among apps launched between ${old.y0} and ${old.y1}, ${p1(old.lo)} to ${p1(old.hi)} got ≥30% of their 2026 reviews from them (${figRef('fig-cohort')}).</p>
    ${fig('fig-cohort', 'Apps with at least 30% of their 2026 reviews from network stores, by launch year', 'Apps with 10 or more reviews in 2026. Below each bar: apps at 30% or more, out of all apps counted.', `<div id="cohorts"></div>`, `Source: ${repoLink('results/cohorts.csv')}.`)}
    <div class="tbl" id="tbl-monthly-share">
      ${tblHead('tbl-monthly-share', 'Monthly Tier 1 review share on apps launched in 2026', `Oct–Nov (${p1(pct(nas.network, nas.total))}) is the highest two-month window of 2026 (all 2026: ${nas.windows.all_2026.share_pct}%). Fitting the detector strictly before Oct 1 yields ${nas.pre_oct_holdout.validated_stores} pre-Oct stores accounting for ${nas.pre_oct_holdout.oct_nov_share_pct}% of Oct–Nov reviews.`)}
      <div class="tbl-wrap"><table class="t dense">
        <thead><tr><th>Month (2026)</th><th class="r">Live reviews on 2026 apps</th><th class="r">From Tier 1</th><th class="r">Share</th><th class="r">Strongly corroborated</th></tr></thead>
        <tbody>${(nas.monthly_2026 || []).map(r => `<tr${r.month === '2026-10' || r.month === '2026-11' ? ' class="base"' : ''}><td>${mS(r.month + '-01')}${r.partial ? ' <span class="k">(Dec 1–4)</span>' : ''}</td><td class="r">${fmt(r.total)}</td><td class="r"><b>${fmt(r.network)}</b></td><td class="r"><b>${r.share_pct.toFixed(1)}%</b></td><td class="r">${fmt(r.corroborated)} <span class="k">(${r.corroborated_pct.toFixed(1)}%)</span></td></tr>`).join('')}
        <tr class="base"><td><b>All 2026 (Jan–Dec 4)</b></td><td class="r"><b>${fmt(nas.windows.all_2026.total)}</b></td><td class="r"><b>${fmt(nas.windows.all_2026.network)}</b></td><td class="r"><b>${nas.windows.all_2026.share_pct.toFixed(1)}%</b></td><td class="r">—</td></tr></tbody>
      </table></div>
      <p class="fig-src">Retrospective membership at the ${dL(SNAP)} snapshot; across all apps in Oct–Nov the share is ${nas.windows.all_apps_oct_nov.share_pct}%. Source: ${repoLink('results/summary.json')}.</p>
    </div>
    <p>The same concentration appears on Shopify’s quality badge (${figRef('fig-badge')}). Built for Shopify requires at least five reviews and a minimum recent rating (${ext(CITE.bfsRules, 'Shopify’s requirements')}). Counting apps with <b>≥30% and ≥5 reviews</b> from Tier 1 stores: <b>${bfs.leaning} of ${bfs.total_10p} (${p1(pct(bfs.leaning, bfs.total_10p))})</b> Built for Shopify apps launched in 2026 with 10+ total reviews qualify (${bfs.leaning_no_min5} without the 5-review minimum), or <b>${bfs.non_net_10p_leaning} of ${bfs.non_net_10p_total} (${p1(pct(bfs.non_net_10p_leaning, bfs.non_net_10p_total))})</b> requiring 10+ non-network reviews. Across all ${fmt(SUM.apps_counts.bfs_total)} badge holders, ${SUM.apps_counts.leaning_bfs} meet ≥30% and ≥5 reviews (${SUM.apps_counts.leaning_bfs_no_min5} without ≥5) and ${SUM.apps_counts.bfs_any} have at least one such review. Shopify’s rules prohibit fake and incentivised reviews (${ext(CITE.storeRules, 'App Store requirements')}). These counts measure review volume share — we have not checked whether any app received the badge before or after its network reviews, or whether its displayed rating would change without them.</p>
    ${fig('fig-badge', 'Apps launched in 2026 with 10+ total reviews, one square per app', 'Built for Shopify counts also require ≥5 Tier 1 reviews. Requiring 10+ non-network reviews: ' + c26Non.leaning + '/' + c26Non.apps + ' all 2026 apps; ' + bfs.non_net_10p_leaning + '/' + bfs.non_net_10p_total + ' BFS apps.', `<div class="waffles">
        <div><p class="wf-t"><b>${c26.leaning}</b> of ${c26.apps} apps</p>${waffle(c26.apps, c26.majority, c26.leaning, 25)}</div>
        <div><p class="wf-t"><b>${bfs.leaning}</b> of ${bfs.total_10p} Built for Shopify apps</p>${waffle(bfs.total_10p, bfs.majority, bfs.leaning, 25)}</div>
      </div><div class="legend"><span><i class="sw red"></i>Half or more of the app’s reviews from network stores</span><span><i class="sw pink"></i>30% to 50%</span><span><i class="sw light"></i>Under 30%</span></div>`, `Source: ${repoLink('results/bfs_apps.csv')}, ${repoLink('results/cohorts.csv')}.`)}
    <h3>One app: ${before} reviews in ${yrStr} years, then ${ex.reviews_in_2026_11} in a single month</h3>
    <p>${short} launched in ${ex.launched_on.slice(0, 4)}. By the end of 2025 it had ${before} reviews${ex.one_star_before_2026 ? `, ${ex.one_star_before_2026} of them one-star` : ''}. In November 2026 it received ${ex.reviews_in_2026_11}, and ${ex.network_reviews_in_2026_11} of those came from network stores (${figRef('fig-app')}). At the ${dL(SNAP)} snapshot, Shopify rated it ${ex.rating.toFixed(1)} stars (its overall rating weights recent reviews more heavily, ${ext(CITE.rating, 'Shopify’s documentation')}, so the November burst outweighed the older one-star reviews; listings can change afterward). Receiving these reviews does not show that the developer bought them.</p>
    ${fig('fig-app', `Every live review of ${short} (as of ${dL(SNAP)})`, 'Each dot is one review live at capture. Hover over a dot to read who wrote it.', `<div id="exapp"></div><div class="legend"><span><i class="sw dot red"></i>From network stores</span><span><i class="sw dot gray"></i>From all other stores</span><span><i class="sw dot hollow"></i>1 or 2 stars</span></div>`, `${SRC} <a class="lnk" href="#/app/${encodeURIComponent(a.h)}">Every review of ${short}</a>.`)}
    <h3>After Shopify’s July 6 update: ${fmt(T.since_crackdown_listed)} reviews still live on listed apps</h3>
    <p>Developers had been raising concerns in a partner thread on ${ext(CITE.devThread, 'Shopify’s developer community')}. On July 6, 2026, Shopify published ${ext(CITE.jul6Post, 'Strengthening trust in App Store reviews')}, announcing stronger untrusted-review detection and a retroactive backfill on existing reviews. In our ${dL(SNAP)} snapshot, <b>${fmt(T.since_crackdown_listed)}</b> reviews on listed apps (${fmt(T.since_crackdown_listed_orig_date)} by ID-implied original date; ${fmt(T.since_crackdown)} including ${T.since_crackdown_delisted} on delisted apps) were posted <i>after</i> July 6, including ${fmt(monthsListed['2026-10'])} listed (+${monthsDelisted['2026-10']} delisted) from October and ${fmt(monthsListed['2026-11'])} listed (+${monthsDelisted['2026-11']} delisted) from November (${figRef('fig-monthly')}).</p>
    <p><b>Why this chart is not a growth trend.</b> These bars count reviews not seen removed at our November–December 2026 snapshot. Because Shopify retroactively unpublished older reviews during its backfill, earlier months are undercounted and cannot show whether pre-July volume was lower or higher than today. What the latest two full months establish is substantial ongoing volume: in October and November 2026, Tier 1 stores wrote ${fmt(nas.network)} of ${fmt(nas.total)} (${p1(pct(nas.network, nas.total))}; corroborated stores alone: ${fmt(nas.corroborated)} or ${p1(pct(nas.corroborated, nas.total))}) reviews on apps launched in 2026${c26Sep && sepOld.length ? ` (and restricting the cohort check to reviews posted since September 2026 gives ${p1(pct(c26Sep.leaning, c26Sep.apps))} of 2026 apps at 30%+ vs ${Math.min(...sepOld).toFixed(1)}–${Math.max(...sepOld).toFixed(1)}% for older launch years)` : ''}. Of ${fmt(cap.reviews)} captured reviews from Tier 1 stores, ${fmt(cap.seen_up)} (${p0(pct(cap.seen_up, cap.reviews))}) were last seen live on or after ${dL(SUM.captured.rechecked_since.slice(0, 10))} (${cap.first_seen_in_recheck_window} first captured inside that window), ${fmt(cap.seen_removed)} had been removed, and ${fmt(cap.app_removed)} disappeared with delisted apps.</p>
    ${fig('fig-monthly', 'Surviving live reviews by Tier 1 stores, by month posted (listed + delisted)', 'Full months only. Dashed line marks Shopify’s July 6, 2026 enforcement announcement. Single-snapshot counts: earlier months undercount reviews removed prior to collection. Click a bar to read that month’s reviews.', `<div id="monthly"></div>`, `${partialN ? `The data ends on ${dL(SUM.corpus.last)}; those ${+SUM.corpus.last.slice(8, 10)} days of ${MONL[+partialMonth.slice(5, 7) - 1]} add ${fmt(partialN)} more reviews. ` : ''}Source: ${repoLink('results/monthly_volume.csv')}.`)}
    ${secCleanVsNet()}
    ${secTriage()}
  </section>`;
}

function secCleanVsNet() {
  const C26 = SFR.compare2026;
  if (!C26) return '';
  const sg = C26.segments, fn = C26.funnel, df = C26.diff, fw = C26.flywheel, rg = C26.regions;
  const ind = C26.archetypes.find(x => x.key === 'indie');
  return `
    <h3>Can a new app succeed cleanly? Clean 2026 apps vs. network-heavy apps</h3>
    <p>Yes — and at the top, clean apps are winning. Of the ${fmt(fn.listed)} listed apps launched in 2026, only <b>${fmt(fn.r10p)} (${p1(pct(fn.r10p, fn.listed))})</b> reached 10 or more live reviews. Setting aside apps with network reviews (${sg.t1_heavy.apps} at 30%+, ${sg.light.apps} with a few) and ${sg.suspect.apps} zero-network apps with other suspicious patterns we do not name here, <b>${sg.clean.apps} apps (${p1(pct(sg.clean.apps, fn.r10p))})</b> grew cleanly. They make up <b>${sg.clean.r50p} of the ${fn.r50p}</b> 2026 apps with 50+ reviews, <b>${sg.clean.r100p} of ${fn.r100p}</b> with 100+, and include <b>${ind.apps} first-time 2026 developers</b> with no earlier apps on Shopify (${ind.r50p} at 50+ reviews; ${ind.bfs} with the Built for Shopify badge).</p>
    <p><b>How clean apps differ — and what doesn’t matter (${figRef('fig-clean-diff')}).</b> First-time clean developers take longer to reach 10 reviews (typically ${df.cleanIndie.daysTo10} days vs. ${df.bad30.daysTo10} days), but their reviews look completely different. They earn <b>${df.cleanIndie.medNonT1} vs. ${df.bad30.medNonT1}</b> typical reviews from outside the networks, mention customer support <b>${p0(df.cleanIndie.support)} vs. ${p0(df.bad30.support)}</b> of the time, include far more star-only and one-line reviews (<b>${p0(df.cleanIndie.short50)} vs. ${p0(df.bad30.short50)}</b>) as well as non-English reviews (<b>${df.cleanIndie.nonEn}% vs. ${df.bad30.nonEn}%</b>), slow down on weekends (<b>${p0(df.cleanIndie.wknd)} vs. ${p0(df.bad30.wknd)}</b>), and come heavily from first-time reviewers (<b>${p0(df.cleanIndie.oneRev)} vs. ${p0(df.bad30.oneRev)}</b>). Every gap holds inside the exact same crowded categories (upsells, bundles, SEO, product options, loyalty). Most striking: <b>network reviews don’t kickstart real growth.</b> Among ${fw.badEnded.n} network-heavy apps whose network reviews stopped before November 4, <b>${p0(fw.badEnded.zeroL30)} got zero reviews from other stores over the next 30 days</b>. Developer country does <i>not</i> tell them apart: <b>${p0(rg.bad30.west)}</b> of network-heavy 2026 apps list Western countries (US, UK, Canada, EU), almost identical to clean first-time developers (${p0(rg.cleanIndie.west)}).</p>
    ${fig('fig-clean-diff', 'Clean 2026 apps vs. network-heavy (30%+) 2026 apps', 'Switch between first-time 2026 developers, all clean 2026 winners (excluding the one-off EU legal-button wave), and apps in the same crowded categories. None of these signals were used to find the networks.', `<div id="clean-diff"></div>`, `Excludes 15 one-off EU legal-compliance apps and ${sg.suspect.apps} zero-network apps with other suspicious patterns. ${SRC}`, 'wide-on')}
    <p><b>Read them side by side (${figRef('fig-side-by-side')}).</b> Numbers only tell half the story. Below are six pairs of 2026 apps in the same niche, showing every 2026 review on the same timeline alongside each app’s six newest reviews live on Shopify. <a class="lnk" href="#/compare">Compare any two 2026 apps →</a></p>
    ${fig('fig-side-by-side', 'Side by side: clean 2026 apps vs. network-heavy apps in the same niche', 'Pick a pair below. Both sides show the app’s full 2026 review timeline and its six newest live reviews on Shopify, unfiltered. Every app on the right gets ≥50% of its reviews from network stores (with ≥3 from strongest-evidence stores). Receiving network reviews does not prove the developer bought them.', `<div id="side-by-side"></div>`, `<a class="lnk" href="#/compare">Mix and match ${C26.cleanApps.length} clean vs. ${C26.netApps.length} network-heavy 2026 apps →</a> · ${SRC}`, 'wide-on')}`;
}

function secTriage() {
  const act = SUM.actionable;
  if (!act) return '';
  const lflAll = act.like_for_like_3m_by_degree.find(b => b.bucket === 'All 3+');
  return `
    <h3>Where the evidence is clearest</h3>
    <p>Not every touched store or app looks the same: ${fmt(act.incidental_1_2_review_apps)} of the ${fmt(T.apps)} apps got only 1 or 2 incidental reviews. While all ${fmt(T.stores)} network stores are searchable here, <b>${fmt(act.corroborated_stores)} stores</b> (${p0(pct(act.corroborated_stores, T.stores))}) stand out with the strongest individual evidence — an unpaid-review complaint, a word-for-word identical copy within 14 days, or repeated co-firing in Network 1 on 3+ days. On the broader 3 comparable ID/clock markers across 3+-developer stores, network stores still trigger far more often than ordinary stores (<b>${lflAll.tier1_1p_pct}% vs ${lflAll.ordinary_1p_pct}%</b> at ≥1, <b>${lflAll.tier1_2p_pct}% vs ${lflAll.ordinary_2p_pct}%</b> at ≥2; see <a class="lnk" href="#/method#idclock">Method §7</a>):</p>
    <div class="triage-grid">
      <a class="triage-c" href="#/stores?tier=clear">
        <span class="tg-k">Strongest-evidence stores</span>
        <b>${fmt(act.corroborated_stores)} of ${fmt(T.stores)} stores</b>
        <p>Unpaid-review complaint, identical 5★ copy, or Network 1 co-firing pair (3+ days). Best starting list for internal <code>shop_id</code> checks.</p>
        <span class="tg-l">Browse these stores →</span>
      </a>
      <a class="triage-c" href="#/reviews?flag=clear">
        <span class="tg-k">Reviews by those stores</span>
        <b>${fmt(act.corroborated_live_reviews)} live reviews</b>
        <p>${p0(pct(act.corroborated_live_reviews, T.reviews))} of all live reviews from the two networks.</p>
        <span class="tg-l">Browse these reviews →</span>
      </a>
      <a class="triage-c" href="#/apps?f=priority">
        <span class="tg-k">Highest-share apps</span>
        <b>${fmt(act.priority_audit_apps)} listed apps</b>
        <p>${act.priority_audit_bfs_apps} carry Built for Shopify. ≥50% of reviews from these networks (≥5 reviews, ≥3 from strongest-evidence stores) — separated from ${fmt(act.incidental_1_2_review_apps)} apps with 1–2 reviews.</p>
        <span class="tg-l">Browse these apps →</span>
      </a>
    </div>`;
}

// ================================================================ 6 · Limitations
const LIMITS = () => {
  const lflAll = SUM.actionable && SUM.actionable.like_for_like_3m_by_degree.find(b => b.bucket === 'All 3+');
  const lfl11 = SUM.actionable && SUM.actionable.like_for_like_3m_by_degree.find(b => b.bucket === '11+');
  const excl = SUM.all_groups.excluded_groups || [];
  return [
    ['Real-world business identity of any listed store', STORE_IDENTITY_NOTE],
    ['Whether activity grew or shrank over 2026', 'This is a single snapshot of reviews still live in November–December 2026. Shopify explicitly noted on July 6 that it was retroactively unpublishing older reviews, so earlier months are undercounted and monthly bars cannot establish a trend — only that substantial volume remained live at capture.'],
    ['Who paid', `An app receiving network reviews does not show that its developer ordered them. An agency, a reseller or a competitor could have, and some of the payment complaints blame a middleman. As Shopify itself noted in its ${ext(CITE.jul6Post, 'July 6 announcement')}, “untrusted reviewers often leave reviews across many listings to appear more legitimate” — consistent with the ${fmt(SUM.actionable ? SUM.actionable.incidental_1_2_review_apps : 0)} apps in our dataset that received only 1 or 2 incidental or camouflage reviews.`],
    ['That every network store was paid', `${cap1(numWord(SUM.said.network_stores))} stores said in 1-star reviews that they were never paid for reviews they wrote. The rest are linked statistically across unrelated developers; ${fmt(SUM.actionable.corroborated_stores)} carry strong individual evidence (complaint, word-for-word copy, or Network 1 co-firing pair). Broader timing and ID signals also appear at low rates among ordinary stores (${lflAll ? `like-for-like on 3 markers: ${lflAll.ordinary_1p_pct}% at ≥1, ${lflAll.ordinary_2p_pct}% at ≥2${lfl11 ? `, rising to ${lfl11.ordinary_1p_pct}% among ordinary stores with 11+ developers` : ''}` : 'rising with store activity'}), so this is strong evidence about the networks rather than standalone proof about every single account.`],
    ['The full size of the trade', `${fmt(T.stores)} is likely an undercount rather than an exact floor. The method captures coordinated multi-developer networks, not in-app incentivised review prompts shown to real merchants (documented in Shopify’s ${ext(CITE.devThread, 'developer community thread')}), single-developer self-farms, one-off single-app surges, default-name stores, or stores whose reviews were already deleted; counting deleted reviews alone yields ${fmt(SUM.captured.with_removed.stores)} validated stores.`],
    ['Excluded Stage-1 clusters', `Our non-timing Stage-2 gate excluded ${excl.length} Stage-1 clusters (${sum(excl.map(x => x.total_stores))} stores total) without naming their stores or developers; their aggregate figures remain published on the <a class="lnk" href="#/method#networks">Method</a> page.`],
    ['A moving live store', `Snapshot captured ${dL(SNAP)}. A 2026-12-10 follow-up check found 9 of 95 randomly sampled Tier 1 reviews already removed (404) in six days, and MultiPixels subsequently gained a Built for Shopify badge.`],
    ['Who deleted a review', 'A deleted review returns a 404, which does not say whether Shopify or the store removed it.'],
  ];
};
function secLimits() {
  return `
  <section id="s-limits">
    <h2><span class="sn">6</span>What this analysis does not show</h2>
    ${LIMITS().map(([h, p]) => `<p><b>${h}.</b> ${p}</p>`).join('')}
  </section>`;
}

// ================================================================ 7 · Data and code
function secData() {
  return `
  <section id="s-data">
    <h2><span class="sn">7</span>Data, code and verification</h2>
    <p>Every network, app, store and review in this report links to the original on apps.shopify.com. The data, and the code that produces every number, are public. Phone numbers, email addresses, and bank details found by best-effort patterns are masked (and accused person names in confession/dispute reviews are replaced with <code>[NAME]</code>).</p>
    <p>Browse the underlying data: <a class="lnk" href="#/networks">the ${T.networks} networks</a>, <a class="lnk" href="#/campaigns">${fmt(CAMPS.length)} bounded campaigns</a>, <a class="lnk" href="#/compare">clean vs. network-heavy 2026 apps</a>, <a class="lnk" href="#/apps">the ${fmt(LIVE_APPS.length)} apps</a> they reviewed (searchable, to check a specific app), <a class="lnk" href="#/stores">the ${fmt(T.stores)} stores</a> and <a class="lnk" href="#/reviews">all ${fmt(R.length)} reviews</a>. The full specification, the null-model and timing tests, and every alternative setting are on the <a class="lnk" href="#/method">Method</a> page and in ${repoLink('METHODOLOGY.md')}.</p>
    <p>To check the published rows against the live pages on Shopify and recompute every result, from the top folder of the repository:</p>
    <pre class="code"><span class="c"># compare published reviews with the live pages on apps.shopify.com</span>
python3 scripts/verify_live.py --sample 20
<span class="c"># rebuild every result from data/ and compare (~2–3 minutes)</span>
python3 scripts/verify.py
<span class="c"># also redo the ${NULL_RUNS} randomisations (~10 minutes)</span>
python3 scripts/verify.py --full</pre>
  </section>`;
}

function secRefs() {
  return `
  <section id="s-refs">
    <h2>References</h2>
    <ol class="refs">
      <li>Saracco F., Straka M. J., Di Clemente R., Gabrielli A., Caldarelli G., Squartini T. (2017). Inferring monopartite projections of bipartite networks: an entropy-based approach. <i>New Journal of Physics</i> 19, 053022. ${ext(CITE.saracco17, 'doi:10.1088/1367-2630/aa6b38')}; ${ext(CITE.saracco17arxiv, 'arXiv:1607.02481')}</li>
      <li>Saracco F., Di Clemente R., Gabrielli A., Squartini T. (2015). Randomizing bipartite networks: the case of the World Trade Web. <i>Scientific Reports</i> 5, 10595. ${ext(CITE.saracco15, 'doi:10.1038/srep10595')}</li>
      <li>Tumminello M., Miccichè S., Lillo F., Piilo J., Mantegna R. N. (2011). Statistically validated networks in bipartite complex systems. <i>PLOS ONE</i> 6(3), e17994. ${ext(CITE.tumminello11, 'doi:10.1371/journal.pone.0017994')}</li>
      <li>Caldarelli G., De Nicola R., Del Vigna F., Petrocchi M., Saracco F. (2020). The role of bot squads in the political propaganda on Twitter. <i>Communications Physics</i> 3, 81. ${ext(CITE.caldarelli20, 'doi:10.1038/s42005-020-0340-4')}</li>
      <li>Shopify. Built for Shopify: requirements. ${ext(CITE.bfsRules, 'shopify.dev')}</li>
      <li>Shopify. Shopify App Store: app requirements. ${ext(CITE.storeRules, 'shopify.dev')}</li>
      <li>Shopify. Managing app reviews (developer documentation). ${ext(CITE.rating, 'shopify.dev')}</li>
      <li>Shopify Developer Community (Jul 6, 2026). Strengthening trust in App Store reviews. ${ext(CITE.jul6Post, 'community.shopify.dev/t/35829')}</li>
      <li>Shopify Developer Community (Nov 2025 – Oct 2026). Is Shopify actually addressing the fake review problem? (151-post partner thread). ${ext(CITE.devThread, 'community.shopify.dev/t/25364')}</li>
    </ol>
  </section>`;
}

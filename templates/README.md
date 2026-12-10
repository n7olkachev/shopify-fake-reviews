# Two review networks on the Shopify App Store: data, method and checks

This repository holds the public dataset and code behind one finding: two networks of Shopify stores — {{ n(T["stores"]) }} stores in all — repeatedly review the same little-known developers, leaving five stars {{ pct(T["five_star"], T["reviews"]) }} of the time. Every number below is recomputed from `data/`, and every example links directly to apps.shopify.com.

- **Interactive report:** [n7olkachev.github.io/shopify-fake-reviews](https://n7olkachev.github.io/shopify-fake-reviews/) — the full write-up with interactive charts and searchable tables for both networks, all {{ n(T["apps"]) }} apps, all {{ n(T["stores"]) }} stores, and every review.
- **Snapshot:** `{{ S["snapshot"] }}`. {{ n(C["total_reviews_incl_removed"]) }} reviews across {{ n(C["total_apps_with_reviews"]) }} apps captured from public pages ({{ n(C["reviews"]) }} reviews across {{ n(C["apps"]) }} apps still live; {{ n(C["period_reviews"]) }} live reviews dated {{ P["since"] }} or later).
- **Main finding:** {{ n(T["stores"]) }} stores across {{ T["networks"] }} networks wrote {{ n(T["reviews"]) }} live reviews on {{ n(T["apps"]) }} apps from {{ n(T["developers"]) }} developers (**{{ n(ACT["corroborated_stores"]) }} stores**, writing {{ n(ACT["corroborated_live_reviews"]) }} reviews, carry an unpaid-review complaint, word-for-word copy, or Network 1 co-firing pair). Five smaller first-pass clusters ({{ sum(int(r["total_stores"]) for r in NG_EXCL) }} stores) did not clear our second-stage check and are left out of the store list.
- **Recent sightings:** every live listed-app review by these {{ n(T["stores"]) }} stores was last seen live on or after {{ CAP["rechecked_since"][:10] }} ({{ CAP["published_set"]["first_seen_in_recheck_window"] }} were first captured inside that window). Of {{ n(PUB["reviews"]) }} captured, {{ n(PUB["seen_up"]) }} were last seen live, {{ n(PUB["seen_removed"]) }} had been removed, and {{ n(PUB["app_removed"]) }} are on delisted apps.
- **Stores drop out as reviews are deleted.** Rerunning detection with deleted reviews included gives a wider set of {{ n(ALL["stores"]) }} stores ({{ ALL["networks"] }} networks) and {{ n(ALL["reviews"]) }} reviews, of which {{ n(gone(ALL)) }} are gone.

## The numbers (validated Tier 1 networks)

{{ headline_table() }}

### Monthly share on apps launched in 2026

The headline **{{ pct(NAS["network"], NAS["total"]) }}** covers October–November 2026 (the highest two-month window of the year). Here is the full 2026 monthly series for comparison:

{{ monthly_share_table() }}

*(Fitting the detector strictly on reviews dated before October 1 finds {{ NAS["pre_oct_holdout"]["validated_stores"] }} pre-October stores across {{ NAS["pre_oct_holdout"]["validated_networks"] }} networks, which wrote {{ NAS["pre_oct_holdout"]["oct_nov_network_reviews"] }} of {{ n(NAS["pre_oct_holdout"]["oct_nov_total_reviews"]) }} = **{{ NAS["pre_oct_holdout"]["oct_nov_share_pct"] }}%** of Oct–Nov reviews on 2026 apps, since newly appearing stores can't be detected before they post.)*

"Tier 1 stores" always means the {{ n(T["stores"]) }} live-set stores; whenever a figure uses the wider {{ n(ALL["stores"]) }}-store removed-inclusive set, it says so explicitly. How the networks are detected and validated — and what we intentionally leave out — is in [METHODOLOGY.md](METHODOLOGY.md). What the figures cannot show is at the end of this page.

## Check it without trusting us

`scripts/verify_live.py` needs only Python. It fetches review pages from apps.shopify.com and compares them with the rows published here:

```bash
python3 scripts/verify_live.py               # the examples in results/live_checks.json
python3 scripts/verify_live.py --sample 20   # plus 20 random reviews by these stores
```

Reviews leave Shopify and get edited, so some lines may say `[GONE]` or `[EDITED]`. The script fails only on `[MISMATCH]`: a review that is up, unedited, and different from what is published here. The same examples are listed as links in [VERIFICATION.md](VERIFICATION.md).

## Recompute everything

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt            # duckdb, networkx and numpy, pinned
(cd data && shasum -a 256 -c SHA256SUMS.txt)
python scripts/verify.py                   # ~2–3 minutes (skips 400 reshuffles)
python scripts/verify.py --full            # ~10 minutes: also redoes the 400 reshuffles
```

`verify.py` checks the checksums, rebuilds every file in `results/` from `data/` and compares, confirms that these documents match the results, and scans the published files for unmasked contact details.

## How the stores are picked

### Tier 1 — Validated multi-developer review networks

> **Adapts peer-reviewed network science:** Rather than inventing a text heuristic, Stage 1 adapts **statistically validated bipartite projections** under the **Bipartite Configuration Model (BiCM)** — [Saracco et al. (2017, *New Journal of Physics*)](https://doi.org/10.1088/1367-2630/aa6b38) ([arXiv:1607.02481](https://arxiv.org/abs/1607.02481)), [Saracco et al. (2015, *Scientific Reports*)](https://doi.org/10.1038/srep10595) and [Tumminello et al. (2011, *PLOS ONE*)](https://doi.org/10.1371/journal.pone.0017994) — using our own **rarity-weighted configuration-model score** (because vanilla unweighted BiCM finds 0 networks when giant developers like Judge.me dominate review counts), tests Stage-1 Rule 1 against 400 approximately degree-preserving graph shuffles, and runs an exact-BiCM consistency check ({{ BC["exact_rarity_stratified_at_7_5"]["overlap_pct"] }}% Stage-1 core-store overlap at 7.5 across {{ BC["exact_rarity_stratified_at_7_5"]["networks"] }} groups; {{ BC["exact_rarity_stratified_at_9_0"]["overlap_pct"] }}% across {{ BC["exact_rarity_stratified_at_9_0"]["networks"] }} groups at 9.0, a stricter threshold reflecting that our sparse formula is empirically more conservative on {{ BC["published_more_conservative_edge_pct"] }}% of links).

Stage 1 filters to live reviews dated {{ P["since"] }} or later (both choices are tested in [METHODOLOGY.md §6](METHODOLOGY.md#6-other-thresholds)), then links stores using only two features per review: **which store** wrote it and **which developer** made the app. Stars, text, time since install, review dates, review IDs and removals are never used as linking features in Stage 1. Stage 2 then validates groups at the **network** level using strong non-timing evidence.

1. Start with live reviews dated {{ P["since"] }} or later, dropping generic default store names ("My Store", etc.) and self-reviews where the store name matches the developer ({{ C["self_review_edges_excluded"] }} edges). Collapse multiple apps by the same developer into one `(store, developer)` link so a developer's real multi-app customers can never link two stores together.
2. **Rule 1 (core groups).** Link two stores when they reviewed at least {{ P["min_shared_devs"] }} of the same developers (leaving out 46 giant developers with >{{ n(P["max_dev_deg"]) }} stores from overlap pairs) and their rarity-weighted overlap score is at least `{{ P["core_surprise_min"] }}`. Keep connected groups of {{ P["group_min"] }}+ stores and merge groups sharing ≥{{ round(100 * P["group_merge_overlap"]) }}% of their core developers.
3. **Rule 2 (synced stores).** Add any store outside the core groups that reviewed at least {{ P["follow_min_devs"] }} of a group's main target developers (reviewed by {{ P["target_core_hits"] }}+ core stores) with a score of at least `{{ P["follow_surprise_min"] }}`.
4. **Stage 2 (validation check).** Because one company using three separate developer handles can still show up in Stage 1 — and ordinary pairs show mild same-week timing clustering on their own — a group enters our main list only if it also has an unpaid-review complaint, a word-for-word identical 5★ copy within 14 days, or ≥30 off-hours US store-days. **{{ T["networks"] }} of the {{ AG["stage1_groups"] }} groups ({{ n(T["stores"]) }} stores)** pass; the **{{ len(NG_EXCL) }} excluded clusters ({{ sum(int(r["total_stores"]) for r in NG_EXCL) }} stores)** appear only as aggregate summary rows without naming their stores or developers.
5. **Display names & caveats.** All {{ n(T["stores"]) }} stores in the two validated networks keep their public review-card display names so every row matches apps.shopify.com directly, with a clear store-identity caveat (display names are self-chosen and unverified). Only stores outside the two networks (in `results/network_edges.csv`) use `x-...` pseudonyms.

No small-app size cliff, no 7-day window, and no single-developer percentage cutoff are needed in Stage 1: giant developers like Judge.me or Klaviyo carry almost no surprise automatically, hyper-active stores are penalized automatically, and staggered/long-usage operations are caught by the exact same rule as bursty ones.

**How this evolved — and why dates stay out of both Stage 1 and Stage 2.** We originally started with a simpler 7-day small-app co-timing rule (`<=300` reviews, `<=35%` top developer), which finds {{ n(LEG["legacy_total_stores"]) }} stores across {{ LEG["legacy_kept_groups"] }} weekly fragments on this snapshot. Upgrading to our timeless rarity-weighted configuration-model detector recovers {{ LEG["overlap_stores"] }} of those {{ LEG["legacy_total_stores"] }} stores ({{ LEG["overlap_pct_of_legacy"] }}%) without ever reading a date or review ID, plus {{ LEG["bicm_only_stores"] }} more validated stores (including staggered/aged operations). Keeping dates completely out of both Stage 1 and Stage 2 lets us test day-level timing ([METHODOLOGY.md §7.7](METHODOLOGY.md#77-when-they-review-independent-timing-check)) independently: {{ TM["overall_cross"]["le7d_pct"] }}% of shared-developer overlaps on validated core links fall within 7 days vs {{ TM["ordinary_3p_dev_pairs"]["le7d_pct"] }}% for {{ n(TM["ordinary_3p_dev_pairs"]["pairs"]) }} ordinary non-Tier-1 pairs sharing 3+ developers; Tier 1 stores space their own reviews a median of {{ TM["intra_tier1"]["median_days"] }} days apart vs {{ TM["intra_others"]["median_days"] }} days for all other 3+-dev stores (**{{ DEG["3"]["network"]["median_days"] }} days vs {{ DEG["3"]["others"]["median_days"] }} days** among 3-developer stores); and review IDs expose off-hours Asia/South-Asia schedules on US store-days (Network 2: {{ IDF["timezone_us_by_network"][1]["sd_pct_asia_window"] }}% in the Asia daytime window, {{ IDF["timezone_us_by_network"][1]["sd_pct_midday_peak"] }}% in the US peak ID window) plus {{ IDF["operator_pods"]["real_pairs_by_network"]["0"] }} co-firing store pairs in Network 1 (vs {{ IDF["operator_pods"]["sched_intact_by_network"]["0"] }}–{{ IDF["operator_pods"]["sched_slot_by_network"]["0"] }} under schedule-preserving nulls).

### What we intentionally do not publish (no speculative watchlists)

Single-developer self-farms and single-app weekly review surges cannot be separated reliably from legitimate multi-app studios, seasonal spikes (e.g., holiday or compliance-deadline apps), or onboarding review prompts using public review data alone. Rather than publish speculative watchlists naming unproven developers or apps, we omit them entirely and document those blind spots in [METHODOLOGY.md §8](METHODOLOGY.md#8-patterns-left-out-by-design).

## What is here

```text
README.md, METHODOLOGY.md, VERIFICATION.md   generated from templates/ by scripts/render_docs.py
data/        the snapshot: one zipped CSV of apps, one of reviews per year, checksums, masking record
results/     everything computed from data/: summary.json and validated Tier 1 network tables
evidence/    the reviews in which stores say they are owed money for reviews
scripts/
  analyze.py          data/ -> results/
  verify.py           checksums, full recomputation, documents, masking
  verify_live.py      compares published rows with apps.shopify.com (standard library only)
  render_docs.py      results/ -> the documents
  export_dataset.py   how data/ was built from the crawler's tables, including the masking
  masking.py          the patterns for email addresses and phone numbers
  rebuild.sh          export, analyze, render and verify in one go, for a new snapshot
templates/   the documents, with placeholders for every figure
explorer/    the interactive report and data explorer (open explorer/index.html)
  build.py            data/ + results/ -> explorer/data.js
```

## What this does not show

- **Whether activity grew or shrank over 2026.** This is one snapshot of surviving live reviews; Shopify retroactively removed older reviews during its 2026 backfill. Monthly bars show surviving live volume, not a growth trend.
- **Who paid whom.** An app can receive these reviews without having ordered them. Where a review names an app owner or a middleman, that is the reviewer's claim. As Shopify noted in its [July 6, 2026 announcement](https://community.shopify.dev/t/strengthening-trust-in-app-store-reviews/35829), untrusted reviewers often post across many listings to appear legitimate — consistent with the {{ n(ACT["incidental_1_2_review_apps"]) }} apps here that got only 1–2 incidental or cover reviews.
- **Real-world business identity of any listed store.** A store here is only the display name and country printed on a public Shopify review card. Display names are chosen by the account holder, are not verified by Shopify, and can imitate well-known brands (for example, `Sephora` or `Jelly cat`), collide across unrelated accounts (like `Thrift store @ United States` and `Carpet Planet @ India`), or reflect a contractor with staff access posting from a client store. Appearing here says nothing about any real-world company of that name.
- **That every one of these stores is paid.** {{ S["said"]["network_stores"] }} stores in Network 1 state in 1-star reviews that they were never paid for reviews they wrote. The rest are linked statistically across unrelated developers; {{ n(ACT["corroborated_stores"]) }} also carry strong individual evidence (a complaint, word-for-word copy, or Network 1 co-firing pair).
- **Excluded Stage-1 clusters.** {{ len(NG_EXCL) }} smaller Stage-1 clusters ({{ sum(int(r["total_stores"]) for r in NG_EXCL) }} stores total) did not meet our second-stage check and are shown only as aggregate summary rows without naming their stores or developers.
- **How many there are in all.** Tier 1 is likely an undercount (not a strict floor, since statistical detection can still have edge-case false positives). Left out are in-app incentivised review prompts shown to real merchants (documented in Shopify's [developer community thread](https://community.shopify.dev/t/is-shopify-actually-addressing-the-fake-review-problem/25364)), single-developer self-farms and single-app surges, stores with fewer than two matching developers, stores with default names, and stores whose reviews were removed before capture ({{ ALL["stores_not_in_published_set"] }} more validated stores appear when removed reviews are counted too).
- **Who removed a review.** A review that is gone returns 404. That does not say whether Shopify or its author took it down.
- **"Still up" is as of the last sighting (snapshot {{ S["snapshot"][:10] }}).** Each review is held as the crawler last saw it. Every live listed-app review by Tier 1 stores was last seen on or after {{ CAP["rechecked_since"][:10] }} ({{ CAP["published_set"]["first_seen_in_recheck_window"] }} of them were first captured inside that window); for most other reviews it was when they were first captured. Live pages continue to change afterward: a 2026-12-10 follow-up check found 9 of 95 randomly sampled Tier 1 reviews already removed (404) in six days, and `multipixel` subsequently gained a Built for Shopify badge.

Phone numbers and email addresses in review texts and in store, developer and app names undergo best-effort pattern masking (and accused person names in confession/dispute reviews are replaced with `[NAME]`). [data/README.md](data/README.md) describes the exact patterns and limitations.

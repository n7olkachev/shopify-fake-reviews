# Fake reviews on the Shopify App Store: data, method and checks

This repository holds the data and code behind one finding: coordinated networks of Shopify stores repeatedly review the same little-known developers, almost always with five stars. Every number below is recomputed from the files in `data/`, and the examples can be opened on apps.shopify.com.

- **Snapshot:** `{{ S["snapshot"] }}`. {{ n(C["total_reviews_incl_removed"]) }} reviews of {{ n(C["apps"]) }} apps, captured from public pages. {{ n(C["period_reviews"]) }} of them are dated {{ P["since"] }} or later and were not seen removed.
- **Tier 1 result (high confidence):** {{ n(T["stores"]) }} stores across {{ T["networks"] }} linked networks wrote {{ n(T["reviews"]) }} reviews that were not seen removed, on {{ n(T["apps"]) }} apps from {{ n(T["developers"]) }} developers.
- **Tier 2 watchlists (lower confidence, excluded from Tier 1):** {{ TIERS["tier2a_single_dev"]["developers"] }} single-developer multi-app clusters and {{ TIERS["tier2b_surges"]["apps"] }} single-app weekly surges are published in separate tables with explicit caveats — legitimate cross-sell, agencies or promo campaigns can produce similar patterns, so they are never counted in the headline numbers.
- **Rechecked:** the crawler requested {{ recheck_scope }} by Tier 1 stores again between {{ CAP["rechecked_since"][:10] }} and the snapshot. Of {{ n(PUB["reviews"]) }} captured, {{ n(PUB["seen_up"]) }} were up, {{ n(PUB["seen_removed"]) }} had been removed and {{ n(PUB["app_removed"]) }} are on apps that have left the store.
- **Stores drop out as their reviews are removed.** The stores are picked from reviews that are still up. Counting removed reviews too gives {{ n(ALL["stores"]) }} stores and {{ n(ALL["reviews"]) }} reviews, of which {{ n(gone(ALL)) }} are gone.

## The numbers (Tier 1, high confidence)

{{ headline_table() }}

"Tier 1 stores" always means the {{ n(T["stores"]) }}. How they are picked — and why Tier 2 is kept separate — is in [METHODOLOGY.md](METHODOLOGY.md). What the figures cannot show is at the end of this page.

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
python scripts/verify.py                   # under a minute
python scripts/verify.py --full            # about six minutes: also redoes the 400 reshuffles
```

`verify.py` checks the checksums, rebuilds every file in `results/` from `data/` and compares, confirms that these documents match the results, and scans the published files for unmasked contact details.

## How the stores are picked

### Tier 1 — High-confidence fake review networks

> **Based on peer-reviewed network science:** Rather than inventing a text heuristic, this detector adapts **statistically validated bipartite projections** under the **Bipartite Configuration Model (BiCM)** — introduced by [Saracco et al. (2017, *New Journal of Physics*)](https://doi.org/10.1088/1367-2630/aa6b38) ([arXiv:1607.02481](https://arxiv.org/abs/1607.02481)), building on [Saracco et al. (2015, *Scientific Reports*)](https://doi.org/10.1038/srep10595) and [Tumminello et al. (2011, *PLOS ONE*)](https://doi.org/10.1371/journal.pone.0017994) — and validates every threshold empirically against 400 degree-preserving random shuffles.

Only two facts per review are used: **which store** wrote it, and **which developer** made the app. Stars, text, time since install, review dates and removals are never used, so they can serve as independent checks afterwards.

1. Take live reviews dated {{ P["since"] }} or later, leaving out generic default store names such as "My Store". Collapse multiple apps by the same developer into one `(store, developer)` review — so a developer sending real customers across its own apps can never link two stores together.
2. **Rule 1 (core networks).** Link two stores when they reviewed at least {{ P["min_shared_devs"] }} of the same developers, and the chance of that exact overlap happening at random — given how many developers each store reviewed and how popular each developer is — is less than 1 in 30 million (`-log10(p) >= {{ P["core_surprise_min"] }}`). Keep connected networks of {{ P["group_min"] }} or more stores, and merge any two networks that share at least {{ round(100 * P["group_merge_overlap"]) }}% of the smaller network's core developers (so weekly waves of the same operation stay in one network).
3. **Rule 2 (synced stores).** Add any store outside the core networks that reviewed at least {{ P["follow_min_devs"] }} developers targeted by a core network (developers reviewed by {{ P["target_core_hits"] }}+ core stores in that network), at random-overlap odds worse than 1 in 1 million (`-log10(p) >= {{ P["follow_surprise_min"] }}`).

No small-app size cliff, no 7-day window, and no single-developer percentage cutoff are needed: giant developers like Judge.me or Klaviyo carry almost no surprise automatically, hyper-active stores are penalized automatically, and staggered/long-usage operations are caught by the exact same rule as bursty ones.

### Tier 2 — Lower-confidence watchlists (separate, not in headline)

Two other patterns are published separately in `results/` and [METHODOLOGY.md §8](METHODOLOGY.md#8-lower-confidence-watchlists-tier-2):

- **Tier 2A (`results/watchlist_single_dev.csv`):** developers whose ratio of 3+-app reviewers to 1-app reviewers is unusually high (`>= 0.15×`). *Why lower confidence:* an agency installing its suite on multi-region client stores looks structurally identical to a single-developer self-farm.
- **Tier 2B (`results/watchlist_surges.csv`):** apps with a weekly review spike `>= 7×` their baseline (`>= 95%` five stars, plus short install age or non-US single-country concentration). *Why lower confidence:* a real community launch, email blast or aggressive onboarding popup can look identical to a single-app review dump.

## What is here

```text
README.md, METHODOLOGY.md, VERIFICATION.md   generated from templates/ by scripts/render_docs.py
data/        the snapshot: one zipped CSV of apps, one of reviews per year, checksums, masking record
results/     everything computed from data/: summary.json, Tier 1 network tables and Tier 2 watchlists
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
explorer/    a dashboard of the results (open explorer/index.html) and the slides for posts (explorer/slides.html)
  build.py            data/ + results/ -> explorer/data.js
  slides.mjs          explorer/slides.html -> one-file HTML, PNG and PDF (needs Chrome and Node 22+)
```

## What this does not show

- **Who paid whom.** An app can receive these reviews without having ordered them. Where a review names an app owner or a middleman, that is the reviewer's claim.
- **That every one of these stores is paid.** {{ S["said"]["network_stores"] }} say so themselves. The rest are tied to them by the pattern.
- **Multi-handle studios.** Collapsing by `developer_handle` prevents single-account cross-sell, but if one company runs three or more separate developer handles, its cross-promoted customers can still form a small network (annotated transparently in `results/network_groups.csv`).
- **How many there are in all.** Tier 1 is a floor. Left out are single-developer self-farms and single-app surges (moved to Tier 2), stores with fewer than two matching developers, stores with default names, and stores whose reviews have been removed ({{ ALL["stores_not_in_published_set"] }} more appear when removed reviews are counted too).
- **Who removed a review.** A review that is gone returns 404. That does not say whether Shopify or its author took it down.
- **"Still up" is as of the last request.** Each review is held as the crawler last saw it. For Tier 1 stores that was after {{ CAP["rechecked_since"][:10] }}; for most other reviews it was when they were first captured.

Phone numbers and email addresses in review texts and in store, developer and app names are masked, and so is the name of a person in two reviews. [data/README.md](data/README.md) says exactly what was changed.

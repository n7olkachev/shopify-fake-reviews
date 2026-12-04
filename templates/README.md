# Shopify App Store review rings: data, method and checks

This repository holds the data and code behind one finding: groups of Shopify stores review the same little-known apps in the same weeks, almost always with five stars. Every number below is recomputed from the files in `data/`, and the examples can be opened on apps.shopify.com.

- **Snapshot:** `{{ S["snapshot"] }}`. {{ n(C["total_reviews_incl_removed"]) }} reviews of {{ n(C["apps"]) }} apps, captured from public pages. {{ n(C["period_reviews"]) }} of them are dated {{ P["since"] }} or later and were not seen removed.
- **Result:** {{ n(T["stores"]) }} stores wrote {{ n(T["reviews"]) }} reviews that were not seen removed, on {{ n(T["apps"]) }} apps.
- **Rechecked:** the crawler requested {{ recheck_scope }} by these stores again between {{ CAP["rechecked_since"][:10] }} and the snapshot. Of {{ n(PUB["reviews"]) }} captured, {{ n(PUB["seen_up"]) }} were up, {{ n(PUB["seen_removed"]) }} had been removed and {{ n(PUB["app_removed"]) }} are on apps that have left the store.
- **Stores drop out as their reviews are removed.** The stores are picked from reviews that are still up. Counting removed reviews too gives {{ n(ALL["stores"]) }} stores and {{ n(ALL["reviews"]) }} reviews, of which {{ n(gone(ALL)) }} are gone.

## The numbers

{{ headline_table() }}

"These stores" always means the {{ n(T["stores"]) }}. How they are picked is in [METHODOLOGY.md](METHODOLOGY.md). What the figures cannot show is at the end of this page.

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
python scripts/verify.py --full            # about five minutes: also redoes the chance test (1,300 random versions)
```

`verify.py` checks the checksums, rebuilds every file in `results/` from `data/` and compares, confirms that these documents match the results, and scans the published files for unmasked contact details. It has been run on Python 3.12 and 3.15 on macOS.

## How the stores are picked

Three facts per review are used: which store, which app, which day. Stars, text and time since install are not, so they can serve as checks afterwards.

1. Take reviews dated {{ P["since"] }} or later that are still up, on small apps only ({{ P["small_app"] }} reviews or fewer). Leave out stores with a default name such as "My Store".
2. **Rule 1.** Link two stores when they reviewed at least {{ P["min_shared"] }} of the same small apps, each within {{ P["window"] }} days of the other. Keep linked groups of {{ P["group_min"] }} or more stores, unless one developer has more than {{ round(100 * P["top_dev_share"]) }}% of the group's reviews.
3. **Rule 2.** Add any other store that reviewed at least {{ P["follow_min_apps"] }} small apps within {{ P["window"] }} days of at least {{ P["follow_min_partners"] }} different stores from rule 1.

## What is here

```text
README.md, METHODOLOGY.md, VERIFICATION.md   generated from templates/ by scripts/render_docs.py
data/        the snapshot: one zipped CSV of apps, one of reviews per year, checksums, masking record
results/     everything computed from data/: summary.json and the tables behind each figure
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
- **That every one of these stores is paid.** {{ S["said"]["ring_stores"] }} say so themselves. The rest are tied to them by the pattern.
- **How many there are in all.** Stores with fewer than three matching reviews are not picked up, nor are groups around a single developer, nor stores with default names. The stores are picked from reviews that are still up, so {{ ALL["stores_not_in_published_set"] }} more appear when removed reviews are counted too.
- **Who removed a review.** A review that is gone returns 404. That does not say whether Shopify or its author took it down.
- **"Still up" is as of the last request.** Each review is held as the crawler last saw it. For these stores that was after {{ CAP["rechecked_since"][:10] }}; for most other reviews it was when they were first captured.

Phone numbers and email addresses in review texts and in store, developer and app names are masked, and so is the name of a person in two reviews. [data/README.md](data/README.md) says exactly what was changed.

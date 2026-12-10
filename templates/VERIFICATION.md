# Checking the results

Three ways, from least to most trust in us:

1. **[Look on Shopify](#1-look-on-shopify).** Open the reviews themselves, by hand or with a script that needs nothing installed.
2. **[Recompute from the data](#2-recompute-from-the-data).** Rebuild every table from `data/` and compare.
3. **[Collect the data again](#3-collect-the-data-again).** Crawl the same public pages and run the same code. We have not run this one ourselves.

## 1. Look on Shopify

Every review has a public address, `https://apps.shopify.com/reviews/<id>`.

### With the script

```bash
python3 scripts/verify_live.py                        # the examples below
python3 scripts/verify_live.py --sample 20            # plus 20 random reviews by the caught stores that should still be up
python3 scripts/verify_live.py --only copies --all-copies
```

It reads `results/live_checks.json` and `results/network_reviews.csv`, fetches the pages and prints one line per check:

| Label | Meaning |
| --- | --- |
| `[OK]`, `[IDENTICAL]` | the page agrees with the published row |
| `[GONE]` | HTTP 404: the review is no longer on Shopify |
| `[EDITED]` | the page shows an "Edited" date other than the captured one, so text or stars may have changed |
| `[RENAMED]` | the review is up, rating/app match, and the store changed its display name or country since capture |
| `[UNCHECKED]` | another HTTP status, for example 429 after too many requests |
| `[MISMATCH]` | the review is up, not edited since, and differs in app, rating, date, or captured text |

Only `[MISMATCH]` makes it exit with an error. Reviews are removed and edited all the time: at this snapshot {{ n(gone(PUB)) }} of the {{ n(PUB["reviews"]) }} reviews captured from the caught stores were already gone, and **attrition continues post-snapshot** — in a 2026-12-10 follow-up check six days after capture, 9 of 95 randomly sampled Tier 1 reviews returned 404 (including complaints `2382014` and `2449470` and review `1934931` on `nihao-dropshipping`), and `multipixel` subsequently gained a Built for Shopify badge. What every review said when captured is preserved in `data/`.

### By hand

Stores explicitly stating in 1-star reviews that promised payment for completed review work went unpaid (all {{ S["said"]["total_reviews"] }} texts: [`evidence/confessions.md`](evidence/confessions.md); display names are unverified review-card labels, not verified businesses):

{{ click_confessions() }}

The same five-star text from two stores. Open both links of a line ({{ len(L["identical_pairs"]) }} such pairs are in [`results/verbatim_copies.csv`](results/verbatim_copies.csv)):

{{ click_pairs() }}

Three stores reviewing the same app on the same day, after the same time since install — {{ S["trio"]["all3_same_day_unedited"] }} posted unedited on the same day plus {{ S["trio"]["all3_same_day_edited_sync"] }} synchronized same-day edit (all their apps: [`results/trio_checklist.csv`](results/trio_checklist.csv)):

{{ click_trio() }}

Tier 1 store names appearing under two countries within the validated networks ([`results/country_hops.csv`](results/country_hops.csv)):

{{ click_hops() }}

Listings ([`results/network_apps.csv`](results/network_apps.csv) has all {{ n(T["apps"]) }}):

{{ click_listings() }}

## 2. Recompute from the data

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
(cd data && shasum -a 256 -c SHA256SUMS.txt)     # sha256sum -c on Linux
python scripts/verify.py
python scripts/verify.py --full
```

`verify.py` runs five checks and prints `[PASS]` or the differences for each:

1. the files in `data/` match `data/SHA256SUMS.txt`;
2. nothing that `scripts/masking.py` recognises as an email address or phone number is left in `data/`, `results/`, `evidence/` or `explorer/`, targeted tokens remain in place, and an independent scan warns on any unexpected uncued digit runs;
3. `scripts/analyze.py`, run on `data/`, reproduces every CSV in `results/` byte for byte and every number in `summary.json`. Without `--full` the 400 reshuffles of the chance test are skipped; with it they are redone and compared too;
4. the tables agree with each other: the networks rebuilt from `network_edges.csv` with networkx, row counts against `summary.json`, and so on;
5. the documents, this one included, are exactly what `scripts/render_docs.py` produces from `results/`.

To look for yourself instead, unzip `data/*.csv.zip` anywhere and query the CSVs:

```bash
mkdir -p /tmp/shopify_csv && for z in data/*.csv.zip; do unzip -qo "$z" -d /tmp/shopify_csv; done
python -c "
import duckdb
con = duckdb.connect()
print(con.execute(\"SELECT count(*) FROM read_csv('/tmp/shopify_csv/reviews_*.csv', sample_size=-1) WHERE deleted_at IS NULL\").fetchone()[0])
"
```

That prints {{ C["reviews"] }}, the number of live reviews. The raw connected components of Stage-1 Rule 1 can be rebuilt without any of our code: load the {{ n(K["pairs"]) }} pairs of `results/network_edges.csv` into a graph tool and take the connected components of {{ P["group_min"] }} or more. There are {{ S["all_groups"]["raw_groups"] }} raw components holding all {{ n(AG["stage1_core_stores"]) }} Stage-1 core stores (merging components that share >= {{ round(100 * P["group_merge_overlap"]) }}% of their core developers gives the {{ AG["stage1_groups"] }} Stage-1 groups, of which {{ T["networks"] }} holding {{ n(T["core_stores"]) }} core stores pass Stage-2 independent validation).

## 3. Collect the data again

1. App handles: `https://apps.shopify.com/sitemap_apps_en.xml`.
2. Listings: `https://apps.shopify.com/<handle>` (rating and count in the page's JSON-LD, launch date, developer, categories, the Built for Shopify badge).
3. Reviews: `https://apps.shopify.com/<handle>/reviews?sort_by=newest&page=N`, ten per page. Each review card carries its id (`data-review-id`), stars (`aria-label="N out of 5 stars"`), date (with "Edited" in front when edited), text, store name, country and time since install.
4. Write them in the layout described in [`data/README.md`](data/README.md) and run `python scripts/analyze.py --data-dir <yours> --out-dir <yours>`.

We have not done this end to end. `analyze.py` expects the whole store: the configuration-model scores use every store's and developer's total review count, and the worked examples (three named stores, the app `{{ A.EXAMPLE_APP }}`) are written into it. The limit Shopify allowed us was about one request every two to three seconds per address, and less at some hours.

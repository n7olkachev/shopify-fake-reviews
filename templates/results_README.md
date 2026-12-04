# The results

Everything here is written by `scripts/analyze.py` from `data/` (snapshot `{{ S["snapshot"] }}`). `scripts/verify.py` rebuilds it and compares.

{{ results_files_table() }}

In the tables, `store` is the store's name and country joined by ` @ `. A review is "live" when it was not seen removed, and `deleted_at` or `removed_at_snapshot` is the time a request for it first returned 404. `app_listed` and `listed` say whether the app was still in the store when its listing was last read; the reviews of an app that has left are gone from Shopify even where `deleted_at` is empty.

An app listed in `network_apps.csv` or `bfs_apps.csv` received reviews from Tier 1 stores. That alone does not show its developer asked for them: see [METHODOLOGY.md §10](../METHODOLOGY.md#10-what-this-does-not-show). Entries in `watchlist_single_dev.csv` and `watchlist_surges.csv` are lower-confidence Tier 2 watchlists and are never included in Tier 1 counts: see [METHODOLOGY.md §8](../METHODOLOGY.md#8-lower-confidence-watchlists-tier-2).

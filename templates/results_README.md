# The results

Everything here is written by `scripts/analyze.py` from `data/` (snapshot `{{ S["snapshot"] }}`). `scripts/verify.py` rebuilds it and compares.

{{ results_files_table() }}

In the tables, `store` is the store's name and country joined by ` @ `. A review is "live" when it was not seen removed, and `deleted_at` or `removed_at_snapshot` is the time a request for it first returned 404. `app_listed` and `listed` say whether the app was still in the store when its listing was last read; the reviews of an app that has left are gone from Shopify even where `deleted_at` is empty.

An app listed in `ring_apps.csv` or `bfs_apps.csv` received reviews from the caught stores. That alone does not show its developer asked for them: see [METHODOLOGY.md §9](../METHODOLOGY.md#9-what-this-does-not-show).

# The results

Everything here is written by `scripts/analyze.py` from `data/` (snapshot `{{ S["snapshot"] }}`). `scripts/verify.py` rebuilds it and compares.

{{ results_files_table() }}

**Store-identity caveat:** `store` is `store_name @ country` from the public review card. Display names are self-chosen, unverified, and can imitate famous brands or reflect staff/contractor access; appearing here says nothing about any real-world company of that name. All {{ n(T["stores"]) }} stores in the two validated networks keep their review-card display name so every row matches apps.shopify.com directly. Stores outside validated Tier 1 in `network_edges.csv` use `x-<hash8> @ Country` pseudonyms, and the {{ len(NG_EXCL) }} excluded Stage-1 clusters omit both store and developer names.

A review is "live" when it was not seen removed, and `deleted_at` or `removed_at_snapshot` is the time a request for it first returned 404. `app_listed` and `listed` say whether the app was still in the store when its listing was last read; the reviews of an app that has left are gone from Shopify even where `deleted_at` is empty.

Key derived columns added by review-ID forensics and triage:
- `network_groups.csv` & `timing_check.csv`: `validated` marks the {{ T["networks"] }} Stage-1 groups passing Stage-2 non-timing validation (`network_id` 0–{{ T["networks"] - 1 }}); `stage1_group_id` preserves the raw Stage-1 index for all {{ AG["stage1_groups"] }} groups, `validation_reasons` records which Stage-2 checks each group passed, and `top_developers` is intentionally blank for excluded clusters.
- `network_stores.csv`: `strong_markers` / `strong_markers_count` (strongest individual evidence: unpaid-review `confession`, `verbatim_copy`, or Network 1 `cofiring_pair`), `corroborated` (`strong_markers_count >= 1`), `forensic_markers` / `forensic_markers_count` (all 6 behavioral/ID markers), `evidence_families_count` (distinct families among the 4 broader families), and `pod_partners` (number of co-firing partners in `operator_pods.csv`).
- `network_reviews.csv`: `id_orig_date` and `edit_delay_days` (recovered original date for edited reviews), `intra_rapid_did` (`Δid <= 5` within-store across different developers), `cross_b2b_did` (`Δid <= 5` across stores on the same small app), and `from_corroborated_store`.
- `network_apps.csv`: `corroborated_reviews` (live reviews from corroborated stores) and `priority_audit` (listed app with `>= 5` network reviews, `>= 50%` Tier 1 review share, and `>= 3` reviews from corroborated stores — a review-share flag, not proof of rating inflation or developer involvement).
- `campaigns.csv`: post-network bounded Tier 1 waves (`>= {{ CAMP["params"]["min_reviews"] }}` live reviews on one app separated by quiet gaps of `>= {{ CAMP["params"]["gap_days"] }}` days on ID-recovered original dates), with `wave_num` / `prev_wave_gap_days`, `non_network_reviews` in the same window, `fano_daily`, `cv_id_gap`, `weekend_pct`, `install_spread_ratio`, `usage_date_corr`, and `cadence_style` (`short_blast` ≤7d, `drip_feed` Fano < 0.75, `steady` 0.75–1.25, `bursty` > 1.25).

An app listed in `network_apps.csv` or `bfs_apps.csv` received reviews from Tier 1 stores. That alone does not show its developer asked for them: see [METHODOLOGY.md §10](../METHODOLOGY.md#10-what-this-does-not-show).

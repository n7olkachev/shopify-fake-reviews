# Methodology

How the data was collected, how the stores are picked, how we tested whether the pattern could be chance, and what the result does not show. All of it is implemented in [`scripts/analyze.py`](scripts/analyze.py); every figure on this page is filled in from `results/`.

## 1. The data

- **Snapshot:** `{{ S["snapshot"] }}` (`data/SNAPSHOT`).
- **Source:** public pages of the Shopify App Store, collected by our crawler since 2026-11-06 (the first full pass ended 2026-11-15). App handles come from `https://apps.shopify.com/sitemap_apps_en.xml`, listings from `/<handle>`, reviews from `/<handle>/reviews?sort_by=newest&page=N`, and new reviews from walking the review-id counter (`/reviews/<id>`), which is shared by the whole store.
- **Size:** {{ n(C["total_reviews_incl_removed"]) }} reviews captured, dated {{ C["first"] }} to {{ C["last"] }}. {{ n(C["reviews"]) }} were not seen removed (called "live" below); {{ n(C["total_reviews_incl_removed"] - C["reviews"]) }} were. They are on {{ n(C["apps"]) }} apps, written by {{ n(C["stores"]) }} stores (a store is a name plus a country, see 3.1). The catalogue holds {{ n(C["total_apps_catalog"]) }} apps, {{ n(C["listed_apps"]) }} of them listed, {{ n(AC["bfs_total"]) }} of those with the Built for Shopify badge.
- **Period analysed:** live reviews dated {{ P["since"] }} or later: {{ n(C["period_reviews"]) }} reviews from {{ n(C["period_stores"]) }} stores.
- **What "live" means.** A removal is recorded when the crawler requests a review it already holds and gets HTTP 404. Most reviews are never requested a second time, so "live" means "captured and not seen removed", and text and rating are as last captured. The exception is the reviews this page is about: {{ recheck_scope }} by the caught stores was requested again between {{ CAP["rechecked_since"][:10] }} and the snapshot (see [7.6](#76-what-has-been-removed)).
- **Apps that leave the store take their reviews with them.** The review pages of such an app return 404, but the crawler records the app as removed, not each review. Those reviews therefore still count as live: {{ n(C["period_reviews_on_removed_apps"]) }} reviews of the period, on {{ n(C["removed_apps_with_period_reviews"]) }} apps.
- **Masking.** The published data has phone numbers, email addresses and two names masked ([`data/README.md`](data/README.md)). No field the rules use is touched. Two kinds of figures can differ slightly from the same analysis on unmasked data: those that depend on review text, because a masked text can fall under a length threshold, and the reshuffling tests of section 5, because they take their random order from a hash of the store name and {{ M["store_names"] }} store names are masked.

## 2. Three facts per review, and nothing else

A method that flags reviews for sounding fake and then offers their sound as proof goes in a circle. The stores here are picked from three facts per review:

1. which store wrote it,
2. which app it is about,
3. on which day it was posted.

Stars, text, time since install, country changes and removals are not used to pick anything. Every check in section 7 uses only those.

## 3. Definitions

### 3.1 A store

Review pages show a store's name and country, not an account id. A store is therefore `store_name @ country`. If a store reviewed an app more than once, the earliest date counts.

Two unrelated stores with the same name and country would be merged, and one store that changes its country setting is counted as two. To keep the first from mattering, stores with default names are dropped before anything is linked. The names are those matching:

```regex
{{ A.DEFAULT_NAMES }}
```

### 3.2 A small app

Two strangers reviewing Klaviyo in the same week means nothing. Links are therefore drawn only through small apps: {{ P["small_app"] }} live reviews or fewer over the app's whole life. {{ n(C["small_apps"]) }} of the {{ n(C["apps"]) }} apps with reviews are small by this measure.

## 4. The two rules

### Rule 1: linked groups

1. Link two stores when they reviewed at least **{{ P["min_shared"] }}** of the same small apps, each within **{{ P["window"] }} days** of the other. This gives **{{ n(K["pairs"]) }} links** (`results/ring_edges.csv`).
2. Take the connected groups of **{{ P["group_min"] }} or more** stores: {{ S["all_groups"]["groups"] }} groups, {{ n(S["all_groups"]["stores"]) }} stores.
3. Drop a group when a single developer has more than **{{ round(100 * P["top_dev_share"]) }}%** of the reviews its stores wrote in the period. A developer with several small apps can send the same customers to all of them; that is not what we are looking for.

Step 3 drops {{ S["all_groups"]["one_developer_groups"] }} groups ({{ excluded_stores }} stores) and leaves **{{ T["rings"] }} groups with {{ n(T["core_stores"]) }} stores**, of sizes {{ ring_sizes }}. The dropped groups are in `results/excluded_single_dev_groups.csv`:

{{ excluded_groups_table() }}

Dropping them is the cautious choice, not a finding that they are innocent. Section 6 shows the result with them left in.

### Rule 2: stores that move with a group

A store can take part in the same campaigns without ever sharing three apps with one particular store. Rule 2 adds any store outside the groups that reviewed at least **{{ P["follow_min_apps"] }}** small apps within {{ P["window"] }} days of group stores, involving at least **{{ P["follow_min_partners"] }}** different group stores.

This adds **{{ n(T["synced_stores"]) }} stores**. Together: **{{ n(T["stores"]) }} stores, {{ n(T["reviews"]) }} live reviews, {{ n(T["apps"]) }} apps, {{ n(T["developers"]) }} developers, {{ T["countries"] }} countries**. {{ n(T["reviews_on_removed_apps"]) }} of the reviews are on {{ T["removed_apps"] }} apps that have since left the store. {{ n(T["stores_started_2026"]) }} of the stores posted their first review in 2026.

## 5. Could it be chance?

The test reshuffles which store reviewed which app. For each run:

1. Put every (store, app, day) record of the period into a bucket by calendar week, or by week and the app's first category for test 2.
2. Within each bucket, deal the apps out again among the (store, day) records at random. The order comes from DuckDB's `hash()` with the run number, so every run can be repeated exactly.
3. Count links as in rule 1, and stores added as in rule 2.

Each store keeps its number of reviews and its dates, and each app keeps its reviews per week. Only the pairing changes. (Shifting each store's dates by a random amount was tried first and dropped: two stores that draw nearly the same shift keep all their links.)

{{ null_table() }}

In test 1 the number of pairs sharing one app is the same as in the data, which shows the reshuffle keeps the overall activity. Pairs sharing three are what does not survive it. Test 2 is the hardest version: every review may only be swapped for another in the same category and week.

## 6. Other thresholds

The same analysis with one setting changed at a time (`results/sensitivity.csv`):

{{ sensitivity_table() }}

Across all variants the share of five-star reviews stays between {{ sensitivity_range("pct_five_star") }}, and the share posted after 2026-07-06 between {{ sensitivity_range("pct_since_crackdown") }}.

## 7. Checks on things the rules never looked at

### 7.1 What the five-star reviews say

Five-star reviews with at least 40 characters of text, dated {{ P["since"] }} or later:

{{ writing_table() }}

### 7.2 The same words

For five-star reviews of at least 90 characters, every two stores that reviewed the same app within 14 days of each other are compared on runs of four words. A pair "shares wording" when it has at least five such runs in common and they make up a quarter of the shorter review.

- Among these stores: {{ S["copies"]["ring"]["shared"] }} of {{ n(S["copies"]["ring"]["pairs_compared"]) }} pairs share wording ({{ pct(S["copies"]["ring"]["shared"], S["copies"]["ring"]["pairs_compared"], 2) }}); {{ S["copies"]["ring"]["identical"] }} are the same text word for word, {{ S["copies"]["ring"]["identical_on_listed_apps"] }} of them on apps still in the store.
- Among all other stores: {{ S["copies"]["everyone"]["shared"] }} of {{ n(S["copies"]["everyone"]["pairs_compared"]) }} ({{ pct(S["copies"]["everyone"]["shared"], S["copies"]["everyone"]["pairs_compared"], 2) }}); {{ S["copies"]["everyone"]["identical"] }} word for word.
- The rate among these stores is {{ times(S["copies"]["ring"]["shared"], S["copies"]["ring"]["pairs_compared"], S["copies"]["everyone"]["shared"], S["copies"]["everyone"]["pairs_compared"]) }} that of the others.

These counts are of live reviews, with their text as last captured. Counting removed reviews too, {{ CAP["copies"]["identical"] }} identical pairs were captured; in {{ CAP["copies"]["identical_with_a_side_removed"] }} of them one side has since been removed. A review whose text was later edited no longer counts as a copy.

### 7.3 One name, several countries

{{ S["country_hops_count"] }} names of caught stores appear under two to five countries in the period (`results/country_hops.csv`). The count is by name, so it can include unrelated stores that share one. The examples in [VERIFICATION.md](VERIFICATION.md) change country within days.

### 7.4 Stores that say they are paid

Every review of one or two stars in the period that matches a list of payment phrases (`SAID_SO_PATTERN` in `analyze.py`) was read in full. {{ S["said"]["total_reviews"] }} say the store was promised money for reviews and has not been paid:

- {{ S["said"]["ring_reviews"] }} reviews from {{ S["said"]["ring_stores"] }} of the caught stores ({{ said_core_stores }} core, {{ said_synced_stores }} synced);
- {{ S["said"]["other_reviews"] }} reviews from {{ S["said"]["other_stores"] }} stores outside them.

{{ count_of(said_with_pk_mobile, S["said"]["total_reviews"]) }} leave a Pakistani mobile number, whatever country the store lists. The same number appears under different store names: {{ shared_numbers() }}. The texts are in [`evidence/confessions.md`](evidence/confessions.md), together with the {{ len(A.NOT_SAID_SO) }} reviews that matched the phrases and were not counted. Matching reviews not yet read: {{ S["unreviewed_confession_candidates"] }}.

### 7.5 Every one-star review

The caught stores wrote {{ S["one_star_totals"]["total"] }} one-star reviews in the period, counting removed ones (`results/one_star_audit.csv`):

- {{ audit["paid_review_confession"] }} are the payment complaints above;
- {{ audit["coordinated_1star_raid"] }} are on {{ len(A.RAID_APPS) }} apps that we class as hit by several of these stores at once (apps where three or more of them gave one or two stars within three days: {{ raids() }});
- {{ audit["related_dispute"] }} are on apps tied to such a complaint;
- {{ audit["other"] }} are ordinary complaints or unclear.

The classes for the second and third line are ours, set by app.

### 7.6 What has been removed

Between {{ CAP["rechecked_since"][:10] }} and the snapshot the crawler requested the caught stores' reviews again: apps with {{ P["small_app"] }} reviews or fewer were read again in full, and reviews on larger apps one by one.

- **These stores.** Of {{ n(PUB["reviews"]) }} reviews captured from them in the period, {{ n(PUB["seen_up"]) }} were up when last requested, {{ n(PUB["seen_removed"]) }} had been removed, and {{ n(PUB["app_removed"]) }} are on apps that have left the store: **{{ n(gone(PUB)) }} gone ({{ pct(gone(PUB), PUB["reviews"]) }})**. Not requested again: {{ n(PUB["not_requested_again"]) }}.
- **Counting removed reviews when picking the stores.** The stores are picked from reviews that are still up, so a store drops out once enough of its reviews are removed. Running the same rules on every captured review gives {{ n(ALL["stores"]) }} stores ({{ ALL["stores_not_in_published_set"] }} more) and {{ n(ALL["reviews"]) }} reviews. {{ n(ALL["seen_removed"]) }} of them had been removed and {{ n(ALL["app_removed"]) }} are on apps that have left the store: **{{ n(gone(ALL)) }} gone ({{ pct(gone(ALL), ALL["reviews"]) }})**.
- **Apps that left the store.** Of the {{ n(RA["apps_reviewed"]) }} apps this wider set of stores reviewed in the period, {{ RA["apps_removed"] }} are no longer listed ({{ pct(RA["apps_removed"], RA["apps_reviewed"]) }}), with {{ pct(RA["reviews_on_removed_apps"], RA["reviews"]) }} of the stores' reviews. For all other stores it is {{ n(RO["apps_removed"]) }} of {{ n(RO["apps_reviewed"]) }} apps ({{ pct(RO["apps_removed"], RO["apps_reviewed"]) }}) and {{ pct(RO["reviews_on_removed_apps"], RO["reviews"]) }} of reviews.
- **Like for like.** On the {{ SAME["apps"] }} listed apps where every review of the period has been requested again, {{ n(SAME["ring_removed"]) }} of {{ n(SAME["ring_reviews"]) }} reviews by these stores are gone ({{ pct(SAME["ring_removed"], SAME["ring_reviews"]) }}), against {{ n(SAME["other_removed"]) }} of {{ n(SAME["other_reviews"]) }} by all other stores on the same apps ({{ pct(SAME["other_removed"], SAME["other_reviews"]) }}). "These stores" here means the wider set from the line above. The other stores on these apps are not a clean comparison group: stores below the thresholds of the two rules are among them.

A 404 does not say who removed a review. And removal counts for the rest of the store ({{ n(S["removed"]["everyone"]["removed"]) }} of {{ n(S["removed"]["everyone"]["n"]) }} reviews in the period) cannot be compared with these: most of those reviews were never requested again.

## 8. New apps and the Built for Shopify badge

An app launched in 2022 has years of reviews behind it, so recent reviews weigh less. The table therefore also counts only reviews dated 2026.

{{ cohort_table() }}

Counting 2026 reviews only, {{ pct(C26R["leaning"], C26R["apps"]) }} of apps launched in 2026 get 30% or more of their reviews from these stores, against {{ cohort_older_range() }} for apps launched in 2021 to 2025.

Built for Shopify apps (`results/bfs_apps.csv`); "30% or more" here also requires at least five reviews from these stores:

- {{ n(AC["bfs_total"]) }} listed apps carry the badge. {{ AC["bfs_any"] }} apps with the badge have a review from these stores, **{{ AC["leaning_bfs"] }}** get 30% or more of their reviews from them, {{ AC["majority_bfs"] }} get half or more. {{ bfs_leaning_removed }} of the {{ AC["leaning_bfs"] }} have since left the store;
- of the {{ B26["total_10p"] }} launched in 2026 with 10 or more reviews: **{{ B26["leaning"] }} ({{ pct(B26["leaning"], B26["total_10p"]) }})** get 30% or more, {{ B26["majority"] }} get half or more.

{{ n(C["listed_apps_without_launch_date"]) }} of the {{ n(C["listed_apps"]) }} listed apps have no launch date on their page and are in no launch-year group.

## 9. What this does not show

1. **Who paid whom.** That an app received these reviews does not show its developer ordered them. An agency, a reseller or a competitor could have. Some of the payment complaints blame a middleman.
2. **That every review by these stores is paid for.** {{ S["said"]["ring_stores"] }} of the {{ n(T["stores"]) }} stores say they are. The others are tied to them by timing and share the same traits as a group.
3. **The size of the whole trade.** The count is a floor. Left out are stores with fewer than three matching reviews (including the {{ S["said"]["other_stores"] }} outside stores that say they are paid), groups around one developer, reviews of apps with more than {{ P["small_app"] }} reviews, stores with default names, and stores whose reviews have been removed. The last weeks before the snapshot are undercounted, because a new store has not yet shared three apps with anyone.
4. **A fixed picture.** Listings were read between 2026-11-07 and the snapshot; a badge or rating can have changed since. Reviews are as last captured, and reviews keep being removed and edited.
5. **Who removed what.** See 7.6.

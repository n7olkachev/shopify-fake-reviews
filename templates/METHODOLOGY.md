# Methodology

How the data was collected, how Tier 1 stores are picked, how we tested whether the pattern could be chance across four null models, what independent checks show, and why Tier 2 watchlists are kept strictly separate. All of it is implemented in [`scripts/analyze.py`](scripts/analyze.py); every figure on this page is filled in from `results/`.

## 1. The data

- **Snapshot:** `{{ S["snapshot"] }}` (`data/SNAPSHOT`).
- **Source:** public pages of the Shopify App Store, collected by our crawler since 2026-11-06 (the first full pass ended 2026-11-15). App handles come from `https://apps.shopify.com/sitemap_apps_en.xml`, listings from `/<handle>`, reviews from `/<handle>/reviews?sort_by=newest&page=N`, and new reviews from walking the review-id counter (`/reviews/<id>`), which is shared by the whole store.
- **Size:** {{ n(C["total_reviews_incl_removed"]) }} reviews captured, dated {{ C["first"] }} to {{ C["last"] }}. {{ n(C["reviews"]) }} were not seen removed (called "live" below); {{ n(C["total_reviews_incl_removed"] - C["reviews"]) }} were. They are on {{ n(C["apps"]) }} apps, written by {{ n(C["stores"]) }} stores (a store is a name plus a country, see 3.1). The catalogue holds {{ n(C["total_apps_catalog"]) }} apps, {{ n(C["listed_apps"]) }} of them listed, {{ n(AC["bfs_total"]) }} of those with the Built for Shopify badge.
- **Period analysed:** live reviews dated {{ P["since"] }} or later: {{ n(C["period_reviews"]) }} reviews from {{ n(C["period_stores"]) }} stores, collapsing to {{ n(C["period_store_dev_edges"]) }} unique `(store, developer)` pairs across {{ n(C["period_developers"]) }} developers.
- **What "live" means.** A removal is recorded when the crawler requests a review it already holds and gets HTTP 404. Most reviews are never requested a second time, so "live" means "captured and not seen removed", and text and rating are as last captured. The exception is the reviews this page is about: {{ recheck_scope }} by Tier 1 stores was requested again between {{ CAP["rechecked_since"][:10] }} and the snapshot (see [7.6](#76-what-has-been-removed)).
- **Apps that leave the store take their reviews with them.** The review pages of such an app return 404, but the crawler records the app as removed, not each review. Those reviews therefore still count as live: {{ n(C["period_reviews_on_removed_apps"]) }} reviews of the period, on {{ n(C["removed_apps_with_period_reviews"]) }} apps.
- **Masking.** The published data has phone numbers, email addresses and two names masked ([`data/README.md`](data/README.md)). No field the rules use is touched. Two kinds of figures can differ slightly from the same analysis on unmasked data: those that depend on review text, because a masked text can fall under a length threshold, and the reshuffling tests of section 5, because they take their random order from a hash of the store name and {{ M["store_names"] }} store names are masked.

## 2. Two facts per review, and nothing else

A method that flags reviews for sounding fake and then offers their sound as proof goes in a circle. Tier 1 stores are picked from only **two facts per review**:

1. **which store** wrote it,
2. **which developer** made the app.

Stars, text, time since install, review dates, country changes and removals are never used to pick anyone. Every check in section 7 uses only those.

## 3. Definitions

### 3.1 A store

Review pages show a store's name and country, not an account id. A store is therefore `store_name @ country`.

Two unrelated stores with the same name and country would be merged, and one store that changes its country setting is counted as two. To keep the first from mattering, stores with default or empty names are dropped before anything is linked. The dropped names are those matching:

```regex
{{ A.DEFAULT_NAMES }}
```

### 3.2 A developer

Apps that share either a `developer_handle` or a `developer_name` (case-insensitive) are unified into one developer identity, so removed apps missing a handle or companies using multiple handles under the same name count once. If a store reviewed multiple apps by the same developer in the period, that counts as **one** `(store, developer)` edge.

This removes the need for a post-hoc single-developer share cutoff: a company whose real customers legitimately install several of its apps cannot link two stores across multiple developers. (See section 8 for single-developer multi-app clusters tracked separately as a lower-confidence watchlist.)

## 4. The two rules (Tier 1, high confidence)

> **Graph-science foundation:** Treating stores and developers as a bipartite graph and keeping only store pairs whose shared-developer overlap is far too unlikely under a degree-preserving null model is the framework of **statistically validated bipartite projections** under the **Bipartite Configuration Model (BiCM)**:
> - Fabio Saracco, Mika J. Straka, Riccardo Di Clemente, Andrea Gabrielli, Guido Caldarelli & Tiziano Squartini (2017), *"Inferring monopartite projections of bipartite networks: an entropy-based approach"*, **New Journal of Physics** 19(5), 053022 — [doi:10.1088/1367-2630/aa6b38](https://doi.org/10.1088/1367-2630/aa6b38) · [arXiv:1607.02481](https://arxiv.org/abs/1607.02481)
> - Fabio Saracco, Riccardo Di Clemente, Andrea Gabrielli & Tiziano Squartini (2015), *"Randomizing bipartite networks: the case of the World Trade Web"*, **Scientific Reports** 5, 10595 — [doi:10.1038/srep10595](https://doi.org/10.1038/srep10595) · [arXiv:1503.05098](https://arxiv.org/abs/1503.05098)
> - Michele Tumminello, Salvatore Miccichè, Fabrizio Lillo, Jyrki Piilo & Rosario N. Mantegna (2011), *"Statistically Validated Networks in Bipartite Complex Systems"*, **PLOS ONE** 6(3), e17994 — [doi:10.1371/journal.pone.0017994](https://doi.org/10.1371/journal.pone.0017994)
>
> Because our store–developer graph is extremely sparse (~0.02% edge density), we score pairs using the closed-form sparse configuration-model overlap upper bound below and validate the resulting thresholds directly against **400 exact degree-preserving bipartite permutation shuffles** (section 5).

Instead of an arbitrary small-app cutoff and a fixed 7-day window — which fragment a large network into weekly batches and miss staggered/aged operations — both rules use the **bipartite configuration-model (BiCM) overlap probability**: how unlikely a pair's developer overlap is if each store kept its review count and each developer kept its total number of reviewers, but pairings were drawn at random.

### Rule 1: linked core networks

Suppose store A reviewed $k_A$ developers, store B reviewed $k_B$ developers, total `(store, developer)` reviews in the period is $M$ ({{ n(C["period_store_dev_edges"]) }}), and A and B share at least **{{ P["min_shared_devs"] }}** developers. Sorting their shared developers from smallest to largest ($n_1 \le n_2 \le \dots \le n_m$), the random-overlap probability upper bound for the rarest $r$ shared developers ($r \ge {{ P["min_shared_devs"] }}$) is:

$$p_{AB}(r) = \frac{1}{r!}\,\frac{k_A!}{(k_A - r)!}\,\frac{k_B!}{(k_B - r)!}\prod_{t=1}^{r}\frac{n_t - 1}{M}, \qquad S_{AB} = \max_{r \ge {{ P["min_shared_devs"] }}} -\log_{10} p_{AB}(r)$$

This automatically builds in two common-sense checks:
- **Giant developers barely count.** Sharing Judge.me or Klaviyo ($n_t \sim 10^4$) gives almost no surprise; sharing three 40-store developers ($n_t = 40$) multiplies the odds by $(39/M)^3 \approx 10^{-12}$.
- **Hyper-active stores are penalized.** Two agencies that each reviewed 50 developers have millions of ways to overlap by chance and are not linked for sharing ordinary developers; two 5-review stores sharing the same rare developers are.

1. Link two stores when they share at least **{{ P["min_shared_devs"] }}** developers and $S_{AB} \ge {{ P["core_surprise_min"] }}$ (**random-overlap odds less than 1 in 30 million**). This gives **{{ n(K["pairs"]) }} links** (`results/network_edges.csv`). *(For speed, mega-developers with more than {{ n(P["max_dev_deg"]) }} stores are skipped in the pair join while still counted in $k_A$, $k_B$ and $M$.)*
2. Take connected networks of **{{ P["group_min"] }} or more** stores ({{ S["all_groups"]["raw_groups"] }} raw components, {{ n(T["core_stores"]) }} core stores).
3. Merge any two networks when at least **{{ round(100 * P["group_merge_overlap"]) }}%** of the smaller network's core developers (developers reviewed by 2+ stores in that network) are also core developers of the larger network. This folds weekly fringes of the same operation back into one network and leaves **{{ T["networks"] }} networks with {{ n(T["core_stores"]) }} core stores**, of sizes {{ network_sizes }}.

### Rule 2: synced stores that target the same network's developers

A store can take part in the same network without sharing three developers with one specific core partner (for example, a newer or quieter store that only reviewed two or three of the network's target developers).

For each core network $C$, let $T_C$ be its **target developers**: developers reviewed by at least **{{ P["target_core_hits"] }}** core stores in $C$. For any store $s$ outside the core networks (with $k_s$ total developers reviewed) that hits $m \ge {{ P["follow_min_devs"] }}$ developers in $T_C$, sort those hits smallest-first and let $q_C(n_r) = \sum_{d \in T_C,\, n_d \le n_r} n_d / M$ be the combined probability mass of all target developers in $C$ of size at most $n_r$. The binomial upper bound for hitting at least $r$ target developers of size $\le n_r$ by chance is:

$$p_{\text{follow}}(s, C; r) = \binom{k_s}{r}\,\big(q_C(n_r)\big)^r, \qquad S_{\text{follow}}(s, C) = \max_{r \ge {{ P["follow_min_devs"] }}} -\log_{10} p_{\text{follow}}(s, C; r)$$

Rule 2 adds any non-core store with $S_{\text{follow}} \ge {{ P["follow_surprise_min"] }}$ (**odds less than 1 in 1 million**), assigning it to its highest-scoring network.

This adds **{{ n(T["synced_stores"]) }} synced stores**. Together: **{{ n(T["stores"]) }} Tier 1 stores, {{ n(T["reviews"]) }} live reviews, {{ n(T["apps"]) }} apps, {{ n(T["developers"]) }} developers, {{ T["countries"] }} countries**. {{ n(T["reviews_on_removed_apps"]) }} of the reviews are on {{ T["removed_apps"] }} apps that have since left the store. {{ n(T["stores_started_2026"]) }} of the stores posted their first review in 2026.

### The {{ T["networks"] }} Tier 1 networks (`results/network_groups.csv`)

Every network returned by the unmodified rule is shown below — none were manually dropped, and any known multi-handle corporate studio is flagged transparently in the Note column:

{{ network_groups_table() }}

## 5. Could it be chance? (400 reshuffles across four null models)

To test whether the groups could arise from normal review activity — or from regional or category-specific merchant overlap — we reshuffle which store reviewed which developer across four increasingly strict null models (100 deterministic DuckDB `hash()` runs each):

1. **Global shuffle:** deal all developers out randomly across all stores, keeping every store's exact developer count and every developer's exact store count.
2. **Same app category:** only swap reviews within the same primary App Store category.
3. **Same store country:** only swap reviews among stores claiming the same country (testing whether regional merchant ecosystems create false groups).
4. **Same country and app category:** only swap reviews within the same `(country, category)` cell.

In each reshuffled world we run the exact same Rule 1 and Rule 2 code:

{{ null_table() }}

{{ "Across all " + n(K["shuffled"]["runs"] + K["shuffled_same_kind"]["runs"] + K["shuffled_same_country"]["runs"] + K["shuffled_same_country_cat"]["runs"]) + " reshuffled worlds — including same-country and same-country+category shuffles — Rule 1 produced **" + n(K["shuffled"]["groups_runs_with_any"] + K["shuffled_same_kind"]["groups_runs_with_any"] + K["shuffled_same_country"]["groups_runs_with_any"] + K["shuffled_same_country_cat"]["groups_runs_with_any"]) + "** groups of 5 or more stores." if have_null else "" }}

## 6. Other thresholds

The same Tier 1 analysis with one setting changed at a time (`results/sensitivity.csv`):

{{ sensitivity_table() }}

Across all variants the share of five-star reviews stays between {{ sensitivity_range("pct_five_star") }}, and the share posted after 2026-07-06 between {{ sensitivity_range("pct_since_crackdown") }}.

## 7. Checks on things the rules never looked at

### 7.1 What the five-star reviews say

Five-star reviews with at least 40 characters of text, dated {{ P["since"] }} or later:

{{ writing_table() }}

Note that Tier 1 catches two very different operating styles: Network 1 (the large open review-for-hire marketplace) posts mostly 1–6 days after install, while Network 2 (the Hong Kong-linked portfolio cluster) deliberately ages installs for 1–6 months before reviewing (see `results/network_groups.csv`).

### 7.2 The same words

For five-star reviews of at least 90 characters, every two stores that reviewed the same app within 14 days of each other are compared on runs of four words. A pair "shares wording" when it has at least five such runs in common and they make up a quarter of the shorter review.

- Among Tier 1 stores: {{ S["copies"]["network"]["shared"] }} of {{ n(S["copies"]["network"]["pairs_compared"]) }} pairs share wording ({{ pct(S["copies"]["network"]["shared"], S["copies"]["network"]["pairs_compared"], 2) }}); {{ S["copies"]["network"]["identical"] }} are the same text word for word, {{ S["copies"]["network"]["identical_on_listed_apps"] }} of them on apps still in the store.
- Among all other stores: {{ S["copies"]["everyone"]["shared"] }} of {{ n(S["copies"]["everyone"]["pairs_compared"]) }} ({{ pct(S["copies"]["everyone"]["shared"], S["copies"]["everyone"]["pairs_compared"], 2) }}); {{ S["copies"]["everyone"]["identical"] }} word for word.
- The rate among Tier 1 stores is {{ times(S["copies"]["network"]["shared"], S["copies"]["network"]["pairs_compared"], S["copies"]["everyone"]["shared"], S["copies"]["everyone"]["pairs_compared"]) }} that of the others.

These counts are of live reviews, with their text as last captured. Counting removed reviews too, {{ CAP["copies"]["identical"] }} identical pairs were captured; in {{ CAP["copies"]["identical_with_a_side_removed"] }} of them one side has since been removed. A review whose text was later edited no longer counts as a copy.

### 7.3 One name, several countries

{{ S["country_hops_count"] }} names of Tier 1 stores appear under two to five countries in the period (`results/country_hops.csv`). The count is by name, so it can include unrelated stores that share one. The examples in [VERIFICATION.md](VERIFICATION.md) change country within days.

### 7.4 Stores that say they are paid

Every review of one or two stars in the period that matches a list of payment phrases (`SAID_SO_PATTERN` in `analyze.py`) was read in full. {{ S["said"]["total_reviews"] }} say the store was promised money for reviews and has not been paid:

- {{ S["said"]["network_reviews"] }} reviews from {{ S["said"]["network_stores"] }} of the Tier 1 stores ({{ said_core_stores }} core, {{ said_synced_stores }} synced);
- {{ S["said"]["other_reviews"] }} reviews from {{ S["said"]["other_stores"] }} stores outside them.

{{ count_of(said_with_pk_mobile, S["said"]["total_reviews"]) }} leave a Pakistani mobile number, whatever country the store lists. The same number appears under different store names: {{ shared_numbers() }}. The texts are in [`evidence/confessions.md`](evidence/confessions.md), together with the {{ len(A.NOT_SAID_SO) }} reviews that matched the phrases and were not counted. Matching reviews not yet read: {{ S["unreviewed_confession_candidates"] }}.

### 7.5 Every one-star review

Tier 1 stores wrote {{ S["one_star_totals"]["total"] }} one-star reviews in the period, counting removed ones (`results/one_star_audit.csv`):

- {{ audit["paid_review_confession"] }} are the payment complaints above;
- {{ audit["coordinated_1star_raid"] }} are on {{ len(A.RAID_APPS) }} apps hit by several of these stores at once (apps where three or more of them gave one or two stars within three days: {{ raids() }});
- {{ audit["related_dispute"] }} are on apps tied to such a complaint;
- {{ audit["other"] }} are ordinary complaints or unclear.

The classes for the second and third line are ours, set by app.

### 7.6 What has been removed

Between {{ CAP["rechecked_since"][:10] }} and the snapshot the crawler requested Tier 1 stores' reviews again: apps with {{ P["small_app"] }} reviews or fewer were read again in full, and reviews on larger apps one by one.

- **Tier 1 stores.** Of {{ n(PUB["reviews"]) }} reviews captured from them in the period, {{ n(PUB["seen_up"]) }} were up when last requested, {{ n(PUB["seen_removed"]) }} had been removed, and {{ n(PUB["app_removed"]) }} are on apps that have left the store: **{{ n(gone(PUB)) }} gone ({{ pct(gone(PUB), PUB["reviews"]) }})**. Not requested again: {{ n(PUB["not_requested_again"]) }}.
- **Counting removed reviews when picking the stores.** The stores are picked from reviews that are still up, so a store drops out once enough of its reviews are removed. Running the same rules on every captured review gives {{ n(ALL["stores"]) }} stores ({{ ALL["stores_not_in_published_set"] }} more) and {{ n(ALL["reviews"]) }} reviews. {{ n(ALL["seen_removed"]) }} of them had been removed and {{ n(ALL["app_removed"]) }} are on apps that have left the store: **{{ n(gone(ALL)) }} gone ({{ pct(gone(ALL), ALL["reviews"]) }})**.
- **Apps that left the store.** Of the {{ n(RA["apps_reviewed"]) }} apps this wider set of stores reviewed in the period, {{ RA["apps_removed"] }} are no longer listed ({{ pct(RA["apps_removed"], RA["apps_reviewed"]) }}), with {{ pct(RA["reviews_on_removed_apps"], RA["reviews"]) }} of the stores' reviews. For all other stores it is {{ n(RO["apps_removed"]) }} of {{ n(RO["apps_reviewed"]) }} apps ({{ pct(RO["apps_removed"], RO["apps_reviewed"]) }}) and {{ pct(RO["reviews_on_removed_apps"], RO["reviews"]) }} of reviews.
- **Like for like.** On the {{ SAME["apps"] }} listed apps where every review of the period has been requested again, {{ n(SAME["network_removed"]) }} of {{ n(SAME["network_reviews"]) }} reviews by these stores are gone ({{ pct(SAME["network_removed"], SAME["network_reviews"]) }}), against {{ n(SAME["other_removed"]) }} of {{ n(SAME["other_reviews"]) }} by all other stores on the same apps ({{ pct(SAME["other_removed"], SAME["other_reviews"]) }}). "These stores" here means the wider set from the line above. The other stores on these apps are not a clean comparison group: stores below the thresholds of the two rules are among them.

A 404 does not say who removed a review. And removal counts for the rest of the store ({{ n(S["removed"]["everyone"]["removed"]) }} of {{ n(S["removed"]["everyone"]["n"]) }} reviews in the period) cannot be compared with these: most of those reviews were never requested again.

## 8. Lower-confidence watchlists (Tier 2)

> **Important disclaimer:** Unlike Tier 1, the two tables below **cannot** be proved to be fake review networks from public review structure alone. Legitimate multi-store agencies, cross-promoted app suites, real community launches, email blasts and aggressive onboarding review popups can produce the exact same patterns. These tables are published strictly as separate inspection watchlists and are **never included** in any Tier 1 store, review, cohort or Built for Shopify headline figure.

### 8.1 Tier 2A: Single-developer multi-app clusters (`results/watchlist_single_dev.csv`)

Because Tier 1 collapses reviews by developer, a developer farming reviews exclusively across its own apps cannot appear in Tier 1. To keep these visible without muddying Tier 1, we compute a purely structural funnel ratio per developer on small apps ({{ P["small_app"] }} live reviews or fewer): stores reviewing 3+ of that developer's small apps divided by stores reviewing 1 (requiring at least 8 stores at 3+ apps and ratio `>= 0.15×`).

Legitimate multi-app studios normally convert ~1–4% of single-app reviewers into 3+-app reviewers, whereas self-farms often show an inverted funnel. However, a legitimate agency installing its suite across a few multi-region brand expansion stores (for example `DigiHyper`: multiple regional storefronts of the same fashion brands) produces an equally high ratio — which is why this list stays in Tier 2:

{{ watchlist_single_dev_table() }}

### 8.2 Tier 2B: Single-app weekly surges (`results/watchlist_surges.csv`)

A pure single-app review dump (stores that review only one app) is a star graph and is mathematically invisible to any co-review network algorithm. To surface candidate bursts for manual inspection, we list live apps (2025+ total `<= 2,000`) whose peak week had at least 12 reviews, `>= 7×` their baseline weekly rate, `>= 95%` five stars, `<= 3` Tier 1 reviews in that week, and either short install age (`>= 60%` within 7 days or `>= 20%` within 30 minutes) or `>= 70%` non-US single-country concentration.

Because holiday/seasonal apps, aggressive onboarding review prompts, and coordinated community launches also spike here, raw indicators are shown side by side without calling any app fraudulent:

{{ watchlist_surges_table() }}

## 9. New apps and the Built for Shopify badge (Tier 1 only)

An app launched in 2022 has years of reviews behind it, so recent reviews weigh less. The table therefore also counts only reviews dated 2026. Only **Tier 1** stores are counted:

{{ cohort_table() }}

Counting 2026 reviews only, {{ pct(C26R["leaning"], C26R["apps"]) }} of apps launched in 2026 get 30% or more of their reviews from Tier 1 stores, against {{ cohort_older_range() }} for apps launched in 2021 to 2025.

Built for Shopify apps (`results/bfs_apps.csv`); "30% or more" here also requires at least five reviews from Tier 1 stores:

- {{ n(AC["bfs_total"]) }} listed apps carry the badge. {{ AC["bfs_any"] }} apps with the badge have a review from Tier 1 stores, **{{ AC["leaning_bfs"] }}** get 30% or more of their reviews from them, {{ AC["majority_bfs"] }} get half or more. {{ bfs_leaning_removed }} of the {{ AC["leaning_bfs"] }} have since left the store;
- of the {{ B26["total_10p"] }} launched in 2026 with 10 or more reviews: **{{ B26["leaning"] }} ({{ pct(B26["leaning"], B26["total_10p"]) }})** get 30% or more, {{ B26["majority"] }} get half or more.

{{ n(C["listed_apps_without_launch_date"]) }} of the {{ n(C["listed_apps"]) }} listed apps have no launch date on their page and are in no launch-year group.

## 10. What this does not show

1. **Who paid whom.** That an app received Tier 1 reviews does not show its developer ordered them. An agency, a reseller or a competitor could have. Some of the payment complaints blame a middleman.
2. **That every review by Tier 1 stores is paid for.** {{ S["said"]["network_stores"] }} of the {{ n(T["stores"]) }} stores say they are. The others are tied to them statistically across unrelated developers and share anomalous traits as a group.
3. **Multi-handle corporate studios.** If one legitimate company splits its apps across three or more distinct Shopify developer handles, cross-promoted real merchants can form a small Tier 1 network. Any known case is flagged in `results/network_groups.csv` rather than silently hidden.
4. **That Tier 2 entries are fake.** Tier 2A and Tier 2B are explicitly lower-confidence watchlists where legitimate agencies, promos or onboarding popups can mimic manipulation.
5. **The size of the whole trade.** Tier 1 is a floor. Left out are single-developer self-farms, single-app burner dumps, stores with fewer than two matching developers, stores with default names, and stores whose reviews have been removed.
6. **A fixed picture.** Listings were read between 2026-11-07 and the snapshot; a badge or rating can have changed since. Reviews are as last captured, and reviews keep being removed and edited.
7. **Who removed what.** See 7.6.

#!/usr/bin/env python3
"""Write README.md, METHODOLOGY.md, VERIFICATION.md, data/README.md, results/README.md and
evidence/confessions.md from templates/ and the files in results/ and data/.

    python scripts/render_docs.py            # rewrite the documents
    python scripts/render_docs.py --check    # exit 1 if any document differs from what would be written

Every figure in those documents comes from results/summary.json, the CSVs next to it or
data/MASKING.json. In a template, {{ expression }} is a Python expression evaluated against the
names defined in `context()` below. Edit the templates, not the generated files.
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import re
import sys
from pathlib import Path

import analyze as A

ROOT = Path(__file__).resolve().parent.parent
TARGETS = {
    "README.md": "README.md",
    "METHODOLOGY.md": "METHODOLOGY.md",
    "VERIFICATION.md": "VERIFICATION.md",
    "data_README.md": "data/README.md",
    "results_README.md": "results/README.md",
    "evidence_confessions.md": "evidence/confessions.md",
}
PLACEHOLDER = re.compile(r"\{\{(.+?)\}\}", re.S)
REVIEW_URL = "https://apps.shopify.com/reviews/{}"

NOT_COUNTED = [
    (1688268, "canal-for-suppliers", "A list of product bugs. \"Payment\" is the app's payout to the merchant."),
    (2015304, "cedcommerce-tiktok-shop", "Complaint about sync errors and support. Mentions changing a review to positive at support's request, not being paid for one."),
    (2322376, "looksy", "Says payment for a \"requested installation/service\" is overdue without explicitly stating the work was reviews. Classified separately in `one_star_audit.csv`."),
    (2386704, "shiprocket", "Complaint about missed pickups and charges. Says the company keeps calling to have the review changed."),
    (2409376, "pricefy-io", "Says payment for \"required work\" is overdue, without saying the work was reviews. Left out to be safe."),
    (2451419, "sl-auto-add-to-cart-free-gift", "Alleges the app owner solicited paid reviews without claiming the author completed paid review work (edited to 5★ on 2026-12-05, one day after capture). Classified separately in `one_star_audit.csv`."),
]

RESULT_FILES = [
    ("summary.json", "Every figure used in the documents, in one file"),
    ("network_groups.csv", "All 7 Stage-1 groups: the 2 validated Tier 1 networks (`validated=True`) plus 5 excluded clusters (`validated=False`, with `top_developers` blank)"),
    ("network_stores.csv", "Tier 1 (validated): one row per store (539 stores, core or synced), with its public review-card display name and behavioral/ID markers"),
    ("network_edges.csv", "Stage 1: every pair of stores sharing 3+ developers (<= 2,000 stores each) at rarity-weighted score >= 7.5; stores outside validated Tier 1 use `x-...` pseudonyms"),
    ("network_reviews.csv", "Tier 1 (validated): every review captured from the 539 stores since 2025, with clickable Shopify URL, removal timestamp, recovered creation date, and ID-gap flags"),
    ("network_apps.csv", "Tier 1 (validated): every app those stores reviewed (721 apps), with network share, `corroborated_reviews`, and `priority_audit` flag"),
    ("bfs_apps.csv", "Tier 1 (validated): the Built for Shopify apps among them, with 30% + 5-review and 50% + 5-review flags"),
    ("verbatim_copies.csv", "Pairs of five-star reviews from two Tier 1 stores on the same app within 14 days sharing wording; `identical` marks word-for-word copies"),
    ("country_hops.csv", "Tier 1 store names that appear under more than one country within the validated networks, with one review link per country"),
    ("confessions.csv", "All 16 reviews (15 stores) stating promised payment for reviews went unpaid, with phone numbers and accused names masked"),
    ("one_star_audit.csv", "Every one-star review by validated Tier 1 stores and how we classed it"),
    ("trio_checklist.csv", "App by app, the review dates of the three stores used as the worked example"),
    ("monthly_volume.csv", "Surviving live reviews per month from validated Tier 1 stores, split by listed vs delisted apps (snapshot counts; not a trend)"),
    ("cohorts.csv", "By launch year: apps with 10+ total reviews, 10+ non-network reviews, 10+ in 2026, and 10+ since Sep 2026, and how many get 30% or 50% from Tier 1 stores"),
    ("timing_check.csv", "Independent timing check for all Stage-1 groups (validated and excluded): overlap with our retired 7-day rule, same-week sync vs 200 date permutations, and intra-store gaps"),
    ("operator_pods.csv", "Co-firing store pairs: pairs of stores in the same validated network posting within 15 global review IDs on 3 or more distinct days"),
    ("campaigns.csv", "Bounded Tier 1 app campaigns (≥5 live reviews split on ≥14-day quiet gaps using ID-recovered dates), with cadence style, daily Fano dispersion, weekend share, and install-cohort metrics"),
    ("sensitivity.csv", "Published validated baseline, all 7 Stage-1 groups, stricter/looser Stage-1 thresholds, our retired 7-day baseline, and the union"),
    ("null_simulations.json", "The 400 Stage-1 reshuffling tests (global, category, country, country+category): summary and distributions"),
    ("live_checks.json", "The concrete examples that `scripts/verify_live.py` checks on Shopify"),
]


def load_json(path: str) -> dict:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def load_csv(name: str) -> list[dict]:
    with (ROOT / "results" / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def n(value) -> str:
    return f"{int(value):,}"


def pct(part, whole, digits: int = 1) -> str:
    return "n/a" if not whole else f"{100 * part / whole:.{digits}f}%"


def times(a_part, a_whole, b_part, b_whole, digits: int = 1) -> str:
    if not a_whole or not b_whole or not b_part:
        return "n/a"
    return f"{(a_part / a_whole) / (b_part / b_whole):.{digits}f}×"


def mib(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    return f"{size / 2**20:.1f} MiB" if size >= 2**20 else f"{size / 2**10:.1f} KiB"


def context() -> dict:
    S = load_json("results/summary.json")
    M = load_json("data/MASKING.json")
    L = load_json("results/live_checks.json")
    T, C, K, CAP = S["totals"], S["corpus"], S["checks"], S["captured"]
    TIERS = S["tiers"]
    AC, B26, NAS = S["apps_counts"], S["bfs_2026"], S["new_app_share"]
    C26 = next(c for c in S["cohort"] if c["year"] == 2026)
    C26_NON = next(c for c in S["cohort_non_net_10p"] if c["year"] == 2026)
    C26_DET = S["cohort_2026_detail"]
    C26R = next(c for c in S["cohort_2026"] if c["year"] == 2026)
    PUB, ALL, SAME = CAP["published_set"], CAP["with_removed"], CAP["same_apps"]
    W = S["writing"]
    LEG = S["legacy_comparison"]
    TM = S["timing"]
    BC = S["bicm_crosscheck"]
    IDF = S["id_forensics"]
    CAMP = S["campaigns"]
    CAMP_CAT = CAMP["catalog"]
    CAMP_REG = CAMP["regularity_vs_matched_organic"]
    CAMP_CAP = CAMP["network2_vs_bernoulli_cap"]
    CAMP_DOW = CAMP["day_of_week"]
    CAMP_INST = CAMP["install_cohort_mature"]
    CAMP_SP = CAMP["local_spillover_mature"]
    CAMP_PKG = CAMP["package_size_check"]
    CAMP_UNSUP = CAMP["unsupervised_boundary_check"]
    ACT = S["actionable"]
    AG = S["all_groups"]
    LFL_ALL = next(r for r in ACT["like_for_like_3m_by_degree"] if r["bucket"] == "All 3+")
    TC = load_csv("timing_check.csv")
    TC_VAL = [r for r in TC if r["validated"] == "True"]
    TC_EXCL = [r for r in TC if r["validated"] != "True"]
    NG_ROWS = load_csv("network_groups.csv")
    NG_VAL = [r for r in NG_ROWS if r["validated"] == "True"]
    NG_EXCL = [r for r in NG_ROWS if r["validated"] != "True"]
    C26SEP = next(c for c in S["cohort_sep_2026"] if c["year"] == 2026)
    MONTHLY_ROWS = load_csv("monthly_volume.csv")
    MONTHS = {r["month"]: int(r["reviews"]) for r in MONTHLY_ROWS}
    MONTHS_LISTED = {r["month"]: int(r["listed_reviews"]) for r in MONTHLY_ROWS}
    MONTHS_DELISTED = {r["month"]: int(r["delisted_reviews"]) for r in MONTHLY_ROWS}
    DEG = {b["bucket"]: b for b in TM["intra_by_degree"]}
    confessions = load_csv("confessions.csv")
    have_null = "shuffled" in K
    P = S["params"]
    said_in_set = [r for r in confessions if r["in_set"] == "True"]
    said_core_stores = len({r["store"] for r in said_in_set if r["in_core"] == "True"})
    said_synced_stores = len({r["store"] for r in said_in_set if r["in_core"] != "True"})
    said_with_pk_mobile = sum(1 for r in confessions if re.search(r"\(\+92 3\d\d|\(03\d\d ", r["phone_tokens"]))
    audit = collections.Counter(r["category"] for r in load_csv("one_star_audit.csv"))
    network_sizes = ", ".join(str(x) for x in T["network_sizes"])
    network_total_sizes = ", ".join(str(x) for x in T["network_total_sizes"])
    masked_network_stores = sum(1 for r in load_csv("network_stores.csv") if "[STORE-" in r["store"])
    redacted_uncorrob_stores = sum(1 for r in load_csv("network_stores.csv") if r.get("display_name_redacted") == "True")
    bfs_leaning_removed = sum(1 for r in load_csv("bfs_apps.csv") if r["is_30pct_plus_5p"] == "True" and r["listed"] != "True")
    RA, RO = CAP["removed_apps"]["these_stores"], CAP["removed_apps"]["everyone_else"]

    s1_cross_obs = sum(int(r["cross_le7d_count"]) for r in TC)
    s1_cross_tot = sum(int(r["dev_overlaps"]) for r in TC)
    s1_cross_pct = round(100.0 * s1_cross_obs / s1_cross_tot, 1) if s1_cross_tot else 0.0

    def gone(group: dict) -> int:
        return group["seen_removed"] + group["app_removed"]

    left_out = CAP["published_set"]["not_requested_again"]
    recheck_scope = "every review" if left_out == 0 else f"all but {left_out:,} of the reviews"

    def count_of(part: int, whole: int) -> str:
        return f"All {whole}" if part == whole else f"{part} of the {whole}"

    def raids() -> str:
        return ", ".join(f"`{x['app_handle']}` {x['stores']} stores" for x in S["one_star_together"]) or "none in this snapshot"

    def link(review_id) -> str:
        return REVIEW_URL.format(review_id)

    def headline_table() -> str:
        excl_stores = sum(int(r["total_stores"]) for r in NG_EXCL)
        rows = [
            ("Stores in the two validated networks", f"**{n(T['stores'])}**: {n(T['core_stores'])} core stores in {T['networks']} networks, plus {n(T['synced_stores'])} synced stores ({n(ACT['corroborated_stores'])} carry the strongest store-level evidence). *{len(NG_EXCL)} smaller Stage-1 clusters ({excl_stores} stores) did not clear the second-stage check and are left out of the store list*", "`results/network_stores.csv`"),
            ("Network sizes (core + synced)", f"**{T['networks']} networks**: {network_total_sizes} *(core: {network_sizes})*", "`results/network_groups.csv`"),
            ("Live reviews (as of " + S["snapshot"][:10] + ")", f"**{n(T['reviews'])}** on {n(T['apps'])} apps from {n(T['developers'])} developers; {pct(T['five_star'], T['reviews'])} are five stars. {n(T['reviews_on_removed_apps'])} are on {T['removed_apps']} delisted apps", "`results/network_reviews.csv`"),
            ("Reviews posted after Shopify's [July 6, 2026 update](https://community.shopify.dev/t/strengthening-trust-in-app-store-reviews/35829)", f"**{n(T['since_crackdown_listed'])}** on listed apps ({n(T['since_crackdown'])} including {n(T['since_crackdown_delisted'])} on delisted apps); {n(MONTHS_LISTED.get('2026-10', 0))} listed from Oct and {n(MONTHS_LISTED.get('2026-11', 0))} listed from Nov. *Single snapshot — does not show a trend*", "`results/monthly_volume.csv`"),
            ("Built for Shopify apps launched in 2026 (10+ reviews)", f"**{B26['leaning']} of {B26['total_10p']}** ({pct(B26['leaning'], B26['total_10p'])}) get ≥30% and ≥5 reviews from these networks ({B26['majority']} get ≥50%). Requiring **10+ non-network reviews**: **{B26['non_net_10p_leaning']} of {B26['non_net_10p_total']}** ({pct(B26['non_net_10p_leaning'], B26['non_net_10p_total'])})", "`results/bfs_apps.csv`"),
            ("All Built for Shopify apps", f"**{AC['leaning_bfs']}** of {n(AC['bfs_total'])} get ≥30% and ≥5 reviews from these networks ({AC['leaning_bfs_no_min5']} without the ≥5 minimum); {AC['majority_bfs']} get ≥50%; {AC['bfs_any']} have at least one", "`results/bfs_apps.csv`"),
            ("All apps launched in 2026 (10+ reviews)", f"**{C26['leaning']} of {C26['apps']}** ({pct(C26['leaning'], C26['apps'])}) get ≥30% from these networks — **{C26_DET['leaning_lt10_non_net']}** of those {C26['leaning']} would not reach 10 reviews without them. Requiring **10+ non-network reviews**: **{C26_NON['leaning']} of {C26_NON['apps']}** ({pct(C26_NON['leaning'], C26_NON['apps'])})", "`results/cohorts.csv`"),
            ("Oct–Nov 2026 reviews on apps launched in 2026", f"**{n(NAS['network'])} of {n(NAS['total'])} ({pct(NAS['network'], NAS['total'])})** from all {n(T['stores'])} stores (**{n(NAS['corroborated'])}**, or {pct(NAS['corroborated'], NAS['total'])}, from the {n(ACT['corroborated_stores'])} stores with strongest individual evidence). Across all of 2026: **{NAS['windows']['all_2026']['share_pct']}%** (pre-Oct holdout: {NAS['pre_oct_holdout']['oct_nov_share_pct']}%)", "`results/summary.json`"),
            ("Gone from Shopify (live set vs wider set)", f"Live set ({n(PUB['stores'])} stores): **{n(gone(PUB))} of {n(PUB['reviews'])}** gone ({pct(gone(PUB), PUB['reviews'])}; {n(PUB['seen_up'])} last seen live since {CAP['rechecked_since'][:10]}). Including deleted reviews in detection (**{n(ALL['stores'])} stores**): **{n(gone(ALL))} of {n(ALL['reviews'])}** gone ({pct(gone(ALL), ALL['reviews'])})", "[METHODOLOGY §7.6](METHODOLOGY.md#76-what-has-been-removed)"),
            ("Removals on the same " + str(SAME['apps']) + " apps *(wider " + n(ALL['stores']) + "-store set)*", f"**{pct(SAME['network_removed'], SAME['network_reviews'])}** vs **{pct(SAME['other_removed'], SAME['other_reviews'])}** (**{SAME['raw_ratio']:.2f}×** pooled, **{SAME['month_adjusted_ratio']:.2f}×** by calendar month, **{SAME['same_app_ratio']:.2f}×** within the same app) — removals cluster by app", "[METHODOLOGY §7.6](METHODOLOGY.md#76-what-has-been-removed)"),
        ]
        if have_null:
            sh, sk, sc, scc = K["shuffled"], K["shuffled_same_kind"], K["shuffled_same_country"], K["shuffled_same_country_cat"]
            sf, sfc, sfcc = K["shuffled_follow"], K["shuffled_follow_same_country"], K["shuffled_follow_same_country_cat"]
            tot_runs = sh["runs"] + sk["runs"] + sc["runs"] + scc["runs"]
            tot_any = sh["groups_runs_with_any"] + sk["groups_runs_with_any"] + sc["groups_runs_with_any"] + scc["groups_runs_with_any"]
            max_sim = max(sh["group_stores_max"], sk["group_stores_max"], sc["group_stores_max"], scc["group_stores_max"])
            rows += [
                ("Could it be chance? (400 shuffled App Stores)", f"**{AG['stage1_groups']} Stage-1 groups ({n(AG['stage1_core_stores'])} core stores, {n(K['pairs'])} links)** in the real data ({T['networks']} validated). Running Stage-1 Rule 1 across **{tot_runs} shuffled copies** produced a group of 5+ stores in **{tot_any} of {tot_runs}** runs (max {max_sim} stores)", "`results/null_simulations.json`"),
                ("Rule 2 chance matches to real target developers", f"**{n(AG['stage1_synced_stores'])}** in Stage 1 ({n(T['synced_stores'])} in validated networks); accidental hits in shuffled copies average **{sf['mean']:.2f}** globally (max {sf['max']}), **{sfc['mean']:.2f}** same country (max {sfc['max']}), **{sfcc['mean']:.2f}** same country + category (max {sfcc['max']})", "`results/null_simulations.json`"),
            ]
        said, ost, cp = S["said"], S["one_star_totals"], S["copies"]
        oc, n1bo, o3p = TM["overall_cross"], TM["net1_bicm_only_edges"], TM["ordinary_3p_dev_pairs"]
        pods = IDF["operator_pods"]
        tz1 = IDF["timezone_us_by_network"][0]
        tz2 = IDF["timezone_us_by_network"][1]
        us_base = IDF["timezone_baseline_countries"]["United States"]
        cr_t1 = IDF["cross_store_b2b_small_apps"]["both_tier1"]
        wov = W["app_month_overlap"]
        rows += [
            ("Independent timing check *(dates never used in detection)*", f"**{oc['le7d_pct']:.1f}%** of shared-developer overlaps on core links fall within 7 days vs **{o3p['le7d_pct']:.1f}%** for {n(o3p['pairs'])} ordinary pairs sharing 3+ developers. Median gap between a store's reviews: **{TM['intra_tier1']['median_days']:.0f} days** vs **{TM['intra_others']['median_days']:.0f} days** (3+ devs)", "[METHODOLOGY §7.7](METHODOLOGY.md#77-when-they-review-independent-timing-check)"),
            ("Writing & install age *(same app, same month)*", f"Across {n(wov['cells'])} overlapping app-months ({n(wov['network_reviews_covered'])} reviews): brochure phrasing **{wov['network']['pct_brochure']:.1f}%** vs **{wov['everyone_weighted']['pct_brochure']:.1f}%**; 1–6 days after install **{wov['network']['pct_1_7_days']:.1f}%** vs **{wov['everyone_weighted']['pct_1_7_days']:.1f}%**; mentions support **{wov['network']['pct_support']:.1f}%** vs **{wov['everyone_weighted']['pct_support']:.1f}%**", "[METHODOLOGY §7.1](METHODOLOGY.md#71-what-the-five-star-reviews-say)"),
            ("Review-ID clock & co-firing pairs", f"Network 2's US-listed stores post **{tz2['sd_pct_asia_window']:.1f}%** of active days during Asia daytime hours and **{tz2['sd_pct_midday_peak']:.1f}%** during US midday (ordinary US: **{us_base['sd_pct_midday_peak']:.1f}%**). **{cr_t1['eq1']}** literally consecutive global IDs (`Δid = 1`) on the same small app. **{pods['real_pairs_by_network']['0']}** pairs in Network 1 post within 15 IDs on 3+ days vs **{pods['sched_intact_by_network']['0']:.1f}–{pods['sched_slot_by_network']['0']:.1f}** expected from shared hours alone", "[METHODOLOGY §7.8](METHODOLOGY.md#78-review-id-clock-time-of-day-minute-level-bursts-and-co-firing-store-pairs)"),
            ("Bounded campaigns & delivery cadence *(post-network)*", f"**{CAMP_CAT['total_campaigns']}** app campaigns (≥5 reviews, ≥14d gap) hold **{CAMP_CAT['total_campaign_reviews_pct']:.1f}%** of live reviews ({CAMP_CAT['by_network']['0']['campaigns']} in Net 1, {CAMP_CAT['by_network']['1']['campaigns']} in Net 2; {CAMP_CAT['by_network']['0']['multi_wave_apps']} multi-wave apps). Network 2 runs an even `≤1/day` drip-feed (**Fano {CAMP_REG['1']['metrics']['fano_daily']['net_median']:.2f}** vs {CAMP_REG['1']['metrics']['fano_daily']['org_median']:.2f} organic, `p = {CAMP_REG['1']['metrics']['fano_daily']['mwu_p']:.1e}`); Network 1 mixes drip-feeds ({CAMP_REG['0']['fano_buckets_net']['pct_drip_lt075']:.1f}%) and bursts ({CAMP_REG['0']['fano_buckets_net']['pct_burst_gt125']:.1f}%), posts flat 7 days/week (**{CAMP_REG['0']['metrics']['weekend_pct']['net_median']:.1f}%** vs {CAMP_REG['0']['metrics']['weekend_pct']['org_median']:.1f}% weekends), and sees **{CAMP_SP['spillover_ratio']:.2f}×** non-Tier-1 spillover inside campaign dates", "`results/campaigns.csv`, [METHODOLOGY §7.10](METHODOLOGY.md#710-bounded-campaigns-drip-feed-vs-burst-cadence-and-install-cohort-footprints)"),
            ("Strongest-evidence stores & high-volume apps", f"**{n(ACT['corroborated_stores'])}** of {n(T['stores'])} stores ({pct(ACT['corroborated_stores'], T['stores'])}, **{n(ACT['corroborated_live_reviews'])}** live reviews) carry a paid complaint, word-for-word copy, or Network 1 co-firing pair. **{ACT['priority_audit_apps']}** listed apps (**{ACT['priority_audit_bfs_apps']}** BFS) get ≥50% of their reviews from these networks (≥5 reviews, ≥3 from corroborated stores)", "`results/network_stores.csv`, `results/network_apps.csv`"),
            ("Unpaid-review complaints", f"**{said['network_stores']}** of {said['total_stores']} complaining stores ({said['network_reviews']} of {said['total_reviews']} reviews saying promised review payment never arrived) are in Network 1 (chance expects **{said['expected_by_chance_matched']:.2f}** matched on developer count)", "`evidence/confessions.md`"),
            ("One-star reviews by these stores", f"{ost['total']} in all: {ost['confessions']} unpaid-review complaints, {ost['raid_or_dispute']} on apps hit by 1-star bursts or payment disputes, {ost['unpaid_install_or_incentive']} unpaid-install, incentive, or solicitation reports", "`results/one_star_audit.csv`"),
            ("Word-for-word identical five-star reviews", f"**{cp['network']['identical_on_listed_apps']} identical pairs** live at snapshot ({CAP['copies']['identical']} counting deleted reviews; {cp['network']['shared']} shared-wording pairs)", "`results/verbatim_copies.csv`"),
            ("Same store name in two countries (within Tier 1)", f"**{S['country_hops_count']}** store names (`The Sunnah Store`: Bangladesh + UK; `Elitesouq`: UAE + US) — {S['country_hops_count_all']} names appear under multiple countries across the full corpus", "`results/country_hops.csv`"),
        ]
        out = ["| | | Check in |", "| --- | --- | --- |"]
        out += [f"| {a} | {b} | {c} |" for a, b, c in rows]
        return "\n".join(out)

    def monthly_share_table() -> str:
        out = [
            "| Month (2026) | Live reviews on 2026 apps | From the 2 networks | Share | Strongest-evidence stores |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
        for r in NAS["monthly_2026"]:
            lbl = f"{r['month']} *(Dec 1–4)*" if r["partial"] else r["month"]
            bold = "**" if r["month"] in ("2026-10", "2026-11") else ""
            out.append(
                f"| {bold}{lbl}{bold} | {n(r['total'])} | {bold}{n(r['network'])}{bold} | {bold}{r['share_pct']:.1f}%{bold} | {n(r['corroborated'])} ({r['corroborated_pct']:.1f}%) |"
            )
        w = NAS["windows"]
        out.append(
            f"| **Oct–Nov 2026 (headline)** | **{n(w['oct_nov']['total'])}** | **{n(w['oct_nov']['network'])}** | **{w['oct_nov']['share_pct']:.1f}%** | **{n(NAS['corroborated'])} ({pct(NAS['corroborated'], NAS['total'])})** |"
        )
        out.append(
            f"| Sep–Nov 2026 | {n(w['sep_nov']['total'])} | {n(w['sep_nov']['network'])} | {w['sep_nov']['share_pct']:.1f}% | — |"
        )
        out.append(
            f"| Jul–Nov 2026 | {n(w['jul_nov']['total'])} | {n(w['jul_nov']['network'])} | {w['jul_nov']['share_pct']:.1f}% | — |"
        )
        out.append(
            f"| All 2026 (Jan–Dec 4) | {n(w['all_2026']['total'])} | {n(w['all_2026']['network'])} | {w['all_2026']['share_pct']:.1f}% | — |"
        )
        return "\n".join(out)

    def network_groups_table() -> str:
        out = [
            "| Network | Status | Core + Synced | Reviews | Devs | 5★ | ≤7d | ≥4w | Brochure | Top developers | Top countries | Note |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |",
        ]
        excl_idx = 0
        for r in NG_ROWS:
            if r["validated"] == "True":
                lbl = f"**{int(r['network_id']) + 1}**"
                status = "Validated"
            else:
                excl_idx += 1
                lbl = f"Excl. {chr(64 + excl_idx)}"
                status = "Excluded"
            sz = f"**{r['total_stores']}** ({r['core_stores']}+{r['synced_stores']})"
            td = r["top_developers"] if r["top_developers"] else "—"
            out.append(
                f"| {lbl} | {status} | {sz} | {n(r['reviews'])} | {r['developers']} | {r['pct_five_star']}% | "
                f"{r['pct_le_7d']}% | {r['pct_ge_4w']}% | {r['pct_brochure']}% | "
                f"{td} | {r['top_countries']} | {r['note']} |"
            )
        return "\n".join(out)

    def removal_strat_table() -> str:
        low, hi = SAME["low_share_lt10"], SAME["high_share_ge50"]
        surv = SAME["live_tier1_survivorship"]
        rows = [
            (f"Pooled (wider {n(ALL['stores'])}-store set, {SAME['apps']} apps)", f"{pct(SAME['network_removed'], SAME['network_reviews'])} vs {pct(SAME['other_removed'], SAME['other_reviews'])}", f"**{SAME['raw_ratio']:.2f}×**"),
            ("Stratified by review month", f"{SAME['network_removed']} vs {SAME['expected_network_removed_month_adj']:.1f} expected", f"**{SAME['month_adjusted_ratio']:.2f}×**"),
            ("Stratified by app (other reviewers of same app)", f"{SAME['same_app_obs']} vs {SAME['same_app_exp']:.1f} ({n(SAME['same_app_covered'])} reviews covered)", f"**{SAME['same_app_ratio']:.2f}×**"),
            ("Mantel–Haenszel odds ratio across apps", "same-app 2×2 tables", f"**{SAME['mantel_haenszel_or']:.2f}**"),
            ("Same app (apps with 10+ other reviews)", f"{SAME['same_app_10p_obs']} vs {SAME['same_app_10p_exp']:.1f} ({n(SAME['same_app_10p_covered'])} covered)", f"**{SAME['same_app_10p_ratio']:.2f}×**"),
            ("Stratified by app × calendar month", f"{SAME['same_app_month_obs']} vs {SAME['same_app_month_exp']:.1f} ({n(SAME['same_app_month_covered'])} covered)", f"**{SAME['same_app_month_ratio']:.2f}×**"),
            ("Subgroup: apps with <10% network share", f"{pct(low['network_removed'], low['network_reviews'])} ({low['network_removed']}/{low['network_reviews']}) vs {pct(low['other_removed'], low['other_reviews'])} ({low['other_removed']}/{n(low['other_reviews'])})", f"{times(low['network_removed'], low['network_reviews'], low['other_removed'], low['other_reviews'])}"),
            ("Subgroup: apps with ≥50% network share", f"{pct(hi['network_removed'], hi['network_reviews'])} ({hi['network_removed']}/{n(hi['network_reviews'])}) vs {pct(hi['other_removed'], hi['other_reviews'])} ({hi['other_removed']}/{n(hi['other_reviews'])})", f"{times(hi['network_removed'], hi['network_reviews'], hi['other_removed'], hi['other_reviews'])}"),
            (f"Live Tier 1 only ({n(PUB['stores'])} stores, survivorship artifact)", f"{pct(surv['network_removed'], surv['network_reviews'])} ({surv['network_removed']}/{n(surv['network_reviews'])}) vs {pct(surv['other_removed'], surv['other_reviews'])} ({surv['other_removed']}/{n(surv['other_reviews'])})", f"{times(surv['network_removed'], surv['network_reviews'], surv['other_removed'], surv['other_reviews'])}"),
        ]
        out = ["| Stratification / cut | Observed vs baseline | Ratio / OR |", "| --- | --- | ---: |"]
        out += [f"| {a} | {b} | {c} |" for a, b, c in rows]
        return "\n".join(out)

    def pod_null_table() -> str:
        p = IDF["operator_pods"]
        cols = [f"Network {i+1}" for i in range(T["networks"])]
        out = ["| Null model | All | " + " | ".join(cols) + " |", "| --- | ---: | " + " | ".join(["---:"] * len(cols)) + " |"]
        out.append("| **Observed pairs (`Δid ≤ " + str(p["max_did"]) + "`, " + str(p["min_days"]) + "+ days)** | **" + str(p["real_pairs"]) + "** | " + " | ".join(f"**{p['real_pairs_by_network'][str(i)]}**" for i in range(T["networks"])) + " |")
        out.append(f"| Global daily ID pool ({p['shuffles']} trials) | {p['null_pairs_mean']:.2f} | " + " | ".join(["—"] * len(cols)) + " |")
        out.append(f"| Schedule-preserving: store-days intact ({p['schedule_shuffles']} trials) | {p['sched_intact_null_mean']:.2f} | " + " | ".join(f"{p['sched_intact_by_network'][str(i)]:.2f}" for i in range(T["networks"])) + " |")
        out.append(f"| Schedule-preserving: occupied slots shuffled ({p['schedule_shuffles']} trials) | {p['sched_slot_null_mean']:.2f} | " + " | ".join(f"{p['sched_slot_by_network'][str(i)]:.2f}" for i in range(T["networks"])) + " |")
        return "\n".join(out)

    def pub_delay_summary() -> str:
        by_h = {r["utc_hour"]: r for r in IDF["calibration"]["publication_delay_utc"]}
        h5, h6, h7 = by_h.get(5, {}), by_h.get(6, {}), by_h.get(7, {})
        p56 = h5.get("prev_day", 0) + h6.get("prev_day", 0)
        t56 = h5.get("total", 0) + h6.get("total", 0)
        return (
            f"{p56} of {t56} unedited reviews first seen 05:00–06:59 UTC "
            f"({h5.get('prev_day', 0)}/{h5.get('total', 0)} in 05:00, {h6.get('prev_day', 0)}/{h6.get('total', 0)} in 06:00) "
            f"still carry the previous day's date; new dates begin appearing at 07:00 UTC "
            f"({h7.get('same_day', 0)} of {h7.get('total', 0)})"
        )

    def null_table() -> str:
        if not have_null:
            return "*(The reshuffling tests were skipped in this run: `python scripts/analyze.py` without `--skip-shuffles` computes them.)*"
        real = K["real"]
        models = [
            ("1. Global shuffle", K["shuffled"], K["shuffled_follow"]),
            ("2. Same app category", K["shuffled_same_kind"], K["shuffled_follow_same_kind"]),
            ("3. Same store country", K["shuffled_same_country"], K["shuffled_follow_same_country"]),
            ("4. Same country + category", K["shuffled_same_country_cat"], K["shuffled_follow_same_country_cat"]),
        ]
        out = [
            "| Reshuffle test | Runs | Edges moved | Rule 1 pairs: mean (max) | **Rule 1 groups of 5+: runs with any (max stores)** | Rule 2 synced added: mean (max) |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
        out.append(
            f"| **Real Shopify data (Stage 1)** | — | — | **{n(real['pairs'])}** | **{AG['stage1_groups']} groups ({n(AG['stage1_core_stores'])} stores; {T['networks']} validated)** | **{n(AG['stage1_synced_stores'])}** |"
        )
        for label, c, f in models:
            out.append(
                f"| {label} | {c['runs']} | {c['pct_edges_moved']}% | "
                f"{c['mean']:.2f} ({c['max']}) | **{c['groups_runs_with_any']}/{c['runs']} (max {c['group_stores_max']})** | "
                f"{f['mean']:.2f} ({f['max']}) |"
            )
        return "\n".join(out)

    def sensitivity_table() -> str:
        out = [
            "| Variant | Networks | Core stores | Synced | Stores | Reviews | Apps | Five stars | After Jul 6 | New BFS apps at 30%+ | New apps at 30%+ |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for r in load_csv("sensitivity.csv"):
            bold = "**" if r["scenario"] == "baseline" else ""
            out.append(
                f"| {bold}{r['description']}{bold} | {r['core_networks']} | {r['core_stores']} | {r['synced_stores']} | {bold}{r['total_stores']}{bold} | {n(r['reviews'])} | {r['apps']} | "
                f"{float(r['pct_five_star']):.1f}% | {float(r['pct_since_crackdown']):.1f}% | {r['bfs_2026_leaning']} of {r['bfs_2026_apps']} | {r['new_2026_leaning']} of {r['new_2026_apps']} |"
            )
        return "\n".join(out)

    def sensitivity_range(column: str) -> str:
        values = [float(r[column]) for r in load_csv("sensitivity.csv")]
        return f"{min(values):.1f}% and {max(values):.1f}%"

    def writing_table() -> str:
        r, e = W["network"], W["everyone"]
        ov = W["app_month_overlap"]
        ovn, ove = ov["network"], ov["everyone_weighted"]
        mr, me = W["matched"]["network"], W["matched"]["everyone"]
        rows = [
            ("Brochure phrasing (\"for Shopify stores\", \"useful option\", \"looks like a\" ...)", "pct_brochure"),
            ("Written 1 to 6 days after installing", "pct_1_7_days"),
            ("Written under 30 days after installing", "pct_within_month"),
            ("Mentions support, customer service or the team", "pct_support"),
            ("Contains \"thank\"", "pct_thanks"),
            ("Contains an exclamation mark", "pct_exclam"),
        ]
        out = [
            f"| | Same app × month: Tier 1 ({n(ovn['n'])}) | Same app × month: Others weighted | Non-net 2026 apps Jul–Dec: Tier 1 ({n(mr['n'])}) | Non-net 2026 apps Jul–Dec: Others ({n(me['n'])}) | All 2025+: Tier 1 ({n(r['n'])}) | All 2025+: Others ({n(e['n'])}) |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        out += [
            f"| {label} | **{ovn[key]:.1f}%** | {ove[key]:.1f}% | {mr[key]:.1f}% | {me[key]:.1f}% | {r[key]:.1f}% | {e[key]:.1f}% |"
            for label, key in rows
        ]
        return "\n".join(out)

    def timing_table() -> str:
        out = [
            "| Network | Status | Stores | In first 7-day rule | Core links | Cross-store ≤7d (vs perm null) | Cross-store median Δt | Same-store gap on core devs (≤7d) | Same-store same-day |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        excl_i = 0
        for r in TC:
            if r["validated"] == "True":
                lbl = f"**{int(r['network_id']) + 1}**"
                st = "Validated"
            else:
                excl_i += 1
                lbl = f"Excl. {chr(64 + excl_i)}"
                st = "Excluded"
            ov = int(r["legacy_overlap_stores"])
            ex = int(r["legacy_excluded_stores"])
            leg_cell = f"{ov}" if not ex else f"{ov} *(+{ex} dropped by 35% cap)*"
            ratio = float(r["cross_ratio_vs_null"])
            cross_cell = f"**{float(r['cross_le7d_pct']):.1f}%** vs {float(r['null_le7d_pct']):.1f}% ({ratio:.2f}×)"
            intra_cell = f"**{float(r['intra_core_median_days']):.1f}d** ({float(r['intra_core_le7d_pct']):.1f}%)"
            out.append(
                f"| {lbl} | {st} | {r['total_stores']} | {leg_cell} | {n(r['core_edges'])} | "
                f"{cross_cell} | {float(r['cross_median_days']):.1f}d | {intra_cell} | {float(r['intra_core_sameday_pct']):.1f}% |"
            )
        return "\n".join(out)

    def degree_timing_table() -> str:
        out = [
            "| Developers reviewed by store | Tier 1 stores | Tier 1 median gap (≤1d / ≤7d) | All other stores | Other stores median gap (≤1d / ≤7d) |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
        for b in TM["intra_by_degree"]:
            tn, to = b["network"], b["others"]
            out.append(
                f"| {b['bucket']} | {n(tn['stores'])} | **{tn['median_days']:.1f}d** ({tn['pct_le_1d']:.1f}% / {tn['pct_le_7d']:.1f}%) | "
                f"{n(to['stores'])} | {to['median_days']:.1f}d ({to['pct_le_1d']:.1f}% / {to['pct_le_7d']:.1f}%) |"
            )
        return "\n".join(out)

    def timezone_table() -> str:
        us_b = IDF["timezone_baseline_countries"]["United States"]
        out = [
            "| Network (US-listed stores) | US stores (store-days) | Overnight–early AM (`< 1/3`) | US midday–aft. peak (`1/2–5/6`) | China/HK daytime (`≥5/6` or `<1/3`) | Target-dev control: overnight (net vs other US store-days) |",
            "| --- | ---: | ---: | ---: | ---: | --- |",
        ]
        out.append(
            f"| *Ordinary US baseline* | *({n(us_b['store_days'])} store-days)* | *{us_b['sd_pct_early_third']:.1f}%* | *{us_b['sd_pct_midday_peak']:.1f}%* | *{us_b['sd_pct_asia_window']:.1f}%* | *—* |"
        )
        for r in IDF["timezone_us_by_network"]:
            gid = r["network_id"] + 1
            tc = r["target_devs_control"]
            ctrl = f"**{tc['net_pct_early_third']:.1f}%** ({tc['net_store_days']}d) vs {tc['other_pct_early_third']:.1f}% ({tc['other_store_days']}d, {tc['other_stores']} stores)"
            out.append(
                f"| **{gid}** | {r['us_stores']} ({n(r['us_store_days'])}) | "
                f"**{r['sd_pct_early_third']:.1f}%** | **{r['sd_pct_midday_peak']:.1f}%** | **{r['sd_pct_asia_window']:.1f}%** | {ctrl} |"
            )
        return "\n".join(out)

    def actionable_table() -> str:
        out = [
            "| Network | Total stores | Strongest evidence (complaint / copy / N1 co-firing) | Any ID/timing signal (≥1 of 4) | 2+ signal families | Live reviews by strongest-evidence stores |",
            "| ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for r in ACT["by_network"]:
            gid = r["network_id"] + 1
            out.append(
                f"| {gid} | {r['total_stores']} | **{r['corroborated_stores']}** ({pct(r['corroborated_stores'], r['total_stores'])}) | "
                f"{r['any_marker_stores']} ({pct(r['any_marker_stores'], r['total_stores'])}) | "
                f"{r['two_family_stores']} ({pct(r['two_family_stores'], r['total_stores'])}) | "
                f"{n(r['corroborated_reviews'])} ({pct(r['corroborated_reviews'], r['total_reviews'])}) |"
            )
        out.append(
            f"| **Total** | **{n(T['stores'])}** | **{n(ACT['corroborated_stores'])} ({pct(ACT['corroborated_stores'], T['stores'])})** | "
            f"{n(ACT['any_marker_stores'])} ({pct(ACT['any_marker_stores'], T['stores'])}) | "
            f"**{n(ACT['two_family_stores'])} ({pct(ACT['two_family_stores'], T['stores'])})** | "
            f"**{n(ACT['corroborated_live_reviews'])} ({pct(ACT['corroborated_live_reviews'], T['reviews'])})** |"
        )
        return "\n".join(out)

    def like_for_like_table() -> str:
        out = [
            "| Developers reviewed | Tier 1: ≥1 marker | Ordinary: ≥1 marker | Tier 1: ≥2 markers | Ordinary: ≥2 markers |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
        for b in ACT["like_for_like_3m_by_degree"]:
            bold = "**" if b["bucket"] == "All 3+" else ""
            out.append(
                f"| {bold}{b['bucket']}{bold} | {bold}{b['tier1_1p_pct']:.1f}%{bold} ({b['tier1_1p']}/{b['tier1_stores']}) | "
                f"{b['ordinary_1p_pct']:.2f}% ({n(b['ordinary_1p'])}/{n(b['ordinary_stores'])}) | "
                f"{bold}{b['tier1_2p_pct']:.1f}%{bold} ({b['tier1_2p']}/{b['tier1_stores']}) | "
                f"{b['ordinary_2p_pct']:.2f}% ({n(b['ordinary_2p'])}/{n(b['ordinary_stores'])}) |"
            )
        return "\n".join(out)

    def fmt_p(p) -> str:
        if p is None:
            return "—"
        if p < 1e-4:
            return f"`{p:.1e}`"
        return f"`{p:.4f}`"

    def campaign_gap_table() -> str:
        out = [
            "| Quiet-gap threshold | Net 1 app campaigns (≥5 revs) | Net 1 share of live reviews | Net 1 dev-level share | Net 2 app stretches (≥5 revs) | Net 2 share of live reviews | Net 2 dev-level share |",
            "| ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for row in CAMP_CAT["gap_sensitivity"]:
            g = row["gap_days"]
            a0, a1 = row["app_level"]["0"], row["app_level"]["1"]
            d0, d1 = row["dev_level"]["0"], row["dev_level"]["1"]
            b = "**" if g == CAMP["params"]["gap_days"] else ""
            out.append(
                f"| {b}{g} days{b} | {b}{a0['campaigns']}{b} (med {a0['median_reviews']:.0f} in {a0['median_window_days']:.0f}d) | "
                f"{b}{a0['reviews_pct']:.1f}%{b} ({n(a0['reviews'])}) | {d0['reviews_pct']:.1f}% ({d0['campaigns']}) | "
                f"{b}{a1['campaigns']}{b} (med {a1['median_reviews']:.0f} in {a1['median_window_days']:.0f}d) | "
                f"{b}{a1['reviews_pct']:.1f}%{b} ({n(a1['reviews'])}) | {d1['reviews_pct']:.1f}% ({d1['campaigns']}) |"
            )
        return "\n".join(out)

    def campaign_regularity_table() -> str:
        r0, r1 = CAMP_REG["0"], CAMP_REG["1"]
        m0, m1 = r0["metrics"], r1["metrics"]
        specs = [
            ("Daily Fano (`Var/Mean`, `<1` = even)", "fano_daily", "{:.2f}"),
            ("Weekly Fano (`≥14d` windows)", "fano_weekly", "{:.2f}"),
            ("Review-ID gap CV (`Δid`)", "cv_id_gap", "{:.2f}"),
            ("Same-day consecutive gaps (`Δt = 0`)", "same_day_gap_pct", "{:.1f}%"),
            ("Unique active days / reviews", "unique_days_pct", "{:.1f}%"),
            ("KS distance vs Uniform (`lower` = flatter)", "ks_uniform", "{:.3f}"),
            ("Weekend share (`Sat + Sun`)", "weekend_pct", "{:.1f}%"),
        ]
        out = [
            f"| Metric (median across waves, `N≥{CAMP['params']['regularity_min_n']}`, `span≥{CAMP['params']['regularity_min_span_days']}d`) | **Net 1** (`k={r0['waves']}`, med {r0['median_n']:.0f} in {r0['median_span_days']:.0f}d) | Matched Org (`k={r0['matched_organic_waves']}`) | *p* (MWU) | **Net 2** (`k={r1['waves']}`, med {r1['median_n']:.0f} in {r1['median_span_days']:.0f}d) | Matched Org (`k={r1['matched_organic_waves']}`) | *p* (MWU) |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for label, key, fm in specs:
            x0, x1 = m0[key], m1[key]
            out.append(
                f"| {label} | **{fm.format(x0['net_median'])}** | {fm.format(x0['org_median'])} | {fmt_p(x0['mwu_p'])} | "
                f"**{fm.format(x1['net_median'])}** | {fm.format(x1['org_median'])} | {fmt_p(x1['mwu_p'])} |"
            )
        return "\n".join(out)

    def campaign_dow_table() -> str:
        lbls = CAMP_DOW["labels"]
        out = [
            "| Group (2025+ live reviews by ID-recovered date) | Reviews | " + " | ".join(lbls) + " | **Sat+Sun** |",
            "| --- | ---: | " + " | ".join(["---:"] * 7) + " | ---: |",
        ]
        for key, title in (
            ("net0", "**Network 1**"),
            ("net1", "**Network 2**"),
            ("organic_all", "Organic (non-Tier-1 apps)"),
            ("organic_us", "Organic US stores (non-Tier-1 apps)"),
        ):
            d = CAMP_DOW[key]
            cells = " | ".join(f"{v:.1f}%" for v in d["pcts"])
            out.append(f"| {title} | {n(d['total'])} | {cells} | **{d['weekend_pct']:.1f}%** |")
        return "\n".join(out)

    def campaign_install_table() -> str:
        i0, i1 = CAMP_INST["0"], CAMP_INST["1"]
        m0, m1 = i0["metrics"], i1["metrics"]
        out = [
            f"| Metric (mature apps launched `≥{CAMP['params']['mature_app_min_age_days']}d` prior, `N≥{CAMP['params']['regularity_min_n']}`, `span≥{CAMP['params']['regularity_min_span_days']}d`) | **Net 1** (`k={i0['waves']}`) | Matched Mature Org (`k={i0['matched_organic_waves']}`) | *p* (MWU) | **Net 2** (`k={i1['waves']}`) | Matched Mature Org (`k={i1['matched_organic_waves']}`) | *p* (MWU) |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        rows = [
            ("Install-date spread ratio `sd(install)/sd(review)`", "install_spread_ratio", "{:.2f}"),
            ("Usage–date correlation `r(review_date, usage_days)`", "usage_date_corr", "{:+.2f}"),
            ("Median usage age (days)", "med_usage_days", "{:.1f}d"),
        ]
        for label, key, fm in rows:
            x0, x1 = m0[key], m1[key]
            out.append(
                f"| {label} | **{fm.format(x0['net_median'])}** | {fm.format(x0['org_median'])} | {fmt_p(x0['mwu_p'])} | "
                f"**{fm.format(x1['net_median'])}** | {fm.format(x1['org_median'])} | {fmt_p(x1['mwu_p'])} |"
            )
        out.append(
            f"| Waves with linear batch-install ramp (`r > +0.50`) | **{i0['ramp_gt05_net_pct']:.1f}%** ({i0['ramp_gt05_net']}/{i0['waves']}) | "
            f"{i0['ramp_gt05_org_pct']:.1f}% ({i0['ramp_gt05_org']}/{i0['matched_organic_waves']}) | — | "
            f"**{i1['ramp_gt05_net_pct']:.1f}%** ({i1['ramp_gt05_net']}/{i1['waves']}) | "
            f"{i1['ramp_gt05_org_pct']:.1f}% ({i1['ramp_gt05_org']}/{i1['matched_organic_waves']}) | — |"
        )
        return "\n".join(out)

    def cohort_table() -> str:
        bynon = {c["year"]: c for c in S["cohort_non_net_10p"]}
        by26 = {c["year"]: c for c in S["cohort_2026"]}
        bysep = {c["year"]: c for c in S["cohort_sep_2026"]}
        out = [
            "| Launched | 10+ total reviews | 30%+ from Tier 1 | **10+ non-network reviews** | **30%+ (non-net 10+)** | 10+ in 2026 | 30%+ in 2026 | 10+ since Sep 2026 | 30%+ since Sep 2026 |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for c in S["cohort"]:
            nn = bynon.get(c["year"], {"apps": 0, "leaning": 0})
            d = by26.get(c["year"], {"apps": 0, "leaning": 0})
            s9 = bysep.get(c["year"], {"apps": 0, "leaning": 0})
            out.append(
                f"| {c['year']} | {c['apps']} | {c['leaning']} ({pct(c['leaning'], c['apps'])}) | "
                f"{nn['apps']} | **{nn['leaning']} ({pct(nn['leaning'], nn['apps'])})** | "
                f"{d['apps']} | {d['leaning']} ({pct(d['leaning'], d['apps'])}) | "
                f"{s9['apps']} | {s9['leaning']} ({pct(s9['leaning'], s9['apps'])}) |"
            )
        return "\n".join(out)

    def cohort_sep_older_range() -> str:
        shares = [100 * c["leaning"] / c["apps"] for c in S["cohort_sep_2026"] if c["year"] < 2026 and c["apps"]]
        return f"{min(shares):.1f}%–{max(shares):.1f}%"

    def dst_table() -> str:
        out = ["| Country | Winter median `day_frac` (Dec–Feb) | Summer median `day_frac` (Jun–Aug) | Shift (`summer - winter`) |", "| --- | ---: | ---: | ---: |"]
        for r in IDF["calibration"]["dst_check"]:
            out.append(f"| {r['country']} | {r['winter_med_df']:.3f} | {r['summer_med_df']:.3f} | {r['shift_df']:+.3f} |")
        return "\n".join(out)

    def cohort_older_range() -> str:
        shares = [100 * c["leaning"] / c["apps"] for c in S["cohort_2026"] if c["year"] < 2026 and c["apps"]]
        return f"{min(shares):.1f}% to {max(shares):.1f}%"

    def data_files_table() -> str:
        out = ["| File | Rows | Size |", "| --- | ---: | ---: |"]
        for name, size in M["files"].items():
            rows = M.get("rows_by_file", {}).get(name)
            out.append(f"| `{name}` | {n(rows) if rows is not None else ''} | {mib(size)} |")
        return "\n".join(out)

    def results_files_table() -> str:
        out = ["| File | Rows | What it holds |", "| --- | ---: | --- |"]
        for name, what in RESULT_FILES:
            rows = n(len(load_csv(name))) if name.endswith(".csv") else ""
            out.append(f"| `{name}` | {rows} | {what} |")
        return "\n".join(out)

    def membership(row: dict) -> str:
        if row["in_set"] != "True":
            return "outside the caught stores"
        return "core store" if row["in_core"] == "True" else "synced store"

    def confession_blocks(in_set: bool) -> str:
        blocks = []
        for r in confessions:
            if (r["in_set"] == "True") != in_set:
                continue
            status = f"gone from Shopify (404 first recorded {r['removed_at_snapshot'][:10]})" if r["removed_at_snapshot"] else "not seen removed at snapshot"
            badge = " · Built for Shopify" if r["built_for_shopify"] == "True" else ""
            ph_line = f"\n- Phone tokens: {r['phone_tokens']}" if r["phone_tokens"] else "\n- Phone tokens: none in review text"
            blocks.append(
                f"### Review `{r['review_id']}` · {r['store_name']} ({r['country']}) · {membership(r)}\n"
                f"- App: {r['app_name']} (`{r['app_handle']}`){badge}\n"
                f"- {r['reviewed_on']}{' (edited)' if r['edited'] == 'True' else ''} · {r['rating']}★ · {r['usage_text']}\n"
                f"- {link(r['review_id'])} · {status}{ph_line}\n\n"
                f"> {r['body_redacted']}"
            )
        return "\n\n".join(blocks)

    def not_counted_table() -> str:
        out = ["| Review | App | Why it is not counted |", "| --- | --- | --- |"]
        out += [f"| `{rid}` | `{app}` | {why} |" for rid, app, why in NOT_COUNTED]
        return "\n".join(out)

    def shared_numbers() -> str:
        return "; ".join(f"`{t['token']}` in reviews from {' and '.join(s.split(' @ ')[0] for s in t['stores'])}" for t in S["said"]["shared_phone_tokens"])

    def click_confessions() -> str:
        out = []
        for r in confessions:
            if r["removed_at_snapshot"]:
                continue
            quote = r["body_redacted"][:110].rstrip() + ("…" if len(r["body_redacted"]) > 110 else "")
            out.append(f"- {r['store_name']} ({r['country']}, {membership(r)}) on *{r['app_name']}*: {link(r['review_id'])}  \n  \"{quote}\"")
        return "\n".join(out)

    def click_pairs(limit: int = 5) -> str:
        out = []
        for p in L["identical_pairs"][:limit]:
            out.append(
                f"- *{p['app_name']}*: {p['store_1']} ({p['date_1']}, {p['usage_1']}) {link(p['review_id_1'])} "
                f"and {p['store_2']} ({p['date_2']}, {p['usage_2']}) {link(p['review_id_2'])}"
            )
        return "\n".join(out)

    def click_trio() -> str:
        out = []
        for t in L["same_day_trio"]:
            links = ", ".join(f"{r['store'].split(' @ ')[0]} {link(r['review_id'])}" for r in t["reviews"])
            if t.get("all_edited"):
                out.append(f"- *{t['app_name']}*: **synchronized edit** — all three originally posted Oct 24–26 and edited on {t['date']}, all three \"{t['usage_text']}\": {links}")
            else:
                out.append(f"- *{t['app_name']}*: all three posted unedited on {t['date']}, all three \"{t['usage_text']}\": {links}")
        return "\n".join(out)

    def click_hops() -> str:
        out = []
        for h in L["country_hops"]:
            a, b = h["reviews"]
            out.append(f"- `{h['store_name']}`: {a['country']} on {a['date']} {link(a['review_id'])}, {b['country']} on {b['date']} {link(b['review_id'])}")
        return "\n".join(out)

    def click_listings() -> str:
        apps = {r["app_handle"]: r for r in load_csv("network_apps.csv")}
        out = []
        for h in L["listings"]:
            a = apps.get(h)
            if a:
                badge = ", Built for Shopify" if a["built_for_shopify"] == "True" else ""
                out.append(f"- *{a['app_name']}*{badge} *(as of {S['snapshot'][:10]})*: {a['network_reviews']} of {a['total_live_reviews']} live reviews from Tier 1 stores: {a['app_url']}")
        return "\n".join(out)

    zips = {k: v for k, v in M["files"].items() if k.endswith(".zip")}
    ctx = dict(locals())
    ctx.update(A=A, n=n, pct=pct, times=times, mib=mib, len=len, sum=sum, max=max, min=min, round=round, sorted=sorted)
    ctx["snap_day"] = S["snapshot"][:10]
    ctx["zip_total"] = mib(sum(zips.values()))
    ctx["zip_largest"] = mib(max(zips.values()))
    return ctx


def render_all() -> dict[str, str]:
    ctx = context()
    out = {}
    for template, target in TARGETS.items():
        text = (ROOT / "templates" / template).read_text(encoding="utf-8")

        def fill(match: re.Match[str]) -> str:
            try:
                return str(eval(match.group(1).strip(), ctx))  # noqa: S307 - our own templates
            except Exception as err:
                raise SystemExit(f"templates/{template}: cannot evaluate {{{{ {match.group(1).strip()} }}}}: {err!r}") from err

        note = f"<!-- Generated by scripts/render_docs.py from templates/{template}. Edit the template, not this file. -->\n"
        out[target] = note + PLACEHOLDER.sub(fill, text)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="Do not write; exit 1 if a document is out of date")
    args = parser.parse_args()
    stale = []
    for target, text in render_all().items():
        path = ROOT / target
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                stale.append(target)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            print("wrote", target)
    if stale:
        print("out of date:", ", ".join(stale))
        sys.exit(1)


if __name__ == "__main__":
    main()

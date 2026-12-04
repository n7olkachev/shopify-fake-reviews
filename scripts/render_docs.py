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
    (2386704, "shiprocket", "Complaint about missed pickups and charges. Says the company keeps calling to have the review changed."),
    (2409376, "pricefy-io", "Says payment for \"required work\" is overdue, without saying the work was reviews. Left out to be safe."),
]

RESULT_FILES = [
    ("summary.json", "Every figure used in the documents, in one file"),
    ("network_groups.csv", "Tier 1 (high confidence): one row per linked network, with developer/country summary, independent checks and transparency notes"),
    ("network_stores.csv", "Tier 1: one row per caught store (core or synced), review/developer counts, share of five stars, removals and dates"),
    ("network_edges.csv", "Tier 1: every pair of stores sharing 3+ developers at random-overlap odds < 1 in 30 million, so networks can be rebuilt with any graph tool"),
    ("network_reviews.csv", "Tier 1: every review captured from the caught stores since 2025, with its Shopify link and whether it was seen removed"),
    ("network_apps.csv", "Tier 1: every app those stores reviewed, with the share of the app's reviews that comes from them"),
    ("bfs_apps.csv", "Tier 1: the Built for Shopify apps among them, with the 30% and 50% flags"),
    ("watchlist_single_dev.csv", "Tier 2A (lower confidence, excluded from Tier 1): single-developer multi-app clusters ranked by 3+-app to 1-app store ratio"),
    ("watchlist_surges.csv", "Tier 2B (lower confidence, excluded from Tier 1): single-app weekly review surges (>= 7x baseline) with raw anomaly indicators"),
    ("verbatim_copies.csv", "Pairs of five-star reviews from two Tier 1 stores on the same app that share wording; `identical` marks word-for-word copies"),
    ("country_hops.csv", "Tier 1 store names that appear under more than one country, with one review link per country"),
    ("confessions.csv", "The reviews in which a store says it is owed money for reviews (phone numbers and one name masked)"),
    ("one_star_audit.csv", "Every one-star review by Tier 1 stores and how we classed it"),
    ("trio_checklist.csv", "App by app, the review dates of the three stores used as the worked example"),
    ("monthly_volume.csv", "Reviews per month from Tier 1 stores"),
    ("cohorts.csv", "By launch year: apps with 10+ reviews, and how many get 30% or 50% of them from Tier 1 stores"),
    ("sensitivity.csv", "The same Tier 1 analysis under stricter and looser thresholds"),
    ("null_simulations.json", "The 400 reshuffling tests (global, category, country, country+category): summary and distributions"),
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
    C26R = next(c for c in S["cohort_2026"] if c["year"] == 2026)
    PUB, ALL, SAME = CAP["published_set"], CAP["with_removed"], CAP["same_apps"]
    W = S["writing"]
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
    bfs_leaning_removed = sum(1 for r in load_csv("bfs_apps.csv") if r["is_30pct_plus_5p"] == "True" and r["listed"] != "True")
    RA, RO = CAP["removed_apps"]["these_stores"], CAP["removed_apps"]["everyone_else"]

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
        rows = [
            ("Tier 1 stores picked out (high confidence)", f"**{n(T['stores'])}**: {n(T['core_stores'])} core stores in {T['networks']} linked networks, plus {n(T['synced_stores'])} synced stores", "`results/network_stores.csv`"),
            ("Tier 1 network sizes (core + synced)", f"**{T['networks']} networks**: {network_total_sizes} *(core: {network_sizes})*", "`results/network_groups.csv`"),
            ("Their reviews not seen removed", f"**{n(T['reviews'])}** on {n(T['apps'])} apps from {n(T['developers'])} developers; {pct(T['five_star'], T['reviews'])} are five stars. {n(T['reviews_on_removed_apps'])} of them are on {T['removed_apps']} apps that have since left the store", "`results/network_reviews.csv`"),
            ("Posted after 2026-07-06", f"{n(T['since_crackdown'])} of {n(T['reviews'])} ({pct(T['since_crackdown'], T['reviews'])})", "`results/monthly_volume.csv`"),
            ("Built for Shopify apps launched in 2026 with 10+ reviews", f"**{B26['leaning']} of {B26['total_10p']}** ({pct(B26['leaning'], B26['total_10p'])}) get 30% or more of their reviews from Tier 1 stores; {B26['majority']} get half or more", "`results/bfs_apps.csv`"),
            ("All Built for Shopify apps", f"**{AC['leaning_bfs']}** of {n(AC['bfs_total'])} get 30% or more; {AC['majority_bfs']} get half or more; {AC['bfs_any']} have at least one such review", "`results/bfs_apps.csv`"),
            ("All apps launched in 2026 with 10+ reviews", f"**{C26['leaning']} of {C26['apps']}** ({pct(C26['leaning'], C26['apps'])}) get 30% or more; {C26['majority']} get half or more", "`results/cohorts.csv`"),
            ("October and November 2026 reviews of apps launched in 2026", f"{n(NAS['network'])} of {n(NAS['total'])} ({pct(NAS['network'], NAS['total'])}) come from Tier 1 stores", "`results/summary.json`"),
            ("Gone from Shopify", f"Of {n(PUB['reviews'])} reviews captured from Tier 1 stores, **{n(gone(PUB))} are gone** ({pct(gone(PUB), PUB['reviews'])}): {n(PUB['seen_removed'])} removed, {n(PUB['app_removed'])} with their app" + (f"; {n(PUB['not_requested_again'])} were not requested again" if PUB["not_requested_again"] else ""), "[METHODOLOGY §7.6](METHODOLOGY.md#76-what-has-been-removed)"),
            ("Same rules, counting removed reviews too", f"{n(ALL['stores'])} stores, {n(ALL['reviews'])} reviews, of which **{n(gone(ALL))} are gone** ({pct(gone(ALL), ALL['reviews'])})", "[METHODOLOGY §7.6](METHODOLOGY.md#76-what-has-been-removed)"),
            ("Removed, on apps where every review was read again", f"{pct(SAME['network_removed'], SAME['network_reviews'])} of Tier 1 stores' reviews, {pct(SAME['other_removed'], SAME['other_reviews'])} of other stores' reviews on the same {SAME['apps']} apps", "[METHODOLOGY §7.6](METHODOLOGY.md#76-what-has-been-removed)"),
        ]
        if have_null:
            sh, sk, sc, scc = K["shuffled"], K["shuffled_same_kind"], K["shuffled_same_country"], K["shuffled_same_country_cat"]
            sf, sfc = K["shuffled_follow"], K["shuffled_follow_same_country"]
            tot_runs = sh["runs"] + sk["runs"] + sc["runs"] + scc["runs"]
            tot_any = sh["groups_runs_with_any"] + sk["groups_runs_with_any"] + sc["groups_runs_with_any"] + scc["groups_runs_with_any"]
            rows += [
                ("Could it be chance? Rule 1 linked networks of 5+ stores", f"**{T['networks']} networks ({n(T['core_stores'])} stores, {n(K['pairs'])} links)** in the data. Across **{tot_runs} reshuffled worlds** (100 each: global, same category, same country, same country+category): **{tot_any} of {tot_runs}** produced a single network of 5+ stores", "`results/null_simulations.json`"),
                ("Stores added by Rule 2 (synced)", f"**{n(T['synced_stores'])}** in the data; left to chance, **{sf['mean']:.2f}** on average globally (max {sf['max']}), **{sfc['mean']:.2f}** within the same country (max {sfc['max']})", "`results/null_simulations.json`"),
            ]
        said, ost, cp = S["said"], S["one_star_totals"], S["copies"]
        rows += [
            ("Stores that say they are owed money for reviews", f"**{said['network_stores']}** of the {n(T['stores'])} ({said['network_reviews']} reviews), and {said['other_stores']} stores outside them", "`evidence/confessions.md`"),
            ("One-star reviews by Tier 1 stores", f"{ost['total']} in all: {ost['confessions']} payment complaints, {ost['raid_or_dispute']} on apps hit by several of these stores at once or tied to such a complaint", "`results/one_star_audit.csv`"),
            ("The same five-star text from two stores", f"{cp['network']['identical_on_listed_apps']} pairs still up ({CAP['copies']['identical']} captured); shared wording {times(cp['network']['shared'], cp['network']['pairs_compared'], cp['everyone']['shared'], cp['everyone']['pairs_compared'])} as often as among other stores", "`results/verbatim_copies.csv`"),
            ("Store names under more than one country", f"{S['country_hops_count']}", "`results/country_hops.csv`"),
            ("Tier 2 lower-confidence watchlists *(excluded from Tier 1)*", f"{TIERS['tier2a_single_dev']['developers']} single-developer multi-app clusters; {TIERS['tier2b_surges']['apps']} single-app weekly surges ({TIERS['tier2b_surges']['bfs_apps']} BFS) — **ambiguous patterns, not counted as networks**", "`results/watchlist_single_dev.csv`, `results/watchlist_surges.csv`"),
        ]
        out = ["| | | Check in |", "| --- | --- | --- |"]
        out += [f"| {a} | {b} | {c} |" for a, b, c in rows]
        return "\n".join(out)

    def network_groups_table() -> str:
        out = [
            "| Network | Core + Synced | Reviews | Devs | 5★ | ≤7d | ≥4w | Brochure | Top developers | Top countries | Note |",
            "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |",
        ]
        for r in load_csv("network_groups.csv"):
            gid = int(r["network_id"]) + 1
            sz = f"**{r['total_stores']}** ({r['core_stores']}+{r['synced_stores']})"
            out.append(
                f"| {gid} | {sz} | {n(r['reviews'])} | {r['developers']} | {r['pct_five_star']}% | "
                f"{r['pct_le_7d']}% | {r['pct_ge_4w']}% | {r['pct_brochure']}% | "
                f"{r['top_developers']} | {r['top_countries']} | {r['note']} |"
            )
        return "\n".join(out)

    def watchlist_single_dev_table() -> str:
        out = [
            "| Developer | Country | Small apps | BFS apps | 1-app stores | 2-app | 3+-app | 3+ / 1 ratio | 5★ (1-app → 3+) | ≤7d (3+) | Overlap w/ Tier 1 |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for r in load_csv("watchlist_single_dev.csv"):
            out.append(
                f"| {r['developer_name']} (`{r['developer_handle']}`) | {r['developer_country']} | "
                f"{r['small_apps_reviewed']} | {r['bfs_apps']} | {r['stores_1app']} | {r['stores_2apps']} | "
                f"**{r['stores_3p_apps']}** | {float(r['ratio_3p_to_1']):.2f}× | "
                f"{r['pct_5star_1app']}% → {r['pct_5star_3p']}% | {r['pct_le7d_3p']}% | {r['tier1_overlap_stores']} |"
            )
        return "\n".join(out)

    def watchlist_surges_table() -> str:
        out = [
            "| App | Developer | BFS | Peak week | Peak / Total | Burst | 5★ | ≤7d | ≤30m | 1-app stores | Top country | Empty text | Exact copies |",
            "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |",
        ]
        for r in load_csv("watchlist_surges.csv"):
            bfs = "Yes" if r["built_for_shopify"] == "True" else ""
            out.append(
                f"| `{r['app_handle']}` | {r['developer_name']} | {bfs} | {r['peak_week']} | "
                f"**{r['peak_week_reviews']}** / {r['reviews_2025_plus']} | {r['burst_ratio']}× | "
                f"{r['pct_5star_peak']}% | {r['pct_le7d_peak']}% | {r['pct_le30m_peak']}% | "
                f"{r['pct_one_app_stores']}% | {r['top_country']} ({r['top_country_pct']}%) | "
                f"{r['pct_empty_body']}% | {r['identical_copy_pairs']} |"
            )
        return "\n".join(out)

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
            f"| **Real Shopify data** | — | — | **{n(real['pairs'])}** | **{real['groups']} groups ({n(real['group_stores'])} stores)** | **{n(T['synced_stores'])}** |"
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
        rows = [
            ("Brochure phrasing (\"for Shopify stores\", \"useful option\", \"looks like a\" ...)", "pct_brochure"),
            ("Written 1 to 6 days after installing", "pct_1_7_days"),
            ("Written under 30 days after installing", "pct_within_month"),
            ("Mentions support, customer service or the team", "pct_support"),
            ("Contains \"thank\"", "pct_thanks"),
            ("Contains an exclamation mark", "pct_exclam"),
        ]
        out = [f"| | Tier 1 stores ({n(r['n'])} reviews) | All other stores ({n(e['n'])}) |", "| --- | ---: | ---: |"]
        out += [f"| {label} | {r[key]:.1f}% | {e[key]:.1f}% |" for label, key in rows]
        return "\n".join(out)

    def cohort_table() -> str:
        by26 = {c["year"]: c for c in S["cohort_2026"]}
        out = ["| Launched | Apps with 10+ reviews | 30%+ from Tier 1 | Apps with 10+ reviews in 2026 | 30%+ of their 2026 reviews |", "| --- | ---: | ---: | ---: | ---: |"]
        for c in S["cohort"]:
            d = by26.get(c["year"], {"apps": 0, "leaning": 0})
            out.append(f"| {c['year']} | {c['apps']} | {c['leaning']} ({pct(c['leaning'], c['apps'])}) | {d['apps']} | {d['leaning']} ({pct(d['leaning'], d['apps'])}) |")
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
            status = f"gone from Shopify (404 first recorded {r['removed_at_snapshot'][:10]})" if r["removed_at_snapshot"] else "not seen removed"
            badge = " · Built for Shopify" if r["built_for_shopify"] == "True" else ""
            blocks.append(
                f"### Review `{r['review_id']}` · {r['store_name']} ({r['country']}) · {membership(r)}\n"
                f"- App: {r['app_name']} (`{r['app_handle']}`){badge}\n"
                f"- {r['reviewed_on']}{' (edited)' if r['edited'] == 'True' else ''} · {r['rating']}★ · {r['usage_text']}\n"
                f"- {link(r['review_id'])} · {status}\n"
                f"- Phone tokens: {r['phone_tokens']}\n\n"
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
            out.append(f"- *{t['app_name']}*: all three on {t['date']}, all three \"{t['usage_text']}\": {links}")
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
                out.append(f"- *{a['app_name']}*{badge}: {a['network_reviews']} of {a['total_live_reviews']} reviews from Tier 1 stores: {a['app_url']}")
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

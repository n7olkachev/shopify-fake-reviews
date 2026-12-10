#!/usr/bin/env python3
"""Check the published files against each other and against a fresh recomputation.

    python scripts/verify.py          # ~2–3 minutes (skips 400 reshuffles)
    python scripts/verify.py --full   # ~10 minutes: also redoes the 400 reshuffles

Five checks:
  1. data/ matches data/SHA256SUMS.txt
  2. nothing that masking.py recognises as an email address or phone number is left in data/,
     results/, evidence/, explorer/ or the documents, and the reviews that should carry tokens do
  3. analyze.py, run on data/, reproduces results/ (CSVs byte for byte, JSON number for number)
  4. the tables agree with each other
  5. the documents are what render_docs.py produces from results/
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import networkx as nx
import numpy as np

import analyze
import export_dataset
import render_docs
from masking import contact_details

ROOT = Path(__file__).resolve().parent.parent


def check_checksums() -> list[str]:
    sums = ROOT / "data" / "SHA256SUMS.txt"
    if not sums.exists():
        return ["data/SHA256SUMS.txt is missing"]
    errors, checked = [], 0
    for line in sums.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        expected, name = line.split(None, 1)
        path = ROOT / "data" / name.strip()
        if not path.exists():
            errors.append(f"data/{name} is listed in SHA256SUMS.txt but missing")
            continue
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            errors.append(f"data/{name}: checksum differs")
        checked += 1
    listed = {line.split(None, 1)[1].strip() for line in sums.read_text(encoding="utf-8").splitlines() if line.strip()}
    for path in sorted((ROOT / "data").glob("*.zip")):
        if path.name not in listed:
            errors.append(f"data/{path.name} is not listed in SHA256SUMS.txt")
    if not errors:
        print(f"[PASS] 1. checksums of {checked} files in data/")
    return errors


def check_masking() -> list[str]:
    errors = []
    record = json.loads((ROOT / "data" / "MASKING.json").read_text(encoding="utf-8"))
    if not record.get("masked"):
        errors.append("data/MASKING.json says the data was exported without masking")

    con, _ = analyze.load_data_into_duckdb(ROOT / "data")
    scanned = 0
    for table, columns in (("reviews", ["body", "store_name"]), ("apps", ["name", "developer_name"])):
        for column in columns:
            where = export_dataset.CANDIDATE_SQL.format(col=column)
            for (value,) in con.execute(f"SELECT {column} FROM {table} WHERE {column} IS NOT NULL AND {where}").fetchall():
                scanned += 1
                found = contact_details(value)
                if found:
                    errors.append(f"data: {table}.{column} still holds {found[0]} ({len(found)} hit(s) in one value)")
    for rid in analyze.SAID_SO_WITH_NUMBERED_PHONE:
        row = con.execute("SELECT body FROM reviews WHERE id = ?", [rid]).fetchone()
        if row is None or "[PHONE-" not in (row[0] or ""):
            errors.append(f"data: review {rid} should carry a [PHONE-nn] token")
    for rid in export_dataset.NAME_RULES:
        row = con.execute("SELECT body FROM reviews WHERE id = ?", [rid]).fetchone()
        if row is None or "[NAME]" not in (row[0] or ""):
            errors.append(f"data: review {rid} should carry [NAME]")
    for rid in export_dataset.EXTRA_PHONE_RULES:
        row = con.execute("SELECT body FROM reviews WHERE id = ?", [rid]).fetchone()
        if row is None or "[PHONE]" not in (row[0] or ""):
            errors.append(f"data: review {rid} should carry [PHONE]")
    for _, repl, expected in export_dataset.EXTRA_STORE_RULES:
        got = con.execute("SELECT count(DISTINCT store_name) FROM reviews WHERE store_name LIKE ?", [f"%{repl}%"]).fetchone()[0]
        if got != expected:
            errors.append(f"data: expected {expected} store_name(s) carrying {repl}, got {got}")

    # Independent (non-circular) warning scan: store names with 9-15 digit runs outside tokens & no
    # business-registration word, and bare digit-only review bodies >= 9 digits.
    tok_rx = re.compile(r"\[[^\]]+\]")
    dig_rx = re.compile(r"(?<!\d)\d[\d\s().\-]{7,}\d(?!\d)")
    biz_rx = re.compile(r"(?i)(abn|acn|tax|rut|cnpj|cpf|gst|vat|nif|cif|siret|ein|kvk|ust|p\.?\s?iva|iva|reg|ltd|ltda|s\.r\.l|gmbh|pty|inc|llc|npwp|tin|nit|ruc|mva|org|sdn|bhd|plt|ičo|dič|nip|regon|cui|btw|ood)")
    susp_stores = []
    for (sn,) in con.execute("SELECT DISTINCT store_name FROM reviews WHERE store_name IS NOT NULL").fetchall():
        clean = tok_rx.sub(" ", sn)
        if any(9 <= len(re.sub(r"\D", "", m.group(0))) <= 15 for m in dig_rx.finditer(clean)):
            if not biz_rx.search(clean) and not re.search(r"^(bys-store-|Hammer |Piper |Test\d|Lovily|Antwerp Outlanders|Boxbit|IPDEOK|PAI Wellness|O'Coffee Club|TwoMenBaker)", sn):
                susp_stores.append(re.sub(r"\d", "#", sn))
    bare_digit_bodies = con.execute(r"SELECT count(*) FROM reviews WHERE body IS NOT NULL AND regexp_matches(trim(body), '^\d{9,15}$') AND length(list_distinct(string_split(trim(body), ''))) >= 5").fetchone()[0]
    if susp_stores:
        print(f"  [WARN] independent scan found {len(susp_stores)} uncued digit-run store name(s): {susp_stores[:5]}")
    if bare_digit_bodies:
        print(f"  [WARN] independent scan found {bare_digit_bodies} bare digit-only review body/bodies")

    texts = sorted((ROOT / "results").glob("*.csv")) + sorted((ROOT / "results").glob("*.json")) + sorted((ROOT / "evidence").glob("*.md"))
    texts += [ROOT / "README.md", ROOT / "METHODOLOGY.md", ROOT / "VERIFICATION.md", ROOT / "data" / "README.md", ROOT / "results" / "README.md"]
    texts += [p for p in (ROOT / "explorer" / "README.md", ROOT / "explorer" / "data.js", ROOT / "explorer" / "index.html") if p.exists()]
    texts += sorted((ROOT / "explorer" / "js").glob("*.js"))
    for path in texts:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            found = contact_details(line)
            if found:
                errors.append(f"{path.relative_to(ROOT)}:{number} holds {found[0]}")
    if not errors:
        print(f"[PASS] 2. no email address or phone number left ({scanned:,} candidate values in data/ and {len(texts)} text files scanned); tokens in place")
    return errors[:20]


def differences(a, b, path: str) -> list[str]:
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None or isinstance(a, str) or isinstance(b, str):
        return [] if a == b else [f"{path}: {a!r} != {b!r}"]
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return [] if math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9) else [f"{path}: {a} != {b}"]
    if isinstance(a, dict) and isinstance(b, dict):
        out = [f"{path}: keys differ: {sorted(set(a) ^ set(b))}"] if set(a) != set(b) else []
        for key in sorted(set(a) & set(b)):
            out += differences(a[key], b[key], f"{path}.{key}")
        return out
    if isinstance(a, list) and isinstance(b, list):
        out = [f"{path}: {len(a)} items != {len(b)}"] if len(a) != len(b) else []
        for i, (x, y) in enumerate(zip(a, b)):
            out += differences(x, y, f"{path}[{i}]")
        return out
    return [f"{path}: {type(a).__name__} != {type(b).__name__}"]


def check_recomputation(full: bool) -> list[str]:
    errors = []
    results = ROOT / "results"
    tmp = Path(tempfile.mkdtemp(prefix="sfr_verify_"))
    try:
        command = [sys.executable, str(ROOT / "scripts" / "analyze.py"), "--out-dir", str(tmp)] + ([] if full else ["--skip-shuffles"])
        print(f"       recomputing results/ from data/ ({'with' if full else 'without'} the reshuffles) ...", flush=True)
        run = subprocess.run(command, capture_output=True, text=True)
        if run.returncode != 0:
            return [f"analyze.py failed:\n{run.stderr[-2000:]}"]
        tables = sorted(results.glob("*.csv"))
        for path in tables:
            fresh = tmp / path.name
            if not fresh.exists():
                errors.append(f"results/{path.name}: not produced by analyze.py")
            elif fresh.read_bytes() != path.read_bytes():
                errors.append(f"results/{path.name}: differs from a fresh run")
        for name in ("summary.json", "live_checks.json") + (("null_simulations.json",) if full else ()):
            old = json.loads((results / name).read_text(encoding="utf-8"))
            new = json.loads((tmp / name).read_text(encoding="utf-8"))
            if name == "summary.json" and not full:
                # The reshuffles were skipped: compare everything else.
                old = {**old, "checks": {k: old["checks"][k] for k in ("pairs", "strict")}}
                new = {**new, "checks": {k: new["checks"][k] for k in ("pairs", "strict")}}
            errors += differences(old, new, name)
        if not errors:
            extra = "and the 400 reshuffles" if full else "(reshuffles not redone: use --full)"
            print(f"[PASS] 3. a fresh run reproduces {len(tables)} CSVs, summary.json and live_checks.json {extra}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return errors[:30]


def check_tables() -> list[str]:
    errors = []
    results = ROOT / "results"
    summary = json.loads((results / "summary.json").read_text(encoding="utf-8"))
    totals, captured = summary["totals"], summary["captured"]

    def rows(name: str) -> list[dict]:
        with (results / name).open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    def expect(ok: bool, what: str) -> None:
        if not ok:
            errors.append(what)

    expect(totals["core_stores"] + totals["synced_stores"] == totals["stores"], "core + synced stores != stores")
    expect(sum(totals["network_sizes"]) == totals["core_stores"] and len(totals["network_sizes"]) == totals["networks"], "network sizes do not add up")
    expect(summary["unreviewed_confession_candidates"] == 0, "there are payment-complaint candidates nobody has read")

    stores = rows("network_stores.csv")
    expect(len(stores) == totals["stores"], "network_stores.csv: row count")
    expect(sum(r["membership"] == "core" for r in stores) == totals["core_stores"], "network_stores.csv: core rows")
    expect(sum(r["corroborated"] == "True" for r in stores) == summary["actionable"]["corroborated_stores"], "network_stores.csv: corroborated rows")
    expect(sum(int(r["evidence_families_count"]) >= 2 for r in stores) == summary["actionable"]["two_family_stores"], "network_stores.csv: 2+ family rows")

    reviews = rows("network_reviews.csv")
    expect(sum(not r["deleted_at"] for r in reviews) == totals["reviews"], "network_reviews.csv: live rows")
    expect(sum(not r["deleted_at"] and r["from_corroborated_store"] == "True" for r in reviews) == summary["actionable"]["corroborated_live_reviews"], "network_reviews.csv: corroborated live rows")
    expect(sum(bool(r["deleted_at"]) for r in reviews) == captured["published_set"]["seen_removed"], "network_reviews.csv: removed rows")
    expect(len(reviews) == captured["published_set"]["reviews"], "network_reviews.csv: all rows")
    published = captured["published_set"]
    expect(published["seen_removed"] + published["app_removed"] + published["seen_up"] + published["not_requested_again"] == published["reviews"], "captured.published_set does not add up")
    expect(sum(not r["deleted_at"] and r["app_listed"] == "False" for r in reviews) == published["app_removed"] == totals["reviews_on_removed_apps"], "network_reviews.csv: rows on removed apps")

    net_apps = rows("network_apps.csv")
    expect(len(net_apps) == totals["apps"], "network_apps.csv: row count")
    expect(sum(r["priority_audit"] == "True" for r in net_apps) == summary["actionable"]["priority_audit_apps"], "network_apps.csv: priority_audit rows")
    expect(len(rows("operator_pods.csv")) == summary["id_forensics"]["operator_pods"]["real_pairs"], "operator_pods.csv: row count")
    bfs = rows("bfs_apps.csv")
    counts = summary["apps_counts"]
    expect(len(bfs) == counts["bfs_any"], "bfs_apps.csv: row count")
    expect(sum(r["is_30pct_plus_5p"] == "True" for r in bfs) == counts["leaning_bfs"], "bfs_apps.csv: 30% rows")
    expect(sum(r["is_50pct_plus_5p"] == "True" for r in bfs) == counts["majority_bfs"], "bfs_apps.csv: 50% rows")
    expect(sum(r["in_2026_10p_cohort"] == "True" and r["is_30pct_plus_5p"] == "True" for r in bfs) == summary["bfs_2026"]["leaning"], "bfs_apps.csv: 2026 cohort")

    # Rebuild the raw connected components of Stage-1 Rule 1 from the published pairs, without analyze.py.
    edges = rows("network_edges.csv")
    expect(len(edges) == summary["checks"]["pairs"], "network_edges.csv: row count")
    graph = nx.Graph()
    graph.add_edges_from((e["store_1"], e["store_2"]) for e in edges)
    raw_groups = [g for g in nx.connected_components(graph) if len(g) >= summary["params"]["group_min"]]
    expect(len(raw_groups) == summary["all_groups"]["raw_groups"], "raw groups rebuilt from network_edges.csv: number")
    expect(sum(len(g) for g in raw_groups) == summary["all_groups"]["stage1_core_stores"], "raw groups rebuilt from network_edges.csv: Stage-1 core stores")
    core = {r["store"] for r in stores if r["membership"] == "core"}
    raw_union = set().union(*raw_groups) if raw_groups else set()
    expect(core <= raw_union, "validated core stores must be a subset of rebuilt Stage-1 raw groups")
    # Every raw component that enters a validated network must sit completely inside one network (never split).
    store_to_network = {r["store"]: r["network_id"] for r in stores if r["membership"] == "core"}
    for g in raw_groups:
        in_val = {store_to_network[s] for s in g if s in store_to_network}
        expect(len(in_val) == 0 or (len(in_val) == 1 and all(s in store_to_network for s in g)), "a raw connected component was split across validated/excluded networks")

    network_groups = rows("network_groups.csv")
    val_groups = [r for r in network_groups if r["validated"] == "True"]
    expect(len(network_groups) == summary["all_groups"]["stage1_groups"], "network_groups.csv: total Stage-1 row count")
    expect(len(val_groups) == totals["networks"], "network_groups.csv: validated row count")
    expect(sum(int(r["core_stores"]) for r in val_groups) == totals["core_stores"], "network_groups.csv: validated core_stores sum")
    expect(sum(int(r["synced_stores"]) for r in val_groups) == totals["synced_stores"], "network_groups.csv: validated synced_stores sum")
    expect(sum(int(r["total_stores"]) for r in val_groups) == totals["stores"], "network_groups.csv: validated total_stores sum")

    timing_rows = rows("timing_check.csv")
    val_timing = [r for r in timing_rows if r["validated"] == "True"]
    expect(len(timing_rows) == summary["all_groups"]["stage1_groups"], "timing_check.csv: total Stage-1 row count")
    expect(len(val_timing) == totals["networks"], "timing_check.csv: validated row count")
    expect(sum(int(r["total_stores"]) for r in val_timing) == totals["stores"], "timing_check.csv: validated total_stores sum")
    expect(sum(int(r["core_edges"]) for r in val_timing) == sum(e["both_in_core_networks"] == "True" for e in edges), "timing_check.csv: validated core_edges sum")
    expect(sum(int(r["legacy_overlap_stores"]) for r in val_timing) == summary["legacy_comparison"]["overlap_stores"], "timing_check.csv: validated legacy overlap sum")

    # Unit test for _poibin_tail_table overflow mass
    pb_val = float(analyze._poibin_tail_table(np.array([0.5]), np.array([10]), 3)[3])
    pb_exact = sum(math.comb(10, k) * (0.5 ** 10) for k in range(3, 11))
    expect(math.isclose(pb_val, pb_exact, rel_tol=1e-12, abs_tol=1e-12), f"_poibin_tail_table exactness: {pb_val} != {pb_exact}")

    # Verify naming hygiene: non-Tier-1 edges pseudonymized (x-...), excluded groups omit
    # developer names, and country_hops/operator_pods only reference validated Tier-1 keys.
    expect(all(not r["store"].startswith("u-") for r in stores), "Tier 1 stores should keep their review-card display name")
    expect(all(r["top_developers"] == "" for r in network_groups if r["validated"] != "True"), "excluded Stage-1 groups must not name developers")
    tier1_keys = {r["store"] for r in stores}
    for e in edges:
        for col in ("store_1", "store_2"):
            if e[col] not in tier1_keys:
                expect(e[col].startswith("x-"), f"network_edges.csv leaked non-Tier-1 store name in {col}")
    for h in rows("country_hops.csv"):
        expect(f"{h['store_name']} @ {h['country']}" in tier1_keys, f"country_hops.csv contains non-Tier-1 key {h['store_name']} @ {h['country']}")
    for p in rows("operator_pods.csv"):
        expect(p["store_1"] in tier1_keys and p["store_2"] in tier1_keys, "operator_pods.csv key does not match published Tier-1 keys")

    expect(not (results / "watchlist_single_dev.csv").exists(), "legacy watchlist_single_dev.csv should not exist")
    expect(not (results / "watchlist_surges.csv").exists(), "legacy watchlist_surges.csv should not exist")

    audit = rows("one_star_audit.csv")
    star = summary["one_star_totals"]
    expect(len(audit) == star["total"], "one_star_audit.csv: row count")
    expect(sum(r["category"] in ("paid_review_confession", "paid_review_solicitation") for r in audit) == star["confessions"], "one_star_audit.csv: confessions")
    expect(sum(r["category"] in ("coordinated_1star_raid", "related_dispute") for r in audit) == star["raid_or_dispute"], "one_star_audit.csv: raids and disputes")
    expect(sum(r["category"] == "unpaid_install_or_incentive" for r in audit) == star["unpaid_install_or_incentive"], "one_star_audit.csv: unpaid_install_or_incentive")

    copies = rows("verbatim_copies.csv")
    expect(len(copies) == summary["copies"]["network"]["shared"], "verbatim_copies.csv: row count")
    expect(sum(r["identical"] == "True" for r in copies) == summary["copies"]["network"]["identical"], "verbatim_copies.csv: identical rows")

    campaigns = rows("campaigns.csv")
    camp_cat = summary["campaigns"]["catalog"]
    app_handles = {r["app_handle"] for r in net_apps}
    expect(len(campaigns) == camp_cat["total_campaigns"], "campaigns.csv: row count")
    expect(sum(int(r["network_reviews"]) for r in campaigns) == camp_cat["total_campaign_reviews"], "campaigns.csv: network_reviews sum")
    expect(all(int(r["network_id"]) in range(totals["networks"]) for r in campaigns), "campaigns.csv: network_id out of validated Tier-1 range")
    expect(all(r["app_handle"] in app_handles for r in campaigns), "campaigns.csv: app_handle missing from network_apps.csv")

    base = next((r for r in rows("sensitivity.csv") if r["scenario"] == "baseline"), None)
    expect(base is not None and int(base["total_stores"]) == totals["stores"] and int(base["reviews"]) == totals["reviews"], "sensitivity.csv: baseline row")
    if not errors:
        print("[PASS] 4. the tables agree with each other and with summary.json")
    return errors


def check_documents() -> list[str]:
    errors = []
    for target, text in render_docs.render_all().items():
        path = ROOT / target
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            errors.append(f"{target} is not what render_docs.py produces: run python scripts/render_docs.py")
    if not errors:
        print(f"[PASS] 5. {len(render_docs.TARGETS)} documents match results/")
    return errors


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--full", action="store_true", help="Also redo the 400 reshuffles (~10 minutes)")
    args = parser.parse_args()

    failed = []
    for check in (check_checksums, check_masking, lambda: check_recomputation(args.full), check_tables, check_documents):
        failed += check()
    if failed:
        print("\nFAILED:")
        for line in failed:
            print("  -", line)
        sys.exit(1)
    print("\nALL CHECKS PASSED.")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Check the published files against each other and against a fresh recomputation.

    python scripts/verify.py          # under a minute
    python scripts/verify.py --full   # about five minutes: also redoes the 400 reshuffles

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
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import networkx as nx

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
    for rid in analyze.SAID_SO:
        row = con.execute("SELECT body FROM reviews WHERE id = ?", [rid]).fetchone()
        if row is None or "[PHONE-" not in (row[0] or ""):
            errors.append(f"data: review {rid} should carry a [PHONE-nn] token")
    for rid in export_dataset.NAME_RULES:
        row = con.execute("SELECT body FROM reviews WHERE id = ?", [rid]).fetchone()
        if row is None or "[NAME]" not in (row[0] or ""):
            errors.append(f"data: review {rid} should carry [NAME]")

    texts = sorted((ROOT / "results").glob("*.csv")) + sorted((ROOT / "results").glob("*.json")) + sorted((ROOT / "evidence").glob("*.md"))
    texts += [ROOT / "README.md", ROOT / "METHODOLOGY.md", ROOT / "VERIFICATION.md", ROOT / "data" / "README.md", ROOT / "results" / "README.md"]
    texts += [p for p in (ROOT / "explorer" / "README.md", ROOT / "explorer" / "data.js", ROOT / "explorer" / "slides" / "shopify-fake-reviews-slides.html") if p.exists()]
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

    reviews = rows("network_reviews.csv")
    expect(sum(not r["deleted_at"] for r in reviews) == totals["reviews"], "network_reviews.csv: live rows")
    expect(sum(bool(r["deleted_at"]) for r in reviews) == captured["published_set"]["seen_removed"], "network_reviews.csv: removed rows")
    expect(len(reviews) == captured["published_set"]["reviews"], "network_reviews.csv: all rows")
    published = captured["published_set"]
    expect(published["seen_removed"] + published["app_removed"] + published["seen_up"] + published["not_requested_again"] == published["reviews"], "captured.published_set does not add up")
    expect(sum(not r["deleted_at"] and r["app_listed"] == "False" for r in reviews) == published["app_removed"] == totals["reviews_on_removed_apps"], "network_reviews.csv: rows on removed apps")

    expect(len(rows("network_apps.csv")) == totals["apps"], "network_apps.csv: row count")
    bfs = rows("bfs_apps.csv")
    counts = summary["apps_counts"]
    expect(len(bfs) == counts["bfs_any"], "bfs_apps.csv: row count")
    expect(sum(r["is_30pct_plus_5p"] == "True" for r in bfs) == counts["leaning_bfs"], "bfs_apps.csv: 30% rows")
    expect(sum(r["is_50pct_plus_5p"] == "True" for r in bfs) == counts["majority_bfs"], "bfs_apps.csv: 50% rows")
    expect(sum(r["in_2026_10p_cohort"] == "True" and r["is_30pct_plus_5p"] == "True" for r in bfs) == summary["bfs_2026"]["leaning"], "bfs_apps.csv: 2026 cohort")

    # Rebuild the raw connected components of rule 1 from the published pairs, without analyze.py.
    edges = rows("network_edges.csv")
    expect(len(edges) == summary["checks"]["pairs"], "network_edges.csv: row count")
    graph = nx.Graph()
    graph.add_edges_from((e["store_1"], e["store_2"]) for e in edges)
    raw_groups = [g for g in nx.connected_components(graph) if len(g) >= summary["params"]["group_min"]]
    expect(len(raw_groups) == summary["all_groups"]["raw_groups"], "raw groups rebuilt from network_edges.csv: number")
    expect(sum(len(g) for g in raw_groups) == totals["core_stores"], "raw groups rebuilt from network_edges.csv: stores")
    core = {r["store"] for r in stores if r["membership"] == "core"}
    expect(core == (set().union(*raw_groups) if raw_groups else set()), "core stores are not exactly the rebuilt groups")
    # Every raw component must sit completely inside one merged network (never split).
    store_to_network = {r["store"]: r["network_id"] for r in stores if r["membership"] == "core"}
    expect(all(len({store_to_network[s] for s in g}) == 1 for g in raw_groups), "a raw connected component was split across networks")

    network_groups = rows("network_groups.csv")
    expect(len(network_groups) == totals["networks"], "network_groups.csv: row count")
    expect(sum(int(r["core_stores"]) for r in network_groups) == totals["core_stores"], "network_groups.csv: core_stores sum")
    expect(sum(int(r["synced_stores"]) for r in network_groups) == totals["synced_stores"], "network_groups.csv: synced_stores sum")
    expect(sum(int(r["total_stores"]) for r in network_groups) == totals["stores"], "network_groups.csv: total_stores sum")

    tiers = summary["tiers"]
    expect(len(rows("watchlist_single_dev.csv")) == tiers["tier2a_single_dev"]["developers"], "watchlist_single_dev.csv: row count")
    expect(len(rows("watchlist_surges.csv")) == tiers["tier2b_surges"]["apps"], "watchlist_surges.csv: row count")

    audit = rows("one_star_audit.csv")
    star = summary["one_star_totals"]
    expect(len(audit) == star["total"], "one_star_audit.csv: row count")
    expect(sum(r["category"] == "paid_review_confession" for r in audit) == star["confessions"], "one_star_audit.csv: confessions")
    expect(sum(r["category"] in ("coordinated_1star_raid", "related_dispute") for r in audit) == star["raid_or_dispute"], "one_star_audit.csv: raids and disputes")

    copies = rows("verbatim_copies.csv")
    expect(len(copies) == summary["copies"]["network"]["shared"], "verbatim_copies.csv: row count")
    expect(sum(r["identical"] == "True" for r in copies) == summary["copies"]["network"]["identical"], "verbatim_copies.csv: identical rows")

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
    parser.add_argument("--full", action="store_true", help="Also redo the 400 reshuffles (about five minutes)")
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

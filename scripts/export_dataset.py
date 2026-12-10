#!/usr/bin/env python3
"""Build data/ from a private copy of the crawler's tables. For maintainers: readers start from data/.

    python scripts/export_dataset.py --src ../snapshots/<name>      # writes data/

The source directory holds the crawler's tables as written by `psql \\copy ... csv` and gzipped
(reviews.csv.gz, apps.csv.gz) plus a SNAPSHOT file with the UTC time of the pull.

What this does, and all that it does, to the crawler's rows:

  columns   keeps the 13 review columns and 15 app columns listed below. Developer replies, support
            email, developer address and website, and the listing's marketing copy are left out.
  split     one CSV per calendar year of `reviewed_on`, each in its own zip; timestamps in UTC.
  masking   1. In the reviews listed in analyze.SAID_SO (stores saying they are owed money for
               reviews) every phone number becomes a token such as [PHONE-02: +92 302 •••••••].
               The same number gets the same token wherever it appears, so reuse across stores
               stays visible.
            2. In three reviews that accuse a person by name, the name becomes [NAME] (NAME_RULES);
               in three reviews with uncued bare phone/digit strings, those become [PHONE]
               (EXTRA_PHONE_RULES); and in three store names with uncued phone or bank details,
               those become [STORE-PHONE-EXTRA-n] / [STORE-BANK-n] (EXTRA_STORE_RULES).
            3. In every review text, what masking.py recognises as an email address or a phone
               number becomes [EMAIL] or [PHONE].
            4. In store, developer and app names, the same things become numbered tokens such as
               [STORE-EMAIL-3], one number per distinct original, so two different names never
               merge into one.
  checks    refuses to finish if masking.py still finds anything in what it wrote.

The zips are written with fixed timestamps, so the same input gives the same bytes on the same
Python/zlib. data/MASKING.json records how many things were masked.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

import duckdb

from analyze import SAID_SO
from masking import EMAIL_RE, contact_details, mask_text, phone_spans

REVIEW_COLUMNS = [
    "id", "app_handle", "rating", "reviewed_on", "edited", "body", "store_name", "country",
    "usage_text", "usage_hours", "first_seen_at", "last_seen_at", "deleted_at",
]
APP_COLUMNS = [
    "handle", "name", "developer_name", "developer_handle", "developer_country", "launched_on",
    "rating", "rating_count", "built_for_shopify", "categories", "listing_status", "first_seen_at",
    "listing_fetched_at", "delisted_at", "reviews_synced_at",
]

# Review id -> pattern for the name of the person the review accuses. Written as patterns so that
# the names themselves are not in this repository. Each must match exactly once.
NAME_RULES = {
    2261957: r"(?<=SCAM ALERT: )[A-Z][a-z]+(?: [A-Z][a-z]+)+",
    2309702: r"(?<=[“\"])[^”\"]{3,60}(?=[”\"] tried to scam)",
    2450783: r"^[A-Z][a-z]+ [A-Z][a-z]+(?= is a scammer)",
}

# Review id -> (pattern, expected_matches) for bare uncued phone/digit runs that general rules skip.
EXTRA_PHONE_RULES = {
    1670586: (r"^\d{11}$", 1),
    2149565: (r"(?<=accurately\. )\d{10}$", 1),
    2279467: (r"(?<=workspace ID was )91\d{10}|(?<=Workspace: )91\d{10}", 2),
}

# (pattern, replacement, expected_distinct_store_names) for uncued phone/bank details in store names.
EXTRA_STORE_RULES = [
    (r"(?<=students - )\d{10}$", "[STORE-PHONE-EXTRA-1]", 1),
    (r"(?<=^ecomshop)\d{9}$", "[STORE-PHONE-EXTRA-2]", 1),
    (r"BSB:\s*\d{3}\s*\d{3}\s*ACC:\s*\d{9}", "[STORE-BANK-1]", 1),
]

CONFESSION_PHONE = re.compile(r"\+?\d[\d \-]{8,15}\d")
# Rows worth running the Python patterns on. Must be wider than everything masking.py can match.
CANDIDATE_SQL = (
    r"({col} LIKE '%@%' OR regexp_matches({col}, '\d[\d\s().\-]{{6,}}\d')"
    r" OR regexp_matches(lower({col}), '[\[(]\s*at\s*[\])]|\sat\s+[a-z]+\s+dot\s'))"
)


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def load_source(src: Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    con.execute("SET threads = 6")
    con.execute(f"""
        CREATE TABLE reviews AS SELECT * FROM read_csv('{src / "reviews.csv.gz"}',
            header = true, quote = '"', escape = '"', sample_size = -1,
            types = {{'id': 'BIGINT', 'rating': 'INTEGER', 'reviewed_on': 'DATE', 'edited': 'BOOLEAN',
                     'usage_hours': 'DOUBLE', 'body': 'VARCHAR', 'store_name': 'VARCHAR', 'country': 'VARCHAR',
                     'usage_text': 'VARCHAR', 'reply_author': 'VARCHAR', 'reply_on': 'DATE', 'reply_body': 'VARCHAR',
                     'first_seen_at': 'TIMESTAMPTZ', 'last_seen_at': 'TIMESTAMPTZ', 'deleted_at': 'TIMESTAMPTZ'}})""")
    con.execute(f"""
        CREATE TABLE apps AS SELECT * FROM read_csv('{src / "apps.csv.gz"}',
            header = true, quote = '"', escape = '"', sample_size = -1,
            types = {{'handle': 'VARCHAR', 'name': 'VARCHAR', 'developer_name': 'VARCHAR', 'developer_handle': 'VARCHAR',
                     'developer_country': 'VARCHAR', 'launched_on': 'DATE', 'rating': 'DOUBLE', 'rating_count': 'INTEGER',
                     'built_for_shopify': 'BOOLEAN', 'categories': 'VARCHAR', 'listing_status': 'BIGINT',
                     'first_seen_at': 'TIMESTAMPTZ', 'listing_fetched_at': 'TIMESTAMPTZ', 'delisted_at': 'TIMESTAMPTZ',
                     'reviews_synced_at': 'TIMESTAMPTZ'}})""")
    return con


def mask_confessions(con: duckdb.DuckDBPyConnection) -> tuple[dict[int, str], int]:
    """Phone numbers in the SAID_SO reviews -> [PHONE-nn: prefix •••], numbered in review-id order."""
    numbers: dict[str, str] = {}

    def token(match: re.Match[str]) -> str:
        raw = match.group(0)
        digits = re.sub(r"\D", "", raw)
        if digits.startswith("92") and len(digits) >= 12:
            cc, national = "92", digits[2:].lstrip("0")
        elif digits.startswith("1") and len(digits) == 11:
            cc, national = "1", digits[1:]
        elif digits.startswith("234") and len(digits) == 13:
            cc, national = "234", digits[3:].lstrip("0")
        elif digits.startswith("966") and len(digits) == 12:
            cc, national = "966", digits[3:].lstrip("0")
        elif digits.startswith("03") and len(digits) == 11:
            cc, national = "92", digits.lstrip("0")
        else:
            cc, national = "", digits.lstrip("0")
        name = numbers.setdefault((cc, national), f"PHONE-{len(numbers) + 1:02d}")
        if raw.startswith("+92"):
            shown = f"+92 {national[:3]} •••••••"
        elif raw.startswith("+1"):
            shown = f"+1 {national[:3]}-•••-••••"
        elif raw.startswith("+234"):
            shown = f"+234 {national[:3]} •••••••"
        elif raw.startswith("+966"):
            shown = f"+966 {national[:2]} •••••••"
        else:
            shown = f"0{national[:3]} •••••••"
        return f"[{name}: {shown}]"

    out: dict[int, str] = {}
    ids = ", ".join(str(i) for i in sorted(SAID_SO))
    for rid, body in con.execute(f"SELECT id, body FROM reviews WHERE id IN ({ids}) ORDER BY id").fetchall():
        masked = CONFESSION_PHONE.sub(token, body or "")
        if masked != (body or ""):
            out[rid] = masked
    present = {r[0] for r in con.execute(f"SELECT id FROM reviews WHERE id IN ({ids})").fetchall()}
    missing = sorted(set(SAID_SO) - present)
    if missing:
        raise SystemExit(f"SAID_SO reviews missing from the source: {missing}")
    return out, len(numbers)


def mask_names(con: duckdb.DuckDBPyConnection, bodies: dict[int, str]) -> None:
    for rid, pattern in NAME_RULES.items():
        if rid not in bodies:
            row = con.execute("SELECT body FROM reviews WHERE id = ?", [rid]).fetchone()
            if row is None:
                raise SystemExit(f"NAME_RULES: review {rid} is not in the source")
            bodies[rid] = row[0] or ""
        masked, n = re.subn(pattern, "[NAME]", bodies[rid])
        if n != 1:
            raise SystemExit(f"NAME_RULES: the pattern for review {rid} matched {n} times, expected 1 (was the review edited?)")
        bodies[rid] = masked


def mask_extra_phones(con: duckdb.DuckDBPyConnection, bodies: dict[int, str]) -> tuple[int, int]:
    texts, hits = 0, 0
    for rid, (pattern, expected) in EXTRA_PHONE_RULES.items():
        if rid not in bodies:
            row = con.execute("SELECT body FROM reviews WHERE id = ?", [rid]).fetchone()
            if row is None:
                raise SystemExit(f"EXTRA_PHONE_RULES: review {rid} is not in the source")
            bodies[rid] = row[0] or ""
        masked, n = re.subn(pattern, "[PHONE]", bodies[rid])
        if n != expected:
            raise SystemExit(f"EXTRA_PHONE_RULES: review {rid} matched {n} times, expected {expected}")
        bodies[rid] = masked
        texts += 1
        hits += n
    return texts, hits


def mask_bodies(con: duckdb.DuckDBPyConnection, bodies: dict[int, str]) -> dict[str, int]:
    counts = {"review_texts_with_email": 0, "review_texts_with_phone": 0, "emails": 0, "phones": 0}
    rows = con.execute(f"SELECT id, body FROM reviews WHERE body IS NOT NULL AND {CANDIDATE_SQL.format(col='body')}").fetchall()
    for rid, body in rows:
        text = bodies.get(rid, body)
        masked, emails, phones = mask_text(text)
        if emails or phones:
            bodies[rid] = masked
            counts["review_texts_with_email"] += bool(emails)
            counts["review_texts_with_phone"] += bool(phones)
            counts["emails"] += emails
            counts["phones"] += phones
    return counts


def apply_extra_store_rules(con: duckdb.DuckDBPyConnection, stores: dict[str, str]) -> int:
    """Apply EXTRA_STORE_RULES for uncued mobile numbers or bank details in store names."""
    all_names = [r[0] for r in con.execute("SELECT DISTINCT store_name FROM reviews WHERE store_name IS NOT NULL ORDER BY 1").fetchall()]
    hits_total = 0
    for pattern, repl, expected in EXTRA_STORE_RULES:
        rx = re.compile(pattern)
        matched = 0
        for orig in all_names:
            cur = stores.get(orig, orig)
            masked, n = rx.subn(repl, cur)
            if n:
                stores[orig] = masked
                matched += 1
                hits_total += n
        if matched != expected:
            raise SystemExit(f"EXTRA_STORE_RULES: pattern {pattern!r} matched {matched} store names, expected {expected}")
    if len(set(stores.values())) != len(stores):
        raise SystemExit("EXTRA_STORE_RULES: two different store names became the same after masking")
    return hits_total


def mask_names_column(values: list[str], prefix: str) -> dict[str, str]:
    """original -> masked for names holding an email address or phone number.

    Every distinct original fragment gets its own number, in the order given, so distinct names
    stay distinct.
    """
    seen: dict[tuple[str, str], str] = {}
    out: dict[str, str] = {}

    def token(kind: str, raw: str) -> str:
        key = (kind, raw)
        if key not in seen:
            seen[key] = f"[{prefix}-{kind}-{sum(1 for k in seen if k[0] == kind) + 1}]"
        return seen[key]

    for value in values:
        masked = EMAIL_RE.sub(lambda m: token("EMAIL", m.group(0)), value)
        for _ in range(20):  # repeat for lists of numbers, as in masking.mask_text
            spans = phone_spans(masked)
            if not spans:
                break
            for start, end in reversed(spans):
                masked = masked[:start] + token("PHONE", masked[start:end]) + masked[end:]
        if masked != value:
            out[value] = masked
    if len(set(out.values())) != len(out):
        raise SystemExit(f"{prefix}: two different names became the same after masking")
    return out


def write_zip(zip_path: Path, arcname: str, csv_path: Path) -> None:
    info = zipfile.ZipInfo(arcname, date_time=(1980, 1, 1, 0, 0, 0))
    info.external_attr = 0o644 << 16
    info.create_system = 3
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr(info, csv_path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--src", type=Path, required=True, help="Directory with reviews.csv.gz, apps.csv.gz and SNAPSHOT")
    parser.add_argument("--out", type=Path, default=repo_root() / "data", help="Where to write (default: data/)")
    parser.add_argument("--no-mask", action="store_true", help="Skip all masking. Only for private comparisons; refused for data/")
    args = parser.parse_args()
    out_dir = args.out.resolve()
    if args.no_mask and out_dir == (repo_root() / "data").resolve():
        raise SystemExit("--no-mask must not write into data/: give another --out")

    con = load_source(args.src)
    snapshot = (args.src / "SNAPSHOT").read_text(encoding="utf-8").strip()
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in list(out_dir.glob("reviews_*.csv.zip")) + [out_dir / "apps.csv.zip"]:
        old.unlink(missing_ok=True)

    bodies: dict[int, str] = {}
    stores: dict[str, str] = {}
    developers: dict[str, str] = {}
    app_names: dict[str, str] = {}
    report: dict[str, object] = {"snapshot": snapshot, "masked": not args.no_mask}
    if not args.no_mask:
        bodies, phone_tokens = mask_confessions(con)
        confession_reviews_with_phone = len(bodies)
        mask_names(con, bodies)
        extra_phone_texts, extra_phone_hits = mask_extra_phones(con, bodies)
        counts = mask_bodies(con, bodies)
        counts["review_texts_with_phone"] += extra_phone_texts
        counts["phones"] += extra_phone_hits
        stores = mask_names_column(
            [r[0] for r in con.execute(f"SELECT store_name FROM reviews WHERE store_name IS NOT NULL AND {CANDIDATE_SQL.format(col='store_name')} GROUP BY 1 ORDER BY min(id)").fetchall()],
            "STORE",
        )
        apply_extra_store_rules(con, stores)
        developers = mask_names_column(
            [r[0] for r in con.execute(f"SELECT developer_name FROM apps WHERE developer_name IS NOT NULL AND {CANDIDATE_SQL.format(col='developer_name')} GROUP BY 1 ORDER BY min(handle)").fetchall()],
            "DEV",
        )
        app_names = mask_names_column(
            [r[0] for r in con.execute(f"SELECT name FROM apps WHERE name IS NOT NULL AND {CANDIDATE_SQL.format(col='name')} GROUP BY 1 ORDER BY min(handle)").fetchall()],
            "APP",
        )
        report.update({
            "confession_reviews": confession_reviews_with_phone,
            "confession_phone_tokens": phone_tokens,
            "reviews_with_a_name_masked": len(NAME_RULES),
            **counts,
            "store_names": len(stores),
            "developer_names": len(developers),
            "app_names": len(app_names),
        })

    con.execute("CREATE TABLE new_body (id BIGINT, body VARCHAR)")
    con.execute("CREATE TABLE new_store (store_name VARCHAR, masked VARCHAR)")
    con.execute("CREATE TABLE new_dev (developer_name VARCHAR, masked VARCHAR)")
    con.execute("CREATE TABLE new_app (name VARCHAR, masked VARCHAR)")
    if bodies:
        con.executemany("INSERT INTO new_body VALUES (?, ?)", list(bodies.items()))
    if stores:
        con.executemany("INSERT INTO new_store VALUES (?, ?)", list(stores.items()))
    if developers:
        con.executemany("INSERT INTO new_dev VALUES (?, ?)", list(developers.items()))
    if app_names:
        con.executemany("INSERT INTO new_app VALUES (?, ?)", list(app_names.items()))
    con.execute("""
        CREATE TABLE out_reviews AS
        SELECT r.id, r.app_handle, r.rating, r.reviewed_on, r.edited, COALESCE(b.body, r.body) AS body,
               COALESCE(s.masked, r.store_name) AS store_name, r.country, r.usage_text, r.usage_hours,
               r.first_seen_at, r.last_seen_at, r.deleted_at
        FROM reviews r LEFT JOIN new_body b ON b.id = r.id LEFT JOIN new_store s ON s.store_name = r.store_name""")
    con.execute("""
        CREATE TABLE out_apps AS
        SELECT a.handle, COALESCE(n.masked, a.name) AS name, COALESCE(d.masked, a.developer_name) AS developer_name,
               a.developer_handle, a.developer_country, a.launched_on, a.rating, a.rating_count, a.built_for_shopify,
               a.categories, a.listing_status, a.first_seen_at, a.listing_fetched_at, a.delisted_at, a.reviews_synced_at
        FROM apps a LEFT JOIN new_dev d ON d.developer_name = a.developer_name LEFT JOIN new_app n ON n.name = a.name""")
    assert [c[0] for c in con.execute("DESCRIBE out_reviews").fetchall()] == REVIEW_COLUMNS
    assert [c[0] for c in con.execute("DESCRIBE out_apps").fetchall()] == APP_COLUMNS

    if not args.no_mask:
        left = []
        for table, cols in (("out_reviews", ["body", "store_name"]), ("out_apps", ["name", "developer_name"])):
            for col in cols:
                for (value,) in con.execute(f"SELECT {col} FROM {table} WHERE {col} IS NOT NULL AND {CANDIDATE_SQL.format(col=col)}").fetchall():
                    if contact_details(value):
                        left.append(f"{table}.{col}")
        if left:
            raise SystemExit(f"masking left {len(left)} values that still match: {sorted(set(left))}")

    tmp = Path(tempfile.mkdtemp(prefix="sfr_export_"))
    try:
        files = ["SNAPSHOT"]
        (out_dir / "SNAPSHOT").write_text(snapshot + "\n", encoding="utf-8")
        con.execute(f"COPY (SELECT * FROM out_apps ORDER BY handle) TO '{tmp / 'apps.csv'}' (HEADER, FORMAT CSV)")
        write_zip(out_dir / "apps.csv.zip", "apps.csv", tmp / "apps.csv")
        files.append("apps.csv.zip")
        rows = {"apps": con.execute("SELECT count(*) FROM out_apps").fetchone()[0], "reviews": 0}
        rows_by_file = {"apps.csv.zip": rows["apps"]}
        for (year,) in con.execute("SELECT DISTINCT year(reviewed_on) FROM out_reviews ORDER BY 1").fetchall():
            name = f"reviews_{year}.csv"
            con.execute(f"COPY (SELECT * FROM out_reviews WHERE year(reviewed_on) = {year} ORDER BY id) TO '{tmp / name}' (HEADER, FORMAT CSV)")
            write_zip(out_dir / f"{name}.zip", name, tmp / name)
            (tmp / name).unlink()
            files.append(f"{name}.zip")
            rows_by_file[f"{name}.zip"] = con.execute(f"SELECT count(*) FROM out_reviews WHERE year(reviewed_on) = {year}").fetchone()[0]
        rows["reviews"] = con.execute("SELECT count(*) FROM out_reviews").fetchone()[0]
        report["rows"] = rows
        report["rows_by_file"] = rows_by_file
        report["files"] = {f: (out_dir / f).stat().st_size for f in files}
        (out_dir / "MASKING.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        files.append("MASKING.json")
        with (out_dir / "SHA256SUMS.txt").open("w", encoding="utf-8") as f:
            for name in files:
                f.write(f"{hashlib.sha256((out_dir / name).read_bytes()).hexdigest()}  {name}\n")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    total = sum(v for k, v in report["files"].items() if k.endswith(".zip"))
    biggest = max((v, k) for k, v in report["files"].items())
    print(f"snapshot {snapshot}: {rows['reviews']:,} reviews, {rows['apps']:,} apps -> {out_dir}")
    print(f"zips: {total / 2**20:.1f} MiB in total, largest {biggest[1]} at {biggest[0] / 2**20:.1f} MiB")
    print("masking:", {k: v for k, v in report.items() if k not in ("files", "rows", "snapshot")})


if __name__ == "__main__":
    sys.exit(main())

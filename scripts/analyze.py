#!/usr/bin/env python3
"""Reproduce every number and table in the Shopify App Store fake-review-rings investigation.

Reads the per-year zipped CSV snapshot in ``data/`` directly into DuckDB (no external
database or network access required) and writes deterministic CSV/JSON outputs to ``results/``.

Usage:
    python scripts/analyze.py                  # full run (about 4.5 min including 1,300 null shuffles)
    python scripts/analyze.py --skip-shuffles  # fast run (under a minute; skips permutation tests)
    python scripts/analyze.py --out-dir /tmp/r # write outputs to an alternate directory

Detection rules (timing & co-review graph only; ratings, text, and usage time are never used):
  - Period:      public (non-deleted) reviews dated on or after 2025-01-01.
  - Store:       ``store_name @ country`` (excluding generic default names like "My Store").
  - Small app:   app with <= 300 lifetime public reviews as of the snapshot.
  - Rule 1:      connect two stores if they reviewed >= 3 of the same small apps, each pair
                 within <= 7 days. Keep connected components of >= 5 stores where no single
                 developer accounts for > 35% of the group's reviews.
  - Rule 2:      add any store that reviewed >= 3 small apps within <= 7 days alongside
                 >= 5 distinct Rule-1 core stores.
"""

from __future__ import annotations

import argparse
import collections
import csv
import datetime
import itertools
import json
import os
import re
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import duckdb
import networkx as nx

# ---- Detection & analysis parameters -----------------------------------------------------------
SMALL_APP = 300
MIN_SHARED = 3
WINDOW = 7
GROUP_MIN = 5
TOP_DEV_SHARE = 0.35
FOLLOW_MIN_APPS = 3
FOLLOW_MIN_PARTNERS = 5
SINCE = "2025-01-01"
CRACKDOWN = "2026-07-06"

SHUFFLES_GLOBAL = 1000
SHUFFLES_SAME_CATEGORY = 200
SHUFFLES_FOLLOW = 100

DEFAULT_NAMES = (
    r"^(my store( \d+)?|mystore|my shop|mi tienda|ma boutique|mein shop|"
    r"il mio negozio|mijn winkel|minha loja|mağazam|我的商店|test|test store|store|shop)$"
)

TRIO = [
    "Luxora Deals @ United States",
    "Keebs with Marianne @ United States",
    "Rachaello @ United States",
]
EXAMPLE_APP = "multipixel"
# Store names shown as examples of one name under two countries.
HOP_EXAMPLES = ["minimap.co", "Ostrich Shoes", "ZEHVARA", "The Sunnah Store"]
# The crawler requested every review by the caught stores again after this moment (the time of the
# previous snapshot). "Seen since then" therefore means "still up when last requested".
RECHECKED_SINCE = "2026-12-01 01:26:00+00"

# Hand-audited unpaid-review confessions (reviews explicitly stating payment was promised for reviews).
SAID_SO = [
    2047258, 2047273, 2152241, 2261957, 2313613,
    2351015, 2382014, 2388812, 2407872, 2414158, 2430766,
]
# Borderline regex hits reviewed by hand and explicitly excluded (see METHODOLOGY.md).
NOT_SAID_SO = [1688268, 2015304, 2386704, 2409376]

SAID_SO_PATTERN = (
    r"(?i)(deal with (him|her|them|the (app )?(owner|developer))[a-z ]{0,20}reviews?"
    r"|agreement with the (app )?(owner|developer)[a-z ]{0,20}reviews?"
    r"|not (yet )?(received|recieved) (my|the|any) (promised )?payment"
    r"|promised to pay me|promise of payment|promis(ed|ing) (me )?\$? ?\d+ ?\$? for"
    r"|requested reviews? for (pkr|\$|usd|rs)|clear (my|the) (pending |outstanding )?payment"
    r"|review (back )?to (a )?positive|make (this|the|my) review positive"
    r"|payment is still pending|fake and paid|review tasks?|review fraud|waiting for my payment)"
)

BROCHURE_PATTERN = (
    r"(?i)\b(for (shopify )?(stores|merchants|businesses|store owners|shop owners)"
    r"|useful (option|addition|concept|tool)|good option|reasonable option"
    r"|solid option|convenient option|looks like a)\b"
)

WRITING_QUOTE_IDS = [2398216, 2436017, 2427659]

# Categorization for transparent audit of all 1-star reviews by caught stores
RAID_APPS = {"chatifai", "ai-autocomplete"}
DISPUTE_APPS = {"decionis-checkout-gate", "glmall-sales-channel"}
TOKEN_RE = re.compile(r"\[(PHONE-\d+):\s*([^\]]+)\]")
RAW_PHONE_RE = re.compile(r"\+?\d[\d \-]{8,15}\d")


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def load_data_into_duckdb(data_dir: Path, db_path: str | None = None, threads: int = 6) -> tuple[duckdb.DuckDBPyConnection, str]:
    """Unzip ``data/apps.csv.zip`` and ``data/reviews_*.csv.zip`` into a temp dir and load into DuckDB."""
    apps_zip = data_dir / "apps.csv.zip"
    review_zips = sorted(data_dir.glob("reviews_*.csv.zip"))
    if not apps_zip.exists():
        raise FileNotFoundError(f"Missing {apps_zip}")
    if not review_zips:
        raise FileNotFoundError(f"No reviews_*.csv.zip files found in {data_dir}")

    snapshot_file = data_dir / "SNAPSHOT"
    snapshot = snapshot_file.read_text(encoding="utf-8").strip() if snapshot_file.exists() else "unknown"

    con = duckdb.connect(db_path or ":memory:")
    con.execute("SET TimeZone = 'UTC'")
    con.execute(f"SET threads = {int(threads)}")

    tmp_dir = Path(tempfile.mkdtemp(prefix="sfrr_load_"))
    try:
        with zipfile.ZipFile(apps_zip) as zf:
            zf.extractall(tmp_dir)
        extracted_reviews = []
        for rz in review_zips:
            with zipfile.ZipFile(rz) as zf:
                names = zf.namelist()
                zf.extractall(tmp_dir)
                for nm in names:
                    if nm.endswith(".csv"):
                        extracted_reviews.append(str(tmp_dir / nm))

        apps_csv = str(tmp_dir / "apps.csv")
        con.execute(f"""
            CREATE OR REPLACE TABLE apps AS
            SELECT * FROM read_csv(
                '{apps_csv}',
                header = true, quote = '"', escape = '"', sample_size = -1,
                types = {{
                    'handle': 'VARCHAR', 'name': 'VARCHAR', 'developer_name': 'VARCHAR',
                    'developer_handle': 'VARCHAR', 'developer_country': 'VARCHAR',
                    'launched_on': 'DATE', 'rating': 'DOUBLE', 'rating_count': 'INTEGER',
                    'built_for_shopify': 'BOOLEAN', 'categories': 'VARCHAR',
                    'listing_status': 'BIGINT', 'first_seen_at': 'TIMESTAMPTZ',
                    'listing_fetched_at': 'TIMESTAMPTZ', 'delisted_at': 'TIMESTAMPTZ',
                    'reviews_synced_at': 'TIMESTAMPTZ'
                }}
            )
        """)

        review_paths_sql = ", ".join(f"'{p}'" for p in sorted(extracted_reviews))
        con.execute(f"""
            CREATE OR REPLACE TABLE reviews AS
            SELECT * FROM read_csv(
                [{review_paths_sql}],
                header = true, quote = '"', escape = '"', sample_size = -1,
                types = {{
                    'id': 'BIGINT', 'app_handle': 'VARCHAR', 'rating': 'INTEGER',
                    'reviewed_on': 'DATE', 'edited': 'BOOLEAN', 'body': 'VARCHAR',
                    'store_name': 'VARCHAR', 'country': 'VARCHAR', 'usage_text': 'VARCHAR',
                    'usage_hours': 'DOUBLE', 'first_seen_at': 'TIMESTAMPTZ',
                    'last_seen_at': 'TIMESTAMPTZ', 'deleted_at': 'TIMESTAMPTZ'
                }}
            )
        """)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    return con, snapshot


def query_rows(con: duckdb.DuckDBPyConnection, sql: str, params=None) -> list[dict]:
    cur = con.execute(sql, params or [])
    cols = [c[0] for c in cur.description]
    out = []
    for r in cur.fetchall():
        row = {}
        for c, v in zip(cols, r):
            if isinstance(v, datetime.datetime):
                row[c] = v.astimezone(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
            elif isinstance(v, datetime.date):
                row[c] = v.isoformat()
            else:
                row[c] = v
        out.append(row)
    return out


def query_one(con: duckdb.DuckDBPyConnection, sql: str, params=None) -> dict:
    return query_rows(con, sql, params)[0]


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in fieldnames})


def groups_of(edge_list: list[tuple[str, str, int]], minimum: int = GROUP_MIN):
    g = nx.Graph()
    g.add_weighted_edges_from(edge_list)
    comps = [c for c in nx.connected_components(g) if len(c) >= minimum]
    return g, sorted(comps, key=lambda c: (-len(c), sorted(c)[0]))


def setup_base_views(con: duckdb.DuckDBPyConnection, since: str = SINCE, include_removed: bool = False) -> None:
    """Build the working tables. `live` holds reviews not seen removed, or every captured review
    when include_removed is set (used for the variant that also counts reviews since removed)."""
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE rs AS
        SELECT r.*,
               r.store_name || ' @ ' || COALESCE(r.country, '?') AS store,
               regexp_matches(lower(trim(r.store_name)), '{DEFAULT_NAMES}') AS default_name
        FROM reviews r
    """)
    con.execute(f"CREATE OR REPLACE TEMP TABLE live AS SELECT * FROM rs {'' if include_removed else 'WHERE deleted_at IS NULL'}")
    con.execute(f"CREATE OR REPLACE TEMP TABLE period AS SELECT * FROM live WHERE reviewed_on >= '{since}'")
    con.execute("""
        CREATE OR REPLACE TEMP TABLE sa AS
        SELECT store, app_handle, min(reviewed_on) AS d
        FROM period
        WHERE NOT default_name
        GROUP BY 1, 2
    """)
    con.execute("CREATE OR REPLACE TEMP TABLE store_sizes AS SELECT store, count(*) AS n FROM sa GROUP BY 1")
    con.execute("CREATE OR REPLACE TEMP TABLE app_sizes AS SELECT app_handle, count(*) AS n FROM live GROUP BY 1")
    # Apps whose listing is gone. Their reviews went with them (the review pages return 404), but
    # the crawler does not mark those reviews one by one, so `deleted_at` stays empty for them.
    con.execute("CREATE OR REPLACE TEMP TABLE gone_apps AS SELECT handle AS app_handle FROM apps WHERE listing_status IS DISTINCT FROM 200")


def compute_links(
    con: duckdb.DuckDBPyConnection,
    table: str = "sa",
    small: int = SMALL_APP,
    shared: int = MIN_SHARED,
    window: int = WINDOW,
) -> list[tuple[str, str, int]]:
    return con.execute(f"""
        WITH x AS (
            SELECT * FROM {table}
            WHERE store IN (SELECT store FROM store_sizes WHERE n >= {shared})
              AND app_handle IN (SELECT app_handle FROM app_sizes WHERE n <= {small})
        )
        SELECT a.store AS s1, b.store AS s2, count(*) AS shared
        FROM x a
        JOIN x b
          ON a.app_handle = b.app_handle
         AND a.store < b.store
         AND abs(date_diff('day', a.d, b.d)) <= {window}
        GROUP BY 1, 2
        HAVING count(*) >= {shared}
    """).fetchall()


def detect_rings(
    con: duckdb.DuckDBPyConnection,
    *,
    small_app: int = SMALL_APP,
    min_shared: int = MIN_SHARED,
    window: int = WINDOW,
    group_min: int = GROUP_MIN,
    top_dev_share: float = TOP_DEV_SHARE,
    follow_min_apps: int | None = FOLLOW_MIN_APPS,
    follow_min_partners: int | None = FOLLOW_MIN_PARTNERS,
    since: str = SINCE,
    include_removed: bool = False,
    keep_as: str | None = None,
) -> dict:
    """Run Rule 1 (+ optional Rule 2) under arbitrary parameter choices.

    include_removed runs the same rules on every captured review, whether or not it has since been
    removed. keep_as names a temp table that keeps the resulting membership (ring, store, is_core).
    """
    custom_views = since != SINCE or include_removed
    if custom_views:
        setup_base_views(con, since=since, include_removed=include_removed)

    edges = compute_links(con, "sa", small=small_app, shared=min_shared, window=window)
    _, groups = groups_of(edges, minimum=group_min)

    con.execute("CREATE OR REPLACE TEMP TABLE _grp (gid INT, store VARCHAR)")
    if groups:
        con.executemany("INSERT INTO _grp VALUES (?, ?)", [(i, s) for i, c in enumerate(groups) for s in c])

    dev_share = dict(con.execute("""
        WITH d AS (
            SELECT g.gid, COALESCE(a.developer_name, '?' || l.app_handle) AS dev, count(*) AS n
            FROM period l
            JOIN _grp g USING (store)
            JOIN apps a ON a.handle = l.app_handle
            GROUP BY 1, 2
        )
        SELECT gid, max(n) * 1.0 / sum(n) FROM d GROUP BY 1
    """).fetchall())

    ring_ids = [i for i in range(len(groups)) if dev_share.get(i, 1.0) <= top_dev_share]
    excluded_ids = [i for i in range(len(groups)) if dev_share.get(i, 1.0) > top_dev_share]
    rings = [groups[i] for i in ring_ids]

    con.execute("CREATE OR REPLACE TEMP TABLE _core (ring INT, store VARCHAR)")
    if rings:
        con.executemany("INSERT INTO _core VALUES (?, ?)", [(i, s) for i, c in enumerate(rings) for s in c])

    followers: list[str] = []
    if follow_min_apps is not None and follow_min_partners is not None and rings:
        followers = [
            r[0]
            for r in con.execute(f"""
                WITH x AS (
                    SELECT * FROM sa
                    WHERE app_handle IN (SELECT app_handle FROM app_sizes WHERE n <= {small_app})
                )
                SELECT b.store
                FROM x a
                JOIN x b
                  ON a.app_handle = b.app_handle
                 AND a.store <> b.store
                 AND abs(date_diff('day', a.d, b.d)) <= {window}
                WHERE a.store IN (SELECT store FROM _core)
                  AND b.store NOT IN (SELECT store FROM _core)
                GROUP BY 1
                HAVING count(DISTINCT a.app_handle) >= {follow_min_apps}
                   AND count(DISTINCT a.store) >= {follow_min_partners}
                ORDER BY 1
            """).fetchall()
        ]

    con.execute("CREATE OR REPLACE TEMP TABLE _mem (ring INT, store VARCHAR, is_core BOOLEAN)")
    if rings:
        con.executemany("INSERT INTO _mem VALUES (?, ?, true)", [(i, s) for i, c in enumerate(rings) for s in c])
    if followers:
        con.executemany("INSERT INTO _mem VALUES (-1, ?, false)", [(s,) for s in followers])

    stats = query_one(con, f"""
        WITH rv AS (
            SELECT m.ring, m.is_core, l.*, a.launched_on, a.built_for_shopify
            FROM period l
            JOIN _mem m USING (store)
            JOIN apps a ON a.handle = l.app_handle
        ),
        ar AS (
            SELECT l.app_handle, count(*) AS total,
                   (SELECT count(*) FROM rv WHERE rv.app_handle = l.app_handle) AS ring
            FROM live l
            GROUP BY 1
        )
        SELECT
            (SELECT count(*) FROM _core) AS core_stores,
            (SELECT count(*) FROM _mem WHERE NOT is_core) AS synced_stores,
            (SELECT count(*) FROM _mem) AS total_stores,
            (SELECT count(*) FROM rv) AS reviews,
            (SELECT count(*) FROM rv WHERE deleted_at IS NOT NULL) AS reviews_seen_removed,
            (SELECT count(DISTINCT app_handle) FROM rv) AS apps,
            (SELECT count(*) FROM ar JOIN apps a ON a.handle = ar.app_handle
              WHERE a.built_for_shopify AND ar.total >= 10 AND a.launched_on >= '2026-01-01') AS bfs_2026_apps,
            (SELECT count(*) FROM ar JOIN apps a ON a.handle = ar.app_handle
              WHERE ar.total >= 10 AND a.launched_on >= '2026-01-01') AS new_2026_apps,
            (SELECT round(100.0 * count(*) FILTER (WHERE rating = 5) / NULLIF(count(*), 0), 2) FROM rv) AS pct_five_star,
            (SELECT round(100.0 * count(*) FILTER (WHERE reviewed_on >= '{CRACKDOWN}') / NULLIF(count(*), 0), 1) FROM rv) AS pct_since_crackdown,
            (SELECT count(*) FROM ar JOIN apps a ON a.handle = ar.app_handle
              WHERE a.built_for_shopify AND ar.total >= 10 AND a.launched_on >= '2026-01-01'
                AND ar.ring >= 5 AND ar.ring >= 0.3 * ar.total) AS bfs_2026_leaning,
            (SELECT count(*) FROM ar JOIN apps a ON a.handle = ar.app_handle
              WHERE ar.total >= 10 AND a.launched_on >= '2026-01-01'
                AND ar.ring >= 0.3 * ar.total) AS new_2026_leaning
    """)
    stats["core_rings"] = len(rings)
    stats["excluded_groups"] = len(excluded_ids)
    stats["edges"] = len(edges)

    if keep_as:
        con.execute(f"CREATE OR REPLACE TEMP TABLE {keep_as} AS SELECT * FROM _mem")
    if custom_views:
        setup_base_views(con, since=SINCE)

    return {
        "edges": edges,
        "groups": groups,
        "dev_share": dev_share,
        "ring_ids": ring_ids,
        "excluded_ids": excluded_ids,
        "rings": rings,
        "followers": followers,
        "stats": stats,
    }


def run_null_simulations(con: duckdb.DuckDBPyConnection, real_edges_count: int) -> dict:
    """Run deterministic week-preserving permutation tests (1,000 global, 200 same-category, 100 Rule-2)."""
    con.execute("""
        CREATE OR REPLACE TEMP TABLE cat AS
        SELECT handle AS app_handle,
               COALESCE(json_extract_string(categories, '$[0].slug'), 'none') AS kind
        FROM apps
    """)

    def ladder(table: str) -> dict:
        one_, two, pairs, most = con.execute(f"""
            WITH x AS (
                SELECT * FROM {table}
                WHERE app_handle IN (SELECT app_handle FROM app_sizes WHERE n <= {SMALL_APP})
            ),
            co AS (
                SELECT a.store AS s1, b.store AS s2, count(*) AS shared
                FROM x a
                JOIN x b
                  ON a.app_handle = b.app_handle
                 AND a.store < b.store
                 AND abs(date_diff('day', a.d, b.d)) <= {WINDOW}
                GROUP BY 1, 2
            )
            SELECT count(*),
                   count(*) FILTER (WHERE shared >= 2),
                   count(*) FILTER (WHERE shared >= {MIN_SHARED}),
                   max(shared)
            FROM co
        """).fetchone()
        return {"one": one_, "two": two, "pairs": pairs, "most": most}

    def run_shuffles(runs: int, same_kind: bool) -> list[dict]:
        t0 = time.time()
        bucket = "cast(date_trunc('week', sa.d) AS VARCHAR)" + (" || '|' || c.kind" if same_kind else "")
        con.execute(f"""
            CREATE OR REPLACE TEMP TABLE base AS
            SELECT sa.store, sa.app_handle, sa.d, {bucket} AS w
            FROM sa JOIN cat c USING (app_handle)
        """)
        out = []
        for i in range(runs):
            con.execute(f"""
                CREATE OR REPLACE TEMP TABLE perm AS
                WITH ra AS MATERIALIZED (SELECT store, d, w, hash(store, app_handle, {i}, 'a') AS r FROM base),
                     rb AS MATERIALIZED (SELECT app_handle, w, hash(store, app_handle, {i}, 'b') AS r FROM base),
                     a AS (SELECT store, d, w, row_number() OVER (PARTITION BY w ORDER BY r) AS k FROM ra),
                     b AS (SELECT app_handle, w, row_number() OVER (PARTITION BY w ORDER BY r) AS k FROM rb)
                SELECT a.store, b.app_handle, min(a.d) AS d
                FROM a JOIN b USING (w, k)
                GROUP BY 1, 2
            """)
            run = ladder("perm")
            run["groups"] = len(groups_of(compute_links(con, "perm"))[1]) if run["pairs"] else 0
            out.append(run)
            if (i + 1) % 200 == 0 or (i + 1) == runs:
                label = "same-category" if same_kind else "global"
                print(f"  [{label} shuffles] {i + 1}/{runs} ({time.time() - t0:.1f}s)", flush=True)
        return out

    def run_follow_shuffles(runs: int) -> list[int]:
        t0 = time.time()
        con.execute("""
            CREATE OR REPLACE TEMP TABLE base_w AS
            SELECT sa.store, sa.app_handle, sa.d, cast(date_trunc('week', sa.d) AS VARCHAR) AS w
            FROM sa
        """)
        hits = []
        for i in range(runs):
            h = con.execute(f"""
                WITH ra AS MATERIALIZED (SELECT store, d, w, hash(store, app_handle, {i}, 'a') AS r FROM base_w),
                     rb AS MATERIALIZED (SELECT app_handle, w, hash(store, app_handle, {i}, 'b') AS r FROM base_w),
                     a AS (SELECT store, d, w, row_number() OVER (PARTITION BY w ORDER BY r) AS k FROM ra),
                     b AS (SELECT app_handle, w, row_number() OVER (PARTITION BY w ORDER BY r) AS k FROM rb),
                     perm AS (SELECT a.store, b.app_handle, min(a.d) AS d FROM a JOIN b USING (w, k) GROUP BY 1, 2),
                     x AS (SELECT * FROM perm WHERE app_handle IN (SELECT app_handle FROM app_sizes WHERE n <= {SMALL_APP}))
                SELECT count(*) FROM (
                    SELECT b.store
                    FROM x a
                    JOIN x b
                      ON a.app_handle = b.app_handle
                     AND a.store <> b.store
                     AND abs(date_diff('day', a.d, b.d)) <= {WINDOW}
                    WHERE a.store IN (SELECT store FROM core_mem)
                      AND b.store NOT IN (SELECT store FROM core_mem)
                    GROUP BY 1
                    HAVING count(DISTINCT a.app_handle) >= {FOLLOW_MIN_APPS}
                       AND count(DISTINCT a.store) >= {FOLLOW_MIN_PARTNERS}
                )
            """).fetchone()[0]
            hits.append(h)
        print(f"  [rule-2 follower shuffles] {runs}/{runs} ({time.time() - t0:.1f}s)", flush=True)
        return hits

    def summarize(runs: list[dict]) -> dict:
        pairs = [r["pairs"] for r in runs]
        mean = lambda k: sum(r[k] for r in runs) / len(runs)
        dist = dict(sorted(collections.Counter(pairs).items()))
        return {
            "runs": len(runs),
            "mean": mean("pairs"),
            "max": max(pairs),
            "runs_with_none": pairs.count(0),
            "runs_with_any": sum(1 for p in pairs if p),
            "mean_one": mean("one"),
            "mean_two": mean("two"),
            "max_two": max(r["two"] for r in runs),
            "most": max(r["most"] for r in runs),
            "pairs_distribution": {str(k): v for k, v in dist.items()},
        }

    real_ladder = ladder("sa")
    g_runs = run_shuffles(SHUFFLES_GLOBAL, same_kind=False)
    c_runs = run_shuffles(SHUFFLES_SAME_CATEGORY, same_kind=True)
    f_hits = run_follow_shuffles(SHUFFLES_FOLLOW)
    f_dist = dict(sorted(collections.Counter(f_hits).items()))

    return {
        "real": real_ladder,
        "pairs": real_edges_count,
        "shuffled": summarize(g_runs),
        "shuffled_same_kind": summarize(c_runs),
        "shuffled_follow": {
            "runs": len(f_hits),
            "mean": sum(f_hits) / len(f_hits),
            "max": max(f_hits),
            "runs_with_none": f_hits.count(0),
            "hits_distribution": {str(k): v for k, v in f_dist.items()},
        },
    }


def run_sensitivity_grid(con: duckdb.DuckDBPyConnection) -> list[dict]:
    """Evaluate sensitivity across parameter variations to verify results are not fragile."""
    specs = [
        ("baseline", "Baseline (published)", dict()),
        ("core_only", "Rule 1 only (no Rule 2 synced stores)", dict(follow_min_apps=None, follow_min_partners=None)),
        ("window_3d", "Tighter window: 3 days", dict(window=3)),
        ("window_5d", "Tighter window: 5 days", dict(window=5)),
        ("window_10d", "Wider window: 10 days", dict(window=10)),
        ("window_14d", "Wider window: 14 days", dict(window=14)),
        ("shared_4", "Stricter overlap: >= 4 shared apps", dict(min_shared=4)),
        ("strict_4_5d", "Strictest core: >= 4 apps within 5 days (Rule 1 only)", dict(min_shared=4, window=5, follow_min_apps=None, follow_min_partners=None)),
        ("small_100", "Smaller app cap: <= 100 reviews", dict(small_app=100)),
        ("small_200", "Smaller app cap: <= 200 reviews", dict(small_app=200)),
        ("small_500", "Larger app cap: <= 500 reviews", dict(small_app=500)),
        ("dev_25pct", "Stricter dev filter: <= 25% top dev", dict(top_dev_share=0.25)),
        ("dev_50pct", "Looser dev filter: <= 50% top dev", dict(top_dev_share=0.50)),
        ("dev_100pct", "No dev filter (include single-dev pools)", dict(top_dev_share=1.00)),
        ("follow_4apps", "Stricter Rule 2: >= 4 apps & >= 5 partners", dict(follow_min_apps=4, follow_min_partners=5)),
        ("follow_8part", "Stricter Rule 2: >= 3 apps & >= 8 partners", dict(follow_min_apps=3, follow_min_partners=8)),
        ("since_2026", "2026 reviews only (since 2026-01-01)", dict(since="2026-01-01")),
        ("all_years", "All years (2012-2026)", dict(since="2012-01-01")),
        ("with_removed", "Also counting reviews that have since been removed", dict(include_removed=True)),
    ]
    results = []
    for key, label, kw in specs:
        res = detect_rings(con, **kw)
        st = res["stats"]
        results.append({
            "scenario": key,
            "description": label,
            "small_app": kw.get("small_app", SMALL_APP),
            "min_shared": kw.get("min_shared", MIN_SHARED),
            "window_days": kw.get("window", WINDOW),
            "top_dev_share": kw.get("top_dev_share", TOP_DEV_SHARE),
            "follow_min_apps": kw.get("follow_min_apps", FOLLOW_MIN_APPS) if "follow_min_apps" in kw else FOLLOW_MIN_APPS,
            "follow_min_partners": kw.get("follow_min_partners", FOLLOW_MIN_PARTNERS) if "follow_min_partners" in kw else FOLLOW_MIN_PARTNERS,
            "since": kw.get("since", SINCE),
            "counts_removed_reviews": bool(kw.get("include_removed", False)),
            "edges": st["edges"],
            "core_rings": st["core_rings"],
            "core_stores": st["core_stores"],
            "synced_stores": st["synced_stores"],
            "total_stores": st["total_stores"],
            "reviews": st["reviews"],
            "reviews_seen_removed": st["reviews_seen_removed"],
            "apps": st["apps"],
            "pct_five_star": st["pct_five_star"],
            "pct_since_crackdown": st["pct_since_crackdown"],
            "bfs_2026_leaning": st["bfs_2026_leaning"],
            "bfs_2026_apps": st["bfs_2026_apps"],
            "new_2026_leaning": st["new_2026_leaning"],
            "new_2026_apps": st["new_2026_apps"],
        })
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", type=Path, default=repo_root() / "data", help="Directory containing apps.csv.zip & reviews_*.csv.zip")
    parser.add_argument("--out-dir", type=Path, default=repo_root() / "results", help="Output directory for JSON/CSV artifacts")
    parser.add_argument("--db", type=str, default=None, help="Optional persistent DuckDB path (defaults to in-memory)")
    parser.add_argument("--threads", type=int, default=6, help="DuckDB worker threads")
    parser.add_argument("--skip-shuffles", action="store_true", help="Skip 1,300 permutation tests (fast ~5s run)")
    parser.add_argument("--skip-sensitivity", action="store_true", help="Skip parameter sensitivity grid")
    args = parser.parse_args()

    t_start = time.time()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Loading zipped CSV snapshot from {args.data_dir} ...", flush=True)
    con, snapshot = load_data_into_duckdb(args.data_dir, db_path=args.db, threads=args.threads)
    print(f"Loaded snapshot {snapshot} in {time.time() - t_start:.1f}s.", flush=True)

    setup_base_views(con, since=SINCE)

    # ---- Rule 1 & Rule 2 detection --------------------------------------------------------------
    det = detect_rings(con)
    edges = det["edges"]
    groups = det["groups"]
    dev_share = det["dev_share"]
    rings = det["rings"]
    excluded_ids = det["excluded_ids"]
    followers = det["followers"]

    con.execute("CREATE OR REPLACE TEMP TABLE grp (gid INT, store VARCHAR)")
    con.executemany("INSERT INTO grp VALUES (?, ?)", [(i, s) for i, c in enumerate(groups) for s in c])

    con.execute("CREATE OR REPLACE TEMP TABLE core_mem (ring INT, store VARCHAR)")
    con.executemany("INSERT INTO core_mem VALUES (?, ?)", [(i, s) for i, c in enumerate(rings) for s in c])

    con.execute("CREATE OR REPLACE TEMP TABLE edge (s1 VARCHAR, s2 VARCHAR, shared INT)")
    con.executemany("INSERT INTO edge VALUES (?, ?, ?)", edges)

    con.execute("CREATE OR REPLACE TEMP TABLE mem (ring INT, store VARCHAR, is_core BOOLEAN)")
    con.executemany("INSERT INTO mem VALUES (?, ?, true)", [(i, s) for i, c in enumerate(rings) for s in c])
    con.executemany("INSERT INTO mem VALUES (-1, ?, false)", [(s,) for s in followers])

    con.execute("""
        CREATE OR REPLACE TEMP TABLE rv AS
        SELECT m.ring, m.is_core, l.*, a.name AS app_name, a.developer_name,
               a.launched_on, a.built_for_shopify
        FROM period l
        JOIN mem m USING (store)
        JOIN apps a ON a.handle = l.app_handle
    """)

    # ---- Corpus & headline totals ---------------------------------------------------------------
    corpus = query_one(con, """
        SELECT count(*) AS reviews,
               count(DISTINCT app_handle) AS apps,
               count(DISTINCT store) AS stores,
               min(reviewed_on) AS first,
               max(reviewed_on) AS last
        FROM live
    """)
    corpus["total_reviews_incl_removed"] = query_one(con, "SELECT count(*) AS n FROM reviews")["n"]
    corpus["total_apps_catalog"] = query_one(con, "SELECT count(*) AS n FROM apps")["n"]
    corpus["period_reviews"] = query_one(con, "SELECT count(*) AS n FROM period")["n"]
    corpus["period_stores"] = query_one(con, "SELECT count(DISTINCT store) AS n FROM period")["n"]
    corpus["small_apps"] = query_one(con, f"SELECT count(*) AS n FROM app_sizes WHERE n <= {SMALL_APP}")["n"]
    corpus["listed_apps"] = query_one(con, "SELECT count(*) AS n FROM apps WHERE listing_status = 200")["n"]
    corpus["listed_apps_without_launch_date"] = query_one(con, "SELECT count(*) AS n FROM apps WHERE listing_status = 200 AND launched_on IS NULL")["n"]
    corpus["first_removal_seen"] = query_one(con, "SELECT min(deleted_at) AS d FROM rs")["d"]
    on_gone = query_one(con, "SELECT count(*) AS reviews, count(DISTINCT app_handle) AS apps FROM period WHERE app_handle IN (SELECT app_handle FROM gone_apps)")
    corpus["period_reviews_on_removed_apps"] = on_gone["reviews"]
    corpus["removed_apps_with_period_reviews"] = on_gone["apps"]

    totals = query_one(con, f"""
        SELECT count(DISTINCT store) AS stores,
               count(DISTINCT store) FILTER (WHERE is_core) AS core_stores,
               count(DISTINCT store) FILTER (WHERE NOT is_core) AS synced_stores,
               count(*) AS reviews,
               count(DISTINCT app_handle) AS apps,
               count(DISTINCT COALESCE(developer_name, '?' || app_handle)) AS developers,
               count(DISTINCT country) AS countries,
               count(*) FILTER (WHERE rating = 5) AS five_star,
               count(*) FILTER (WHERE rating <= 3) AS three_or_less,
               count(*) FILTER (WHERE reviewed_on >= '{CRACKDOWN}') AS since_crackdown,
               count(*) FILTER (WHERE reviewed_on >= '2026-01-01') AS in_2026,
               count(DISTINCT app_handle) FILTER (WHERE built_for_shopify) AS bfs_apps_touched
        FROM rv
    """)
    totals["rings"] = len(rings)
    totals["largest_ring"] = len(rings[0])
    totals["ring_sizes"] = [len(c) for c in rings]
    on_removed_apps = query_one(con, "SELECT count(*) AS reviews, count(DISTINCT app_handle) AS apps FROM rv WHERE app_handle IN (SELECT app_handle FROM gone_apps)")
    totals["reviews_on_removed_apps"] = on_removed_apps["reviews"]
    totals["removed_apps"] = on_removed_apps["apps"]
    gone_handles = {r[0] for r in con.execute("SELECT app_handle FROM gone_apps").fetchall()}
    totals["stores_started_2026"] = query_one(con, """
        SELECT count(*) AS n
        FROM (SELECT m.store, min(l.reviewed_on) AS f FROM mem m JOIN live l USING (store) GROUP BY 1)
        WHERE f >= '2026-01-01'
    """)["n"]

    all_groups = {
        "groups": len(groups),
        "stores": sum(len(c) for c in groups),
        "one_developer_groups": len(excluded_ids),
        "reviews": query_one(con, "SELECT count(*) AS n FROM period JOIN grp USING (store)")["n"],
    }

    # ---- Excluded single-developer groups (transparency) ----------------------------------------
    excluded_rows = []
    for gid in excluded_ids:
        info = query_one(con, """
            WITH d AS (
                SELECT COALESCE(a.developer_name, '?' || l.app_handle) AS dev, count(*) AS n
                FROM period l
                JOIN grp g USING (store)
                JOIN apps a ON a.handle = l.app_handle
                WHERE g.gid = ?
                GROUP BY 1
            )
            SELECT (SELECT count(*) FROM grp WHERE gid = ?) AS stores,
                   sum(n) AS reviews,
                   count(*) AS developers,
                   arg_max(dev, n) AS top_developer,
                   round(100.0 * max(n) / sum(n), 1) AS top_developer_share_pct
            FROM d
        """, [gid, gid])
        sample_stores = sorted(groups[gid])[:5]
        excluded_rows.append({
            "group_id": gid,
            **info,
            "sample_stores": " | ".join(sample_stores),
        })
    write_csv(
        args.out_dir / "excluded_single_dev_groups.csv",
        ["group_id", "stores", "reviews", "developers", "top_developer", "top_developer_share_pct", "sample_stores"],
        excluded_rows,
    )

    # ---- Monthly volume -------------------------------------------------------------------------
    monthly = query_rows(con, f"""
        WITH m AS (
            SELECT strftime(d, '%Y-%m') AS month
            FROM generate_series(
                date '{SINCE}',
                date_trunc('month', (SELECT max(reviewed_on) FROM live)),
                INTERVAL 1 MONTH
            ) t(d)
        )
        SELECT m.month,
               count(rv.id) AS reviews,
               count(DISTINCT rv.store) AS active_stores,
               count(DISTINCT rv.app_handle) AS apps_reviewed,
               m.month >= '{CRACKDOWN[:7]}' AS after_crackdown
        FROM m
        LEFT JOIN rv ON strftime(rv.reviewed_on, '%Y-%m') = m.month
        GROUP BY 1
        ORDER BY 1
    """)
    write_csv(
        args.out_dir / "monthly_volume.csv",
        ["month", "reviews", "active_stores", "apps_reviewed", "after_crackdown"],
        monthly,
    )

    # ---- Ring stores table (every caught store) -----------------------------------------------------
    ring_stores_rows = query_rows(con, f"""
        WITH core_deg AS (
            SELECT store, count(*) AS core_edges FROM (
                SELECT s1 AS store FROM edge WHERE s1 IN (SELECT store FROM core_mem) AND s2 IN (SELECT store FROM core_mem)
                UNION ALL
                SELECT s2 AS store FROM edge WHERE s1 IN (SELECT store FROM core_mem) AND s2 IN (SELECT store FROM core_mem)
            ) GROUP BY 1
        ),
        sync_stats AS (
            WITH x AS (
                SELECT * FROM sa WHERE app_handle IN (SELECT app_handle FROM app_sizes WHERE n <= {SMALL_APP})
            )
            SELECT b.store,
                   count(DISTINCT a.store) AS synced_core_partners,
                   count(DISTINCT a.app_handle) AS synced_small_apps
            FROM x a
            JOIN x b
              ON a.app_handle = b.app_handle
             AND a.store <> b.store
             AND abs(date_diff('day', a.d, b.d)) <= {WINDOW}
            WHERE a.store IN (SELECT store FROM core_mem)
              AND b.store IN (SELECT store FROM mem)
            GROUP BY 1
        ),
        ever AS (
            SELECT store, min(reviewed_on) AS first_review_ever FROM live GROUP BY 1
        ),
        rem AS (
            SELECT store, count(*) AS removed_reviews
            FROM rs
            WHERE reviewed_on >= '{SINCE}' AND deleted_at IS NOT NULL
            GROUP BY 1
        )
        SELECT
            m.store,
            split_part(m.store, ' @ ', 1) AS store_name,
            split_part(m.store, ' @ ', 2) AS country,
            CASE WHEN m.is_core THEN 'core' ELSE 'synced' END AS membership,
            CASE WHEN m.is_core THEN m.ring ELSE NULL END AS ring_id,
            count(rv.id) AS reviews_2025_plus,
            count(DISTINCT rv.app_handle) AS apps_2025_plus,
            count(*) FILTER (WHERE rv.rating = 5) AS five_star_reviews,
            round(100.0 * count(*) FILTER (WHERE rv.rating = 5) / count(*), 1) AS pct_five_star,
            count(*) FILTER (WHERE rv.rating = 1) AS one_star_reviews,
            COALESCE(max(rem.removed_reviews), 0) AS removed_reviews,
            min(ever.first_review_ever) AS first_review_ever,
            min(rv.reviewed_on) AS first_review_2025_plus,
            max(rv.reviewed_on) AS last_review,
            COALESCE(max(cd.core_edges), 0) AS core_edges,
            COALESCE(max(ss.synced_core_partners), 0) AS synced_core_partners,
            COALESCE(max(ss.synced_small_apps), 0) AS synced_small_apps
        FROM mem m
        JOIN rv ON rv.store = m.store
        LEFT JOIN core_deg cd ON cd.store = m.store
        LEFT JOIN sync_stats ss ON ss.store = m.store
        LEFT JOIN ever ON ever.store = m.store
        LEFT JOIN rem ON rem.store = m.store
        GROUP BY m.store, m.is_core, m.ring
        ORDER BY m.is_core DESC, m.ring ASC, reviews_2025_plus DESC, m.store ASC
    """)
    write_csv(
        args.out_dir / "ring_stores.csv",
        [
            "store", "store_name", "country", "membership", "ring_id",
            "reviews_2025_plus", "apps_2025_plus", "five_star_reviews", "pct_five_star",
            "one_star_reviews", "removed_reviews", "first_review_ever",
            "first_review_2025_plus", "last_review", "core_edges",
            "synced_core_partners", "synced_small_apps",
        ],
        ring_stores_rows,
    )

    # ---- Pairwise edges (every linked pair) -------------------------------------------------------
    ring_lookup = {s: i for i, c in enumerate(rings) for s in c}
    all_set = set(ring_lookup) | set(followers)
    edge_rows = []
    for s1, s2, sh in sorted(edges, key=lambda e: (-e[2], e[0], e[1])):
        r1 = ring_lookup.get(s1)
        r2 = ring_lookup.get(s2)
        edge_rows.append({
            "store_1": s1,
            "store_2": s2,
            "shared_small_apps_within_7d": sh,
            "both_in_core_rings": (r1 is not None and r2 is not None),
            "core_ring_id": r1 if (r1 is not None and r1 == r2) else "",
            "both_in_set": (s1 in all_set and s2 in all_set),
        })
    write_csv(
        args.out_dir / "ring_edges.csv",
        ["store_1", "store_2", "shared_small_apps_within_7d", "both_in_core_rings", "core_ring_id", "both_in_set"],
        edge_rows,
    )

    # ---- Ring reviews (live and seen removed) ----------------------------
    ring_reviews_rows = query_rows(con, f"""
        SELECT
            r.id AS review_id,
            'https://apps.shopify.com/reviews/' || r.id AS url,
            r.app_handle,
            a.name AS app_name,
            a.developer_name,
            a.built_for_shopify,
            r.app_handle NOT IN (SELECT app_handle FROM gone_apps) AS app_listed,
            r.store,
            r.store_name,
            r.country,
            CASE WHEN m.is_core THEN 'core' ELSE 'synced' END AS membership,
            CASE WHEN m.is_core THEN m.ring ELSE NULL END AS ring_id,
            r.rating,
            r.reviewed_on,
            r.edited,
            r.usage_text,
            r.usage_hours,
            length(trim(COALESCE(r.body, ''))) AS body_chars,
            r.deleted_at
        FROM rs r
        JOIN mem m USING (store)
        JOIN apps a ON a.handle = r.app_handle
        WHERE r.reviewed_on >= '{SINCE}'
        ORDER BY r.reviewed_on DESC, r.id DESC
    """)
    write_csv(
        args.out_dir / "ring_reviews.csv",
        [
            "review_id", "url", "app_handle", "app_name", "developer_name",
            "built_for_shopify", "app_listed", "store", "store_name", "country",
            "membership", "ring_id", "rating", "reviewed_on", "edited",
            "usage_text", "usage_hours", "body_chars", "deleted_at",
        ],
        ring_reviews_rows,
    )

    # ---- App-level impact & Built for Shopify ---------------------------------------------------
    con.execute("""
        CREATE OR REPLACE TEMP TABLE app_ring AS
        SELECT l.app_handle,
               count(*) AS total,
               (SELECT count(*) FROM rv WHERE rv.app_handle = l.app_handle) AS ring,
               (SELECT count(DISTINCT store) FROM rv WHERE rv.app_handle = l.app_handle) AS ring_stores,
               (SELECT min(reviewed_on) FROM rv WHERE rv.app_handle = l.app_handle) AS first_ring_review,
               (SELECT max(reviewed_on) FROM rv WHERE rv.app_handle = l.app_handle) AS last_ring_review,
               avg(l.rating) AS avg_rating
        FROM live l
        GROUP BY 1
    """)

    ring_apps_rows = query_rows(con, """
        SELECT
            a.handle AS app_handle,
            a.name AS app_name,
            'https://apps.shopify.com/' || a.handle || '/reviews' AS app_url,
            a.developer_name,
            a.launched_on,
            a.built_for_shopify,
            a.handle NOT IN (SELECT app_handle FROM gone_apps) AS listed,
            t.total AS total_live_reviews,
            t.ring AS ring_reviews,
            t.ring_stores,
            round(100.0 * t.ring / t.total, 1) AS pct_ring,
            round(t.avg_rating, 2) AS avg_rating,
            t.first_ring_review,
            t.last_ring_review
        FROM app_ring t
        JOIN apps a ON a.handle = t.app_handle
        WHERE t.ring >= 1
        ORDER BY t.ring * 1.0 / t.total DESC, t.ring DESC, a.handle ASC
    """)
    write_csv(
        args.out_dir / "ring_apps.csv",
        [
            "app_handle", "app_name", "app_url", "developer_name", "launched_on",
            "built_for_shopify", "listed", "total_live_reviews", "ring_reviews", "ring_stores",
            "pct_ring", "avg_rating", "first_ring_review", "last_ring_review",
        ],
        ring_apps_rows,
    )

    bfs_apps_rows = query_rows(con, """
        SELECT
            a.handle AS app_handle,
            a.name AS app_name,
            'https://apps.shopify.com/' || a.handle || '/reviews' AS app_url,
            a.developer_name,
            a.launched_on,
            a.handle NOT IN (SELECT app_handle FROM gone_apps) AS listed,
            t.total AS total_live_reviews,
            t.ring AS ring_reviews,
            t.ring_stores,
            round(100.0 * t.ring / t.total, 1) AS pct_ring,
            round(t.avg_rating, 2) AS avg_rating,
            (t.ring >= 5 AND t.ring >= 0.3 * t.total) AS is_30pct_plus_5p,
            (t.ring >= 5 AND t.ring >= 0.5 * t.total) AS is_50pct_plus_5p,
            COALESCE(a.launched_on >= '2026-01-01' AND t.total >= 10, false) AS in_2026_10p_cohort
        FROM app_ring t
        JOIN apps a ON a.handle = t.app_handle
        WHERE a.built_for_shopify AND t.ring >= 1
        ORDER BY is_30pct_plus_5p DESC, t.ring * 1.0 / t.total DESC, t.ring DESC, a.handle ASC
    """)
    write_csv(
        args.out_dir / "bfs_apps.csv",
        [
            "app_handle", "app_name", "app_url", "developer_name", "launched_on",
            "listed", "total_live_reviews", "ring_reviews", "ring_stores", "pct_ring",
            "avg_rating", "is_30pct_plus_5p", "is_50pct_plus_5p", "in_2026_10p_cohort",
        ],
        bfs_apps_rows,
    )

    apps_counts = query_one(con, """
        SELECT
            count(*) FILTER (WHERE ring >= 1) AS any_ring,
            count(*) FILTER (WHERE ring >= 5) AS five_plus,
            count(*) FILTER (WHERE ring >= 5 AND ring >= 0.3 * total) AS leaning,
            count(*) FILTER (WHERE ring >= 5 AND ring >= 0.5 * total) AS majority,
            count(*) FILTER (WHERE ring >= 1 AND a.built_for_shopify) AS bfs_any,
            count(*) FILTER (WHERE ring >= 5 AND ring >= 0.3 * total AND a.built_for_shopify) AS leaning_bfs,
            count(*) FILTER (WHERE ring >= 5 AND ring >= 0.5 * total AND a.built_for_shopify) AS majority_bfs,
            (SELECT count(*) FROM apps WHERE built_for_shopify AND listing_status = 200) AS bfs_total
        FROM app_ring t
        JOIN apps a ON a.handle = t.app_handle
    """)

    bfs_2026 = query_one(con, """
        SELECT count(*) AS total_10p,
               count(*) FILTER (WHERE t.ring >= 1) AS any_ring,
               count(*) FILTER (WHERE t.ring >= 5 AND t.ring >= 0.3 * t.total) AS leaning,
               count(*) FILTER (WHERE t.ring >= 5 AND t.ring >= 0.5 * t.total) AS majority
        FROM app_ring t
        JOIN apps a ON a.handle = t.app_handle
        WHERE a.built_for_shopify AND t.total >= 10 AND a.launched_on >= '2026-01-01'
    """)

    new_app_share = query_one(con, """
        SELECT count(*) AS total,
               count(*) FILTER (WHERE l.store IN (SELECT store FROM mem)) AS ring
        FROM live l
        JOIN apps a ON a.handle = l.app_handle
        WHERE a.launched_on >= '2026-01-01'
          AND l.reviewed_on >= '2026-10-01'
          AND l.reviewed_on < '2026-12-01'
    """)

    cohort_all = query_rows(con, """
        SELECT year(a.launched_on) AS year,
               count(*) AS apps,
               count(*) FILTER (WHERE t.ring >= 0.3 * t.total) AS leaning,
               count(*) FILTER (WHERE t.ring >= 0.5 * t.total) AS majority
        FROM app_ring t
        JOIN apps a ON a.handle = t.app_handle
        WHERE t.total >= 10 AND a.launched_on >= '2021-01-01'
        GROUP BY 1
        ORDER BY 1
    """)
    cohort_2026 = query_rows(con, """
        WITH r26 AS (
            SELECT l.app_handle,
                   count(*) AS total,
                   count(*) FILTER (WHERE l.store IN (SELECT store FROM mem)) AS ring
            FROM live l
            WHERE l.reviewed_on >= '2026-01-01'
            GROUP BY 1
            HAVING count(*) >= 10
        )
        SELECT year(a.launched_on) AS year,
               count(*) AS apps,
               count(*) FILTER (WHERE r.ring >= 0.3 * r.total) AS leaning,
               count(*) FILTER (WHERE r.ring >= 0.5 * r.total) AS majority
        FROM r26 r
        JOIN apps a ON a.handle = r.app_handle
        WHERE a.launched_on >= '2021-01-01'
        GROUP BY 1
        ORDER BY 1
    """)
    cohort_csv = []
    for denom, rows_list in [("all_time_reviews_10p", cohort_all), ("reviews_2026_only_10p", cohort_2026)]:
        for r in rows_list:
            cohort_csv.append({
                "denominator": denom,
                "launch_year": r["year"],
                "apps": r["apps"],
                "leaning_30pct": r["leaning"],
                "pct_leaning": round(100.0 * r["leaning"] / r["apps"], 1),
                "majority_50pct": r["majority"],
                "pct_majority": round(100.0 * r["majority"] / r["apps"], 1),
            })
    write_csv(
        args.out_dir / "cohorts.csv",
        ["denominator", "launch_year", "apps", "leaning_30pct", "pct_leaning", "majority_50pct", "pct_majority"],
        cohort_csv,
    )

    # ---- Three stores, one checklist (worked example) -------------------------------------------
    trio_raw = query_rows(con, """
        SELECT l.store, l.app_handle, a.name AS app_name, a.developer_name,
               min(l.reviewed_on) AS d, min(l.rating) AS rating,
               min(l.usage_text) AS usage_text, min(l.id) AS review_id
        FROM live l
        JOIN apps a ON a.handle = l.app_handle
        WHERE l.store IN (?, ?, ?)
        GROUP BY 1, 2, 3, 4
    """, TRIO)
    by_app_trio: dict[str, dict] = {}
    for r in trio_raw:
        entry = by_app_trio.setdefault(
            r["app_handle"],
            {"handle": r["app_handle"], "name": r["app_name"], "developer": r["developer_name"], "dates": {}, "ids": {}, "usage": {}},
        )
        entry["dates"][r["store"]] = r["d"]
        entry["ids"][r["store"]] = r["review_id"]
        entry["usage"][r["store"]] = r["usage_text"]

    apps_trio = sorted(by_app_trio.values(), key=lambda a: (min(a["dates"].values()), a["handle"]))

    def trio_span(a: dict) -> int:
        ds = [datetime.date.fromisoformat(v) for v in a["dates"].values()]
        return (max(ds) - min(ds)).days

    all3 = [a for a in apps_trio if len(a["dates"]) == 3]
    same_day = [a for a in all3 if trio_span(a) == 0]
    trio_summary = {
        "stores": [
            {
                "store": s,
                "name": s.split(" @ ")[0],
                "country": s.split(" @ ")[1],
                **query_one(con, """
                    SELECT count(*) AS reviews,
                           count(DISTINCT app_handle) AS apps,
                           count(*) FILTER (WHERE rating = 5) AS five_star,
                           min(reviewed_on) AS first,
                           max(reviewed_on) AS last
                    FROM live WHERE store = ?
                """, [s]),
            }
            for s in TRIO
        ],
        "total_distinct_apps": len(apps_trio),
        "shared_by_all": len(all3),
        "all3_within_7_days": sum(1 for a in all3 if trio_span(a) <= 7),
        "all3_same_day_same_install": sum(1 for a in same_day if len(set(a["usage"].values())) == 1),
    }

    trio_csv_rows = []
    for a in apps_trio:
        s0, s1, s2 = TRIO
        n_stores = len(a["dates"])
        sp = trio_span(a) if n_stores >= 2 else 0
        trio_csv_rows.append({
            "app_handle": a["handle"],
            "app_name": a["name"],
            "developer_name": a["developer"],
            "stores_count": n_stores,
            "shared_by_all_3": n_stores == 3,
            "span_days": sp,
            "within_7_days": (n_stores == 3 and sp <= 7),
            "same_day_same_install": (n_stores == 3 and sp == 0 and len(set(a["usage"].values())) == 1),
            "luxora_date": a["dates"].get(s0, ""),
            "luxora_usage": a["usage"].get(s0, ""),
            "luxora_url": f"https://apps.shopify.com/reviews/{a['ids'][s0]}" if s0 in a["ids"] else "",
            "keebs_date": a["dates"].get(s1, ""),
            "keebs_usage": a["usage"].get(s1, ""),
            "keebs_url": f"https://apps.shopify.com/reviews/{a['ids'][s1]}" if s1 in a["ids"] else "",
            "rachaello_date": a["dates"].get(s2, ""),
            "rachaello_usage": a["usage"].get(s2, ""),
            "rachaello_url": f"https://apps.shopify.com/reviews/{a['ids'][s2]}" if s2 in a["ids"] else "",
        })
    write_csv(
        args.out_dir / "trio_checklist.csv",
        [
            "app_handle", "app_name", "developer_name", "stores_count", "shared_by_all_3",
            "span_days", "within_7_days", "same_day_same_install",
            "luxora_date", "luxora_usage", "luxora_url",
            "keebs_date", "keebs_usage", "keebs_url",
            "rachaello_date", "rachaello_usage", "rachaello_url",
        ],
        trio_csv_rows,
    )

    # ---- Worked app example (MultiPixels) -------------------------------------------------------
    ex_app = query_one(con, """
        SELECT handle, name, developer_name, launched_on, rating, rating_count, built_for_shopify
        FROM apps WHERE handle = ?
    """, [EXAMPLE_APP])
    ex_reviews = query_rows(con, """
        SELECT r.id, r.reviewed_on AS d, r.rating, r.store_name, r.country, r.usage_text,
               r.store IN (SELECT store FROM mem) AS in_ring,
               r.store IN (SELECT store FROM core_mem) AS in_core
        FROM live r
        WHERE r.app_handle = ?
        ORDER BY r.reviewed_on, r.id
    """, [EXAMPLE_APP])
    ex_before_2026 = [r for r in ex_reviews if r["d"] < "2026-01-01"]
    ex_nov_2026 = [r for r in ex_reviews if r["d"].startswith("2026-11")]
    example_app_summary = {
        **ex_app,
        "held_live_reviews": len(ex_reviews),
        "reviews_before_2026": len(ex_before_2026),
        "one_star_before_2026": sum(1 for r in ex_before_2026 if r["rating"] <= 2),
        "reviews_in_2026_11": len(ex_nov_2026),
        "ring_reviews_in_2026_11": sum(1 for r in ex_nov_2026 if r["in_ring"]),
        "total_ring_reviews": sum(1 for r in ex_reviews if r["in_ring"]),
    }

    # ---- 5-star writing forensics ---------------------------------------------------------------
    def writing_profile(where: str) -> dict:
        return query_one(con, f"""
            SELECT count(*) AS n,
                   100.0 * count(*) FILTER (WHERE regexp_matches(body, '{BROCHURE_PATTERN}')) / count(*) AS pct_brochure,
                   100.0 * count(*) FILTER (WHERE regexp_matches(body, '(?i)\\b(support|customer service|team)\\b')) / count(*) AS pct_support,
                   100.0 * count(*) FILTER (WHERE regexp_matches(body, '(?i)\\bthank')) / count(*) AS pct_thanks,
                   100.0 * count(*) FILTER (WHERE body LIKE '%!%') / count(*) AS pct_exclam,
                   100.0 * count(*) FILTER (WHERE usage_hours >= 24 AND usage_hours < 168) / NULLIF(count(usage_hours), 0) AS pct_1_7_days,
                   100.0 * count(*) FILTER (WHERE usage_hours < 720) / NULLIF(count(usage_hours), 0) AS pct_within_month
            FROM period
            WHERE rating = 5 AND length(trim(COALESCE(body, ''))) >= 40 AND {where}
        """)

    writing = {
        "ring": writing_profile("store IN (SELECT store FROM mem)"),
        "everyone": writing_profile("store NOT IN (SELECT store FROM mem)"),
    }

    # ---- Country-hopping stores -----------------------------------------------------------------
    hop_rows = query_rows(con, """
        WITH all_names AS (
            SELECT store_name, count(DISTINCT country) AS countries
            FROM period WHERE NOT default_name GROUP BY 1
        ),
        ring_names AS (
            SELECT DISTINCT split_part(store, ' @ ', 1) AS store_name FROM mem
        ),
        per_c AS (
            SELECT p.store_name, p.country, count(*) AS n,
                   min(p.reviewed_on) AS d1, max(p.reviewed_on) AS d2,
                   first(p.id ORDER BY (g.app_handle IS NOT NULL), p.reviewed_on, p.id) AS sample_review_id,
                   first(p.reviewed_on ORDER BY (g.app_handle IS NOT NULL), p.reviewed_on, p.id) AS sample_date
            FROM period p
            LEFT JOIN gone_apps g ON g.app_handle = p.app_handle
            JOIN ring_names rn USING (store_name)
            JOIN all_names an USING (store_name)
            WHERE an.countries BETWEEN 2 AND 5
            GROUP BY 1, 2
        )
        SELECT store_name, country, n, d1, d2, sample_review_id, sample_date
        FROM per_c
        ORDER BY store_name, d1, country
    """)
    by_name: dict[str, list[dict]] = collections.defaultdict(list)
    for r in hop_rows:
        by_name[r["store_name"]].append(r)
    hop_groups = []
    for nm, entries in by_name.items():
        if len(entries) >= 2:
            hop_groups.append({"store_name": nm, "total": sum(e["n"] for e in entries), "entries": entries})
    hop_groups.sort(key=lambda h: (-h["total"], h["store_name"]))

    country_hop_csv = []
    for h in hop_groups:
        for e in h["entries"]:
            country_hop_csv.append({
                "store_name": h["store_name"],
                "total_reviews": h["total"],
                "num_countries": len(h["entries"]),
                "country": e["country"],
                "country_reviews": e["n"],
                "first_review": e["d1"],
                "last_review": e["d2"],
                "sample_review_id": e["sample_review_id"],
                "sample_date": e["sample_date"],
                "sample_url": f"https://apps.shopify.com/reviews/{e['sample_review_id']}",
            })
    write_csv(
        args.out_dir / "country_hops.csv",
        [
            "store_name", "total_reviews", "num_countries", "country",
            "country_reviews", "first_review", "last_review", "sample_review_id", "sample_date", "sample_url",
        ],
        country_hop_csv,
    )

    # ---- Word-for-word copies & shared wording --------------------------------------------------
    def four_word_runs(text: str) -> set[str]:
        words = re.findall(r"[a-z0-9']+", text.lower())
        return {" ".join(words[i:i + 4]) for i in range(len(words) - 3)}

    by_app_c: dict[str, list[dict]] = collections.defaultdict(list)
    for r in query_rows(con, """
        SELECT l.id, l.app_handle, a.name AS app_name, l.store, l.store_name, l.country,
               l.reviewed_on AS d, l.usage_text, l.usage_hours, l.body,
               l.store IN (SELECT store FROM mem) AS in_ring
        FROM period l
        JOIN apps a ON a.handle = l.app_handle
        WHERE l.rating = 5 AND length(l.body) >= 90
        ORDER BY l.app_handle, l.id
    """):
        r["runs"] = four_word_runs(r["body"])
        by_app_c[r["app_handle"]].append(r)

    def shared_wording(by_app: dict[str, list[dict]], in_ring: bool):
        tested, found, seen = 0, [], set()
        norm = lambda t: re.sub(r"\W+", " ", t).strip().lower()
        for group in by_app.values():
            sel = [r for r in group if r["in_ring"] == in_ring]
            if not 2 <= len(sel) <= 400:
                continue
            for a, b in itertools.combinations(sel, 2):
                if a["store"] == b["store"]:
                    continue
                gap = abs((datetime.date.fromisoformat(a["d"]) - datetime.date.fromisoformat(b["d"])).days)
                if gap > 14:
                    continue
                key = (a["app_handle"], frozenset((a["store"], b["store"])))
                if key in seen:
                    continue
                seen.add(key)
                tested += 1
                common = len(a["runs"] & b["runs"])
                smaller = min(len(a["runs"]), len(b["runs"]))
                if common >= 5 and common >= 0.25 * smaller:
                    ordered = (a, b) if (a["d"], a["id"]) <= (b["d"], b["id"]) else (b, a)
                    found.append({
                        "overlap": common / smaller,
                        "identical": norm(a["body"]) == norm(b["body"]),
                        "days_apart": gap,
                        "pair": ordered,
                    })
        return tested, found

    ring_tested, ring_found = shared_wording(by_app_c, True)
    rest_tested, rest_found = shared_wording(by_app_c, False)

    copy_csv_rows = []
    for f in sorted(
        ring_found,
        key=lambda x: (-x["identical"], -x["overlap"], -len(x["pair"][0]["body"]), x["pair"][0]["id"]),
    ):
        a, b = f["pair"]
        copy_csv_rows.append({
            "app_handle": a["app_handle"],
            "app_name": a["app_name"],
            "app_listed": a["app_handle"] not in gone_handles,
            "identical": f["identical"],
            "overlap": round(f["overlap"], 3),
            "days_apart": f["days_apart"],
            "review_id_1": a["id"],
            "url_1": f"https://apps.shopify.com/reviews/{a['id']}",
            "store_1": a["store"],
            "country_1": a["country"],
            "date_1": a["d"],
            "usage_1": a["usage_text"],
            "review_id_2": b["id"],
            "url_2": f"https://apps.shopify.com/reviews/{b['id']}",
            "store_2": b["store"],
            "country_2": b["country"],
            "date_2": b["d"],
            "usage_2": b["usage_text"],
            "excerpt": re.sub(r"\s+", " ", a["body"]).strip()[:220],
        })
    write_csv(
        args.out_dir / "verbatim_copies.csv",
        [
            "app_handle", "app_name", "app_listed", "identical", "overlap", "days_apart",
            "review_id_1", "url_1", "store_1", "country_1", "date_1", "usage_1",
            "review_id_2", "url_2", "store_2", "country_2", "date_2", "usage_2", "excerpt",
        ],
        copy_csv_rows,
    )

    copies_summary = {
        "ring": {
            "pairs_compared": ring_tested,
            "shared": len(ring_found),
            "identical": sum(1 for f in ring_found if f["identical"]),
            "identical_on_listed_apps": sum(1 for r in copy_csv_rows if r["identical"] and r["app_listed"]),
        },
        "everyone": {
            "pairs_compared": rest_tested,
            "shared": len(rest_found),
            "identical": sum(1 for f in rest_found if f["identical"]),
        },
    }

    # ---- Removals, coordinated 1-star raids, and unpaid-review confessions ----------------------
    removed = {
        "ring": query_one(con, f"SELECT count(*) AS n, count(*) FILTER (WHERE deleted_at IS NOT NULL) AS removed FROM rs WHERE reviewed_on >= '{SINCE}' AND store IN (SELECT store FROM mem)"),
        "everyone": query_one(con, f"SELECT count(*) AS n, count(*) FILTER (WHERE deleted_at IS NOT NULL) AS removed FROM rs WHERE reviewed_on >= '{SINCE}' AND store NOT IN (SELECT store FROM mem)"),
        "watching_since": query_one(con, "SELECT min(deleted_at) AS d FROM rs")["d"],
    }
    totals["removed"] = removed["ring"]["removed"]
    # A removal is only seen when the crawler requests a review again. How many never were?
    removed["ring_live_never_seen_again"] = query_one(con, f"""
        SELECT count(*) AS n FROM live
        WHERE reviewed_on >= '{SINCE}' AND store IN (SELECT store FROM mem) AND last_seen_at = first_seen_at
    """)["n"]

    # ---- The same rules on everything captured, and what has been removed since ------------------
    # The published set is built from reviews that are still up, so a store whose reviews were
    # removed can drop out of it. Running the rules on every captured review shows what that hides.
    det_all = detect_rings(con, include_removed=True, keep_as="mem_all")
    gone = "app_handle IN (SELECT app_handle FROM gone_apps)"
    # Four states: the review was seen removed; its app was taken off the store (and the review with
    # it); it was up when last requested; or it has not been requested since RECHECKED_SINCE.
    status_sql = f"""
        count(*) AS reviews,
        count(*) FILTER (WHERE deleted_at IS NOT NULL) AS seen_removed,
        count(*) FILTER (WHERE deleted_at IS NULL AND {gone}) AS app_removed,
        count(*) FILTER (WHERE deleted_at IS NULL AND NOT {gone} AND last_seen_at >= TIMESTAMPTZ '{RECHECKED_SINCE}') AS seen_up,
        count(*) FILTER (WHERE deleted_at IS NULL AND NOT {gone} AND last_seen_at < TIMESTAMPTZ '{RECHECKED_SINCE}') AS not_requested_again
    """
    captured = {
        "rechecked_since": RECHECKED_SINCE,
        "published_set": query_one(con, f"SELECT count(DISTINCT store) AS stores, {status_sql} FROM rs WHERE reviewed_on >= '{SINCE}' AND store IN (SELECT store FROM mem)"),
        "with_removed": {
            **query_one(con, f"SELECT count(DISTINCT store) AS stores, {status_sql} FROM rs WHERE reviewed_on >= '{SINCE}' AND store IN (SELECT store FROM mem_all)"),
            "core_stores": det_all["stats"]["core_stores"],
            "synced_stores": det_all["stats"]["synced_stores"],
            "rings": det_all["stats"]["core_rings"],
            "stores_not_in_published_set": query_one(con, "SELECT count(*) AS n FROM mem_all WHERE store NOT IN (SELECT store FROM mem)")["n"],
            "published_stores_not_in_it": query_one(con, "SELECT count(*) AS n FROM mem WHERE store NOT IN (SELECT store FROM mem_all)")["n"],
        },
    }
    removed_apps_sql = f"""
        count(DISTINCT app_handle) AS apps_reviewed,
        count(DISTINCT app_handle) FILTER (WHERE {gone}) AS apps_removed,
        count(*) AS reviews,
        count(*) FILTER (WHERE {gone}) AS reviews_on_removed_apps
    """
    captured["removed_apps"] = {
        "these_stores": query_one(con, f"SELECT {removed_apps_sql} FROM rs WHERE reviewed_on >= '{SINCE}' AND store IN (SELECT store FROM mem_all)"),
        "everyone_else": query_one(con, f"SELECT {removed_apps_sql} FROM rs WHERE reviewed_on >= '{SINCE}' AND store NOT IN (SELECT store FROM mem_all)"),
    }
    # Like for like: listed apps these stores reviewed on which every review since SINCE has been
    # requested again. On those apps, how many reviews by these stores are gone, and how many by anyone else?
    captured["same_apps"] = query_one(con, f"""
        WITH app_status AS (
            SELECT app_handle,
                   count(*) FILTER (WHERE deleted_at IS NULL AND last_seen_at < TIMESTAMPTZ '{RECHECKED_SINCE}') AS unknown,
                   count(*) FILTER (WHERE store IN (SELECT store FROM mem_all)) AS ring_n
            FROM rs WHERE reviewed_on >= '{SINCE}' AND NOT {gone} GROUP BY 1
        )
        SELECT count(DISTINCT r.app_handle) AS apps,
               count(*) FILTER (WHERE r.store IN (SELECT store FROM mem_all)) AS ring_reviews,
               count(*) FILTER (WHERE r.store IN (SELECT store FROM mem_all) AND r.deleted_at IS NOT NULL) AS ring_removed,
               count(*) FILTER (WHERE r.store NOT IN (SELECT store FROM mem_all)) AS other_reviews,
               count(*) FILTER (WHERE r.store NOT IN (SELECT store FROM mem_all) AND r.deleted_at IS NOT NULL) AS other_removed
        FROM rs r JOIN app_status s USING (app_handle)
        WHERE r.reviewed_on >= '{SINCE}' AND s.unknown = 0 AND s.ring_n > 0
    """)
    cap_rows: dict[str, list[dict]] = collections.defaultdict(list)
    for r in query_rows(con, f"""
        SELECT l.id, l.app_handle, l.store, l.reviewed_on AS d, l.body, true AS in_ring, l.deleted_at IS NOT NULL AS removed
        FROM rs l
        WHERE l.reviewed_on >= '{SINCE}' AND l.rating = 5 AND length(l.body) >= 90 AND l.store IN (SELECT store FROM mem_all)
        ORDER BY l.app_handle, l.id
    """):
        r["runs"] = four_word_runs(r["body"])
        cap_rows[r["app_handle"]].append(r)
    cap_tested, cap_found = shared_wording(cap_rows, True)
    captured["copies"] = {
        "pairs_compared": cap_tested,
        "shared": len(cap_found),
        "identical": sum(1 for f in cap_found if f["identical"]),
        "identical_with_a_side_removed": sum(1 for f in cap_found if f["identical"] and (f["pair"][0]["removed"] or f["pair"][1]["removed"])),
    }

    one_star_together = query_rows(con, """
        WITH low AS (
            SELECT app_handle, app_name, store, reviewed_on FROM rv WHERE rating <= 2
        ),
        win AS (
            SELECT a.app_handle, max(a.app_name) AS app_name, a.reviewed_on AS start_d,
                   count(DISTINCT b.store) AS stores, min(b.reviewed_on) AS first, max(b.reviewed_on) AS last
            FROM low a
            JOIN low b
              ON a.app_handle = b.app_handle
             AND b.reviewed_on BETWEEN a.reviewed_on AND a.reviewed_on + INTERVAL 3 DAY
            GROUP BY a.app_handle, a.reviewed_on
            HAVING count(DISTINCT b.store) >= 3
        )
        SELECT app_handle, max(app_name) AS app_name, max(stores) AS stores,
               arg_max(first, stores) AS first, arg_max(last, stores) AS last
        FROM win
        GROUP BY app_handle
        ORDER BY stores DESC, app_handle ASC
    """)

    said_ids_sql = ", ".join(str(i) for i in SAID_SO)
    one_star_totals = query_one(con, f"""
        SELECT count(*) AS total,
               count(*) FILTER (WHERE id IN ({said_ids_sql})) AS confessions,
               count(*) FILTER (
                   WHERE app_handle IN ('chatifai', 'ai-autocomplete', 'decionis-checkout-gate', 'glmall-sales-channel')
                     AND id NOT IN ({said_ids_sql})
               ) AS raid_or_dispute
        FROM rs
        WHERE reviewed_on >= '{SINCE}' AND rating = 1 AND store IN (SELECT store FROM mem)
    """)

    # Confessions table (works with already-redacted public data AND safely masks raw data if ever re-run on unmasked crawl)
    said_rows = query_rows(con, f"""
        SELECT r.id AS review_id,
               'https://apps.shopify.com/reviews/' || r.id AS url,
               r.store IN (SELECT store FROM mem) AS in_set,
               r.store IN (SELECT store FROM core_mem) AS in_core,
               r.store, r.store_name, r.country, r.app_handle, a.name AS app_name,
               a.built_for_shopify, r.reviewed_on, r.rating, r.usage_text, r.edited,
               r.deleted_at AS removed_at_snapshot, r.body
        FROM rs r
        JOIN apps a ON a.handle = r.app_handle
        WHERE r.id IN ({said_ids_sql})
        ORDER BY r.reviewed_on, r.id
    """)
    shared_token_stores: dict[str, set[str]] = collections.defaultdict(set)
    confessions_csv = []
    for s in said_rows:
        body = s["body"] or ""
        tokens = TOKEN_RE.findall(body)
        if tokens:
            body_safe = body
            phone_tokens = [f"{tid} ({prefix})" for tid, prefix in tokens]
            for tid, _ in tokens:
                shared_token_stores[tid].add(s["store"])
        else:
            # Fallback masking if run on an unredacted third-party crawl
            def _mask(m):
                raw = m.group(0)
                seen, out = 0, []
                keep = 6 if raw.startswith("+") else 4
                for ch in raw:
                    if ch.isdigit():
                        seen += 1
                        out.append(ch if seen <= keep else "•")
                    else:
                        out.append(ch)
                return "".join(out)
            body_safe = RAW_PHONE_RE.sub(_mask, body)
            phone_tokens = [m.group(0)[:6] + "••••" for m in RAW_PHONE_RE.finditer(body)]
        confessions_csv.append({
            **{k: v for k, v in s.items() if k != "body"},
            "phone_tokens": "; ".join(phone_tokens),
            "body_redacted": re.sub(r"\s*\n\s*", " ", body_safe).strip(),
        })
    write_csv(
        args.out_dir / "confessions.csv",
        [
            "review_id", "url", "in_set", "in_core", "store", "store_name", "country",
            "app_handle", "app_name", "built_for_shopify", "reviewed_on", "rating",
            "usage_text", "edited", "removed_at_snapshot", "phone_tokens", "body_redacted",
        ],
        confessions_csv,
    )

    ring_said = [s for s in confessions_csv if s["in_set"]]
    confessors = sorted({s["store"] for s in ring_said})
    said_summary = {
        "total_reviews": len(confessions_csv),
        "ring_reviews": len(ring_said),
        "ring_stores": len(confessors),
        "other_reviews": sum(1 for s in confessions_csv if not s["in_set"]),
        "other_stores": len({s["store"] for s in confessions_csv if not s["in_set"]}),
        "removed_at_snapshot": sum(1 for s in confessions_csv if s["removed_at_snapshot"] is not None),
        "shared_phone_tokens": [
            {"token": tid, "stores": sorted(stores)}
            for tid, stores in sorted(shared_token_stores.items())
            if len(stores) > 1
        ],
    }

    # Check if any unreviewed candidates appear (should be 0 on the snapshot)
    all_reviewed_ids = ", ".join(str(i) for i in SAID_SO + NOT_SAID_SO)
    new_candidates = query_rows(con, f"""
        SELECT id, store, app_handle, reviewed_on, rating
        FROM rs
        WHERE reviewed_on >= '{SINCE}' AND rating <= 2
          AND regexp_matches(COALESCE(body, ''), '{SAID_SO_PATTERN}')
          AND id NOT IN ({all_reviewed_ids})
        ORDER BY reviewed_on, id
    """)

    # Every one-star review by the caught stores, classified
    one_star_all = query_rows(con, f"""
        SELECT r.id AS review_id,
               'https://apps.shopify.com/reviews/' || r.id AS url,
               r.reviewed_on, r.app_handle, a.name AS app_name, r.store,
               r.deleted_at AS removed_at_snapshot, r.body
        FROM rs r
        JOIN apps a ON a.handle = r.app_handle
        WHERE r.reviewed_on >= '{SINCE}' AND r.rating = 1 AND r.store IN (SELECT store FROM mem)
        ORDER BY r.app_handle, r.reviewed_on, r.id
    """)
    said_set = set(SAID_SO)
    audit_rows = []
    for r in one_star_all:
        rid, ah = r["review_id"], r["app_handle"]
        if rid in said_set:
            cat = "paid_review_confession"
            note = "Explicitly states payment was promised for reviews and remains unpaid"
        elif ah == "chatifai":
            cat = "coordinated_1star_raid"
            note = "One of several 1-star reviews these stores posted on this app within three days; an earlier review here asks for an unpaid review fee"
        elif ah == "ai-autocomplete":
            cat = "coordinated_1star_raid"
            note = "One of several 1-star reviews these stores posted on this app on the same day"
        elif ah == "decionis-checkout-gate":
            cat = "related_dispute"
            note = "1-star review on an app where another of these stores posted an unpaid-payment complaint"
        elif ah == "glmall-sales-channel":
            cat = "related_dispute"
            note = "Accuses a named person of trying to scam the reviewer by message"
        else:
            cat = "other"
            note = "Ordinary/unclassified 1-star complaint"
        audit_rows.append({
            **{k: v for k, v in r.items() if k != "body"},
            "category": cat,
            "notes": note,
            "body_redacted": re.sub(r"\s*\n\s*", " ", r["body"] or "").strip(),
        })
    write_csv(
        args.out_dir / "one_star_audit.csv",
        ["review_id", "url", "reviewed_on", "app_handle", "app_name", "store", "removed_at_snapshot", "category", "notes", "body_redacted"],
        audit_rows,
    )

    # ---- Strict parameter check -----------------------------------------------------------------
    strict_edges = compute_links(con, "sa", small=SMALL_APP, shared=4, window=5)
    _, strict_groups = groups_of(strict_edges, minimum=GROUP_MIN)
    strict_stores = [s for c in strict_groups for s in c]
    con.execute("CREATE OR REPLACE TEMP TABLE strict_s (store VARCHAR)")
    con.executemany("INSERT INTO strict_s VALUES (?)", [(s,) for s in strict_stores])
    strict_check = {
        "groups": len(strict_groups),
        "stores": len(strict_stores),
        "reviews": query_one(con, "SELECT count(*) AS n FROM period JOIN strict_s USING (store)")["n"],
    }

    # ---- Null permutation simulations -----------------------------------------------------------
    null_path = args.out_dir / "null_simulations.json"
    if args.skip_shuffles:
        saved = json.loads(null_path.read_text(encoding="utf-8")) if null_path.exists() else {}
        if saved.get("snapshot") == snapshot and saved.get("pairs") == len(edges):
            null_checks = saved
            print("Skipped shuffles (reused null_simulations.json from the same snapshot).", flush=True)
        else:
            null_checks = {"skipped": True, "pairs": len(edges)}
            if null_path.exists():
                null_path.unlink()  # from another snapshot: do not leave it next to these results
            print("Skipped shuffles (--skip-shuffles).", flush=True)
    else:
        print(f"Running permutation null tests ({SHUFFLES_GLOBAL} global, {SHUFFLES_SAME_CATEGORY} same-category, {SHUFFLES_FOLLOW} follower) ...", flush=True)
        null_checks = {"snapshot": snapshot, **run_null_simulations(con, real_edges_count=len(edges))}
        null_path.write_text(json.dumps(null_checks, indent=2, sort_keys=False) + "\n", encoding="utf-8")

    # ---- Sensitivity grid -----------------------------------------------------------------------
    if not args.skip_sensitivity:
        print("Running parameter sensitivity grid ...", flush=True)
        sens_rows = run_sensitivity_grid(con)
        write_csv(
            args.out_dir / "sensitivity.csv",
            [
                "scenario", "description", "small_app", "min_shared", "window_days",
                "top_dev_share", "follow_min_apps", "follow_min_partners", "since", "counts_removed_reviews",
                "edges", "core_rings", "core_stores", "synced_stores", "total_stores",
                "reviews", "reviews_seen_removed", "apps", "pct_five_star", "pct_since_crackdown",
                "bfs_2026_leaning", "bfs_2026_apps", "new_2026_leaning", "new_2026_apps",
            ],
            sens_rows,
        )

    # ---- Concrete things a reader can check on Shopify (read by verify_live.py and the docs) -----
    hop_by_name = {h["store_name"]: h for h in hop_groups}
    live_checks = {
        "snapshot": snapshot,
        "confessions": [
            {
                "review_id": s["review_id"], "app_handle": s["app_handle"], "app_name": s["app_name"],
                "store_name": s["store_name"], "country": s["country"], "rating": s["rating"],
                "reviewed_on": s["reviewed_on"], "in_set": s["in_set"],
                "seen_removed": s["removed_at_snapshot"] is not None,
            }
            for s in confessions_csv
        ],
        "identical_pairs": [
            {k: r[k] for k in ("app_handle", "app_name", "days_apart", "review_id_1", "store_1", "date_1", "usage_1", "review_id_2", "store_2", "date_2", "usage_2")}
            for r in copy_csv_rows if r["identical"] and r["app_listed"]
        ],
        "same_day_trio": [
            {
                "app_handle": a["handle"], "app_name": a["name"], "date": a["dates"][TRIO[0]], "usage_text": a["usage"][TRIO[0]],
                "reviews": [{"store": s, "review_id": a["ids"][s]} for s in TRIO],
            }
            for a in apps_trio
            if len(a["dates"]) == 3 and trio_span(a) == 0 and len(set(a["usage"].values())) == 1 and a["handle"] not in gone_handles
        ],
        "country_hops": [
            {
                "store_name": name,
                "reviews": [{"review_id": e["sample_review_id"], "country": e["country"], "date": e["sample_date"]} for e in hop_by_name[name]["entries"][:2]],
            }
            for name in HOP_EXAMPLES if name in hop_by_name
        ],
        "listings": [EXAMPLE_APP] + [r["app_handle"] for r in bfs_apps_rows if r["is_30pct_plus_5p"] and r["listed"]][:3],
    }
    (args.out_dir / "live_checks.json").write_text(json.dumps(live_checks, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # ---- Write master summary.json --------------------------------------------------------------
    summary = {
        "snapshot": snapshot,
        "params": {
            "small_app": SMALL_APP,
            "min_shared": MIN_SHARED,
            "window": WINDOW,
            "group_min": GROUP_MIN,
            "top_dev_share": TOP_DEV_SHARE,
            "follow_min_apps": FOLLOW_MIN_APPS,
            "follow_min_partners": FOLLOW_MIN_PARTNERS,
            "since": SINCE,
            "crackdown": CRACKDOWN,
            "rechecked_since": RECHECKED_SINCE,
        },
        "corpus": corpus,
        "totals": totals,
        "all_groups": all_groups,
        "apps_counts": apps_counts,
        "bfs_2026": bfs_2026,
        "new_app_share": new_app_share,
        "cohort": cohort_all,
        "cohort_2026": cohort_2026,
        "writing": writing,
        "copies": copies_summary,
        "country_hops_count": len(hop_groups),
        "removed": removed,
        "captured": captured,
        "one_star_totals": one_star_totals,
        "one_star_together": one_star_together,
        "said": said_summary,
        "trio": trio_summary,
        "example_app": example_app_summary,
        "checks": {
            **null_checks,
            "strict": strict_check,
        },
        "unreviewed_confession_candidates": len(new_candidates),
    }
    (args.out_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    elapsed = time.time() - t_start
    print(f"\nDone in {elapsed:.1f}s -> wrote outputs to {args.out_dir}")
    print(
        f"HEADLINE: {totals['stores']} stores ({totals['core_stores']} core in {totals['rings']} rings + "
        f"{totals['synced_stores']} synced) | {totals['reviews']:,} reviews ({100 * totals['five_star'] / totals['reviews']:.1f}% 5★) | "
        f"{totals['apps']} apps | {totals['developers']} developers | {totals['since_crackdown']:,} after {CRACKDOWN}"
    )
    print(
        f"BFS 2026: {bfs_2026['leaning']}/{bfs_2026['total_10p']} ({100 * bfs_2026['leaning'] / bfs_2026['total_10p']:.1f}%) at 30%+ | "
        f"All BFS: {apps_counts['leaning_bfs']}/{apps_counts['bfs_total']} at 30%+ ({apps_counts['majority_bfs']} at 50%+)"
    )
    print(
        f"NEW 2026: {cohort_all[-1]['leaning']}/{cohort_all[-1]['apps']} ({100 * cohort_all[-1]['leaning'] / cohort_all[-1]['apps']:.1f}%) at 30%+ | "
        f"Oct-Nov share: {new_app_share['ring']:,}/{new_app_share['total']:,} ({100 * new_app_share['ring'] / new_app_share['total']:.1f}%)"
    )
    print(
        f"EVIDENCE: {copies_summary['ring']['identical']} identical pairs ({copies_summary['ring']['shared']} shared) | "
        f"{len(hop_groups)} country-hopping store names | {said_summary['ring_stores']} ring stores confessed ({said_summary['ring_reviews']} reviews) | "
        f"1★ audit: {one_star_totals['confessions'] + one_star_totals['raid_or_dispute']}/{one_star_totals['total']} extortion/raids"
    )
    cp, cw, sa_ = captured["published_set"], captured["with_removed"], captured["same_apps"]
    print(
        f"STILL UP: of {cp['reviews']:,} reviews captured from these stores, {cp['seen_up']:,} seen up since {RECHECKED_SINCE[:10]}, "
        f"{cp['seen_removed']:,} removed, {cp['app_removed']:,} on apps taken off the store, {cp['not_requested_again']:,} not requested again | "
        f"counting removed reviews too: {cw['stores']} stores, {cw['reviews']:,} reviews, {cw['seen_removed']:,} removed, {cw['app_removed']:,} on removed apps | "
        f"same listed apps, all re-read ({sa_['apps']} apps): "
        f"{sa_['ring_removed']}/{sa_['ring_reviews']} of theirs gone vs {sa_['other_removed']}/{sa_['other_reviews']} of others"
    )
    if "shuffled" in null_checks:
        sh = null_checks["shuffled"]
        sf = null_checks["shuffled_follow"]
        print(
            f"NULL TESTS: global={sh['mean']:.3f} mean (max {sh['max']}, {sh['runs_with_none']}/{sh['runs']} zero) vs {null_checks['pairs']:,} real | "
            f"same-category={null_checks['shuffled_same_kind']['mean']:.2f} (max {null_checks['shuffled_same_kind']['max']}) | "
            f"Rule-2 followers={sf['mean']:.2f} (max {sf['max']}, {sf['runs_with_none']}/{sf['runs']} zero) vs {totals['synced_stores']} real"
        )


if __name__ == "__main__":
    main()

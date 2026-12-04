#!/usr/bin/env python3
"""Reproduce every number and table in the Shopify App Store fake-reviews investigation.

Reads the per-year zipped CSV snapshot in ``data/`` directly into DuckDB (no external
database or network access required) and writes deterministic CSV/JSON outputs to ``results/``.

Usage:
    python scripts/analyze.py                  # full run (~5.5 min including 400 null shuffles)
    python scripts/analyze.py --skip-shuffles  # fast run (~10 s; skips permutation tests)
    python scripts/analyze.py --out-dir /tmp/r # write outputs to an alternate directory

Tier 1 — High-confidence multi-developer review networks (two facts per review: store & developer;
ratings, text, install age, dates, and removals are never used to pick anyone):
  - Period:      public (non-deleted) reviews dated on or after 2025-01-01.
  - Store:       ``store_name @ country`` (excluding generic default names like "My Store").
  - Developer:   ``developer_handle`` (falling back to ``developer_name``). Multiple apps by the
                 same developer count once per store, so single-developer cross-sell never links
                 two stores.
  - Rule 1:      link two stores when they reviewed >= 3 of the same developers and the exact
                 configuration-model probability of that overlap by chance (given each store's
                 review count and each developer's size) is < 10^-7.5 (~1 in 30 million). Keep
                 connected groups of >= 5 stores.
  - Rule 2:      add any store outside the groups whose overlap with a group's target developers
                 (developers reviewed by >= 4 core stores of that group) spans >= 2 developers
                 with configuration-model probability < 10^-6 (1 in 1 million).

Tier 2 — Lower-confidence watchlists (reported in separate CSVs, never added to Tier 1 counts):
  - Tier 2A (watchlist_single_dev.csv): single-developer multi-app funnel inversion
    (ratio of stores reviewing 3+ small apps of one developer to stores reviewing 1).
  - Tier 2B (watchlist_surges.csv): single-app weekly review surges (>= 7x baseline, >= 95% 5★,
    with short install age or non-US single-country concentration).
"""

from __future__ import annotations

import argparse
import collections
import csv
import datetime
import itertools
import json
import math
import re
import shutil
import tempfile
import time
import zipfile
from pathlib import Path

import duckdb
import networkx as nx

# ---- Tier 1 detection parameters ---------------------------------------------------------------
MIN_SHARED_DEVS = 3
CORE_SURPRISE_MIN = 7.5        # -log10(p) >= 7.5  (< 1 in 30 million)
GROUP_MIN = 5
GROUP_MERGE_OVERLAP = 0.50     # merge two Rule-1 groups if >= 50% of the smaller group's core devs are in the larger
FOLLOW_MIN_DEVS = 2
FOLLOW_SURPRISE_MIN = 6.0      # -log10(p) >= 6.0  (< 1 in 1 million)
TARGET_CORE_HITS = 4           # core stores in a group reviewing a developer for it to be a target
MAX_DEV_DEG = 2000             # mega-developers skipped in pair join for speed (still counted in k_s & M)

# Used for §7.6 full-app vs one-by-one recheck split and Tier-2A single-dev funnel watchlist.
SMALL_APP = 300
SINCE = "2025-01-01"
CRACKDOWN = "2026-07-06"

# Permutation null tests (400 total: 100 per stratification model).
SHUFFLES_GLOBAL = 100
SHUFFLES_SAME_CATEGORY = 100
SHUFFLES_SAME_COUNTRY = 100
SHUFFLES_SAME_COUNTRY_CAT = 100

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
HOP_EXAMPLES = ["minimap.co", "Ostrich Shoes", "ZEHVARA", "The Sunnah Store"]
# The crawler requested the caught stores' reviews again after this timestamp.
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
RAID_APPS = {"chatifai", "ai-autocomplete"}
DISPUTE_APPS = {"decionis-checkout-gate", "glmall-sales-channel"}
TOKEN_RE = re.compile(r"\[(PHONE-\d+):\s*([^\]]+)\]")
RAW_PHONE_RE = re.compile(r"\+?\d[\d \-]{8,15}\d")

# Transparent plain-English notes for Tier-1 groups (never used to drop or alter any group).
GROUP_NOTES = [
    ({"nerd-labs8", "dropsure-inc", "netprism-inc"}, "Main review-for-hire marketplace: hundreds of developers, mostly 1-6 day installs, includes the stores that complained they were not paid."),
    ({"crazy-load", "innovation-works", "ph-group-limited"}, "Stealth US-store farm targeting 5 Hong Kong-linked developer accounts; waits 1-6 months before posting 100% 5-star reviews."),
    ({"ecombe", "layout-hub", "omnise"}, "Caution: 3 separate developer accounts belonging to one Hanoi page-builder company; kept by the unmodified rule and flagged here for transparency."),
    ({"seolab-apps", "orderediting", "loyal-subscriptions"}, "Cluster across 5 US-listed developer accounts whose reviews repeatedly praise the same support reps minutes after install."),
    ({"nextvence", "axilweb-limited", "twigapps"}, "Cluster across 3 Bangladesh-based developer accounts launching overlapping utility apps in 2026."),
    ({"bify", "bony-ecommerce", "mirava"}, "Small US-focused group posting 100% 5-star reviews within days of install across dozens of developers."),
    ({"recte", "algocommerce", "denser"}, "Small group posting 5-star reviews within days of install across ~18 developers."),
]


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

    tmp_dir = Path(tempfile.mkdtemp(prefix="sfr_load_"))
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


def groups_of(edge_list: list[tuple[str, str, float]], minimum: int = GROUP_MIN):
    g = nx.Graph()
    g.add_weighted_edges_from(edge_list)
    comps = [c for c in nx.connected_components(g) if len(c) >= minimum]
    return g, sorted(comps, key=lambda c: (-len(c), sorted(c)[0]))


def setup_base_views(con: duckdb.DuckDBPyConnection, since: str = SINCE, include_removed: bool = False) -> None:
    """Build working tables: `rs`, `live`, `period`, `app_dev`, `sa` (store-app) and `sd` (store-developer)."""
    # Canonical developer key: unify apps sharing the same developer_handle OR the same developer_name
    # (so removed apps missing a handle, or companies with multiple handles under one name, count once).
    dev_graph = nx.Graph()
    app_rows = con.execute("SELECT handle, developer_handle, developer_name FROM apps").fetchall()
    app_keys: dict[str, str] = {}
    for handle, dh, dn in app_rows:
        h_key = f"h:{dh.strip().lower()}" if dh and dh.strip() else None
        n_key = f"n:{dn.strip().lower()}" if dn and dn.strip() else None
        if h_key and n_key:
            dev_graph.add_edge(h_key, n_key)
        elif h_key:
            dev_graph.add_node(h_key)
        elif n_key:
            dev_graph.add_node(n_key)
    node_to_canon: dict[str, str] = {}
    for comp in nx.connected_components(dev_graph):
        handles = sorted(x[2:] for x in comp if x.startswith("h:"))
        names = sorted(x[2:] for x in comp if x.startswith("n:"))
        canon = handles[0] if handles else f"name:{names[0]}"
        for node in comp:
            node_to_canon[node] = canon
    for handle, dh, dn in app_rows:
        h_key = f"h:{dh.strip().lower()}" if dh and dh.strip() else None
        n_key = f"n:{dn.strip().lower()}" if dn and dn.strip() else None
        app_keys[handle] = node_to_canon.get(h_key or n_key, f"?{handle}")
    con.execute("CREATE OR REPLACE TEMP TABLE app_dev (app_handle VARCHAR, dev_key VARCHAR)")
    con.executemany("INSERT INTO app_dev VALUES (?, ?)", sorted(app_keys.items()))

    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE rs AS
        SELECT r.*,
               r.store_name || ' @ ' || COALESCE(r.country, '?') AS store,
               (
                   r.store_name IS NULL
                   OR trim(r.store_name) = ''
                   OR regexp_matches(lower(trim(r.store_name)), '{DEFAULT_NAMES}')
               ) AS default_name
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
    con.execute("""
        CREATE OR REPLACE TEMP TABLE sd AS
        SELECT p.store,
               COALESCE(ad.dev_key, '?' || p.app_handle) AS dev_key,
               first(COALESCE(p.country, '?') ORDER BY p.reviewed_on, p.app_handle) AS country,
               first(COALESCE(json_extract_string(a.categories, '$[0].slug'), 'none') ORDER BY p.reviewed_on, p.app_handle) AS cat1,
               min(p.reviewed_on) AS d
        FROM period p
        LEFT JOIN app_dev ad ON ad.app_handle = p.app_handle
        LEFT JOIN apps a ON a.handle = p.app_handle
        WHERE NOT p.default_name
        GROUP BY 1, 2
    """)
    con.execute("CREATE OR REPLACE TEMP TABLE store_sizes AS SELECT store, count(*) AS n FROM sa GROUP BY 1")
    con.execute("CREATE OR REPLACE TEMP TABLE app_sizes AS SELECT app_handle, count(*) AS n FROM live GROUP BY 1")
    con.execute("CREATE OR REPLACE TEMP TABLE gone_apps AS SELECT handle AS app_handle FROM apps WHERE listing_status IS DISTINCT FROM 200")


# ---- BiCM Core & Follow scoring ----------------------------------------------------------------

def compute_bicm_core(
    con: duckdb.DuckDBPyConnection,
    table: str = "sd",
    *,
    min_shared_devs: int = MIN_SHARED_DEVS,
    surprise_min: float = CORE_SURPRISE_MIN,
    max_dev_deg: int = MAX_DEV_DEG,
) -> tuple[list[tuple[str, str, float, int, int]], int, dict[str, int], dict[str, int]]:
    """Compute all store pairs sharing >= min_shared_devs developers with BiCM surprise >= surprise_min.

    Returns (edges, M, store_k, dev_n) where each edge is (s1, s2, surprise_log10, best_r, shared_devs).
    """
    M = con.execute(f"SELECT count(*) FROM {table}").fetchall()[0][0]
    if M <= 1:
        return [], M, {}, {}
    store_k = dict(con.execute(f"SELECT store, count(*) FROM {table} GROUP BY 1").fetchall())
    dev_n = dict(con.execute(f"SELECT dev_key, count(*) FROM {table} GROUP BY 1").fetchall())

    rows = con.execute(f"""
        WITH sub AS (
            SELECT t.store, t.dev_key
            FROM {table} t
            JOIN (SELECT store FROM {table} GROUP BY 1 HAVING count(*) >= {min_shared_devs}) st USING (store)
            JOIN (SELECT dev_key FROM {table} GROUP BY 1 HAVING count(*) BETWEEN 2 AND {max_dev_deg}) dv USING (dev_key)
        )
        SELECT a.store, b.store, list(a.dev_key)
        FROM sub a
        JOIN sub b ON a.dev_key = b.dev_key AND a.store < b.store
        GROUP BY 1, 2
        HAVING count(*) >= {min_shared_devs}
    """).fetchall()

    lg = math.lgamma
    lnM = math.log(M)
    ln10 = math.log(10.0)
    edges: list[tuple[str, str, float, int, int]] = []
    for s1, s2, devs in rows:
        k1, k2 = store_k[s1], store_k[s2]
        ns = sorted(dev_n[d] for d in devs)
        m = len(ns)
        if m < min_shared_devs or k1 < min_shared_devs or k2 < min_shared_devs:
            continue
        best_s = -1e9
        best_r = 0
        cum = 0.0
        for r in range(1, m + 1):
            nd = ns[r - 1]
            if nd <= 1:
                break
            cum += math.log(nd - 1) - lnM
            if r >= min_shared_devs:
                log_comb = (
                    (lg(k1 + 1) - lg(k1 - r + 1))
                    + (lg(k2 + 1) - lg(k2 - r + 1))
                    - lg(r + 1)
                )
                surp = -(log_comb + cum) / ln10
                if surp > best_s:
                    best_s = surp
                    best_r = r
        if best_s >= surprise_min:
            edges.append((s1, s2, best_s, best_r, m))

    edges.sort(key=lambda e: (-round(e[2], 6), -e[4], e[0], e[1]))
    return edges, M, store_k, dev_n


def build_cluster_targets(
    con: duckdb.DuckDBPyConnection,
    networks: list[set[str]],
    dev_n: dict[str, int],
    *,
    table: str = "sd",
    min_core_hits: int = TARGET_CORE_HITS,
    max_dev_deg: int = MAX_DEV_DEG,
) -> dict[int, dict[str, tuple[int, int, int]]]:
    """For each core network, return {dev_key: (global_nd, cum_n_le_nd, core_hits)} for developers
    reviewed by >= min_core_hits core stores in that network."""
    if not networks:
        return {}
    con.execute("CREATE OR REPLACE TEMP TABLE _ct_map (cid INT, store VARCHAR)")
    con.executemany("INSERT INTO _ct_map VALUES (?, ?)", [(i, s) for i, c in enumerate(networks) for s in c])
    rows = con.execute(f"""
        SELECT m.cid, t.dev_key, count(DISTINCT t.store) AS core_hits
        FROM {table} t
        JOIN _ct_map m ON m.store = t.store
        GROUP BY 1, 2
        HAVING count(DISTINCT t.store) >= {min_core_hits}
    """).fetchall()

    by_cid: dict[int, list[tuple[int, str, int]]] = collections.defaultdict(list)
    for cid, dk, hits in rows:
        nd = dev_n.get(dk, 0)
        if 2 <= nd <= max_dev_deg:
            by_cid[cid].append((nd, dk, hits))

    target_lookup: dict[int, dict[str, tuple[int, int, int]]] = {}
    for cid, lst in by_cid.items():
        by_nd: dict[int, list[tuple[str, int]]] = collections.defaultdict(list)
        for nd, dk, hits in lst:
            by_nd[nd].append((dk, hits))
        cum_n = 0
        lu: dict[str, tuple[int, int, int]] = {}
        for nd in sorted(by_nd):
            cum_n += nd * len(by_nd[nd])
            for dk, hits in by_nd[nd]:
                lu[dk] = (nd, cum_n, hits)
        target_lookup[cid] = lu
    return target_lookup


def score_bicm_follow(
    con: duckdb.DuckDBPyConnection,
    table: str,
    core_set: set[str],
    target_lookup: dict[int, dict[str, tuple[int, int, int]]],
    M: int,
    store_k: dict[str, int],
    *,
    min_shared_devs: int = FOLLOW_MIN_DEVS,
    surprise_min: float = FOLLOW_SURPRISE_MIN,
) -> list[tuple[str, int, float, int]]:
    """Return sorted list of (store, network_id, surprise_log10, best_r) for non-core stores
    clearing the Rule-2 BiCM store->cluster surprise threshold."""
    t_rows = [(cid, dk) for cid, lu in target_lookup.items() for dk in lu]
    if not t_rows or not core_set:
        return []
    con.execute("CREATE OR REPLACE TEMP TABLE _ft_devs (cid INT, dev_key VARCHAR)")
    con.executemany("INSERT INTO _ft_devs VALUES (?, ?)", t_rows)
    con.execute("CREATE OR REPLACE TEMP TABLE _ft_core (store VARCHAR)")
    con.executemany("INSERT INTO _ft_core VALUES (?)", [(s,) for s in sorted(core_set)])

    cand = con.execute(f"""
        SELECT t.store, td.cid, list(t.dev_key) AS hit_devs
        FROM {table} t
        JOIN _ft_devs td ON td.dev_key = t.dev_key
        WHERE t.store NOT IN (SELECT store FROM _ft_core)
        GROUP BY 1, 2
        HAVING count(*) >= {min_shared_devs}
    """).fetchall()

    lg = math.lgamma
    lnM = math.log(M)
    ln10 = math.log(10.0)
    best: dict[str, tuple[int, float, int]] = {}
    for store, cid, hit_devs in cand:
        k = store_k[store]
        if k < min_shared_devs:
            continue
        lu = target_lookup[cid]
        hits_sorted = sorted((lu[d][0], lu[d][1]) for d in hit_devs)
        best_s = -1e9
        best_r = 0
        for r, (nd, cum_n) in enumerate(hits_sorted, 1):
            if r < min_shared_devs or cum_n <= 0 or cum_n >= M:
                continue
            log_comb = lg(k + 1) - lg(r + 1) - lg(k - r + 1)
            surp = -(log_comb + r * (math.log(cum_n) - lnM)) / ln10
            if surp > best_s:
                best_s = surp
                best_r = r
        if best_s >= surprise_min:
            prev = best.get(store)
            if prev is None or (round(best_s, 6), best_r, -cid) > (round(prev[1], 6), prev[2], -prev[0]):
                best[store] = (cid, best_s, best_r)

    return sorted(
        [(s, cid, sc, r) for s, (cid, sc, r) in best.items()],
        key=lambda x: (x[1], -round(x[2], 6), x[0]),
    )


def merge_overlapping_groups(
    con: duckdb.DuckDBPyConnection,
    raw_groups: list[set[str]],
    *,
    table: str = "sd",
    min_overlap: float = GROUP_MERGE_OVERLAP,
    max_dev_deg: int = MAX_DEV_DEG,
) -> list[set[str]]:
    """Merge two Rule-1 groups when >= min_overlap of the smaller group's core developers
    (developers reviewed by >= 2 stores in that group) are also core developers of the other group."""
    if len(raw_groups) <= 1 or min_overlap is None:
        return raw_groups

    con.execute("CREATE OR REPLACE TEMP TABLE _mg_map (gid INT, store VARCHAR)")
    con.executemany("INSERT INTO _mg_map VALUES (?, ?)", [(i, s) for i, c in enumerate(raw_groups) for s in sorted(c)])
    rows = con.execute(f"""
        WITH ok_devs AS (SELECT dev_key FROM {table} GROUP BY 1 HAVING count(*) BETWEEN 2 AND {max_dev_deg})
        SELECT m.gid, t.dev_key
        FROM {table} t
        JOIN _mg_map m ON m.store = t.store
        JOIN ok_devs USING (dev_key)
        GROUP BY 1, 2
        HAVING count(DISTINCT t.store) >= 2
    """).fetchall()

    core_devs: dict[int, set[str]] = collections.defaultdict(set)
    for gid, dk in rows:
        core_devs[gid].add(dk)

    mg = nx.Graph()
    mg.add_nodes_from(range(len(raw_groups)))
    for i in range(len(raw_groups)):
        di = core_devs[i]
        if not di:
            continue
        for j in range(i + 1, len(raw_groups)):
            dj = core_devs[j]
            if not dj:
                continue
            ov = len(di & dj) / min(len(di), len(dj))
            if ov >= min_overlap:
                mg.add_edge(i, j)

    merged = [set().union(*(raw_groups[idx] for idx in comp)) for comp in nx.connected_components(mg)]
    return sorted(merged, key=lambda c: (-len(c), sorted(c)[0]))


def detect_networks(
    con: duckdb.DuckDBPyConnection,
    *,
    min_shared_devs: int = MIN_SHARED_DEVS,
    core_surprise_min: float = CORE_SURPRISE_MIN,
    group_min: int = GROUP_MIN,
    group_merge_overlap: float | None = GROUP_MERGE_OVERLAP,
    follow_min_devs: int | None = FOLLOW_MIN_DEVS,
    follow_surprise_min: float | None = FOLLOW_SURPRISE_MIN,
    target_core_hits: int = TARGET_CORE_HITS,
    since: str = SINCE,
    include_removed: bool = False,
    keep_as: str | None = None,
) -> dict:
    """Run Tier 1 Rule 1 (+ group target-overlap merge + optional Rule 2) under arbitrary parameter choices."""
    custom_views = since != SINCE or include_removed
    if custom_views:
        setup_base_views(con, since=since, include_removed=include_removed)

    edges, M, store_k, dev_n = compute_bicm_core(
        con, "sd", min_shared_devs=min_shared_devs, surprise_min=core_surprise_min
    )
    _, raw_networks = groups_of([(s1, s2, sc) for s1, s2, sc, _, _ in edges], minimum=group_min)
    networks = merge_overlapping_groups(con, raw_networks, table="sd", min_overlap=group_merge_overlap)
    core_set = set().union(*networks) if networks else set()

    target_lookup = build_cluster_targets(con, networks, dev_n, table="sd", min_core_hits=target_core_hits)
    followers: list[tuple[str, int, float, int]] = []
    if follow_min_devs is not None and follow_surprise_min is not None and networks:
        followers = score_bicm_follow(
            con, "sd", core_set, target_lookup, M, store_k,
            min_shared_devs=follow_min_devs, surprise_min=follow_surprise_min,
        )

    con.execute("CREATE OR REPLACE TEMP TABLE _mem (network INT, synced_network INT, store VARCHAR, is_core BOOLEAN, follow_surprise DOUBLE, follow_devs INT)")
    if networks:
        con.executemany(
            "INSERT INTO _mem VALUES (?, NULL, ?, true, NULL, NULL)",
            [(i, s) for i, c in enumerate(networks) for s in sorted(c)],
        )
    if followers:
        con.executemany(
            "INSERT INTO _mem VALUES (-1, ?, ?, false, ?, ?)",
            [(cid, s, round(sc, 3), r) for s, cid, sc, r in followers],
        )

    stats = query_one(con, f"""
        WITH rv AS (
            SELECT m.network, m.is_core, l.*, a.launched_on, a.built_for_shopify
            FROM period l
            JOIN _mem m USING (store)
            JOIN apps a ON a.handle = l.app_handle
        ),
        ar AS (
            SELECT l.app_handle, count(*) AS total,
                   (SELECT count(*) FROM rv WHERE rv.app_handle = l.app_handle) AS net
            FROM live l
            GROUP BY 1
        )
        SELECT
            (SELECT count(*) FROM _mem WHERE is_core) AS core_stores,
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
                AND ar.net >= 5 AND ar.net >= 0.3 * ar.total) AS bfs_2026_leaning,
            (SELECT count(*) FROM ar JOIN apps a ON a.handle = ar.app_handle
              WHERE ar.total >= 10 AND a.launched_on >= '2026-01-01'
                AND ar.net >= 0.3 * ar.total) AS new_2026_leaning
    """)
    stats["core_networks"] = len(networks)
    stats["edges"] = len(edges)

    if keep_as:
        con.execute(f"CREATE OR REPLACE TEMP TABLE {keep_as} AS SELECT * FROM _mem")
    if custom_views:
        setup_base_views(con, since=SINCE)

    return {
        "edges": edges,
        "raw_networks": raw_networks,
        "networks": networks,
        "followers": followers,
        "target_lookup": target_lookup,
        "M": M,
        "store_k": store_k,
        "dev_n": dev_n,
        "stats": stats,
    }


# ---- 4-model permutation null tests (global, category, country, country+category) --------------

def run_null_simulations(
    con: duckdb.DuckDBPyConnection,
    *,
    real_edges: list[tuple[str, str, float, int, int]],
    real_networks: list[set[str]],
    real_core_set: set[str],
    real_target_lookup: dict[int, dict[str, tuple[int, int, int]]],
) -> dict:
    """Run deterministic degree-preserving permutation tests across 4 null stratifications."""

    def overlap_ladder(table: str, edges_scored: list[tuple[str, str, float, int, int]]) -> dict:
        one_d, two_d, three_d, most_d = con.execute(f"""
            WITH sub AS (
                SELECT t.store, t.dev_key
                FROM {table} t
                JOIN (SELECT dev_key FROM {table} GROUP BY 1 HAVING count(*) BETWEEN 2 AND {MAX_DEV_DEG}) dv USING (dev_key)
            ),
            co AS (
                SELECT a.store AS s1, b.store AS s2, count(*) AS shared
                FROM sub a
                JOIN sub b ON a.dev_key = b.dev_key AND a.store < b.store
                GROUP BY 1, 2
            )
            SELECT count(*),
                   count(*) FILTER (WHERE shared >= 2),
                   count(*) FILTER (WHERE shared >= {MIN_SHARED_DEVS}),
                   COALESCE(max(shared), 0)
            FROM co
        """).fetchall()[0]
        _, comps = groups_of([(s1, s2, sc) for s1, s2, sc, _, _ in edges_scored], minimum=GROUP_MIN)
        return {
            "one": int(one_d),
            "two": int(two_d),
            "three_raw": int(three_d),
            "pairs": len(edges_scored),
            "raw_groups": len(comps),
            "groups": len(real_networks),
            "group_stores": sum(len(c) for c in comps),
            "most": int(most_d),
        }

    def run_mode(label: str, runs: int, part: str, join_cond: str, salt: int) -> tuple[dict, dict]:
        t0 = time.time()
        core_runs: list[dict] = []
        follow_hits: list[int] = []
        moved_fracs: list[float] = []

        for i in range(runs):
            con.execute(f"""
                CREATE OR REPLACE TEMP TABLE perm_sd AS
                WITH ra AS MATERIALIZED (
                    SELECT store, country, cat1, dev_key, hash(store, dev_key, {i + salt}, 'a') AS r FROM sd
                ),
                rb AS MATERIALIZED (
                    SELECT dev_key, country, cat1, hash(store, dev_key, {i + salt}, 'b') AS r FROM sd
                ),
                a AS (SELECT store, country, cat1, dev_key AS orig_dev, row_number() OVER ({part} ORDER BY r) AS k FROM ra),
                b AS (SELECT dev_key, country, cat1, row_number() OVER ({part} ORDER BY r) AS k FROM rb)
                SELECT a.store, b.dev_key, bool_or(a.orig_dev <> b.dev_key) AS moved
                FROM a JOIN b ON a.k = b.k {join_cond}
                GROUP BY 1, 2
            """)
            if i < 5:
                mv = con.execute("SELECT avg(CASE WHEN moved THEN 1.0 ELSE 0.0 END) FROM perm_sd").fetchall()[0][0]
                moved_fracs.append(float(mv or 0.0))

            sc_edges, M_s, sk_s, _ = compute_bicm_core(con, "perm_sd")
            _, comps = groups_of([(s1, s2, sc) for s1, s2, sc, _, _ in sc_edges], minimum=GROUP_MIN)
            max_shared = max((e[4] for e in sc_edges), default=0)
            core_runs.append({
                "pairs": len(sc_edges),
                "groups": len(comps),
                "group_stores": sum(len(c) for c in comps),
                "most": max_shared,
            })

            f_hits = score_bicm_follow(con, "perm_sd", real_core_set, real_target_lookup, M_s, sk_s)
            follow_hits.append(len(f_hits))

            if (i + 1) % 25 == 0 or (i + 1) == runs:
                print(f"  [{label} shuffles] {i + 1}/{runs} ({time.time() - t0:.1f}s)", flush=True)

        pairs_list = [r["pairs"] for r in core_runs]
        groups_list = [r["groups"] for r in core_runs]
        gstores_list = [r["group_stores"] for r in core_runs]
        p_dist = dict(sorted(collections.Counter(pairs_list).items()))
        f_dist = dict(sorted(collections.Counter(follow_hits).items()))

        core_summary = {
            "runs": runs,
            "pct_edges_moved": round(100.0 * sum(moved_fracs) / len(moved_fracs), 1) if moved_fracs else 0.0,
            "mean": round(sum(pairs_list) / runs, 4),
            "max": max(pairs_list),
            "runs_with_none": pairs_list.count(0),
            "runs_with_any": sum(1 for x in pairs_list if x > 0),
            "groups_runs_with_any": sum(1 for x in groups_list if x > 0),
            "groups_max": max(groups_list),
            "group_stores_mean": round(sum(gstores_list) / runs, 4),
            "group_stores_max": max(gstores_list),
            "most": max(r["most"] for r in core_runs),
            "pairs_distribution": {str(k): v for k, v in p_dist.items()},
        }
        follow_summary = {
            "runs": runs,
            "mean": round(sum(follow_hits) / runs, 3),
            "max": max(follow_hits),
            "runs_with_none": follow_hits.count(0),
            "hits_distribution": {str(k): v for k, v in f_dist.items()},
        }
        return core_summary, follow_summary

    real_ladder = overlap_ladder("sd", real_edges)
    g_core, g_fol = run_mode("global", SHUFFLES_GLOBAL, "", "", 0)
    cat_core, cat_fol = run_mode("same-category", SHUFFLES_SAME_CATEGORY, "PARTITION BY cat1", "AND a.cat1 = b.cat1", 10000)
    ctry_core, ctry_fol = run_mode("same-country", SHUFFLES_SAME_COUNTRY, "PARTITION BY country", "AND a.country = b.country", 20000)
    cc_core, cc_fol = run_mode(
        "same-country+category",
        SHUFFLES_SAME_COUNTRY_CAT,
        "PARTITION BY country, cat1",
        "AND a.country = b.country AND a.cat1 = b.cat1",
        30000,
    )

    return {
        "real": real_ladder,
        "pairs": len(real_edges),
        "shuffled": g_core,
        "shuffled_same_kind": cat_core,
        "shuffled_same_country": ctry_core,
        "shuffled_same_country_cat": cc_core,
        "shuffled_follow": g_fol,
        "shuffled_follow_same_kind": cat_fol,
        "shuffled_follow_same_country": ctry_fol,
        "shuffled_follow_same_country_cat": cc_fol,
    }


# ---- Sensitivity grid --------------------------------------------------------------------------

def run_sensitivity_grid(con: duckdb.DuckDBPyConnection) -> list[dict]:
    """Evaluate sensitivity across parameter variations to verify Tier 1 results are stable."""
    # Note: keep sensitivity baseline + no-merge comparison
    specs = [
        ("baseline", "Baseline (published: S>=7.5 core, 50% target-dev merge, S>=6.0 follow)", dict()),
        ("no_merge", "Without target-developer group merging", dict(group_merge_overlap=None)),
        ("core_only", "Rule 1 only (no Rule 2 synced stores)", dict(follow_min_devs=None, follow_surprise_min=None)),
        ("core_70", "Looser core odds: < 1 in 10 million (S>=7.0)", dict(core_surprise_min=7.0)),
        ("core_80", "Stricter core odds: < 1 in 100 million (S>=8.0)", dict(core_surprise_min=8.0)),
        ("core_90", "Strictest core odds: < 1 in 1 billion (S>=9.0)", dict(core_surprise_min=9.0)),
        ("devs_4", "Stricter overlap: >= 4 shared developers", dict(min_shared_devs=4)),
        ("strict_core_4_80", "Strictest core only: >= 4 devs & S>=8.0 (no Rule 2)", dict(min_shared_devs=4, core_surprise_min=8.0, follow_min_devs=None, follow_surprise_min=None)),
        ("follow_55", "Looser Rule 2: < 1 in 300k (S>=5.5)", dict(follow_surprise_min=5.5)),
        ("follow_65", "Stricter Rule 2: < 1 in 3 million (S>=6.5)", dict(follow_surprise_min=6.5)),
        ("follow_3devs", "Stricter Rule 2: >= 3 target developers", dict(follow_min_devs=3)),
        ("group_min_8", "Larger minimum group: >= 8 stores", dict(group_min=8)),
        ("since_2026", "2026 reviews only (since 2026-01-01)", dict(since="2026-01-01")),
        ("all_years", "All years (2012-2026)", dict(since="2012-01-01")),
        ("with_removed", "Also counting reviews that have since been removed", dict(include_removed=True)),
    ]
    results = []
    for key, label, kw in specs:
        res = detect_networks(con, **kw)
        st = res["stats"]
        results.append({
            "scenario": key,
            "description": label,
            "min_shared_devs": kw.get("min_shared_devs", MIN_SHARED_DEVS),
            "core_surprise_min": kw.get("core_surprise_min", CORE_SURPRISE_MIN),
            "group_min": kw.get("group_min", GROUP_MIN),
            "follow_min_devs": kw["follow_min_devs"] if "follow_min_devs" in kw else FOLLOW_MIN_DEVS,
            "follow_surprise_min": kw["follow_surprise_min"] if "follow_surprise_min" in kw else FOLLOW_SURPRISE_MIN,
            "since": kw.get("since", SINCE),
            "counts_removed_reviews": bool(kw.get("include_removed", False)),
            "edges": st["edges"],
            "core_networks": st["core_networks"],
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


# ---- Tier 2 lower-confidence watchlists --------------------------------------------------------

def compute_watchlist_single_dev(con: duckdb.DuckDBPyConnection) -> list[dict]:
    """Tier 2A: single-developer multi-app funnel inversion (lower confidence)."""
    rows = query_rows(con, f"""
        WITH dev_small AS (
            SELECT COALESCE(ad.dev_key, '?' || p.app_handle) AS dev_key,
                   first(COALESCE(a.developer_name, '?' || p.app_handle) ORDER BY p.app_handle) AS developer_name,
                   first(COALESCE(a.developer_handle, '') ORDER BY (a.developer_handle IS NULL), p.app_handle) AS developer_handle,
                   first(COALESCE(a.developer_country, '') ORDER BY (a.developer_country IS NULL), p.app_handle) AS developer_country,
                   p.store,
                   count(DISTINCT p.app_handle) AS k_apps,
                   avg(CASE WHEN p.rating = 5 THEN 1.0 ELSE 0.0 END) AS p5,
                   avg(CASE WHEN p.usage_hours <= 168 THEN 1.0 ELSE 0.0 END) FILTER (WHERE p.usage_hours IS NOT NULL) AS le7d,
                   max(CASE WHEN p.store IN (SELECT store FROM mem) THEN 1 ELSE 0 END) AS in_tier1
            FROM period p
            JOIN app_sizes s USING (app_handle)
            LEFT JOIN app_dev ad ON ad.app_handle = p.app_handle
            JOIN apps a ON a.handle = p.app_handle
            WHERE NOT p.default_name AND s.n <= {SMALL_APP}
            GROUP BY 1, 5
        ),
        dev_agg AS (
            SELECT dev_key,
                   first(developer_name ORDER BY store) AS developer_name,
                   first(developer_handle ORDER BY store) AS developer_handle,
                   first(developer_country ORDER BY store) AS developer_country,
                   count(*) FILTER (WHERE k_apps = 1) AS stores_1app,
                   count(*) FILTER (WHERE k_apps = 2) AS stores_2apps,
                   count(*) FILTER (WHERE k_apps >= 3) AS stores_3p_apps,
                   round(count(*) FILTER (WHERE k_apps >= 3) * 1.0 / greatest(count(*) FILTER (WHERE k_apps = 1), 1), 3) AS ratio_3p_to_1,
                   round(100.0 * avg(p5) FILTER (WHERE k_apps = 1), 1) AS pct_5star_1app,
                   round(100.0 * avg(p5) FILTER (WHERE k_apps >= 3), 1) AS pct_5star_3p,
                   round(100.0 * avg(le7d) FILTER (WHERE k_apps >= 3), 1) AS pct_le7d_3p,
                   count(*) FILTER (WHERE k_apps >= 3 AND in_tier1 = 1) AS tier1_overlap_stores,
                   string_agg(store, ' | ' ORDER BY k_apps DESC, store ASC) FILTER (WHERE k_apps >= 3) AS all_s3
            FROM dev_small
            GROUP BY 1
            HAVING count(*) FILTER (WHERE k_apps >= 3) >= 8
               AND count(*) FILTER (WHERE k_apps >= 3) * 1.0 / greatest(count(*) FILTER (WHERE k_apps = 1), 1) >= 0.15
        ),
        dev_apps AS (
            SELECT COALESCE(ad.dev_key, '?' || a.handle) AS dev_key,
                   count(DISTINCT a.handle) FILTER (WHERE a.handle IN (SELECT app_handle FROM app_sizes WHERE n <= {SMALL_APP})) AS small_apps_reviewed,
                   count(DISTINCT a.handle) FILTER (WHERE a.built_for_shopify AND a.listing_status = 200) AS bfs_apps
            FROM apps a
            LEFT JOIN app_dev ad ON ad.app_handle = a.handle
            GROUP BY 1
        )
        SELECT d.developer_name, d.developer_handle, d.developer_country,
               COALESCE(da.small_apps_reviewed, 0) AS small_apps_reviewed,
               COALESCE(da.bfs_apps, 0) AS bfs_apps,
               d.stores_1app, d.stores_2apps, d.stores_3p_apps,
               d.ratio_3p_to_1, d.pct_5star_1app, d.pct_5star_3p, d.pct_le7d_3p,
               d.tier1_overlap_stores, d.all_s3
        FROM dev_agg d
        LEFT JOIN dev_apps da USING (dev_key)
        ORDER BY d.ratio_3p_to_1 DESC, d.stores_3p_apps DESC, d.developer_name ASC
    """)
    for r in rows:
        parts = (r.pop("all_s3") or "").split(" | ")
        r["sample_stores"] = " | ".join(parts[:5])
    return rows


def compute_watchlist_surges(con: duckdb.DuckDBPyConnection) -> list[dict]:
    """Tier 2B: single-app weekly review surges not already explained by Tier 1 (lower confidence)."""
    rows = query_rows(con, """
        WITH rev25 AS (
            SELECT p.id, p.app_handle, p.reviewed_on, p.rating, p.usage_hours,
                   COALESCE(p.country, '?') AS country, p.store, p.body,
                   date_trunc('week', p.reviewed_on) AS wk
            FROM period p
        ),
        app_wk AS (
            SELECT app_handle, wk, count(*) AS wk_n,
                   round(100.0 * avg(CASE WHEN rating = 5 THEN 1.0 ELSE 0.0 END), 1) AS pct_5star_peak,
                   round(100.0 * count(*) FILTER (WHERE usage_hours <= 168) / NULLIF(count(*) FILTER (WHERE usage_hours IS NOT NULL), 0), 1) AS pct_le7d_peak,
                   round(100.0 * count(*) FILTER (WHERE usage_hours <= 0.5) / NULLIF(count(*) FILTER (WHERE usage_hours IS NOT NULL), 0), 1) AS pct_le30m_peak,
                   round(100.0 * count(*) FILTER (WHERE length(trim(COALESCE(body, ''))) = 0) / count(*), 1) AS pct_empty_body
            FROM rev25
            GROUP BY 1, 2
        ),
        app_stats AS (
            SELECT app_handle, sum(wk_n) AS reviews_2025_plus, count(*) AS active_wks, max(wk_n) AS peak_week_reviews
            FROM app_wk
            GROUP BY 1
            HAVING max(wk_n) >= 12 AND sum(wk_n) <= 2000
        ),
        peak_wk AS (
            SELECT DISTINCT ON (w.app_handle)
                   w.app_handle, w.wk AS peak_week, w.wk_n, w.pct_5star_peak,
                   w.pct_le7d_peak, w.pct_le30m_peak, w.pct_empty_body
            FROM app_wk w
            JOIN app_stats s ON s.app_handle = w.app_handle AND w.wk_n = s.peak_week_reviews
            ORDER BY w.app_handle, w.wk DESC
        ),
        peak_ctry AS (
            SELECT DISTINCT ON (r.app_handle)
                   r.app_handle, r.country AS top_country, count(*) AS c_n
            FROM rev25 r
            JOIN peak_wk p ON p.app_handle = r.app_handle AND r.wk = p.peak_week
            GROUP BY 1, 2
            ORDER BY r.app_handle, count(*) DESC, r.country ASC
        ),
        life_apps AS (
            SELECT store, count(DISTINCT app_handle) AS la
            FROM live WHERE NOT default_name GROUP BY 1
        ),
        peak_extra AS (
            SELECT r.app_handle,
                   round(100.0 * count(*) FILTER (WHERE COALESCE(la.la, 1) = 1) / count(*), 1) AS pct_one_app_stores,
                   count(*) FILTER (WHERE r.store IN (SELECT store FROM mem)) AS tier1_in_wk
            FROM rev25 r
            JOIN peak_wk p ON p.app_handle = r.app_handle AND r.wk = p.peak_week
            LEFT JOIN life_apps la ON la.store = r.store
            GROUP BY 1
        )
        SELECT s.app_handle,
               a.name AS app_name,
               'https://apps.shopify.com/' || s.app_handle || '/reviews' AS app_url,
               a.developer_name,
               a.built_for_shopify,
               a.launched_on,
               s.reviews_2025_plus,
               strftime(p.peak_week, '%Y-%m-%d') AS peak_week,
               s.peak_week_reviews,
               round(s.peak_week_reviews * 1.0 / greatest((s.reviews_2025_plus - s.peak_week_reviews) * 1.0 / greatest(s.active_wks - 1, 1), 0.5), 1) AS burst_ratio,
               p.pct_5star_peak,
               COALESCE(p.pct_le7d_peak, 0.0) AS pct_le7d_peak,
               COALESCE(p.pct_le30m_peak, 0.0) AS pct_le30m_peak,
               e.pct_one_app_stores,
               pc.top_country,
               round(100.0 * pc.c_n / s.peak_week_reviews, 1) AS top_country_pct,
               p.pct_empty_body
        FROM app_stats s
        JOIN peak_wk p USING (app_handle)
        JOIN peak_ctry pc USING (app_handle)
        JOIN peak_extra e USING (app_handle)
        JOIN apps a ON a.handle = s.app_handle
        WHERE a.listing_status = 200
          AND e.tier1_in_wk <= 3
          AND p.pct_5star_peak >= 95.0
          AND s.peak_week_reviews * 1.0 / greatest((s.reviews_2025_plus - s.peak_week_reviews) * 1.0 / greatest(s.active_wks - 1, 1), 0.5) >= 7.0
          AND (
              COALESCE(p.pct_le7d_peak, 0.0) >= 60.0
              OR COALESCE(p.pct_le30m_peak, 0.0) >= 20.0
              OR (100.0 * pc.c_n / s.peak_week_reviews >= 70.0 AND pc.top_country <> 'United States')
          )
        ORDER BY burst_ratio DESC, s.peak_week_reviews DESC, s.app_handle ASC
    """)

    # Count exact identical-text pairs (>= 50 chars) inside each surge's peak week
    norm = lambda t: re.sub(r"\W+", " ", t).strip().lower()
    for r in rows:
        bodies = con.execute("""
            SELECT store, body FROM period
            WHERE app_handle = ? AND date_trunc('week', reviewed_on) = CAST(? AS DATE)
              AND length(trim(COALESCE(body, ''))) >= 50
        """, [r["app_handle"], r["peak_week"]]).fetchall()
        by_norm: dict[str, set[str]] = collections.defaultdict(set)
        for st, b in bodies:
            by_norm[norm(b)].add(st)
        r["identical_copy_pairs"] = sum(len(sts) * (len(sts) - 1) // 2 for sts in by_norm.values() if len(sts) >= 2)
    return rows


def group_note(top_dev_handles: set[str]) -> str:
    for handles, note in GROUP_NOTES:
        if len(handles & top_dev_handles) >= 2:
            return note
    return ""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", type=Path, default=repo_root() / "data", help="Directory containing apps.csv.zip & reviews_*.csv.zip")
    parser.add_argument("--out-dir", type=Path, default=repo_root() / "results", help="Output directory for JSON/CSV artifacts")
    parser.add_argument("--db", type=str, default=None, help="Optional persistent DuckDB path (defaults to in-memory)")
    parser.add_argument("--threads", type=int, default=6, help="DuckDB worker threads")
    parser.add_argument("--skip-shuffles", action="store_true", help="Skip 400 permutation tests (fast ~10s run)")
    parser.add_argument("--skip-sensitivity", action="store_true", help="Skip parameter sensitivity grid")
    args = parser.parse_args()

    t_start = time.time()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Loading zipped CSV snapshot from {args.data_dir} ...", flush=True)
    con, snapshot = load_data_into_duckdb(args.data_dir, db_path=args.db, threads=args.threads)
    print(f"Loaded snapshot {snapshot} in {time.time() - t_start:.1f}s.", flush=True)

    setup_base_views(con, since=SINCE)

    # ---- Tier 1 detection (Rule 1 + Rule 2 BiCM) ------------------------------------------------
    det = detect_networks(con)
    edges = det["edges"]
    networks = det["networks"]
    followers = det["followers"]
    core_set = set().union(*networks) if networks else set()

    con.execute("CREATE OR REPLACE TEMP TABLE core_mem (network INT, store VARCHAR)")
    con.executemany("INSERT INTO core_mem VALUES (?, ?)", [(i, s) for i, c in enumerate(networks) for s in sorted(c)])

    con.execute("CREATE OR REPLACE TEMP TABLE edge (s1 VARCHAR, s2 VARCHAR, surprise DOUBLE, best_r INT, shared_devs INT)")
    con.executemany("INSERT INTO edge VALUES (?, ?, ?, ?, ?)", edges)

    con.execute("CREATE OR REPLACE TEMP TABLE mem (network INT, synced_network INT, store VARCHAR, is_core BOOLEAN, follow_surprise DOUBLE, follow_devs INT)")
    con.executemany(
        "INSERT INTO mem VALUES (?, NULL, ?, true, NULL, NULL)",
        [(i, s) for i, c in enumerate(networks) for s in sorted(c)],
    )
    con.executemany(
        "INSERT INTO mem VALUES (-1, ?, ?, false, ?, ?)",
        [(cid, s, round(sc, 3), r) for s, cid, sc, r in followers],
    )

    con.execute("""
        CREATE OR REPLACE TEMP TABLE rv AS
        SELECT m.network, m.synced_network, m.is_core, l.*, a.name AS app_name, a.developer_name,
               COALESCE(ad.dev_key, '?' || l.app_handle) AS dev_key,
               a.launched_on, a.built_for_shopify
        FROM period l
        JOIN mem m USING (store)
        LEFT JOIN app_dev ad ON ad.app_handle = l.app_handle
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
    corpus["period_store_dev_edges"] = det["M"]
    corpus["period_developers"] = len(det["dev_n"])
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
               count(DISTINCT dev_key) AS developers,
               count(DISTINCT country) AS countries,
               count(*) FILTER (WHERE rating = 5) AS five_star,
               count(*) FILTER (WHERE rating <= 3) AS three_or_less,
               count(*) FILTER (WHERE reviewed_on >= '{CRACKDOWN}') AS since_crackdown,
               count(*) FILTER (WHERE reviewed_on >= '2026-01-01') AS in_2026,
               count(DISTINCT app_handle) FILTER (WHERE built_for_shopify) AS bfs_apps_touched
        FROM rv
    """)
    totals["networks"] = len(networks)
    totals["largest_network"] = len(networks[0]) if networks else 0
    totals["network_sizes"] = [len(c) for c in networks]
    # Also total sizes including each network's Rule-2 followers
    fol_counts = collections.Counter(cid for _, cid, _, _ in followers)
    totals["network_total_sizes"] = [len(networks[i]) + fol_counts.get(i, 0) for i in range(len(networks))]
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
        "raw_groups": len(det["raw_networks"]),
        "groups": len(networks),
        "stores": sum(len(c) for c in networks),
        "reviews": query_one(con, "SELECT count(*) AS n FROM period JOIN core_mem USING (store)")["n"],
    }

    # ---- Per-group Tier 1 breakdown (network_groups.csv) ----------------------------------------
    group_rows = []
    for nid in range(len(networks)):
        info = query_one(con, f"""
            SELECT count(DISTINCT store) FILTER (WHERE is_core) AS core_stores,
                   count(DISTINCT store) FILTER (WHERE NOT is_core) AS synced_stores,
                   count(DISTINCT store) AS total_stores,
                   count(*) AS reviews,
                   count(DISTINCT app_handle) AS apps,
                   count(DISTINCT dev_key) AS developers,
                   count(DISTINCT country) AS countries,
                   round(100.0 * count(*) FILTER (WHERE rating = 5) / NULLIF(count(*), 0), 1) AS pct_five_star,
                   round(100.0 * count(*) FILTER (WHERE usage_hours <= 168) / NULLIF(count(*) FILTER (WHERE usage_hours IS NOT NULL), 0), 1) AS pct_le_7d,
                   round(100.0 * count(*) FILTER (WHERE usage_hours >= 672) / NULLIF(count(*) FILTER (WHERE usage_hours IS NOT NULL), 0), 1) AS pct_ge_4w,
                   round(100.0 * count(*) FILTER (WHERE rating = 5 AND length(trim(COALESCE(body, ''))) >= 40 AND regexp_matches(body, '{BROCHURE_PATTERN}'))
                         / NULLIF(count(*) FILTER (WHERE rating = 5 AND length(trim(COALESCE(body, ''))) >= 40), 0), 1) AS pct_brochure,
                   min(reviewed_on) AS first_review,
                   max(reviewed_on) AS last_review
            FROM rv
            WHERE (is_core AND network = ?) OR (NOT is_core AND synced_network = ?)
        """, [nid, nid])
        top_devs = con.execute("""
            SELECT COALESCE(developer_name, dev_key) AS dn, dev_key, count(*) AS n
            FROM rv
            WHERE (is_core AND network = ?) OR (NOT is_core AND synced_network = ?)
            GROUP BY 1, 2
            ORDER BY 3 DESC, 1 ASC
            LIMIT 3
        """, [nid, nid]).fetchall()
        top_ctry = con.execute("""
            SELECT COALESCE(country, '?'), count(DISTINCT store) AS n
            FROM rv
            WHERE (is_core AND network = ?) OR (NOT is_core AND synced_network = ?)
            GROUP BY 1
            ORDER BY 2 DESC, 1 ASC
            LIMIT 3
        """, [nid, nid]).fetchall()
        revs_n = info["reviews"] or 1
        top_handles = {dk for _, dk, _ in top_devs}
        group_rows.append({
            "network_id": nid,
            **info,
            "top_developers": ", ".join(f"{dn} ({round(100 * cnt / revs_n)}%)" for dn, _, cnt in top_devs),
            "top_countries": ", ".join(f"{c} ({cnt})" for c, cnt in top_ctry),
            "note": group_note(top_handles),
        })
    write_csv(
        args.out_dir / "network_groups.csv",
        [
            "network_id", "core_stores", "synced_stores", "total_stores", "reviews", "apps",
            "developers", "countries", "pct_five_star", "pct_le_7d", "pct_ge_4w", "pct_brochure",
            "first_review", "last_review", "top_developers", "top_countries", "note",
        ],
        group_rows,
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

    # ---- Network stores table (every Tier 1 store) ----------------------------------------------
    network_stores_rows = query_rows(con, f"""
        WITH core_deg AS (
            SELECT store, count(*) AS core_edges FROM (
                SELECT s1 AS store FROM edge WHERE s1 IN (SELECT store FROM core_mem) AND s2 IN (SELECT store FROM core_mem)
                UNION ALL
                SELECT s2 AS store FROM edge WHERE s1 IN (SELECT store FROM core_mem) AND s2 IN (SELECT store FROM core_mem)
            ) GROUP BY 1
        ),
        sync_stats AS (
            WITH x AS (
                SELECT t.store, t.dev_key
                FROM sd t
                JOIN (SELECT dev_key FROM sd GROUP BY 1 HAVING count(*) BETWEEN 2 AND {MAX_DEV_DEG}) dv USING (dev_key)
            )
            SELECT b.store,
                   count(DISTINCT a.store) AS synced_core_partners,
                   count(DISTINCT a.dev_key) AS synced_shared_devs
            FROM x a
            JOIN x b ON a.dev_key = b.dev_key AND a.store <> b.store
            JOIN core_mem cm ON cm.store = a.store
            JOIN mem bm ON bm.store = b.store
            WHERE (bm.is_core AND cm.network = bm.network) OR (NOT bm.is_core AND cm.network = bm.synced_network)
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
            CASE WHEN m.is_core THEN m.network ELSE NULL END AS network_id,
            m.synced_network AS synced_network_id,
            m.follow_surprise AS follow_surprise_log10,
            count(rv.id) AS reviews_2025_plus,
            count(DISTINCT rv.app_handle) AS apps_2025_plus,
            count(DISTINCT rv.dev_key) AS devs_2025_plus,
            count(*) FILTER (WHERE rv.rating = 5) AS five_star_reviews,
            round(100.0 * count(*) FILTER (WHERE rv.rating = 5) / count(*), 1) AS pct_five_star,
            count(*) FILTER (WHERE rv.rating = 1) AS one_star_reviews,
            COALESCE(max(rem.removed_reviews), 0) AS removed_reviews,
            min(ever.first_review_ever) AS first_review_ever,
            min(rv.reviewed_on) AS first_review_2025_plus,
            max(rv.reviewed_on) AS last_review,
            COALESCE(max(cd.core_edges), 0) AS core_edges,
            COALESCE(max(ss.synced_core_partners), 0) AS synced_core_partners,
            COALESCE(max(ss.synced_shared_devs), 0) AS synced_shared_devs
        FROM mem m
        JOIN rv ON rv.store = m.store
        LEFT JOIN core_deg cd ON cd.store = m.store
        LEFT JOIN sync_stats ss ON ss.store = m.store
        LEFT JOIN ever ON ever.store = m.store
        LEFT JOIN rem ON rem.store = m.store
        GROUP BY m.store, m.is_core, m.network, m.synced_network, m.follow_surprise
        ORDER BY m.is_core DESC, COALESCE(m.network, -1) ASC, COALESCE(m.synced_network, 999) ASC, reviews_2025_plus DESC, m.store ASC
    """)
    write_csv(
        args.out_dir / "network_stores.csv",
        [
            "store", "store_name", "country", "membership", "network_id", "synced_network_id",
            "follow_surprise_log10", "reviews_2025_plus", "apps_2025_plus", "devs_2025_plus",
            "five_star_reviews", "pct_five_star", "one_star_reviews", "removed_reviews",
            "first_review_ever", "first_review_2025_plus", "last_review", "core_edges",
            "synced_core_partners", "synced_shared_devs",
        ],
        network_stores_rows,
    )

    # ---- Pairwise edges (every linked pair passing Rule 1) --------------------------------------
    network_lookup = {s: i for i, c in enumerate(networks) for s in c}
    all_set = set(network_lookup) | {s for s, _, _, _ in followers}
    edge_rows = []
    for s1, s2, surp, best_r, sh_devs in edges:
        n1 = network_lookup.get(s1)
        n2 = network_lookup.get(s2)
        edge_rows.append({
            "store_1": s1,
            "store_2": s2,
            "shared_devs": sh_devs,
            "best_r": best_r,
            "surprise_log10": round(surp, 3),
            "both_in_core_networks": (n1 is not None and n2 is not None),
            "core_network_id": n1 if (n1 is not None and n1 == n2) else "",
            "both_in_set": (s1 in all_set and s2 in all_set),
        })
    write_csv(
        args.out_dir / "network_edges.csv",
        ["store_1", "store_2", "shared_devs", "best_r", "surprise_log10", "both_in_core_networks", "core_network_id", "both_in_set"],
        edge_rows,
    )

    # ---- Network reviews (live and seen removed) ------------------------------------------------
    network_reviews_rows = query_rows(con, f"""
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
            CASE WHEN m.is_core THEN m.network ELSE NULL END AS network_id,
            m.synced_network AS synced_network_id,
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
        args.out_dir / "network_reviews.csv",
        [
            "review_id", "url", "app_handle", "app_name", "developer_name",
            "built_for_shopify", "app_listed", "store", "store_name", "country",
            "membership", "network_id", "synced_network_id", "rating", "reviewed_on", "edited",
            "usage_text", "usage_hours", "body_chars", "deleted_at",
        ],
        network_reviews_rows,
    )

    # ---- App-level impact & Built for Shopify ---------------------------------------------------
    con.execute("""
        CREATE OR REPLACE TEMP TABLE app_net AS
        SELECT l.app_handle,
               count(*) AS total,
               (SELECT count(*) FROM rv WHERE rv.app_handle = l.app_handle) AS net,
               (SELECT count(DISTINCT store) FROM rv WHERE rv.app_handle = l.app_handle) AS network_stores,
               (SELECT min(reviewed_on) FROM rv WHERE rv.app_handle = l.app_handle) AS first_network_review,
               (SELECT max(reviewed_on) FROM rv WHERE rv.app_handle = l.app_handle) AS last_network_review,
               avg(l.rating) AS avg_rating
        FROM live l
        GROUP BY 1
    """)

    network_apps_rows = query_rows(con, """
        SELECT
            a.handle AS app_handle,
            a.name AS app_name,
            'https://apps.shopify.com/' || a.handle || '/reviews' AS app_url,
            a.developer_name,
            a.launched_on,
            a.built_for_shopify,
            a.handle NOT IN (SELECT app_handle FROM gone_apps) AS listed,
            t.total AS total_live_reviews,
            t.net AS network_reviews,
            t.network_stores,
            round(100.0 * t.net / t.total, 1) AS pct_network,
            round(t.avg_rating, 2) AS avg_rating,
            t.first_network_review,
            t.last_network_review
        FROM app_net t
        JOIN apps a ON a.handle = t.app_handle
        WHERE t.net >= 1
        ORDER BY t.net * 1.0 / t.total DESC, t.net DESC, a.handle ASC
    """)
    write_csv(
        args.out_dir / "network_apps.csv",
        [
            "app_handle", "app_name", "app_url", "developer_name", "launched_on",
            "built_for_shopify", "listed", "total_live_reviews", "network_reviews", "network_stores",
            "pct_network", "avg_rating", "first_network_review", "last_network_review",
        ],
        network_apps_rows,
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
            t.net AS network_reviews,
            t.network_stores,
            round(100.0 * t.net / t.total, 1) AS pct_network,
            round(t.avg_rating, 2) AS avg_rating,
            (t.net >= 5 AND t.net >= 0.3 * t.total) AS is_30pct_plus_5p,
            (t.net >= 5 AND t.net >= 0.5 * t.total) AS is_50pct_plus_5p,
            COALESCE(a.launched_on >= '2026-01-01' AND t.total >= 10, false) AS in_2026_10p_cohort
        FROM app_net t
        JOIN apps a ON a.handle = t.app_handle
        WHERE a.built_for_shopify AND t.net >= 1
        ORDER BY is_30pct_plus_5p DESC, t.net * 1.0 / t.total DESC, t.net DESC, a.handle ASC
    """)
    write_csv(
        args.out_dir / "bfs_apps.csv",
        [
            "app_handle", "app_name", "app_url", "developer_name", "launched_on",
            "listed", "total_live_reviews", "network_reviews", "network_stores", "pct_network",
            "avg_rating", "is_30pct_plus_5p", "is_50pct_plus_5p", "in_2026_10p_cohort",
        ],
        bfs_apps_rows,
    )

    apps_counts = query_one(con, """
        SELECT
            count(*) FILTER (WHERE net >= 1) AS any_network,
            count(*) FILTER (WHERE net >= 5) AS five_plus,
            count(*) FILTER (WHERE net >= 5 AND net >= 0.3 * total) AS leaning,
            count(*) FILTER (WHERE net >= 5 AND net >= 0.5 * total) AS majority,
            count(*) FILTER (WHERE net >= 1 AND a.built_for_shopify) AS bfs_any,
            count(*) FILTER (WHERE net >= 5 AND net >= 0.3 * total AND a.built_for_shopify) AS leaning_bfs,
            count(*) FILTER (WHERE net >= 5 AND net >= 0.5 * total AND a.built_for_shopify) AS majority_bfs,
            (SELECT count(*) FROM apps WHERE built_for_shopify AND listing_status = 200) AS bfs_total
        FROM app_net t
        JOIN apps a ON a.handle = t.app_handle
    """)

    bfs_2026 = query_one(con, """
        SELECT count(*) AS total_10p,
               count(*) FILTER (WHERE t.net >= 1) AS any_network,
               count(*) FILTER (WHERE t.net >= 5 AND t.net >= 0.3 * t.total) AS leaning,
               count(*) FILTER (WHERE t.net >= 5 AND t.net >= 0.5 * t.total) AS majority
        FROM app_net t
        JOIN apps a ON a.handle = t.app_handle
        WHERE a.built_for_shopify AND t.total >= 10 AND a.launched_on >= '2026-01-01'
    """)

    new_app_share = query_one(con, """
        SELECT count(*) AS total,
               count(*) FILTER (WHERE l.store IN (SELECT store FROM mem)) AS network
        FROM live l
        JOIN apps a ON a.handle = l.app_handle
        WHERE a.launched_on >= '2026-01-01'
          AND l.reviewed_on >= '2026-10-01'
          AND l.reviewed_on < '2026-12-01'
    """)

    cohort_all = query_rows(con, """
        SELECT year(a.launched_on) AS year,
               count(*) AS apps,
               count(*) FILTER (WHERE t.net >= 0.3 * t.total) AS leaning,
               count(*) FILTER (WHERE t.net >= 0.5 * t.total) AS majority
        FROM app_net t
        JOIN apps a ON a.handle = t.app_handle
        WHERE t.total >= 10 AND a.launched_on >= '2021-01-01'
        GROUP BY 1
        ORDER BY 1
    """)
    cohort_2026 = query_rows(con, """
        WITH y AS (
            SELECT app_handle,
                   count(*) AS total,
                   count(*) FILTER (WHERE store IN (SELECT store FROM mem)) AS net
            FROM live
            WHERE reviewed_on >= '2026-01-01'
            GROUP BY 1
        )
        SELECT year(a.launched_on) AS year,
               count(*) AS apps,
               count(*) FILTER (WHERE y.net >= 0.3 * y.total) AS leaning,
               count(*) FILTER (WHERE y.net >= 0.5 * y.total) AS majority
        FROM y
        JOIN apps a ON a.handle = y.app_handle
        WHERE y.total >= 10 AND a.launched_on >= '2021-01-01'
        GROUP BY 1
        ORDER BY 1
    """)
    cohort_csv = [
        {"denominator": "all_time_live", "launch_year": c["year"], "apps": c["apps"], "leaning_30pct": c["leaning"], "majority_50pct": c["majority"]}
        for c in cohort_all
    ] + [
        {"denominator": "reviews_in_2026", "launch_year": c["year"], "apps": c["apps"], "leaning_30pct": c["leaning"], "majority_50pct": c["majority"]}
        for c in cohort_2026
    ]
    write_csv(args.out_dir / "cohorts.csv", ["denominator", "launch_year", "apps", "leaning_30pct", "majority_50pct"], cohort_csv)

    # ---- Worked example: Trio checklist ---------------------------------------------------------
    trio_sql = ", ".join(f"'{s}'" for s in TRIO)
    trio_stores_info = query_rows(con, f"""
        SELECT store, split_part(store, ' @ ', 1) AS name, split_part(store, ' @ ', 2) AS country,
               count(*) AS reviews, count(DISTINCT app_handle) AS apps,
               count(*) FILTER (WHERE rating = 5) AS five_star,
               min(reviewed_on) AS first, max(reviewed_on) AS last
        FROM period
        WHERE store IN ({trio_sql})
        GROUP BY 1, 2, 3
    """)
    trio_by_store = {r["store"]: r for r in trio_stores_info}
    trio_raw = query_rows(con, f"""
        SELECT l.app_handle AS handle, a.name, a.developer_name AS developer,
               l.store, l.reviewed_on AS d, l.usage_text AS usage, l.id
        FROM period l
        JOIN apps a ON a.handle = l.app_handle
        WHERE l.store IN ({trio_sql})
        ORDER BY l.app_handle, l.reviewed_on, l.id
    """)
    by_app_trio: dict[str, dict] = {}
    for r in trio_raw:
        entry = by_app_trio.setdefault(r["handle"], {"handle": r["handle"], "name": r["name"], "developer": r["developer"], "dates": {}, "usage": {}, "ids": {}})
        if r["store"] not in entry["dates"]:
            entry["dates"][r["store"]] = r["d"]
            entry["usage"][r["store"]] = r["usage"] or ""
            entry["ids"][r["store"]] = r["id"]

    def trio_span(a: dict) -> int:
        ds = [datetime.date.fromisoformat(d) for d in a["dates"].values()]
        return (max(ds) - min(ds)).days

    apps_trio = sorted(by_app_trio.values(), key=lambda a: (-len(a["dates"]), trio_span(a) if len(a["dates"]) >= 2 else 9999, min(a["dates"].values()), a["handle"]))
    trio_summary = {
        "stores": [trio_by_store[s] for s in TRIO if s in trio_by_store],
        "total_distinct_apps": len(apps_trio),
        "shared_by_all": sum(1 for a in apps_trio if len(a["dates"]) == 3),
        "all3_within_7_days": sum(1 for a in apps_trio if len(a["dates"]) == 3 and trio_span(a) <= 7),
        "all3_same_day_same_install": sum(1 for a in apps_trio if len(a["dates"]) == 3 and trio_span(a) == 0 and len(set(a["usage"].values())) == 1),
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
               r.store IN (SELECT store FROM mem) AS in_network,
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
        "network_reviews_in_2026_11": sum(1 for r in ex_nov_2026 if r["in_network"]),
        "total_network_reviews": sum(1 for r in ex_reviews if r["in_network"]),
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
        "network": writing_profile("store IN (SELECT store FROM mem)"),
        "everyone": writing_profile("store NOT IN (SELECT store FROM mem)"),
    }

    # ---- Country-hopping stores -----------------------------------------------------------------
    hop_rows = query_rows(con, """
        WITH all_names AS (
            SELECT store_name, count(DISTINCT country) AS countries
            FROM period WHERE NOT default_name GROUP BY 1
        ),
        network_names AS (
            SELECT DISTINCT split_part(store, ' @ ', 1) AS store_name FROM mem
        ),
        per_c AS (
            SELECT p.store_name, p.country, count(*) AS n,
                   min(p.reviewed_on) AS d1, max(p.reviewed_on) AS d2,
                   first(p.id ORDER BY (g.app_handle IS NOT NULL), p.reviewed_on, p.id) AS sample_review_id,
                   first(p.reviewed_on ORDER BY (g.app_handle IS NOT NULL), p.reviewed_on, p.id) AS sample_date
            FROM period p
            LEFT JOIN gone_apps g ON g.app_handle = p.app_handle
            JOIN network_names nn USING (store_name)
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
    hop_groups = [
        {"store_name": nm, "total": sum(e["n"] for e in entries), "entries": entries}
        for nm, entries in by_name.items()
        if len(entries) >= 2
    ]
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
               l.store IN (SELECT store FROM mem) AS in_network
        FROM period l
        JOIN apps a ON a.handle = l.app_handle
        WHERE l.rating = 5 AND length(l.body) >= 90
        ORDER BY l.app_handle, l.id
    """):
        r["runs"] = four_word_runs(r["body"])
        by_app_c[r["app_handle"]].append(r)

    def shared_wording(by_app: dict[str, list[dict]], in_network: bool):
        tested, found, seen = 0, [], set()
        norm = lambda t: re.sub(r"\W+", " ", t).strip().lower()
        for group in by_app.values():
            sel = [r for r in group if r["in_network"] == in_network]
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

    net_tested, net_found = shared_wording(by_app_c, True)
    rest_tested, rest_found = shared_wording(by_app_c, False)

    copy_csv_rows = []
    for f in sorted(
        net_found,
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
        "network": {
            "pairs_compared": net_tested,
            "shared": len(net_found),
            "identical": sum(1 for f in net_found if f["identical"]),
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
        "network": query_one(con, f"SELECT count(*) AS n, count(*) FILTER (WHERE deleted_at IS NOT NULL) AS removed FROM rs WHERE reviewed_on >= '{SINCE}' AND store IN (SELECT store FROM mem)"),
        "everyone": query_one(con, f"SELECT count(*) AS n, count(*) FILTER (WHERE deleted_at IS NOT NULL) AS removed FROM rs WHERE reviewed_on >= '{SINCE}' AND store NOT IN (SELECT store FROM mem)"),
        "watching_since": query_one(con, "SELECT min(deleted_at) AS d FROM rs")["d"],
    }
    totals["removed"] = removed["network"]["removed"]
    removed["network_live_never_seen_again"] = query_one(con, f"""
        SELECT count(*) AS n FROM live
        WHERE reviewed_on >= '{SINCE}' AND store IN (SELECT store FROM mem) AND last_seen_at = first_seen_at
    """)["n"]

    det_all = detect_networks(con, include_removed=True, keep_as="mem_all")
    gone = "app_handle IN (SELECT app_handle FROM gone_apps)"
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
            "networks": det_all["stats"]["core_networks"],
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
    captured["same_apps"] = query_one(con, f"""
        WITH app_status AS (
            SELECT app_handle,
                   count(*) FILTER (WHERE deleted_at IS NULL AND last_seen_at < TIMESTAMPTZ '{RECHECKED_SINCE}') AS unknown,
                   count(*) FILTER (WHERE store IN (SELECT store FROM mem_all)) AS net_n
            FROM rs WHERE reviewed_on >= '{SINCE}' AND NOT {gone} GROUP BY 1
        )
        SELECT count(DISTINCT r.app_handle) AS apps,
               count(*) FILTER (WHERE r.store IN (SELECT store FROM mem_all)) AS network_reviews,
               count(*) FILTER (WHERE r.store IN (SELECT store FROM mem_all) AND r.deleted_at IS NOT NULL) AS network_removed,
               count(*) FILTER (WHERE r.store NOT IN (SELECT store FROM mem_all)) AS other_reviews,
               count(*) FILTER (WHERE r.store NOT IN (SELECT store FROM mem_all) AND r.deleted_at IS NOT NULL) AS other_removed
        FROM rs r JOIN app_status s USING (app_handle)
        WHERE r.reviewed_on >= '{SINCE}' AND s.unknown = 0 AND s.net_n > 0
    """)
    cap_rows: dict[str, list[dict]] = collections.defaultdict(list)
    for r in query_rows(con, f"""
        SELECT l.id, l.app_handle, l.store, l.reviewed_on AS d, l.body, true AS in_network, l.deleted_at IS NOT NULL AS removed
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
            def _mask(m):
                raw = m.group(0)
                seen_d, out_c = 0, []
                keep = 6 if raw.startswith("+") else 4
                for ch in raw:
                    if ch.isdigit():
                        seen_d += 1
                        out_c.append(ch if seen_d <= keep else "•")
                    else:
                        out_c.append(ch)
                return "".join(out_c)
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

    network_said = [s for s in confessions_csv if s["in_set"]]
    confessors = sorted({s["store"] for s in network_said})
    said_summary = {
        "total_reviews": len(confessions_csv),
        "network_reviews": len(network_said),
        "network_stores": len(confessors),
        "other_reviews": sum(1 for s in confessions_csv if not s["in_set"]),
        "other_stores": len({s["store"] for s in confessions_csv if not s["in_set"]}),
        "removed_at_snapshot": sum(1 for s in confessions_csv if s["removed_at_snapshot"] is not None),
        "shared_phone_tokens": [
            {"token": tid, "stores": sorted(stores)}
            for tid, stores in sorted(shared_token_stores.items())
            if len(stores) > 1
        ],
    }

    all_reviewed_ids = ", ".join(str(i) for i in SAID_SO + NOT_SAID_SO)
    new_candidates = query_rows(con, f"""
        SELECT id, store, app_handle, reviewed_on, rating
        FROM rs
        WHERE reviewed_on >= '{SINCE}' AND rating <= 2
          AND regexp_matches(COALESCE(body, ''), '{SAID_SO_PATTERN}')
          AND id NOT IN ({all_reviewed_ids})
        ORDER BY reviewed_on, id
    """)
    if new_candidates:
        print(f"WARNING: {len(new_candidates)} new confession candidates to read by hand: {new_candidates}", flush=True)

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

    # ---- Tier 2 lower-confidence watchlists (never counted in Tier 1!) --------------------------
    tier2a_rows = compute_watchlist_single_dev(con)
    write_csv(
        args.out_dir / "watchlist_single_dev.csv",
        [
            "developer_name", "developer_handle", "developer_country", "small_apps_reviewed",
            "bfs_apps", "stores_1app", "stores_2apps", "stores_3p_apps", "ratio_3p_to_1",
            "pct_5star_1app", "pct_5star_3p", "pct_le7d_3p", "tier1_overlap_stores", "sample_stores",
        ],
        tier2a_rows,
    )
    tier2b_rows = compute_watchlist_surges(con)
    write_csv(
        args.out_dir / "watchlist_surges.csv",
        [
            "app_handle", "app_name", "app_url", "developer_name", "built_for_shopify",
            "launched_on", "reviews_2025_plus", "peak_week", "peak_week_reviews", "burst_ratio",
            "pct_5star_peak", "pct_le7d_peak", "pct_le30m_peak", "pct_one_app_stores",
            "top_country", "top_country_pct", "pct_empty_body", "identical_copy_pairs",
        ],
        tier2b_rows,
    )
    tiers_summary = {
        "tier1": {
            "groups": totals["networks"],
            "core_stores": totals["core_stores"],
            "synced_stores": totals["synced_stores"],
            "stores": totals["stores"],
            "reviews": totals["reviews"],
        },
        "tier2a_single_dev": {
            "developers": len(tier2a_rows),
            "outside_tier1_developers": sum(1 for r in tier2a_rows if r["tier1_overlap_stores"] < r["stores_3p_apps"] * 0.5),
            "stores_3p_total": sum(r["stores_3p_apps"] for r in tier2a_rows),
        },
        "tier2b_surges": {
            "apps": len(tier2b_rows),
            "bfs_apps": sum(1 for r in tier2b_rows if r["built_for_shopify"]),
        },
    }

    # ---- Strict parameter check (>= 4 shared developers, S >= 8.0, Rule 1 only) -----------------
    strict_edges, _, _, _ = compute_bicm_core(con, "sd", min_shared_devs=4, surprise_min=8.0)
    _, strict_groups = groups_of([(s1, s2, sc) for s1, s2, sc, _, _ in strict_edges], minimum=GROUP_MIN)
    strict_stores = [s for c in strict_groups for s in c]
    con.execute("CREATE OR REPLACE TEMP TABLE strict_s (store VARCHAR)")
    con.executemany("INSERT INTO strict_s VALUES (?)", [(s,) for s in strict_stores])
    strict_check = {
        "groups": len(strict_groups),
        "stores": len(strict_stores),
        "reviews": query_one(con, "SELECT count(*) AS n FROM period JOIN strict_s USING (store)")["n"],
    }

    # ---- Null permutation simulations (400 shuffles across 4 models) ----------------------------
    null_path = args.out_dir / "null_simulations.json"
    if args.skip_shuffles:
        saved = json.loads(null_path.read_text(encoding="utf-8")) if null_path.exists() else {}
        if saved.get("snapshot") == snapshot and saved.get("pairs") == len(edges):
            null_checks = saved
            print("Skipped shuffles (reused null_simulations.json from the same snapshot).", flush=True)
        else:
            null_checks = {"skipped": True, "pairs": len(edges)}
            if null_path.exists():
                null_path.unlink()
            print("Skipped shuffles (--skip-shuffles).", flush=True)
    else:
        total_runs = SHUFFLES_GLOBAL + SHUFFLES_SAME_CATEGORY + SHUFFLES_SAME_COUNTRY + SHUFFLES_SAME_COUNTRY_CAT
        print(f"Running {total_runs} permutation null shuffles (global, category, country, country+cat) ...", flush=True)
        null_checks = {
            "snapshot": snapshot,
            **run_null_simulations(
                con,
                real_edges=edges,
                real_networks=networks,
                real_core_set=core_set,
                real_target_lookup=det["target_lookup"],
            ),
        }
        null_path.write_text(json.dumps(null_checks, indent=2, sort_keys=False) + "\n", encoding="utf-8")

    # ---- Sensitivity grid -----------------------------------------------------------------------
    if not args.skip_sensitivity:
        print("Running parameter sensitivity grid ...", flush=True)
        sens_rows = run_sensitivity_grid(con)
        write_csv(
            args.out_dir / "sensitivity.csv",
            [
                "scenario", "description", "min_shared_devs", "core_surprise_min", "group_min",
                "follow_min_devs", "follow_surprise_min", "since", "counts_removed_reviews",
                "edges", "core_networks", "core_stores", "synced_stores", "total_stores",
                "reviews", "reviews_seen_removed", "apps", "pct_five_star", "pct_since_crackdown",
                "bfs_2026_leaning", "bfs_2026_apps", "new_2026_leaning", "new_2026_apps",
            ],
            sens_rows,
        )

    # ---- Concrete examples for verify_live.py and docs ------------------------------------------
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
            "min_shared_devs": MIN_SHARED_DEVS,
            "core_surprise_min": CORE_SURPRISE_MIN,
            "group_min": GROUP_MIN,
            "group_merge_overlap": GROUP_MERGE_OVERLAP,
            "follow_min_devs": FOLLOW_MIN_DEVS,
            "follow_surprise_min": FOLLOW_SURPRISE_MIN,
            "target_core_hits": TARGET_CORE_HITS,
            "max_dev_deg": MAX_DEV_DEG,
            "small_app": SMALL_APP,
            "since": SINCE,
            "crackdown": CRACKDOWN,
            "rechecked_since": RECHECKED_SINCE,
        },
        "corpus": corpus,
        "totals": totals,
        "all_groups": all_groups,
        "tiers": tiers_summary,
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
        f"TIER 1 HEADLINE: {totals['stores']} stores ({totals['core_stores']} core in {totals['networks']} networks + "
        f"{totals['synced_stores']} synced) | {totals['reviews']:,} reviews ({100 * totals['five_star'] / totals['reviews']:.1f}% 5★) | "
        f"{totals['apps']} apps | {totals['developers']} developers | {totals['since_crackdown']:,} after {CRACKDOWN}"
    )
    print(
        f"TIER 2 WATCHLISTS (lower confidence): {tiers_summary['tier2a_single_dev']['developers']} single-dev funnels | "
        f"{tiers_summary['tier2b_surges']['apps']} single-app surges ({tiers_summary['tier2b_surges']['bfs_apps']} BFS)"
    )
    print(
        f"BFS 2026: {bfs_2026['leaning']}/{bfs_2026['total_10p']} ({100 * bfs_2026['leaning'] / bfs_2026['total_10p']:.1f}%) at 30%+ | "
        f"All BFS: {apps_counts['leaning_bfs']}/{apps_counts['bfs_total']} at 30%+ ({apps_counts['majority_bfs']} at 50%+)"
    )
    print(
        f"NEW 2026: {cohort_all[-1]['leaning']}/{cohort_all[-1]['apps']} ({100 * cohort_all[-1]['leaning'] / cohort_all[-1]['apps']:.1f}%) at 30%+ | "
        f"Oct-Nov share: {new_app_share['network']:,}/{new_app_share['total']:,} ({100 * new_app_share['network'] / new_app_share['total']:.1f}%)"
    )
    cp, cw, sa_ = captured["published_set"], captured["with_removed"], captured["same_apps"]
    print(
        f"STILL UP: of {cp['reviews']:,} captured, {cp['seen_up']:,} up since {RECHECKED_SINCE[:10]}, "
        f"{cp['seen_removed']:,} removed, {cp['app_removed']:,} on removed apps, {cp['not_requested_again']:,} not requested again | "
        f"with_removed: {cw['stores']} stores ({cw['seen_removed']} removed)"
    )
    if "shuffled" in null_checks:
        sh = null_checks["shuffled"]
        cc = null_checks["shuffled_same_country_cat"]
        sf = null_checks["shuffled_follow"]
        print(
            f"NULL TESTS: global={sh['groups_runs_with_any']}/{sh['runs']} groups (pairs mean {sh['mean']:.2f}, max {sh['max']}) | "
            f"country+cat={cc['groups_runs_with_any']}/{cc['runs']} groups | "
            f"Rule-2 follow global mean={sf['mean']:.2f} (max {sf['max']}) vs {totals['synced_stores']} real"
        )


if __name__ == "__main__":
    main()

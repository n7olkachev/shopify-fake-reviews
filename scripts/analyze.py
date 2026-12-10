#!/usr/bin/env python3
"""Reproduce every number and table in the Shopify App Store fake-reviews investigation.

Reads the per-year zipped CSV snapshot in ``data/`` directly into DuckDB (no external
database or network access required) and writes deterministic CSV/JSON outputs to ``results/``.

Usage:
    python scripts/analyze.py                  # full run (~8-10 min including 400 null shuffles)
    python scripts/analyze.py --skip-shuffles  # fast run (~2 min; skips permutation tests)
    python scripts/analyze.py --out-dir /tmp/r # write outputs to an alternate directory

Tier 1 — High-confidence multi-developer review networks (two-stage transparent pipeline):
  - Stage 1 (graph detection — two linking features per review: store & developer; ratings, text,
    install age, dates, review IDs and removals are never used as linking features, though the
    input slice filters to live reviews dated >= 2025-01-01):
      * Period:      public (non-deleted) reviews dated on or after 2025-01-01.
      * Store:       ``store_name @ country`` (excluding generic default names like "My Store"
                     and self-review edges where the store name matches the reviewed developer).
      * Developer:   apps sharing either a ``developer_handle`` or a ``developer_name``
                     (case-insensitive) are unified into one developer identity. Multiple apps by
                     the same developer count once per store, so single-developer cross-sell never
                     links two stores.
      * Rule 1:      link two stores when they reviewed >= 3 of the same developers (of <= 2,000
                     period stores each) and our rarity-weighted bipartite configuration-model
                     score (adapting BiCM, Saracco et al. 2017 & Tumminello et al. 2011; checked
                     against 400 degree-preserving shuffles) is >= 7.5. Keep connected groups of
                     >= 5 stores and merge groups sharing >= 50% of the smaller group's core
                     developers.
      * Rule 2:      add any store outside the groups whose overlap with a group's target
                     developers (reviewed by >= 4 core stores of that group) spans >= 2 developers
                     with binomial shell score >= 6.0.
  - Stage 2 (network-level validation — requires strong non-timing evidence):
      * Because the ordinary non-Tier-1 3+-developer pair control passes a simple same-week
        permutation screen on its own, a Stage-1 group enters the headline validated Tier 1 set
        only if it passes at least one strong non-timing network-level check: an explicit unpaid
        paid-review complaint, an identical verbatim 5-star copy pair (>= 90 chars, <= 14d), or
        >= 30 off-hours US store-days (< 15% US peak, >= 75% Asia window). Stage-1 clusters
        failing all checks are published transparently as aggregate summary rows in
        ``network_groups.csv`` and ``timing_check.csv`` without naming their stores or developers.
  - Publication naming policy:
      * Display names on review cards are unverified, self-chosen strings (not verified businesses).
      * All stores in the validated Tier 1 networks keep their public review-card display name so
        every row matches apps.shopify.com directly, with a prominent store-identity caveat.
      * Stores outside validated Tier 1 (the excluded Stage-1 clusters and smaller components in
        ``network_edges.csv``) use ``x-...`` pseudonyms, and excluded clusters omit developer names.
      * Lower-confidence single-developer and single-app surge watchlists are intentionally omitted
        from published outputs so unproven studios and seasonal/compliance surges are never named.
"""

from __future__ import annotations

import argparse
import collections
import csv
import datetime
import hashlib
import itertools
import json
import math
import random
import re
import shutil
import statistics
import tempfile
import time
import zipfile
from pathlib import Path

import duckdb
import networkx as nx
import numpy as np

# ---- Tier 1 detection parameters ---------------------------------------------------------------
MIN_SHARED_DEVS = 3
CORE_SURPRISE_MIN = 7.5        # rarity-weighted BiCM pair score threshold (checked via 400 shuffles)
GROUP_MIN = 5
GROUP_MERGE_OVERLAP = 0.50     # merge two Rule-1 groups if >= 50% of the smaller group's core devs are in the larger
FOLLOW_MIN_DEVS = 2
FOLLOW_SURPRISE_MIN = 6.0      # binomial shell follow score threshold (checked via 400 shuffles)
TARGET_CORE_HITS = 4           # core stores in a group reviewing a developer for it to be a target
MAX_DEV_DEG = 2000             # substantive developer-size cutoff for pair overlaps (mega-devs still counted in k_s & M)

# Used for §7.6 full-app vs one-by-one recheck split and small-app cross-store ID checks.
SMALL_APP = 300
SINCE = "2025-01-01"
CRACKDOWN = "2026-07-06"

# Permutation null tests (400 total: 100 per stratification model).
SHUFFLES_GLOBAL = 100
SHUFFLES_SAME_CATEGORY = 100
SHUFFLES_SAME_COUNTRY = 100
SHUFFLES_SAME_COUNTRY_CAT = 100

# Stage-1 legacy method (7-day small-app co-timing) and independent §7.7 timing validation.
LEGACY_SMALL_APP = 300
LEGACY_MIN_SHARED = 3
LEGACY_WINDOW_DAYS = 7
LEGACY_GROUP_MIN = 5
LEGACY_TOP_DEV_SHARE = 0.35
LEGACY_FOLLOW_MIN_APPS = 3
LEGACY_FOLLOW_MIN_PARTNERS = 5
TIMING_SHUFFLES = 200

# Post-network campaign segmentation and cadence checks (§7.10; never used in Stage 1 or Stage 2).
CAMPAIGN_GAP_DAYS = 14
CAMPAIGN_MIN_REVIEWS = 5
CAMPAIGN_REGULARITY_MIN_N = 8
CAMPAIGN_REGULARITY_MIN_SPAN = 7
CAMPAIGN_MATURE_APP_DAYS = 60
CAMPAIGN_FLANK_DAYS = 60
CAMPAIGN_MATCHED_ORG_K = 5
CAMPAIGN_MC_TRIALS = 300
CAMPAIGN_COMPLETED_CUTOFF = "2026-11-20"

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
HOP_EXAMPLES = ["The Sunnah Store", "Elitesouq"]
# Cutoff for recent live sightings at the end of the crawl window.
RECHECKED_SINCE = "2026-12-01 01:26:00+00"

# Hand-audited unpaid paid-review complaints:
# All 16 reviews explicitly state payment was promised for completed review work and went unpaid.
# Review 2451419 (alleging paid-review solicitation without claiming unpaid work; edited to 5* after
# capture) is classified under NOT_SAID_SO / INSTALL_OR_INCENTIVE_IDS rather than SAID_SO.
SAID_SO = [
    2047258, 2047273, 2152241, 2261957, 2313613,
    2351015, 2382014, 2388812, 2407872, 2414158, 2430766,
    2446748, 2446753, 2447569, 2449470, 2450783,
]
# Reviews in data/ carrying numbered [PHONE-nn] masking tokens (checked by verify.py; includes 2451419).
SAID_SO_WITH_NUMBERED_PHONE = [
    2047258, 2047273, 2152241, 2261957, 2313613,
    2351015, 2382014, 2388812, 2407872, 2414158, 2430766,
    2449470, 2451419,
]
# Regex hits reviewed by hand and excluded from explicit unpaid-review complaints (see METHODOLOGY.md).
NOT_SAID_SO = [1688268, 2015304, 2322376, 2386704, 2409376, 2451419]

SAID_SO_PATTERN = (
    r"(?i)(deal with (him|her|them|the (app )?(owner|developer))[a-z ]{0,20}reviews?"
    r"|agreement with the (app )?(owner|developer)[a-z ]{0,20}reviews?"
    r"|not (yet )?(received|recieved) (my|the|any) (promised )?payment"
    r"|never received my payment|payment has still not been received"
    r"|promised to pay me|promise of payment|promis(ed|ing) (me )?\$? ?\d+ ?\$? for"
    r"|requested reviews? for (pkr|\$|usd|rs)|clear (my|the) (pending |outstanding )?payment"
    r"|review (back )?to (a )?positive|make (this|the|my) review positive"
    r"|payment is still pending|fake and paid|review tasks?|review fraud|waiting for my payment"
    r"|hired to provide reviews|asked to post (two|\d+|fake|5.?star) reviews"
    r"|requesting paid reviews|buying fake 5.?star reviews from me"
    r"|buy all the 5.?star reviews by me|pay me payment for reviews"
    r"|installed 5.?star reviews.{0,90}refused to pay)"
)

BROCHURE_PATTERN = (
    r"(?i)\b(for (shopify )?(stores|merchants|businesses|store owners|shop owners)"
    r"|useful (option|addition|concept|tool)|good option|reasonable option"
    r"|solid option|convenient option|looks like a)\b"
)

RAID_APPS = {"chatifai", "ai-autocomplete"}
DISPUTE_APPS = {"decionis-checkout-gate", "glmall-sales-channel", "sp-recovery-monkey"}
INSTALL_OR_INCENTIVE_IDS = {2008127, 2322376, 2216541, 2451419}
TOKEN_RE = re.compile(r"\[(PHONE-\d+):\s*([^\]]+)\]")
RAW_PHONE_RE = re.compile(r"\+?\d[\d \-]{8,15}\d")


def pseudonym_for(store: str, prefix: str) -> tuple[str, str, str]:
    """Return (store_key, store_name, country) with a deterministic 8-hex pseudonym."""
    parts = store.split(" @ ", 1)
    country = parts[1] if len(parts) == 2 else "?"
    pid = f"{prefix}-{hashlib.sha256(store.encode('utf-8')).hexdigest()[:8]}"
    return f"{pid} @ {country}", pid, country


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


def setup_base_views(
    con: duckdb.DuckDBPyConnection,
    since: str = SINCE,
    include_removed: bool = False,
    until: str | None = None,
) -> None:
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
    until_sql = f" AND reviewed_on < '{until}'" if until else ""
    con.execute(f"CREATE OR REPLACE TEMP TABLE period AS SELECT * FROM live WHERE reviewed_on >= '{since}'{until_sql}")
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
          AND NOT (
              length(regexp_replace(lower(COALESCE(p.store_name, '')), '[^a-z0-9]+', '', 'g')) >= 4
              AND (
                  regexp_replace(lower(COALESCE(p.store_name, '')), '[^a-z0-9]+', '', 'g') = regexp_replace(lower(COALESCE(a.developer_handle, '')), '[^a-z0-9]+', '', 'g')
                  OR regexp_replace(lower(COALESCE(p.store_name, '')), '[^a-z0-9]+', '', 'g') = regexp_replace(lower(COALESCE(a.developer_name, '')), '[^a-z0-9]+', '', 'g')
              )
          )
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
            (SELECT round(100.0 * count(*) FILTER (WHERE rating = 5) / NULLIF(count(*), 0), 1) FROM rv) AS pct_five_star,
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
                    SELECT store, country, cat1, dev_key, hash(store, dev_key, {i + salt}) AS r FROM sd
                ),
                rb AS MATERIALIZED (
                    SELECT dev_key, country, cat1, hash({i + salt + 1000000}, dev_key, store) AS r FROM sd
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


# ---- Stage-1 legacy 7-day baseline & independent §7.7 timing check -----------------------------

def _stats_for_store_set(
    con: duckdb.DuckDBPyConnection,
    stores: set[str],
    core_stores: set[str],
    *,
    core_networks: int,
    edges_count: int,
) -> dict:
    """Compute sensitivity-table metrics for an arbitrary store set using the exact baseline SQL."""
    con.execute("CREATE OR REPLACE TEMP TABLE _tmp_mem (store VARCHAR, is_core BOOLEAN)")
    if stores:
        con.executemany(
            "INSERT INTO _tmp_mem VALUES (?, ?)",
            [(s, s in core_stores) for s in sorted(stores)],
        )
    st = query_one(con, f"""
        WITH rv AS (
            SELECT m.is_core, l.*, a.launched_on, a.built_for_shopify
            FROM period l
            JOIN _tmp_mem m USING (store)
            JOIN apps a ON a.handle = l.app_handle
        ),
        ar AS (
            SELECT l.app_handle, count(*) AS total,
                   (SELECT count(*) FROM rv WHERE rv.app_handle = l.app_handle) AS net
            FROM live l
            GROUP BY 1
        )
        SELECT
            (SELECT count(*) FROM _tmp_mem WHERE is_core) AS core_stores,
            (SELECT count(*) FROM _tmp_mem WHERE NOT is_core) AS synced_stores,
            (SELECT count(*) FROM _tmp_mem) AS total_stores,
            (SELECT count(*) FROM rv) AS reviews,
            (SELECT count(*) FROM rv WHERE deleted_at IS NOT NULL) AS reviews_seen_removed,
            (SELECT count(DISTINCT app_handle) FROM rv) AS apps,
            (SELECT count(*) FROM ar JOIN apps a ON a.handle = ar.app_handle
              WHERE a.built_for_shopify AND ar.total >= 10 AND a.launched_on >= '2026-01-01') AS bfs_2026_apps,
            (SELECT count(*) FROM ar JOIN apps a ON a.handle = ar.app_handle
              WHERE ar.total >= 10 AND a.launched_on >= '2026-01-01') AS new_2026_apps,
            (SELECT round(100.0 * count(*) FILTER (WHERE rating = 5) / NULLIF(count(*), 0), 1) FROM rv) AS pct_five_star,
            (SELECT round(100.0 * count(*) FILTER (WHERE reviewed_on >= '{CRACKDOWN}') / NULLIF(count(*), 0), 1) FROM rv) AS pct_since_crackdown,
            (SELECT count(*) FROM ar JOIN apps a ON a.handle = ar.app_handle
              WHERE a.built_for_shopify AND ar.total >= 10 AND a.launched_on >= '2026-01-01'
                AND ar.net >= 5 AND ar.net >= 0.3 * ar.total) AS bfs_2026_leaning,
            (SELECT count(*) FROM ar JOIN apps a ON a.handle = ar.app_handle
              WHERE ar.total >= 10 AND a.launched_on >= '2026-01-01'
                AND ar.net >= 0.3 * ar.total) AS new_2026_leaning,
            (SELECT count(*) FROM ar JOIN apps a ON a.handle = ar.app_handle
              WHERE a.built_for_shopify AND ar.net >= 5 AND ar.net >= 0.3 * ar.total) AS bfs_all_leaning
    """)
    st["core_networks"] = core_networks
    st["edges"] = edges_count
    return st


def compute_legacy_7day(
    con: duckdb.DuckDBPyConnection,
    bicm_set: set[str],
    bicm_core_set: set[str],
    bicm_networks_count: int,
    bicm_edges_count: int,
) -> dict:
    """Re-run our Stage-1 7-day small-app rule on the same snapshot for transparent comparison."""
    leg_edges = con.execute(f"""
        WITH x AS (
            SELECT * FROM sa
            WHERE store IN (SELECT store FROM store_sizes WHERE n >= {LEGACY_MIN_SHARED})
              AND app_handle IN (SELECT app_handle FROM app_sizes WHERE n <= {LEGACY_SMALL_APP})
        )
        SELECT a.store AS s1, b.store AS s2, count(*) AS shared
        FROM x a
        JOIN x b
          ON a.app_handle = b.app_handle
         AND a.store < b.store
         AND abs(date_diff('day', a.d, b.d)) <= {LEGACY_WINDOW_DAYS}
        GROUP BY 1, 2
        HAVING count(*) >= {LEGACY_MIN_SHARED}
    """).fetchall()
    _, raw_groups = groups_of([(s1, s2, float(w)) for s1, s2, w in leg_edges], minimum=LEGACY_GROUP_MIN)

    con.execute("CREATE OR REPLACE TEMP TABLE _leg_grp (gid INT, store VARCHAR)")
    if raw_groups:
        con.executemany(
            "INSERT INTO _leg_grp VALUES (?, ?)",
            [(i, s) for i, c in enumerate(raw_groups) for s in sorted(c)],
        )
    dev_share = dict(con.execute("""
        WITH d AS (
            SELECT g.gid, COALESCE(a.developer_name, '?' || l.app_handle) AS dev, count(*) AS n
            FROM period l
            JOIN _leg_grp g USING (store)
            JOIN apps a ON a.handle = l.app_handle
            GROUP BY 1, 2
        )
        SELECT gid, max(n) * 1.0 / sum(n) FROM d GROUP BY 1
    """).fetchall())

    kept_groups = [raw_groups[i] for i in range(len(raw_groups)) if dev_share.get(i, 1.0) <= LEGACY_TOP_DEV_SHARE]
    excl_groups = [raw_groups[i] for i in range(len(raw_groups)) if dev_share.get(i, 1.0) > LEGACY_TOP_DEV_SHARE]
    leg_core = set().union(*kept_groups) if kept_groups else set()
    leg_excl = set().union(*excl_groups) if excl_groups else set()

    con.execute("CREATE OR REPLACE TEMP TABLE _leg_core (store VARCHAR)")
    if leg_core:
        con.executemany("INSERT INTO _leg_core VALUES (?)", [(s,) for s in sorted(leg_core)])
    leg_synced = set(r[0] for r in con.execute(f"""
        WITH x AS (
            SELECT * FROM sa
            WHERE app_handle IN (SELECT app_handle FROM app_sizes WHERE n <= {LEGACY_SMALL_APP})
        )
        SELECT b.store
        FROM x a
        JOIN x b
          ON a.app_handle = b.app_handle
         AND a.store <> b.store
         AND abs(date_diff('day', a.d, b.d)) <= {LEGACY_WINDOW_DAYS}
        WHERE a.store IN (SELECT store FROM _leg_core)
          AND b.store NOT IN (SELECT store FROM _leg_core)
        GROUP BY 1
        HAVING count(DISTINCT a.app_handle) >= {LEGACY_FOLLOW_MIN_APPS}
           AND count(DISTINCT a.store) >= {LEGACY_FOLLOW_MIN_PARTNERS}
    """).fetchall()) if leg_core else set()

    leg_all = leg_core | leg_synced
    overlap = bicm_set & leg_all
    bicm_only = bicm_set - leg_all
    leg_only = leg_all - bicm_set
    union_all = bicm_set | leg_all
    union_core = bicm_core_set | leg_core

    leg_stats = _stats_for_store_set(
        con, leg_all, leg_core, core_networks=len(kept_groups), edges_count=len(leg_edges)
    )
    union_stats = _stats_for_store_set(
        con, union_all, union_core, core_networks=bicm_networks_count, edges_count=bicm_edges_count
    )

    con.execute("CREATE OR REPLACE TEMP TABLE _leg_only (store VARCHAR)")
    if leg_only:
        con.executemany("INSERT INTO _leg_only VALUES (?)", [(s,) for s in sorted(leg_only)])
    said_sql = ", ".join(str(i) for i in SAID_SO)
    lo = query_one(con, f"""
        SELECT count(*) AS reviews,
               round(100.0 * count(*) FILTER (WHERE rating = 5) / NULLIF(count(*), 0), 1) AS pct_five_star,
               round(100.0 * count(*) FILTER (WHERE usage_hours <= 168) / NULLIF(count(*) FILTER (WHERE usage_hours IS NOT NULL), 0), 1) AS pct_le_7d,
               round(100.0 * count(*) FILTER (WHERE rating = 5 AND length(trim(COALESCE(body, ''))) >= 40 AND regexp_matches(body, '{BROCHURE_PATTERN}'))
                     / NULLIF(count(*) FILTER (WHERE rating = 5 AND length(trim(COALESCE(body, ''))) >= 40), 0), 1) AS pct_brochure,
               count(*) FILTER (WHERE id IN ({said_sql})) AS confessions
        FROM period JOIN _leg_only USING (store)
    """)

    summary = {
        "params": {
            "small_app": LEGACY_SMALL_APP,
            "min_shared_apps": LEGACY_MIN_SHARED,
            "window_days": LEGACY_WINDOW_DAYS,
            "group_min": LEGACY_GROUP_MIN,
            "top_dev_share": LEGACY_TOP_DEV_SHARE,
            "follow_min_apps": LEGACY_FOLLOW_MIN_APPS,
            "follow_min_partners": LEGACY_FOLLOW_MIN_PARTNERS,
        },
        "legacy_edges": len(leg_edges),
        "legacy_raw_groups": len(raw_groups),
        "legacy_kept_groups": len(kept_groups),
        "legacy_excluded_groups": len(excl_groups),
        "legacy_excluded_stores": len(leg_excl),
        "legacy_core_stores": len(leg_core),
        "legacy_synced_stores": len(leg_synced),
        "legacy_total_stores": len(leg_all),
        "legacy_reviews": leg_stats["reviews"],
        "legacy_apps": leg_stats["apps"],
        "legacy_pct_five_star": leg_stats["pct_five_star"],
        "legacy_bfs_2026_leaning": leg_stats["bfs_2026_leaning"],
        "legacy_new_2026_leaning": leg_stats["new_2026_leaning"],
        "overlap_stores": len(overlap),
        "overlap_pct_of_legacy": round(100.0 * len(overlap) / len(leg_all), 1) if leg_all else 0.0,
        "overlap_pct_of_bicm": round(100.0 * len(overlap) / len(bicm_set), 1) if bicm_set else 0.0,
        "bicm_only_stores": len(bicm_only),
        "bicm_in_legacy_excluded": len(bicm_set & leg_excl),
        "legacy_only_stores": len(leg_only),
        "legacy_only_core": len(leg_only & leg_core),
        "legacy_only_synced": len(leg_only & leg_synced),
        "legacy_only_reviews": lo["reviews"],
        "legacy_only_pct_five_star": lo["pct_five_star"],
        "legacy_only_pct_le_7d": lo["pct_le_7d"],
        "legacy_only_pct_brochure": lo["pct_brochure"],
        "legacy_only_confessions": lo["confessions"],
        "union_stores": union_stats["total_stores"],
        "union_reviews": union_stats["reviews"],
        "union_apps": union_stats["apps"],
        "union_bfs_2026_leaning": union_stats["bfs_2026_leaning"],
        "union_bfs_2026_apps": union_stats["bfs_2026_apps"],
        "union_new_2026_leaning": union_stats["new_2026_leaning"],
        "union_new_2026_apps": union_stats["new_2026_apps"],
        "union_bfs_all_leaning": union_stats["bfs_all_leaning"],
    }
    return {
        "core": leg_core,
        "synced": leg_synced,
        "all": leg_all,
        "excluded": leg_excl,
        "leg_stats": leg_stats,
        "union_stats": union_stats,
        "summary": summary,
    }


def compute_timing_check(
    con: duckdb.DuckDBPyConnection,
    edges: list[tuple[str, str, float, int, int]],
    networks: list[set[str]],
    followers: list[tuple[str, int, float, int]],
    legacy: dict,
    *,
    shuffles: int = TIMING_SHUFFLES,
) -> tuple[list[dict], dict]:
    """Independent §7.7 timing validation (review dates are never used in Tier 1 detection).

    Computes two orthogonal timing checks:
      1. Cross-store synchronization on BiCM core edges (|date_A - date_B| <= 7d across shared
         developers) vs `shuffles` exact within-developer date permutations that preserve every
         developer's empirical timeline and the exact BiCM graph.
      2. Intra-store burstiness (days between consecutive developer reviews by the same store),
         both per network and degree-matched against all other stores with the same review count.
    """
    net_of: dict[str, int] = {}
    for nid, comp in enumerate(networks):
        for s in comp:
            net_of[s] = nid
    core_set = set(net_of.keys())
    full_net: dict[int, set[str]] = {nid: set(comp) for nid, comp in enumerate(networks)}
    for s, cid, _, _ in followers:
        full_net[cid].add(s)

    # Filter to core-network edges (both endpoints inside the same merged core network).
    core_edges = [
        (s1, s2, net_of[s1])
        for s1, s2, _, _, _ in edges
        if s1 in net_of and s2 in net_of and net_of[s1] == net_of[s2]
    ]

    # Eligible developers (matching BiCM's MAX_DEV_DEG filter so shared devs match network_edges.csv).
    ok_devs = {
        r[0]
        for r in con.execute(
            f"SELECT dev_key FROM sd GROUP BY 1 HAVING count(*) BETWEEN 2 AND {MAX_DEV_DEG}"
        ).fetchall()
    }
    store_devs: dict[str, dict[str, int]] = collections.defaultdict(dict)
    for st, dk, dt in con.execute("""
        SELECT sd.store, sd.dev_key, sd.d
        FROM sd
        JOIN core_mem USING (store)
    """).fetchall():
        if dk in ok_devs:
            store_devs[st][dk] = dt.toordinal()

    # Precompute shared developers per core edge and collect every developer touched by any core edge.
    leg_all = legacy["all"]
    leg_excl = legacy["excluded"]
    largest_nid = max(range(len(networks)), key=lambda i: len(networks[i])) if networks else 0
    edge_records: list[tuple[str, str, int, list[str], bool]] = []
    touched_devs: set[str] = set()
    for s1, s2, nid in core_edges:
        d1, d2 = store_devs[s1], store_devs[s2]
        shared = sorted(set(d1.keys()) & set(d2.keys()))
        if not shared:
            continue
        is_n1_bo = (nid == largest_nid) and (s1 not in leg_all) and (s2 not in leg_all)
        edge_records.append((s1, s2, nid, shared, is_n1_bo))
        touched_devs.update(shared)

    # Fetch ALL reviewers' dates for every touched developer (Tier 1 + non-Tier-1) so permutations
    # draw from each developer's full empirical timeline.
    con.execute("CREATE OR REPLACE TEMP TABLE _tdevs (dev_key VARCHAR)")
    if touched_devs:
        con.executemany("INSERT INTO _tdevs VALUES (?)", [(d,) for d in sorted(touched_devs)])
    dev_all_rows: dict[str, list[tuple[str, int]]] = collections.defaultdict(list)
    for dk, st, dt in con.execute("""
        SELECT sd.dev_key, sd.store, sd.d
        FROM sd
        JOIN _tdevs USING (dev_key)
        ORDER BY sd.dev_key, sd.store
    """).fetchall():
        dev_all_rows[dk].append((st, dt.toordinal()))

    dev_perm_plan: list[tuple[str, list[int], list[tuple[int, str]]]] = []
    for dk in sorted(touched_devs):
        items = dev_all_rows[dk]
        dates_ord = [d for _, d in items]
        core_slots = [(idx, st) for idx, (st, _) in enumerate(items) if st in core_set]
        dev_perm_plan.append((dk, dates_ord, core_slots))

    # Real cross-store counts per network, overall, and on Network-1 BiCM-only edges.
    n_nets = len(networks)
    real_edges_n = [0] * n_nets
    real_ovlp = [0] * n_nets
    real_le7 = [0] * n_nets
    real_e3 = [0] * n_nets
    real_dts: list[list[int]] = [[] for _ in range(n_nets)]
    n1bo_edges = 0
    n1bo_ovlp = 0
    n1bo_le7 = 0

    for s1, s2, nid, shared, is_n1_bo in edge_records:
        real_edges_n[nid] += 1
        d1, d2 = store_devs[s1], store_devs[s2]
        c7 = 0
        for dk in shared:
            dt = abs(d1[dk] - d2[dk])
            real_dts[nid].append(dt)
            if dt <= LEGACY_WINDOW_DAYS:
                c7 += 1
        real_ovlp[nid] += len(shared)
        real_le7[nid] += c7
        if c7 >= LEGACY_MIN_SHARED:
            real_e3[nid] += 1
        if is_n1_bo:
            n1bo_edges += 1
            n1bo_ovlp += len(shared)
            n1bo_le7 += c7

    # Deterministic within-developer date permutations (200 runs, < 0.5s in pure Python).
    rng = random.Random(20261204)
    null_le7: list[list[int]] = [[] for _ in range(n_nets)]
    null_e3: list[list[int]] = [[] for _ in range(n_nets)]
    null_tot_le7: list[int] = []
    null_tot_e3: list[int] = []
    null_n1bo_le7: list[int] = []

    for _ in range(shuffles):
        shuf_map: dict[tuple[str, str], int] = {}
        for dk, dates_ord, core_slots in dev_perm_plan:
            buf = list(dates_ord)
            rng.shuffle(buf)
            for idx, st in core_slots:
                shuf_map[(st, dk)] = buf[idx]
        run_le7 = [0] * n_nets
        run_e3 = [0] * n_nets
        run_n1bo = 0
        for s1, s2, nid, shared, is_n1_bo in edge_records:
            c7 = 0
            for dk in shared:
                if abs(shuf_map[(s1, dk)] - shuf_map[(s2, dk)]) <= LEGACY_WINDOW_DAYS:
                    c7 += 1
            run_le7[nid] += c7
            if c7 >= LEGACY_MIN_SHARED:
                run_e3[nid] += 1
            if is_n1_bo:
                run_n1bo += c7
        for nid in range(n_nets):
            null_le7[nid].append(run_le7[nid])
            null_e3[nid].append(run_e3[nid])
        null_tot_le7.append(sum(run_le7))
        null_tot_e3.append(sum(run_e3))
        null_n1bo_le7.append(run_n1bo)

    def _mean_std_z(real_val: int, samples: list[int]) -> tuple[float, int, float]:
        mu = statistics.fmean(samples) if samples else 0.0
        sd_val = statistics.pstdev(samples) if len(samples) > 1 else 0.0
        z = round((real_val - mu) / sd_val, 1) if sd_val > 0 else 0.0
        return round(mu, 2), (max(samples) if samples else 0), z

    # Intra-store consecutive developer review gaps (all developers, k_devs >= 3).
    intra_all_rows = query_rows(con, """
        WITH mem_net AS (
            SELECT store, CASE WHEN is_core THEN network ELSE synced_network END AS nid
            FROM mem
        ),
        ordered AS (
            SELECT sd.store, COALESCE(m.nid, -1) AS nid, sd.d,
                   count(*) OVER (PARTITION BY sd.store) AS k_devs,
                   lag(sd.d) OVER (PARTITION BY sd.store ORDER BY sd.d, sd.dev_key) AS prev_d
            FROM sd
            LEFT JOIN mem_net m USING (store)
        ),
        gaps AS (
            SELECT store, nid, date_diff('day', prev_d, d) AS gap
            FROM ordered
            WHERE k_devs >= 3 AND prev_d IS NOT NULL
        )
        SELECT nid,
               count(DISTINCT store) AS stores_k3p,
               count(*) AS gaps,
               round(median(gap), 1) AS median_days,
               round(100.0 * count(*) FILTER (WHERE gap <= 1) / NULLIF(count(*), 0), 1) AS pct_le_1d,
               round(100.0 * count(*) FILTER (WHERE gap <= 7) / NULLIF(count(*), 0), 1) AS pct_le_7d
        FROM gaps
        GROUP BY 1
        ORDER BY 1
    """)
    intra_by_nid = {r["nid"]: r for r in intra_all_rows}

    intra_tier1_all = query_one(con, """
        WITH ordered AS (
            SELECT sd.store, sd.d,
                   count(*) OVER (PARTITION BY sd.store) AS k_devs,
                   lag(sd.d) OVER (PARTITION BY sd.store ORDER BY sd.d, sd.dev_key) AS prev_d
            FROM sd
            JOIN mem USING (store)
        ),
        gaps AS (
            SELECT store, date_diff('day', prev_d, d) AS gap
            FROM ordered
            WHERE k_devs >= 3 AND prev_d IS NOT NULL
        )
        SELECT count(DISTINCT store) AS stores_k3p,
               count(*) AS gaps,
               round(median(gap), 1) AS median_days,
               round(100.0 * count(*) FILTER (WHERE gap <= 1) / NULLIF(count(*), 0), 1) AS pct_le_1d,
               round(100.0 * count(*) FILTER (WHERE gap <= 7) / NULLIF(count(*), 0), 1) AS pct_le_7d
        FROM gaps
    """)

    # Degree-matched intra-store comparison (exact same developer count bucket k_devs).
    deg_rows = query_rows(con, """
        WITH ordered AS (
            SELECT sd.store, (m.store IS NOT NULL) AS is_t1, sd.d,
                   count(*) OVER (PARTITION BY sd.store) AS k_devs,
                   lag(sd.d) OVER (PARTITION BY sd.store ORDER BY sd.d, sd.dev_key) AS prev_d
            FROM sd
            LEFT JOIN mem m USING (store)
        ),
        gaps AS (
            SELECT store, is_t1,
                   CASE
                     WHEN k_devs = 3 THEN '3'
                     WHEN k_devs = 4 THEN '4'
                     WHEN k_devs = 5 THEN '5'
                     WHEN k_devs <= 10 THEN '6-10'
                     WHEN k_devs <= 20 THEN '11-20'
                     ELSE '21+'
                   END AS k_bucket,
                   CASE
                     WHEN k_devs = 3 THEN 1
                     WHEN k_devs = 4 THEN 2
                     WHEN k_devs = 5 THEN 3
                     WHEN k_devs <= 10 THEN 4
                     WHEN k_devs <= 20 THEN 5
                     ELSE 6
                   END AS ord,
                   date_diff('day', prev_d, d) AS gap
            FROM ordered
            WHERE k_devs >= 3 AND prev_d IS NOT NULL
        )
        SELECT k_bucket, ord, is_t1,
               count(DISTINCT store) AS stores,
               count(*) AS gaps,
               round(median(gap), 1) AS median_days,
               round(100.0 * count(*) FILTER (WHERE gap <= 1) / NULLIF(count(*), 0), 1) AS pct_le_1d,
               round(100.0 * count(*) FILTER (WHERE gap <= 7) / NULLIF(count(*), 0), 1) AS pct_le_7d
        FROM gaps
        GROUP BY 1, 2, 3
        ORDER BY 2, 3
    """)
    deg_map: dict[str, dict] = collections.OrderedDict()
    for r in deg_rows:
        entry = deg_map.setdefault(r["k_bucket"], {"bucket": r["k_bucket"]})
        side = "network" if r["is_t1"] else "others"
        entry[side] = {
            "stores": r["stores"],
            "gaps": r["gaps"],
            "median_days": r["median_days"],
            "pct_le_1d": r["pct_le_1d"],
            "pct_le_7d": r["pct_le_7d"],
        }

    # Per-network intra-store gaps on that network's shared developers (>= 2 stores in the network).
    intra_core_by_nid: dict[int, dict] = {}
    for nid in range(n_nets):
        intra_core_by_nid[nid] = query_one(con, """
            WITH mem_n AS (
                SELECT store FROM mem
                WHERE (is_core AND network = ?) OR (NOT is_core AND synced_network = ?)
            ),
            tdevs AS (
                SELECT dev_key FROM sd JOIN mem_n USING (store)
                GROUP BY 1 HAVING count(*) >= 2
            ),
            ordered AS (
                SELECT sd.store, sd.d,
                       lag(sd.d) OVER (PARTITION BY sd.store ORDER BY sd.d, sd.dev_key) AS prev_d
                FROM sd
                JOIN mem_n USING (store)
                JOIN tdevs USING (dev_key)
            ),
            gaps AS (
                SELECT store, date_diff('day', prev_d, d) AS gap
                FROM ordered WHERE prev_d IS NOT NULL
            )
            SELECT count(DISTINCT store) AS stores,
                   count(*) AS gaps,
                   round(median(gap), 1) AS median_days,
                   round(100.0 * count(*) FILTER (WHERE gap = 0) / NULLIF(count(*), 0), 1) AS pct_same_day,
                   round(100.0 * count(*) FILTER (WHERE gap <= 1) / NULLIF(count(*), 0), 1) AS pct_le_1d,
                   round(100.0 * count(*) FILTER (WHERE gap <= 7) / NULLIF(count(*), 0), 1) AS pct_le_7d
            FROM gaps
        """, [nid, nid])

    # Assemble timing_check.csv rows.
    timing_rows: list[dict] = []
    for nid in range(n_nets):
        ov = real_ovlp[nid]
        mu7, mx7, z7 = _mean_std_z(real_le7[nid], null_le7[nid])
        mue3, mxe3, _ = _mean_std_z(real_e3[nid], null_e3[nid])
        ia = intra_by_nid.get(nid, {"stores_k3p": 0, "gaps": 0, "median_days": None, "pct_le_1d": None, "pct_le_7d": None})
        ic = intra_core_by_nid[nid]
        ns = full_net[nid]
        timing_rows.append({
            "network_id": nid,
            "total_stores": len(ns),
            "core_stores": len(networks[nid]),
            "core_edges": real_edges_n[nid],
            "legacy_overlap_stores": len(ns & leg_all),
            "legacy_excluded_stores": len(ns & leg_excl),
            "dev_overlaps": ov,
            "cross_le7d_count": real_le7[nid],
            "cross_le7d_pct": round(100.0 * real_le7[nid] / ov, 1) if ov else 0.0,
            "cross_median_days": round(float(statistics.median(real_dts[nid])), 1) if real_dts[nid] else None,
            "cross_edges_3p_le7d": real_e3[nid],
            "null_le7d_mean": mu7,
            "null_le7d_pct": round(100.0 * mu7 / ov, 1) if ov else 0.0,
            "null_le7d_max": mx7,
            "cross_ratio_vs_null": round(real_le7[nid] / mu7, 2) if mu7 > 0 else 0.0,
            "cross_z_score": z7,
            "null_edges_3p_le7d_mean": mue3,
            "null_edges_3p_le7d_max": mxe3,
            "intra_stores_k3p": ia["stores_k3p"],
            "intra_median_days_all": ia["median_days"],
            "intra_le1d_pct_all": ia["pct_le_1d"],
            "intra_le7d_pct_all": ia["pct_le_7d"],
            "intra_core_gaps": ic["gaps"],
            "intra_core_median_days": ic["median_days"],
            "intra_core_sameday_pct": ic["pct_same_day"],
            "intra_core_le1d_pct": ic["pct_le_1d"],
            "intra_core_le7d_pct": ic["pct_le_7d"],
        })

    tot_ov = sum(real_ovlp)
    tot_le7 = sum(real_le7)
    tot_e3 = sum(real_e3)
    tot_mu7, tot_mx7, tot_z7 = _mean_std_z(tot_le7, null_tot_le7)
    tot_mue3, tot_mxe3, _ = _mean_std_z(tot_e3, null_tot_e3)
    n1bo_mu7, n1bo_mx7, n1bo_z7 = _mean_std_z(n1bo_le7, null_n1bo_le7)

    # Real control: ordinary (non-Tier-1) store pairs sharing >= 3 developers (deg <= MAX_DEV_DEG),
    # evaluated with the exact same within-developer date permutation test to show why raw
    # permutation timing alone is not used as a Stage-2 admission gate.
    ord_pair_rows = con.execute(f"""
        WITH ok_d AS (SELECT dev_key FROM sd GROUP BY 1 HAVING count(*) BETWEEN 2 AND {MAX_DEV_DEG}),
        sub AS (
            SELECT sd.store, sd.dev_key, sd.d
            FROM sd JOIN ok_d USING (dev_key)
            WHERE sd.store NOT IN (SELECT store FROM mem)
        ),
        pairs AS (
            SELECT a.store AS s1, b.store AS s2, list(a.dev_key ORDER BY a.dev_key) AS devs,
                   count(*) AS sh,
                   count(*) FILTER (WHERE abs(date_diff('day', a.d, b.d)) <= {LEGACY_WINDOW_DAYS}) AS le7
            FROM sub a JOIN sub b ON a.dev_key = b.dev_key AND a.store < b.store
            GROUP BY 1, 2 HAVING count(*) >= {MIN_SHARED_DEVS}
        )
        SELECT s1, s2, devs, sh, le7 FROM pairs ORDER BY s1, s2
    """).fetchall()
    ord_pairs_n = len(ord_pair_rows)
    ord_ovlp = sum(r[3] for r in ord_pair_rows)
    ord_le7 = sum(r[4] for r in ord_pair_rows)
    ord_touched_devs: set[str] = set()
    ord_stores: set[str] = set()
    for s1, s2, devs, _, _ in ord_pair_rows:
        ord_touched_devs.update(devs)
        ord_stores.add(s1)
        ord_stores.add(s2)
    con.execute("CREATE OR REPLACE TEMP TABLE _odevs (dev_key VARCHAR)")
    if ord_touched_devs:
        con.executemany("INSERT INTO _odevs VALUES (?)", [(d,) for d in sorted(ord_touched_devs)])
    odev_rows: dict[str, list[tuple[str, int]]] = collections.defaultdict(list)
    for dk, st, dt in con.execute("""
        SELECT sd.dev_key, sd.store, sd.d
        FROM sd JOIN _odevs USING (dev_key)
        ORDER BY sd.dev_key, sd.store
    """).fetchall():
        odev_rows[dk].append((st, dt.toordinal()))
    ord_perm_plan = [
        (dk, [d for _, d in items], [(idx, st) for idx, (st, _) in enumerate(items) if st in ord_stores])
        for dk, items in sorted(odev_rows.items())
    ]
    rng_ord = random.Random(20261205)
    ord_null_le7: list[int] = []
    for _ in range(shuffles):
        sim_d: dict[str, dict[str, int]] = collections.defaultdict(dict)
        for dk, dates_ord, slots in ord_perm_plan:
            perm = list(dates_ord)
            rng_ord.shuffle(perm)
            for idx, st in slots:
                sim_d[st][dk] = perm[idx]
        c_le7 = 0
        for s1, s2, devs, _, _ in ord_pair_rows:
            d1, d2 = sim_d[s1], sim_d[s2]
            for dk in devs:
                if abs(d1[dk] - d2[dk]) <= LEGACY_WINDOW_DAYS:
                    c_le7 += 1
        ord_null_le7.append(c_le7)
    ord_mu7, ord_mx7, ord_z7 = _mean_std_z(ord_le7, ord_null_le7)
    ord_ctrl = {
        "pairs": ord_pairs_n,
        "dev_overlaps": ord_ovlp,
        "le7d_count": ord_le7,
        "le7d_pct": round(100.0 * ord_le7 / ord_ovlp, 1) if ord_ovlp else 0.0,
        "null_le7d_mean": ord_mu7,
        "null_le7d_pct": round(100.0 * ord_mu7 / ord_ovlp, 1) if ord_ovlp else 0.0,
        "null_le7d_max": ord_mx7,
        "ratio_vs_null": round(ord_le7 / ord_mu7, 2) if ord_mu7 > 0 else 0.0,
        "z_score": ord_z7,
    }

    timing_summary = {
        "shuffles": shuffles,
        "window_days": LEGACY_WINDOW_DAYS,
        "overall_cross": {
            "core_edges": sum(real_edges_n),
            "dev_overlaps": tot_ov,
            "le7d_count": tot_le7,
            "le7d_pct": round(100.0 * tot_le7 / tot_ov, 1) if tot_ov else 0.0,
            "null_le7d_mean": tot_mu7,
            "null_le7d_pct": round(100.0 * tot_mu7 / tot_ov, 1) if tot_ov else 0.0,
            "null_le7d_max": tot_mx7,
            "ratio_vs_null": round(tot_le7 / tot_mu7, 2) if tot_mu7 > 0 else 0.0,
            "z_score": tot_z7,
            "edges_3p_le7d": tot_e3,
            "null_edges_3p_le7d_mean": tot_mue3,
            "null_edges_3p_le7d_max": tot_mxe3,
        },
        "ordinary_3p_dev_pairs": ord_ctrl,
        "net1_bicm_only_edges": {
            "core_edges": n1bo_edges,
            "dev_overlaps": n1bo_ovlp,
            "le7d_count": n1bo_le7,
            "le7d_pct": round(100.0 * n1bo_le7 / n1bo_ovlp, 1) if n1bo_ovlp else 0.0,
            "null_le7d_mean": n1bo_mu7,
            "null_le7d_pct": round(100.0 * n1bo_mu7 / n1bo_ovlp, 1) if n1bo_ovlp else 0.0,
            "null_le7d_max": n1bo_mx7,
            "ratio_vs_null": round(n1bo_le7 / n1bo_mu7, 2) if n1bo_mu7 > 0 else 0.0,
            "z_score": n1bo_z7,
        },
        "intra_others": intra_by_nid.get(-1, {}),
        "intra_tier1": intra_tier1_all,
        "intra_by_degree": list(deg_map.values()),
    }
    return timing_rows, timing_summary


# ---- Exact BiCM cross-check & Review-ID clock forensics ----------------------------------------

def _fisher_two_sided(a: int, b: int, c: int, d: int) -> float:
    """Exact two-sided Fisher's exact test p-value for 2x2 table [[a, b], [c, d]] using log-gamma."""
    r1, r2 = a + b, c + d
    c1, c2 = a + c, b + d
    n = r1 + r2
    if n == 0:
        return 1.0
    lg = math.lgamma
    log_denom = lg(n + 1) - lg(r1 + 1) - lg(r2 + 1) - lg(c1 + 1) - lg(c2 + 1)

    def log_pmf(x: int) -> float:
        return -(lg(x + 1) + lg(r1 - x + 1) + lg(c1 - x + 1) + lg(r2 - c1 + x + 1)) - log_denom

    lo = max(0, c1 - r2)
    hi = min(r1, c1)
    obs = log_pmf(a)
    tol = obs + 1e-12
    vals = [log_pmf(x) for x in range(lo, hi + 1) if log_pmf(x) <= tol]
    if not vals:
        return 1.0
    mx = max(vals)
    log_p = mx + math.log(sum(math.exp(v - mx) for v in vals))
    return min(1.0, math.exp(log_p)) if log_p > -700 else 0.0


def _poibin_tail_table(q_vals: np.ndarray, mults: np.ndarray, max_v: int) -> np.ndarray:
    """Exact Poisson-Binomial tail P(V >= v) for v = 0..max_v via grouped binomial convolution."""
    dp = np.zeros(max_v + 2, dtype=np.float64)
    dp[0] = 1.0
    for q, m in zip(q_vals, mults):
        mi = int(m)
        qf = float(q)
        if qf <= 0.0 or mi <= 0:
            continue
        if mi == 1:
            p1, p0 = qf, 1.0 - qf
            new_dp = dp * p0
            new_dp[1:max_v + 1] += dp[0:max_v] * p1
            new_dp[max_v + 1] += (dp[max_v] + dp[max_v + 1]) * p1
            dp = new_dp
        else:
            jmax = min(mi, max_v + 1)
            log_q = math.log(qf)
            log_1mq = math.log1p(-qf)
            lg_m = math.lgamma(mi + 1)
            b = np.zeros(jmax + 1, dtype=np.float64)
            for j in range(jmax + 1):
                lp = lg_m - math.lgamma(j + 1) - math.lgamma(mi - j + 1) + j * log_q + (mi - j) * log_1mq
                if lp > -700:
                    b[j] = math.exp(lp)
            if mi > max_v + 1:
                b[max_v + 1] += max(0.0, 1.0 - float(b.sum()))
            nz = np.nonzero(b > 0)[0]
            if len(nz) == 0:
                continue
            b = b[:nz[-1] + 1]
            if len(b) == 1 and b[0] == 1.0:
                continue
            conv = np.convolve(dp, b)
            new_dp = conv[:max_v + 2].copy()
            if len(conv) > max_v + 2:
                new_dp[max_v + 1] += conv[max_v + 2:].sum()
            dp = new_dp
    return np.cumsum(dp[::-1])[::-1]


def compute_exact_bicm_crosscheck(
    con: duckdb.DuckDBPyConnection,
    cur_edges: list[tuple[str, str, float, int, int]],
    cur_core_set: set[str],
    store_k: dict[str, int],
    dev_n: dict[str, int],
    M: int,
) -> dict:
    """Solve the exact BiCM maximum-entropy equations p_{i,a} = x_i*y_a / (1 + x_i*y_a) on `sd`
    and compare:
      1. Vanilla unweighted Saracco (2017) BiCM (why mega-hubs like Judge.me swamp unweighted V_ij);
      2. Exact rarity-stratified BiCM (exact p_{i,a} with rarity shells n_r) vs our Rule-1 score.
    """
    k_counts = collections.Counter(store_k.values())
    n_counts = collections.Counter(dev_n.values())
    ks = np.array(sorted(k_counts), dtype=np.float64)
    mk = np.array([k_counts[int(k)] for k in ks], dtype=np.float64)
    ns = np.array(sorted(n_counts), dtype=np.float64)
    mn = np.array([n_counts[int(n)] for n in ns], dtype=np.float64)

    x = ks / math.sqrt(M)
    y = ns / math.sqrt(M)
    iters = 0
    max_err = 1.0
    for it in range(1, 501):
        denom = 1.0 + np.outer(x, y)
        x_new = ks / ((y / denom) @ mn)
        denom = 1.0 + np.outer(x_new, y)
        y_new = ns / ((x_new[:, None] / denom).T @ mk)
        scale = math.sqrt(float(np.mean(x_new)) / float(np.mean(y_new)))
        x_new /= scale
        y_new *= scale
        P = np.outer(x_new, y_new) / (1.0 + np.outer(x_new, y_new))
        max_err = float(max(np.max(np.abs(P @ mn - ks)), np.max(np.abs(P.T @ mk - ns))))
        x, y = x_new, y_new
        iters = it
        if max_err < 1e-10:
            break

    P_mat = np.outer(x, y) / (1.0 + np.outer(x, y))
    k_idx = {int(k): i for i, k in enumerate(ks)}
    n_idx = {int(n): i for i, n in enumerate(ns)}

    all_pairs = con.execute("""
        WITH st AS (SELECT store FROM sd GROUP BY 1 HAVING count(*) >= 3),
             sub AS (SELECT s.store, s.dev_key FROM sd s JOIN st USING (store))
        SELECT a.store, b.store, count(*) AS v_all
        FROM sub a JOIN sub b ON a.dev_key = b.dev_key AND a.store < b.store
        GROUP BY 1, 2 HAVING count(*) >= 3
    """).fetchall()
    deg_maxv: dict[tuple[int, int], int] = {}
    for s1, s2, v_all in all_pairs:
        k1, k2 = sorted((store_k[s1], store_k[s2]))
        if v_all > deg_maxv.get((k1, k2), 0):
            deg_maxv[(k1, k2)] = v_all
    pb_all = {
        (k1, k2): _poibin_tail_table(P_mat[k_idx[k1]] * P_mat[k_idx[k2]], mn, mv)
        for (k1, k2), mv in deg_maxv.items()
    }
    vanilla_edges_75 = []
    for s1, s2, v_all in all_pairs:
        k1, k2 = sorted((store_k[s1], store_k[s2]))
        p = float(pb_all[(k1, k2)][v_all])
        if p <= 10.0 ** (-CORE_SURPRISE_MIN):
            vanilla_edges_75.append((s1, s2, -math.log10(p) if p > 0 else 300.0))
    _, vanilla_nets = groups_of(vanilla_edges_75, minimum=GROUP_MIN)

    rows_le2k = con.execute(f"""
        WITH sub AS (
            SELECT t.store, t.dev_key
            FROM sd t
            JOIN (SELECT store FROM sd GROUP BY 1 HAVING count(*) >= {MIN_SHARED_DEVS}) st USING (store)
            JOIN (SELECT dev_key FROM sd GROUP BY 1 HAVING count(*) BETWEEN 2 AND {MAX_DEV_DEG}) dv USING (dev_key)
        )
        SELECT a.store, b.store, list(a.dev_key)
        FROM sub a JOIN sub b ON a.dev_key = b.dev_key AND a.store < b.store
        GROUP BY 1, 2 HAVING count(*) >= {MIN_SHARED_DEVS}
    """).fetchall()
    cum_mu: dict[tuple[int, int], np.ndarray] = {}
    for s1, s2, _ in rows_le2k:
        k1, k2 = sorted((store_k[s1], store_k[s2]))
        if (k1, k2) not in cum_mu:
            cum_mu[(k1, k2)] = np.cumsum(P_mat[k_idx[k1]] * P_mat[k_idx[k2]] * mn)

    ln10 = math.log(10.0)

    def pois_tail_neglog10(mu: float, r: int) -> float:
        if mu <= 0.0:
            return 300.0
        if mu >= r:
            return 0.0
        log_t = -mu + r * math.log(mu) - math.lgamma(r + 1)
        ratio, term = 1.0, 1.0
        for j in range(1, 50):
            term *= mu / (r + j)
            ratio += term
            if term < 1e-15 * ratio:
                break
        return -(log_t + math.log(ratio)) / ln10

    strat_map: dict[tuple[str, str], float] = {}
    for s1, s2, devs in rows_le2k:
        k1, k2 = sorted((store_k[s1], store_k[s2]))
        cm = cum_mu[(k1, k2)]
        d_ns = sorted(dev_n[d] for d in devs)
        best = 0.0
        for r in range(MIN_SHARED_DEVS, len(d_ns) + 1):
            sc = pois_tail_neglog10(float(cm[n_idx[d_ns[r - 1]]]), r)
            if sc > best:
                best = sc
        strat_map[(s1, s2)] = best

    strat_edges_75 = [(s1, s2, sc) for (s1, s2), sc in strat_map.items() if sc >= CORE_SURPRISE_MIN]
    _, strat_raw_75 = groups_of(strat_edges_75, minimum=GROUP_MIN)
    strat_nets_75 = merge_overlapping_groups(con, strat_raw_75, table="sd", min_overlap=GROUP_MERGE_OVERLAP)
    strat_core_75 = set().union(*strat_nets_75) if strat_nets_75 else set()

    strat_edges_90 = [(s1, s2, sc) for (s1, s2), sc in strat_map.items() if sc >= 9.0]
    _, strat_raw = groups_of(strat_edges_90, minimum=GROUP_MIN)
    strat_nets = merge_overlapping_groups(con, strat_raw, table="sd", min_overlap=GROUP_MERGE_OVERLAP)
    strat_core = set().union(*strat_nets) if strat_nets else set()

    cur_edge_map = {(min(s1, s2), max(s1, s2)): sc for s1, s2, sc, _, _ in cur_edges}
    diffs = [strat_map[k] - sc for k, sc in cur_edge_map.items() if k in strat_map]
    pct_more_cons = round(100.0 * sum(1 for d in diffs if d >= 0) / len(diffs), 1) if diffs else 0.0

    return {
        "unique_store_degrees": int(len(ks)),
        "unique_dev_degrees": int(len(ns)),
        "solver_iterations": iters,
        "max_degree_error": float(f"{max_err:.2e}"),
        "max_exact_p": round(float(P_mat.max()), 4),
        "max_chung_lu_ratio": round(float(ks.max() * ns.max() / M), 3),
        "vanilla_unweighted_at_7_5": {
            "edges": len(vanilla_edges_75),
            "networks_5p": len(vanilla_nets),
            "core_stores": sum(len(c) for c in vanilla_nets),
        },
        "exact_rarity_stratified_at_7_5": {
            "edges": len(strat_edges_75),
            "networks": len(strat_nets_75),
            "core_stores": len(strat_core_75),
            "overlap_with_published_core": len(strat_core_75 & cur_core_set),
            "overlap_pct": round(100.0 * len(strat_core_75 & cur_core_set) / len(cur_core_set), 1) if cur_core_set else 0.0,
            "extra_stores": len(strat_core_75 - cur_core_set),
        },
        "exact_rarity_stratified_at_9_0": {
            "edges": len(strat_edges_90),
            "networks": len(strat_nets),
            "core_stores": len(strat_core),
            "overlap_with_published_core": len(strat_core & cur_core_set),
            "overlap_pct": round(100.0 * len(strat_core & cur_core_set) / len(cur_core_set), 1) if cur_core_set else 0.0,
            "extra_stores": len(strat_core - cur_core_set),
        },
        "published_more_conservative_edge_pct": pct_more_cons,
        "median_surprise_diff_log10": round(float(np.median(diffs)), 2) if diffs else 0.0,
    }


def compute_review_id_forensics(
    con: duckdb.DuckDBPyConnection,
    networks: list[set[str]],
    followers: list[tuple[str, int, float, int]],
    target_lookup: dict[int, dict[str, tuple[int, int, int]]],
    copy_csv_rows: list[dict],
    store_k: dict[str, int],
    *,
    pod_shuffles: int = 50,
    pod_max_did: int = 15,
    pod_min_days: int = 3,
    rapid_max_did: int = 5,
    offhours_min_days: int = 4,
) -> dict:
    """Independent review-ID clock forensics & 4-family corroborated triage.

    Shopify's global auto-incrementing review ID ticks at ~1/minute on average and `reviewed_on`
    flips at midnight America/Toronto (verified empirically via winter-vs-summer DST shifts below).
    Because Stage-1 graph detection uses neither dates nor IDs, all signals below are independent.
    """
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE daily_id_bounds AS
        WITH raw AS (
            SELECT reviewed_on AS d, quantile_cont(id, 0.50) AS q50
            FROM reviews WHERE NOT edited AND reviewed_on >= '{SINCE}'
            GROUP BY 1
        ),
        w AS (
            SELECT d, q50,
                   lag(q50) OVER (ORDER BY d) AS prev_med,
                   lead(q50) OVER (ORDER BY d) AS next_med
            FROM raw
        ),
        in_seq AS (
            SELECT r.id, r.reviewed_on AS d
            FROM reviews r JOIN w ON w.d = r.reviewed_on
            WHERE NOT r.edited
              AND (w.prev_med IS NULL OR r.id >= w.prev_med - 500)
              AND (w.next_med IS NULL OR r.id <= w.next_med + 500)
        ),
        b AS (
            SELECT d, count(*) AS n_in_seq,
                   quantile_disc(id, 0.005) AS p005,
                   quantile_disc(id, 0.995) AS p995
            FROM in_seq GROUP BY 1
        )
        SELECT d, n_in_seq,
               COALESCE((lag(p995) OVER (ORDER BY d) + p005) / 2.0, p005) AS start_id,
               COALESCE((p995 + lead(p005) OVER (ORDER BY d)) / 2.0, p995) AS end_id
        FROM b
    """)

    cal_yr = query_rows(con, """
        SELECT year(d) AS yr, count(*) AS days,
               round(avg(end_id - start_id), 1) AS avg_ids_per_day,
               round(avg(end_id - start_id) / 1440.0, 2) AS avg_ids_per_min,
               round(100.0 * sum(n_in_seq) / NULLIF(sum(end_id - start_id), 0), 1) AS capture_pct
        FROM daily_id_bounds
        WHERE d < (SELECT max(d) FROM daily_id_bounds)
        GROUP BY 1 ORDER BY 1
    """)
    mono = query_one(con, f"""
        WITH u AS (
            SELECT id, reviewed_on, lag(reviewed_on) OVER (ORDER BY id) AS prev_date
            FROM reviews WHERE NOT edited AND reviewed_on >= '{SINCE}'
        )
        SELECT count(*) AS total,
               count(*) FILTER (WHERE reviewed_on < prev_date) AS inversions,
               round(100.0 * (1.0 - count(*) FILTER (WHERE reviewed_on < prev_date) * 1.0 / NULLIF(count(*), 0)), 2) AS monotonic_pct
        FROM u WHERE prev_date IS NOT NULL
    """)

    # Empirical DST rollover check: compare winter (Jan-Feb, Dec) vs summer (Jun-Aug) median day_frac
    # across DST-observing vs non-DST countries (consistent with a DST-observing rollover such as America/Toronto).
    dst_check = query_rows(con, """
        WITH x AS (
            SELECT r.country, month(r.reviewed_on) AS mo,
                   (r.id - b.start_id) / NULLIF(b.end_id - b.start_id, 0) AS df
            FROM reviews r JOIN daily_id_bounds b ON b.d = r.reviewed_on
            WHERE NOT r.edited
              AND r.country IN ('United States', 'United Kingdom', 'Germany', 'India', 'Pakistan', 'Hong Kong SAR')
              AND (r.id - b.start_id) / NULLIF(b.end_id - b.start_id, 0) BETWEEN 0 AND 1
        )
        SELECT country,
               round(quantile_cont(df, 0.5) FILTER (WHERE mo IN (1, 2, 12)), 3) AS winter_med_df,
               round(quantile_cont(df, 0.5) FILTER (WHERE mo IN (6, 7, 8)), 3) AS summer_med_df,
               round(quantile_cont(df, 0.5) FILTER (WHERE mo IN (6, 7, 8))
                     - quantile_cont(df, 0.5) FILTER (WHERE mo IN (1, 2, 12)), 3) AS shift_df
        FROM x GROUP BY 1 ORDER BY 1
    """)

    # Publication-delay check on crawler first_seen_at (2026-11-16..12-04): unedited reviews first
    # seen between 05:00-06:59 UTC (after midnight EST) still carry the previous day's date; new
    # dates begin appearing ~07:00 UTC (~2h moderation/publication hold).
    pub_delay_rows = query_rows(con, """
        SELECT EXTRACT(HOUR FROM first_seen_at AT TIME ZONE 'UTC')::INT AS utc_hour,
               count(*) AS total,
               count(*) FILTER (WHERE reviewed_on = CAST(first_seen_at AT TIME ZONE 'UTC' AS DATE) - INTERVAL 1 DAY) AS prev_day,
               count(*) FILTER (WHERE reviewed_on = CAST(first_seen_at AT TIME ZONE 'UTC' AS DATE)) AS same_day
        FROM reviews
        WHERE NOT edited
          AND first_seen_at >= TIMESTAMPTZ '2026-11-16 00:00:00+00'
          AND reviewed_on IN (
              CAST(first_seen_at AT TIME ZONE 'UTC' AS DATE),
              CAST(first_seen_at AT TIME ZONE 'UTC' AS DATE) - INTERVAL 1 DAY
          )
        GROUP BY 1
        HAVING utc_hour BETWEEN 4 AND 8
        ORDER BY 1
    """)

    con.execute("""
        CREATE OR REPLACE TEMP TABLE rev_clock AS
        SELECT
            p.*,
            b.d AS id_date,
            (p.id - b.start_id) / NULLIF(b.end_id - b.start_id, 0) AS day_frac,
            date_diff('day', b.d, p.reviewed_on) AS date_shift_days,
            COALESCE(ad.dev_key, '?' || p.app_handle) AS dev_key,
            COALESCE(NULLIF(m.network, -1), m.synced_network) AS net_id,
            m.is_core,
            (m.store IS NOT NULL) AS is_tier1
        FROM period p
        ASOF JOIN daily_id_bounds b ON p.id >= b.start_id
        LEFT JOIN app_dev ad ON ad.app_handle = p.app_handle
        LEFT JOIN mem m ON m.store = p.store
        WHERE p.id <= b.end_id + 100
    """)

    all_t1_orig_dates = dict(con.execute(f"""
        SELECT r.id, b.d
        FROM rs r
        JOIN mem m USING (store)
        ASOF JOIN daily_id_bounds b ON r.id >= b.start_id
        WHERE r.reviewed_on >= '{SINCE}' AND r.id <= b.end_id + 100
    """).fetchall())

    bin_sql = ", ".join(
        f"round(100.0 * count(*) FILTER (WHERE day_frac >= {k/6:.6f} AND day_frac < {(k+1)/6:.6f} + {1e-9 if k==5 else 0}) / NULLIF(count(*), 0), 1) AS b{k}"
        for k in range(6)
    )
    baseline_countries = {}
    for ctry in ("United States", "United Kingdom", "Pakistan", "China", "Hong Kong SAR", "Bangladesh", "India"):
        r = query_one(con, f"""
            SELECT count(*) AS n, {bin_sql}
            FROM rev_clock
            WHERE NOT is_tier1 AND NOT edited AND date_shift_days = 0
              AND day_frac BETWEEN 0 AND 1 AND country = ?
        """, [ctry])
        sd_r = query_one(con, """
            WITH sd_c AS (
                SELECT store, id_date, median(day_frac) AS df
                FROM rev_clock
                WHERE NOT is_tier1 AND NOT edited AND date_shift_days = 0
                  AND day_frac BETWEEN 0 AND 1 AND country = ? AND NOT default_name
                GROUP BY 1, 2
            )
            SELECT count(*) AS store_days,
                   round(100.0 * count(*) FILTER (WHERE df < 1.0/3.0) / NULLIF(count(*), 0), 1) AS sd_early,
                   round(100.0 * count(*) FILTER (WHERE df >= 0.5 AND df < 5.0/6.0) / NULLIF(count(*), 0), 1) AS sd_peak,
                   round(100.0 * count(*) FILTER (WHERE df >= 5.0/6.0 OR df < 1.0/3.0) / NULLIF(count(*), 0), 1) AS sd_asia
            FROM sd_c
        """, [ctry])
        baseline_countries[ctry] = {
            "n": r["n"],
            "bins_sixth_day": [r[f"b{k}"] or 0.0 for k in range(6)],
            "pct_early_third": round((r["b0"] or 0.0) + (r["b1"] or 0.0), 1),
            "pct_midday_peak": round((r["b3"] or 0.0) + (r["b4"] or 0.0), 1),
            "pct_asia_window": round((r["b5"] or 0.0) + (r["b0"] or 0.0) + (r["b1"] or 0.0), 1),
            "store_days": sd_r["store_days"],
            "sd_pct_early_third": sd_r["sd_early"] or 0.0,
            "sd_pct_midday_peak": sd_r["sd_peak"] or 0.0,
            "sd_pct_asia_window": sd_r["sd_asia"] or 0.0,
        }

    # Per-network US clock:
    #   (a) store-day level (1 independent observation per US store per active day) vs ordinary US store-days;
    #   (b) target-developer level (strictly developers in `target_lookup[nid]`, NEVER Judge.me/Shopify).
    tz_by_net = []
    for nid in range(len(networks)):
        bins_r = query_one(con, f"""
            SELECT count(*) AS n, {bin_sql}
            FROM rev_clock
            WHERE net_id = ? AND country = 'United States'
              AND NOT edited AND date_shift_days = 0 AND day_frac BETWEEN 0 AND 1
        """, [nid])
        sd_n = query_one(con, """
            WITH sd_u AS (
                SELECT store, id_date, median(day_frac) AS df
                FROM rev_clock
                WHERE net_id = ? AND country = 'United States'
                  AND NOT edited AND date_shift_days = 0 AND day_frac BETWEEN 0 AND 1
                GROUP BY 1, 2
            )
            SELECT count(DISTINCT store) AS us_stores,
                   count(*) AS us_store_days,
                   round(100.0 * count(*) FILTER (WHERE df < 1.0/3.0) / NULLIF(count(*), 0), 1) AS sd_early,
                   round(100.0 * count(*) FILTER (WHERE df >= 0.5 AND df < 5.0/6.0) / NULLIF(count(*), 0), 1) AS sd_peak,
                   round(100.0 * count(*) FILTER (WHERE df >= 5.0/6.0 OR df < 1.0/3.0) / NULLIF(count(*), 0), 1) AS sd_asia
            FROM sd_u
        """, [nid])
        tdevs = sorted(target_lookup.get(nid, {}).keys())
        con.execute("CREATE OR REPLACE TEMP TABLE _tz_td (dev_key VARCHAR)")
        if tdevs:
            con.executemany("INSERT INTO _tz_td VALUES (?)", [(d,) for d in tdevs])
        td_r = query_one(con, """
            WITH us_td AS (
                SELECT r.store, r.is_tier1, r.net_id, r.id_date, median(r.day_frac) AS df
                FROM rev_clock r JOIN _tz_td USING (dev_key)
                WHERE r.country = 'United States' AND NOT r.edited AND r.date_shift_days = 0
                  AND r.day_frac BETWEEN 0 AND 1 AND (r.net_id = ? OR NOT r.is_tier1)
                GROUP BY 1, 2, 3, 4
            )
            SELECT
                count(*) FILTER (WHERE net_id = ?) AS net_sd,
                count(DISTINCT store) FILTER (WHERE net_id = ?) AS net_stores,
                round(100.0 * count(*) FILTER (WHERE net_id = ? AND df < 1.0/3.0) / NULLIF(count(*) FILTER (WHERE net_id = ?), 0), 1) AS net_early,
                round(100.0 * count(*) FILTER (WHERE net_id = ? AND df >= 0.5 AND df < 5.0/6.0) / NULLIF(count(*) FILTER (WHERE net_id = ?), 0), 1) AS net_peak,
                round(100.0 * count(*) FILTER (WHERE net_id = ? AND (df >= 5.0/6.0 OR df < 1.0/3.0)) / NULLIF(count(*) FILTER (WHERE net_id = ?), 0), 1) AS net_asia,
                count(*) FILTER (WHERE NOT is_tier1) AS oth_sd,
                count(DISTINCT store) FILTER (WHERE NOT is_tier1) AS oth_stores,
                round(100.0 * count(*) FILTER (WHERE NOT is_tier1 AND df < 1.0/3.0) / NULLIF(count(*) FILTER (WHERE NOT is_tier1), 0), 1) AS oth_early,
                round(100.0 * count(*) FILTER (WHERE NOT is_tier1 AND df >= 0.5 AND df < 5.0/6.0) / NULLIF(count(*) FILTER (WHERE NOT is_tier1), 0), 1) AS oth_peak,
                round(100.0 * count(*) FILTER (WHERE NOT is_tier1 AND (df >= 5.0/6.0 OR df < 1.0/3.0)) / NULLIF(count(*) FILTER (WHERE NOT is_tier1), 0), 1) AS oth_asia
            FROM us_td
        """, [nid] * 9)
        tz_by_net.append({
            "network_id": nid,
            "us_reviews": bins_r["n"],
            "us_stores": sd_n["us_stores"],
            "us_store_days": sd_n["us_store_days"],
            "bins_sixth_day": [bins_r[f"b{k}"] or 0.0 for k in range(6)],
            "pct_early_third": round((bins_r["b0"] or 0.0) + (bins_r["b1"] or 0.0), 1),
            "pct_midday_peak": round((bins_r["b3"] or 0.0) + (bins_r["b4"] or 0.0), 1),
            "pct_asia_window": round((bins_r["b5"] or 0.0) + (bins_r["b0"] or 0.0) + (bins_r["b1"] or 0.0), 1),
            "sd_pct_early_third": sd_n["sd_early"] or 0.0,
            "sd_pct_midday_peak": sd_n["sd_peak"] or 0.0,
            "sd_pct_asia_window": sd_n["sd_asia"] or 0.0,
            "target_devs_control": {
                "target_devs_count": len(tdevs),
                "net_store_days": td_r["net_sd"],
                "net_stores": td_r["net_stores"],
                "net_pct_early_third": td_r["net_early"] or 0.0,
                "net_pct_midday_peak": td_r["net_peak"] or 0.0,
                "net_pct_asia_window": td_r["net_asia"] or 0.0,
                "other_store_days": td_r["oth_sd"],
                "other_stores": td_r["oth_stores"],
                "other_pct_early_third": td_r["oth_early"] or 0.0,
                "other_pct_midday_peak": td_r["oth_peak"] or 0.0,
                "other_pct_asia_window": td_r["oth_asia"] or 0.0,
            },
        })

    intra_ctrl = query_rows(con, f"""
        WITH st3 AS (SELECT store FROM sd GROUP BY 1 HAVING count(*) >= 3),
        seq AS (
            SELECT r.store, r.is_tier1, r.id, r.dev_key, r.id_date,
                   lag(r.id) OVER (PARTITION BY r.store ORDER BY r.id) AS prev_id,
                   lag(r.dev_key) OVER (PARTITION BY r.store ORDER BY r.id) AS prev_dev,
                   lag(r.id_date) OVER (PARTITION BY r.store ORDER BY r.id) AS prev_date
            FROM rev_clock r JOIN st3 USING (store)
        ),
        gaps AS (SELECT *, (id - prev_id) AS did FROM seq WHERE prev_id IS NOT NULL AND dev_key <> prev_dev)
        SELECT is_tier1,
               count(*) AS n_gaps,
               count(*) FILTER (WHERE did <= {rapid_max_did}) AS le5,
               round(100.0 * count(*) FILTER (WHERE did <= {rapid_max_did}) / NULLIF(count(*), 0), 2) AS pct_le5,
               count(*) FILTER (WHERE did <= 15) AS le15,
               round(100.0 * count(*) FILTER (WHERE did <= 15) / NULLIF(count(*), 0), 2) AS pct_le15,
               round(median(did) FILTER (WHERE id_date = prev_date), 1) AS med_did_sameday
        FROM gaps GROUP BY 1 ORDER BY 1 DESC
    """)
    intra_by_net = query_rows(con, f"""
        WITH seq AS (
            SELECT store, net_id, id, dev_key, id_date,
                   lag(id) OVER (PARTITION BY store ORDER BY id) AS prev_id,
                   lag(dev_key) OVER (PARTITION BY store ORDER BY id) AS prev_dev,
                   lag(id_date) OVER (PARTITION BY store ORDER BY id) AS prev_date
            FROM rev_clock WHERE is_tier1
        ),
        gaps AS (SELECT *, (id - prev_id) AS did FROM seq WHERE prev_id IS NOT NULL AND dev_key <> prev_dev)
        SELECT net_id AS network_id,
               count(*) AS n_gaps,
               count(*) FILTER (WHERE did <= {rapid_max_did}) AS le5,
               round(100.0 * count(*) FILTER (WHERE did <= {rapid_max_did}) / NULLIF(count(*), 0), 1) AS pct_le5,
               count(*) FILTER (WHERE did <= 15) AS le15,
               round(100.0 * count(*) FILTER (WHERE did <= 15) / NULLIF(count(*), 0), 1) AS pct_le15,
               count(*) FILTER (WHERE id_date = prev_date) AS sameday_gaps,
               round(median(did) FILTER (WHERE id_date = prev_date), 1) AS med_did_sameday
        FROM gaps GROUP BY 1 ORDER BY 1
    """)

    intra_rapid_rev_did: dict[int, int] = {}
    intra_rapid_stores: set[str] = set()
    for rid, pid, store, did in con.execute(f"""
        WITH seq AS (
            SELECT id, store, dev_key,
                   lag(id) OVER (PARTITION BY store ORDER BY id) AS pid,
                   lag(dev_key) OVER (PARTITION BY store ORDER BY id) AS pdev
            FROM rev_clock WHERE is_tier1
        )
        SELECT id, pid, store, (id - pid) AS did
        FROM seq WHERE pid IS NOT NULL AND dev_key <> pdev AND (id - pid) <= {rapid_max_did}
    """).fetchall():
        intra_rapid_stores.add(store)
        for x in (rid, pid):
            if x not in intra_rapid_rev_did or did < intra_rapid_rev_did[x]:
                intra_rapid_rev_did[x] = int(did)

    cross_stats_rows = query_rows(con, f"""
        WITH app_vol AS (SELECT app_handle, count(*) AS app_n FROM rev_clock GROUP BY 1),
        seq AS (
            SELECT r.app_handle, r.id, r.store, r.is_tier1, r.id_date,
                   lag(r.id) OVER (PARTITION BY r.app_handle ORDER BY r.id) AS prev_id,
                   lag(r.store) OVER (PARTITION BY r.app_handle ORDER BY r.id) AS prev_store,
                   lag(r.is_tier1) OVER (PARTITION BY r.app_handle ORDER BY r.id) AS prev_t1,
                   lag(r.id_date) OVER (PARTITION BY r.app_handle ORDER BY r.id) AS prev_date
            FROM rev_clock r JOIN app_vol av USING (app_handle) WHERE av.app_n <= {SMALL_APP}
        ),
        pairs AS (SELECT *, (id - prev_id) AS did FROM seq WHERE prev_id IS NOT NULL AND store <> prev_store)
        SELECT
            CASE WHEN is_tier1 AND prev_t1 THEN 'both_tier1'
                 WHEN is_tier1 OR prev_t1 THEN 'one_tier1'
                 ELSE 'neither_tier1' END AS pair_type,
            count(*) AS n_pairs,
            count(*) FILTER (WHERE did = 1) AS eq1,
            round(100.0 * count(*) FILTER (WHERE did = 1) / NULLIF(count(*), 0), 2) AS pct_eq1,
            count(*) FILTER (WHERE did <= {rapid_max_did}) AS le5,
            round(100.0 * count(*) FILTER (WHERE did <= {rapid_max_did}) / NULLIF(count(*), 0), 2) AS pct_le5,
            count(*) FILTER (WHERE did <= 15) AS le15,
            round(100.0 * count(*) FILTER (WHERE did <= 15) / NULLIF(count(*), 0), 2) AS pct_le15,
            count(*) FILTER (WHERE id_date = prev_date) AS same_day,
            round(100.0 * count(*) FILTER (WHERE did <= 15 AND id_date = prev_date) / NULLIF(count(*) FILTER (WHERE id_date = prev_date), 0), 1) AS pct_le15_given_sameday
        FROM pairs GROUP BY 1 ORDER BY 1
    """)
    cross_by_type = {r["pair_type"]: r for r in cross_stats_rows}

    cross_b2b_rev_did: dict[int, int] = {}
    cross_b2b_stores: set[str] = set()
    for rid, pid, st1, st2, did in con.execute(f"""
        WITH sm AS (SELECT app_handle FROM rev_clock GROUP BY 1 HAVING count(*) <= {SMALL_APP}),
        seq AS (
            SELECT r.app_handle, r.id, r.store, r.net_id,
                   lag(r.id) OVER (PARTITION BY r.app_handle ORDER BY r.id) AS pid,
                   lag(r.store) OVER (PARTITION BY r.app_handle ORDER BY r.id) AS pstore,
                   lag(r.net_id) OVER (PARTITION BY r.app_handle ORDER BY r.id) AS pnet
            FROM rev_clock r JOIN sm USING (app_handle) WHERE r.is_tier1
        )
        SELECT id, pid, store, pstore, (id - pid) AS did
        FROM seq WHERE pid IS NOT NULL AND store <> pstore AND net_id = pnet AND (id - pid) <= {rapid_max_did}
    """).fetchall():
        cross_b2b_stores.add(st1)
        cross_b2b_stores.add(st2)
        for x in (rid, pid):
            if x not in cross_b2b_rev_did or did < cross_b2b_rev_did[x]:
                cross_b2b_rev_did[x] = int(did)

    t1_clock_rows = con.execute("""
        SELECT id, store, id_date, dev_key, net_id
        FROM rev_clock WHERE is_tier1 AND day_frac BETWEEN 0 AND 1
        ORDER BY id
    """).fetchall()
    day_ids_map: dict[datetime.date, list[int]] = collections.defaultdict(list)
    for rid, d in con.execute("SELECT id, id_date FROM rev_clock WHERE day_frac BETWEEN 0 AND 1 ORDER BY id").fetchall():
        day_ids_map[d].append(rid)
    day_ids_arr = {d: np.array(v, dtype=np.int64) for d, v in day_ids_map.items()}

    def _scan_pods(revs_list, collect_details: bool = False):
        rsorted = sorted(revs_list, key=lambda x: x[0])
        pair_all: dict[tuple[str, str], set] = collections.defaultdict(set)
        pair_dd: dict[tuple[str, str], set] = collections.defaultdict(set)
        pair_dids: dict[tuple[str, str], list[int]] = collections.defaultdict(list) if collect_details else {}
        pair_net: dict[tuple[str, str], int] = {}
        n = len(rsorted)
        for i in range(n):
            id_i, s_i, d_i, dk_i, net_i = rsorted[i]
            j = i + 1
            while j < n and rsorted[j][0] - id_i <= pod_max_did:
                id_j, s_j, d_j, dk_j, net_j = rsorted[j]
                if s_i != s_j and net_i == net_j:
                    key = (s_i, s_j) if s_i < s_j else (s_j, s_i)
                    pair_all[key].add(d_i)
                    pair_net[key] = int(net_i)
                    if dk_i != dk_j:
                        pair_dd[key].add(d_i)
                    if collect_details:
                        pair_dids[key].append(int(id_j - id_i))
                j += 1
        kept = {k for k, ds in pair_all.items() if len(ds) >= pod_min_days}
        n_dd = sum(1 for k in kept if len(pair_dd[k]) >= pod_min_days)
        n_5d = sum(1 for k in kept if len(pair_all[k]) >= 5)
        stores_in = {s for k in kept for s in k}
        by_net_counts: dict[int, int] = collections.Counter()
        by_net_dd: dict[int, int] = collections.Counter()
        by_net_5d: dict[int, int] = collections.Counter()
        for k in kept:
            nid_k = pair_net[k]
            by_net_counts[nid_k] += 1
            if len(pair_dd[k]) >= pod_min_days:
                by_net_dd[nid_k] += 1
            if len(pair_all[k]) >= 5:
                by_net_5d[nid_k] += 1
        if not collect_details:
            return len(kept), n_dd, n_5d, len(stores_in), by_net_counts
        rows = []
        for k in sorted(kept, key=lambda kk: (-len(pair_all[kk]), -len(pair_dd[kk]), sum(pair_dids[kk]) / len(pair_dids[kk]), kk)):
            rows.append({
                "network_id": pair_net[k],
                "store_1": k[0],
                "store_2": k[1],
                "country_1": k[0].split(" @ ")[-1],
                "country_2": k[1].split(" @ ")[-1],
                "distinct_days": len(pair_all[k]),
                "diff_dev_days": len(pair_dd[k]),
                "events": len(pair_dids[k]),
                "avg_did": round(sum(pair_dids[k]) / len(pair_dids[k]), 1),
                "min_did": min(pair_dids[k]),
            })
        return len(kept), n_dd, n_5d, len(stores_in), rows, stores_in, by_net_counts, by_net_dd, by_net_5d

    obs_pairs, obs_dd, obs_5d, obs_pod_stores, pod_rows, pod_store_set, obs_by_net, obs_dd_by_net, obs_5d_by_net = _scan_pods(t1_clock_rows, collect_details=True)
    pod_graph = nx.Graph()
    pod_graph.add_edges_from((r["store_1"], r["store_2"]) for r in pod_rows)
    pod_comps = sorted(nx.connected_components(pod_graph), key=lambda c: (-len(c), sorted(c)[0]))
    pod_partner_count = {s: pod_graph.degree(s) for s in pod_graph.nodes()}

    revs_by_date: dict[datetime.date, list[int]] = collections.defaultdict(list)
    revs_by_net_date: dict[tuple[int, datetime.date], list[tuple]] = collections.defaultdict(list)
    for idx, r in enumerate(t1_clock_rows):
        revs_by_date[r[2]].append(idx)
        revs_by_net_date[(r[4], r[2])].append(r)
    rng = np.random.default_rng(20261204)
    null_p, null_dd, null_5d = [], [], []
    for _ in range(pod_shuffles):
        sim = list(t1_clock_rows)
        for d in sorted(revs_by_date):
            idxs = revs_by_date[d]
            pool = day_ids_arr[d]
            sampled = rng.choice(pool, size=len(idxs), replace=(len(idxs) > len(pool)))
            for idx, new_id in zip(idxs, sampled):
                r = t1_clock_rows[idx]
                sim[idx] = (int(new_id), r[1], r[2], r[3], r[4])
        np_, ndd_, n5_, _, _ = _scan_pods(sim, collect_details=False)
        null_p.append(np_)
        null_dd.append(ndd_)
        null_5d.append(n5_)

    # Schedule-preserving nulls (200 trials each): keep each network's exact intra-day ID timestamps
    # fixed and permute only which stores occupy them (both store-day intact and slot-level).
    sched_trials = 200
    rng_sched = np.random.default_rng(20261209)
    n_nets_val = len(networks)
    intact_all, slot_all = [], []
    intact_by_net: dict[int, list[int]] = {k: [] for k in range(n_nets_val)}
    slot_by_net: dict[int, list[int]] = {k: [] for k in range(n_nets_val)}
    sorted_nd_keys = sorted(revs_by_net_date.keys())
    for _ in range(sched_trials):
        sim_intact, sim_slot = [], []
        for nd_k in sorted_nd_keys:
            grp = revs_by_net_date[nd_k]
            uniq_st = sorted({r[1] for r in grp})
            if len(uniq_st) > 1:
                mp = dict(zip(uniq_st, rng_sched.permutation(uniq_st)))
                for r in grp:
                    sim_intact.append((r[0], mp[r[1]], r[2], r[3], r[4]))
            else:
                sim_intact.extend(grp)
            if len(grp) > 1:
                perm_l = rng_sched.permutation([r[1] for r in grp])
                for r, new_st in zip(grp, perm_l):
                    sim_slot.append((r[0], str(new_st), r[2], r[3], r[4]))
            else:
                sim_slot.extend(grp)
        pi_tot, _, _, _, pi_bn = _scan_pods(sim_intact, collect_details=False)
        ps_tot, _, _, _, ps_bn = _scan_pods(sim_slot, collect_details=False)
        intact_all.append(pi_tot)
        slot_all.append(ps_tot)
        for k in range(n_nets_val):
            intact_by_net[k].append(pi_bn.get(k, 0))
            slot_by_net[k].append(ps_bn.get(k, 0))

    unedited_later = query_one(con, """
        SELECT count(*) AS total_unedited,
               count(*) FILTER (WHERE date_shift_days > 0) AS later_any,
               count(*) FILTER (WHERE date_shift_days > 1) AS later_gt1d
        FROM rev_clock WHERE NOT edited
    """)

    # Edited-review recovery across BOTH:
    #   (a) reviews originally posted in 2025+ (apples-to-apples with 2025+ Tier 1 stores), AND
    #   (b) all 2025+ live reviews including pre-2025 reviews edited in 2025+ (all-year ID bounds).
    con.execute("""
        CREATE OR REPLACE TEMP TABLE daily_id_bounds_all AS
        WITH raw AS (
            SELECT reviewed_on AS d, quantile_cont(id, 0.50) AS q50
            FROM reviews WHERE NOT edited GROUP BY 1
        ),
        w AS (
            SELECT d, q50, lag(q50) OVER (ORDER BY d) AS pm, lead(q50) OVER (ORDER BY d) AS nm FROM raw
        ),
        in_seq AS (
            SELECT r.id, r.reviewed_on AS d FROM reviews r JOIN w ON w.d = r.reviewed_on
            WHERE NOT r.edited
              AND (w.pm IS NULL OR r.id >= w.pm - 2000)
              AND (w.nm IS NULL OR r.id <= w.nm + 2000)
        ),
        b AS (
            SELECT d, quantile_disc(id, 0.005) AS p005, quantile_disc(id, 0.995) AS p995
            FROM in_seq GROUP BY 1
        )
        SELECT d,
               COALESCE((lag(p995) OVER (ORDER BY d) + p005) / 2.0, p005) AS start_id,
               COALESCE((p995 + lead(p005) OVER (ORDER BY d)) / 2.0, p995) AS end_id
        FROM b
    """)
    ed_stats_orig25 = query_rows(con, """
        SELECT is_tier1,
               count(*) AS n,
               count(*) FILTER (WHERE edited) AS n_edited,
               round(100.0 * count(*) FILTER (WHERE edited) / NULLIF(count(*), 0), 2) AS pct_edited,
               count(*) FILTER (WHERE rating = 1) AS n_1star,
               count(*) FILTER (WHERE rating = 1 AND edited AND date_shift_days >= 14) AS n_1star_shift_14p,
               round(100.0 * count(*) FILTER (WHERE rating = 1 AND edited AND date_shift_days >= 14) / NULLIF(count(*) FILTER (WHERE rating = 1), 0), 1) AS pct_1star_shift_14p
        FROM rev_clock GROUP BY 1 ORDER BY 1 DESC
    """)
    ed_stats_all = query_rows(con, """
        WITH x AS (
            SELECT p.rating, p.edited, p.reviewed_on, (m.store IS NOT NULL) AS is_tier1,
                   b.d AS orig_d, date_diff('day', b.d, p.reviewed_on) AS date_shift_days
            FROM period p
            LEFT JOIN mem m ON m.store = p.store
            ASOF JOIN daily_id_bounds_all b ON p.id >= b.start_id
        )
        SELECT is_tier1,
               count(*) AS n,
               count(*) FILTER (WHERE edited) AS n_edited,
               round(100.0 * count(*) FILTER (WHERE edited) / NULLIF(count(*), 0), 2) AS pct_edited,
               count(*) FILTER (WHERE rating = 1) AS n_1star,
               count(*) FILTER (WHERE rating = 1 AND edited AND date_shift_days >= 14) AS n_1star_shift_14p,
               round(100.0 * count(*) FILTER (WHERE rating = 1 AND edited AND date_shift_days >= 14) / NULLIF(count(*) FILTER (WHERE rating = 1), 0), 1) AS pct_1star_shift_14p
        FROM x GROUP BY 1 ORDER BY 1 DESC
    """)
    said_sql = ", ".join(str(i) for i in SAID_SO)
    conf_shifts = query_rows(con, f"""
        SELECT r.id AS review_id, r.store, r.app_handle, r.edited,
               b.d AS orig_id_date, r.reviewed_on,
               date_diff('day', b.d, r.reviewed_on) AS delay_days
        FROM rs r
        ASOF JOIN daily_id_bounds b ON r.id >= b.start_id
        WHERE r.id IN ({said_sql}) AND r.id <= b.end_id + 100
        ORDER BY r.id
    """)

    # Distinct-store-day off-hours US marker: collapse each US store's same-day reviews to one median
    # day_frac per active day (so one late-night session of 5 reviews can never trigger it), require
    # >= 4 distinct active days, and test exact binomial tail against ordinary US store-days.
    us_sd_base = con.execute("""
        WITH sd_u AS (
            SELECT store, is_tier1, id_date, median(day_frac) AS df
            FROM rev_clock
            WHERE country = 'United States' AND NOT edited AND date_shift_days = 0
              AND day_frac BETWEEN 0 AND 1 AND NOT default_name
            GROUP BY 1, 2, 3
        )
        SELECT count(*) FILTER (WHERE df < 1.0/3.0) * 1.0 / NULLIF(count(*), 0),
               count(*) FILTER (WHERE df >= 5.0/6.0 OR df < 1.0/3.0) * 1.0 / NULLIF(count(*), 0)
        FROM sd_u WHERE NOT is_tier1
    """).fetchone()
    p0_early, p0_asia = float(us_sd_base[0] or 0.165), float(us_sd_base[1] or 0.399)

    def _binom_tail(k: int, n: int, p: float) -> float:
        return sum(math.comb(n, j) * (p ** j) * ((1.0 - p) ** (n - j)) for j in range(k, n + 1))

    us_cand_all = con.execute(f"""
        WITH sd_u AS (
            SELECT store, is_tier1, id_date, median(day_frac) AS df
            FROM rev_clock
            WHERE country = 'United States' AND NOT edited AND date_shift_days = 0
              AND day_frac BETWEEN 0 AND 1 AND NOT default_name
            GROUP BY 1, 2, 3
        )
        SELECT store, is_tier1, count(*) AS n_days,
               count(*) FILTER (WHERE df < 1.0/3.0) AS n_early,
               count(*) FILTER (WHERE df >= 0.5 AND df < 5.0/6.0) AS n_peak,
               count(*) FILTER (WHERE df >= 5.0/6.0 OR df < 1.0/3.0) AS n_asia
        FROM sd_u GROUP BY 1, 2 HAVING count(*) >= {offhours_min_days}
    """).fetchall()
    offhours_us_map: dict[str, dict] = {}
    offhours_oth_set: set[str] = set()
    for st, is_t1, nd, ne, np_, na in us_cand_all:
        if _binom_tail(ne, nd, p0_early) < 0.005 or (_binom_tail(na, nd, p0_asia) < 0.01 and np_ == 0):
            if is_t1:
                offhours_us_map[st] = {
                    "store": st,
                    "n_us_days": nd,
                    "pct_early_third": round(100.0 * ne / nd, 1),
                    "pct_midday_peak": round(100.0 * np_ / nd, 1),
                    "pct_asia_window": round(100.0 * na / nd, 1),
                }
            else:
                offhours_oth_set.add(st)

    # Like-for-like, activity-stratified comparison on the EXACT SAME 3 behavioral/ID markers
    # defined identically on Tier 1 and ordinary stores: rapid_multi_dev, back_to_back_app, off_hours_us.
    oth_rapid_set = {
        r[0] for r in con.execute(f"""
            WITH seq AS (
                SELECT store, id, dev_key,
                       lag(id) OVER (PARTITION BY store ORDER BY id) AS pid,
                       lag(dev_key) OVER (PARTITION BY store ORDER BY id) AS pdev
                FROM rev_clock WHERE NOT is_tier1 AND NOT default_name
            )
            SELECT DISTINCT store FROM seq WHERE pid IS NOT NULL AND dev_key <> pdev AND (id - pid) <= {rapid_max_did}
        """).fetchall()
    }
    oth_b2b_set: set[str] = set()
    for st1, st2 in con.execute(f"""
        WITH sm AS (SELECT app_handle FROM rev_clock GROUP BY 1 HAVING count(*) <= {SMALL_APP}),
        seq AS (
            SELECT r.app_handle, r.id, r.store,
                   lag(r.id) OVER (PARTITION BY r.app_handle ORDER BY r.id) AS pid,
                   lag(r.store) OVER (PARTITION BY r.app_handle ORDER BY r.id) AS pstore
            FROM rev_clock r JOIN sm USING (app_handle) WHERE NOT r.is_tier1 AND NOT r.default_name
        )
        SELECT store, pstore FROM seq WHERE pid IS NOT NULL AND store <> pstore AND (id - pid) <= {rapid_max_did}
    """).fetchall():
        oth_b2b_set.add(st1)
        oth_b2b_set.add(st2)

    t1_all_set = {r[0] for r in con.execute("SELECT store FROM mem").fetchall()}
    oth_st3 = [s for s, k in store_k.items() if k >= 3 and s not in t1_all_set]
    t1_st3 = [s for s in t1_all_set if store_k.get(s, 0) >= 3]
    activity_buckets = [
        ("3", lambda k: k == 3),
        ("4-5", lambda k: 4 <= k <= 5),
        ("6-10", lambda k: 6 <= k <= 10),
        ("11+", lambda k: k >= 11),
        ("All 3+", lambda k: k >= 3),
    ]
    like_for_like_3m = []
    for lbl, fn in activity_buckets:
        ts = [s for s in t1_st3 if fn(store_k[s])]
        os = [s for s in oth_st3 if fn(store_k[s])]
        t1_1 = sum(1 for s in ts if (s in intra_rapid_stores) + (s in cross_b2b_stores) + (s in offhours_us_map) >= 1)
        t1_2 = sum(1 for s in ts if (s in intra_rapid_stores) + (s in cross_b2b_stores) + (s in offhours_us_map) >= 2)
        o_1 = sum(1 for s in os if (s in oth_rapid_set) + (s in oth_b2b_set) + (s in offhours_oth_set) >= 1)
        o_2 = sum(1 for s in os if (s in oth_rapid_set) + (s in oth_b2b_set) + (s in offhours_oth_set) >= 2)
        like_for_like_3m.append({
            "bucket": lbl,
            "tier1_stores": len(ts),
            "tier1_1p": t1_1,
            "tier1_1p_pct": round(100.0 * t1_1 / len(ts), 1) if ts else 0.0,
            "tier1_2p": t1_2,
            "tier1_2p_pct": round(100.0 * t1_2 / len(ts), 1) if ts else 0.0,
            "ordinary_stores": len(os),
            "ordinary_1p": o_1,
            "ordinary_1p_pct": round(100.0 * o_1 / len(os), 2) if os else 0.0,
            "ordinary_2p": o_2,
            "ordinary_2p_pct": round(100.0 * o_2 / len(os), 2) if os else 0.0,
        })

    said_stores = {r[0] for r in con.execute(f"SELECT DISTINCT store FROM rs WHERE id IN ({said_sql})").fetchall()}
    vc_stores = {r["store_1"] for r in copy_csv_rows if r["identical"]} | {r["store_2"] for r in copy_csv_rows if r["identical"]}

    mem_rows = con.execute("""
        SELECT m.store, COALESCE(NULLIF(m.network, -1), m.synced_network) AS net_id, m.is_core,
               (SELECT count(*) FROM rv WHERE rv.store = m.store) AS live_revs
        FROM mem m
    """).fetchall()

    # Networks where co-firing pair counts clearly exceed schedule-preserving nulls (> 2x null).
    pod_excess_nets = {
        k for k in range(n_nets_val)
        if obs_by_net.get(k, 0) > 2.0 * max(
            float(np.mean(intact_by_net[k])) if intact_by_net[k] else 0.0,
            float(np.mean(slot_by_net[k])) if slot_by_net[k] else 0.0,
            1.0,
        )
    }
    pod_strong_stores = {
        s for r in pod_rows if r["network_id"] in pod_excess_nets for s in (r["store_1"], r["store_2"])
    }

    store_markers: dict[str, list[str]] = {}
    store_strong_markers: dict[str, list[str]] = {}
    store_families: dict[str, list[str]] = {}
    corroborated_stores: set[str] = set()
    any_marker_stores: set[str] = set()
    two_family_stores: set[str] = set()
    by_net_hm: dict[int, dict] = {
        nid: {
            "network_id": nid, "total_stores": 0, "corroborated_stores": 0,
            "any_marker_stores": 0, "two_family_stores": 0,
            "corroborated_reviews": 0, "total_reviews": 0,
        }
        for nid in range(len(networks))
    }
    marker_counts = collections.Counter()
    strong_marker_counts = collections.Counter()
    family_counts = collections.Counter()

    # 6 behavioral/ID markers grouped into 4 evidence families (held out of Stage 1):
    #   (1) confession (explicit unpaid-work complaint), (2) verbatim_copy (identical 5* pair <= 14d),
    #   (3) id_proximity (cofiring_pair | rapid_multi_dev | back_to_back_app), (4) off_hours_us.
    # Public naming (`corroborated`) requires >= 1 high-specificity marker:
    #   confession, verbatim_copy, or cofiring_pair in a network exceeding schedule-preserving nulls.
    for store, nid, is_core, live_revs in mem_rows:
        ms = []
        strong_ms = []
        fams = []
        if store in said_stores:
            ms.append("confession")
            strong_ms.append("confession")
            fams.append("confession")
        if store in vc_stores:
            ms.append("verbatim_copy")
            strong_ms.append("verbatim_copy")
            fams.append("verbatim_copy")
        has_prox = False
        if store in pod_store_set:
            ms.append("cofiring_pair")
            if store in pod_strong_stores:
                strong_ms.append("cofiring_pair")
            has_prox = True
        if store in intra_rapid_stores:
            ms.append("rapid_multi_dev")
            has_prox = True
        if store in cross_b2b_stores:
            ms.append("back_to_back_app")
            has_prox = True
        if has_prox:
            fams.append("id_proximity")
        if store in offhours_us_map:
            ms.append("off_hours_us")
            fams.append("off_hours_us")
        store_markers[store] = ms
        store_strong_markers[store] = strong_ms
        store_families[store] = fams
        for m in ms:
            marker_counts[m] += 1
        for sm in strong_ms:
            strong_marker_counts[sm] += 1
        for f in fams:
            family_counts[f] += 1
        rec = by_net_hm[nid]
        rec["total_stores"] += 1
        rec["total_reviews"] += live_revs
        if len(fams) >= 1:
            any_marker_stores.add(store)
            rec["any_marker_stores"] += 1
        if len(strong_ms) >= 1:
            corroborated_stores.add(store)
            rec["corroborated_stores"] += 1
            rec["corroborated_reviews"] += live_revs
        if len(fams) >= 2:
            two_family_stores.add(store)
            rec["two_family_stores"] += 1

    id_forensics_summary = {
        "calibration": {
            "by_year": cal_yr,
            "monotonic_unedited_2025_plus": mono,
            "date_rollover_tz": "America/Toronto (assumed; consistent with DST check)",
            "dst_check": dst_check,
            "publication_delay_utc": pub_delay_rows,
            "unedited_later_than_id_date": unedited_later,
        },
        "timezone_baseline_countries": baseline_countries,
        "timezone_us_by_network": tz_by_net,
        "intra_store_rapid_3p_devs": {
            "tier1": next((r for r in intra_ctrl if r["is_tier1"]), {}),
            "others": next((r for r in intra_ctrl if not r["is_tier1"]), {}),
            "by_network": intra_by_net,
        },
        "cross_store_b2b_small_apps": cross_by_type,
        "operator_pods": {
            "max_did": pod_max_did,
            "min_days": pod_min_days,
            "shuffles": pod_shuffles,
            "schedule_shuffles": sched_trials,
            "real_pairs": obs_pairs,
            "real_pairs_by_network": {str(k): int(obs_by_net.get(k, 0)) for k in range(n_nets_val)},
            "real_diff_dev_pairs": obs_dd,
            "real_diff_dev_by_network": {str(k): int(obs_dd_by_net.get(k, 0)) for k in range(n_nets_val)},
            "real_5p_day_pairs": obs_5d,
            "real_5p_day_by_network": {str(k): int(obs_5d_by_net.get(k, 0)) for k in range(n_nets_val)},
            "excess_networks": sorted(pod_excess_nets),
            "real_stores": obs_pod_stores,
            "real_pods": len(pod_comps),
            "null_pairs_mean": round(float(np.mean(null_p)), 2),
            "null_pairs_max": int(max(null_p)),
            "null_diff_dev_mean": round(float(np.mean(null_dd)), 2),
            "null_diff_dev_max": int(max(null_dd)),
            "null_5p_day_mean": round(float(np.mean(null_5d)), 2),
            "null_5p_day_max": int(max(null_5d)),
            "sched_intact_null_mean": round(float(np.mean(intact_all)), 2),
            "sched_intact_by_network": {str(k): round(float(np.mean(intact_by_net[k])), 2) for k in range(n_nets_val)},
            "sched_slot_null_mean": round(float(np.mean(slot_all)), 2),
            "sched_slot_by_network": {str(k): round(float(np.mean(slot_by_net[k])), 2) for k in range(n_nets_val)},
            "top_pairs": pod_rows[:12],
        },
        "edited_recovery": {
            "tier1": next((r for r in ed_stats_orig25 if r["is_tier1"]), {}),
            "others": next((r for r in ed_stats_orig25 if not r["is_tier1"]), {}),
            "all_2025_plus": {
                "tier1": next((r for r in ed_stats_all if r["is_tier1"]), {}),
                "others": next((r for r in ed_stats_all if not r["is_tier1"]), {}),
            },
            "confessions_shifted_count": sum(1 for c in conf_shifts if c["delay_days"] and c["delay_days"] >= 1),
            "confessions_total": len(conf_shifts),
            "confessions_max_delay_days": max((c["delay_days"] or 0) for c in conf_shifts) if conf_shifts else 0,
            "confessions": conf_shifts,
        },
    }

    actionable_summary = {
        "marker_counts": dict(marker_counts),
        "strong_marker_counts": dict(strong_marker_counts),
        "family_counts": dict(family_counts),
        "corroborated_stores": len(corroborated_stores),
        "any_marker_stores": len(any_marker_stores),
        "two_family_stores": len(two_family_stores),
        "corroborated_live_reviews": sum(r["corroborated_reviews"] for r in by_net_hm.values()),
        "like_for_like_3m_by_degree": like_for_like_3m,
        "by_network": [by_net_hm[i] for i in range(len(networks))],
    }

    return {
        "summary": id_forensics_summary,
        "actionable": actionable_summary,
        "pod_rows": pod_rows,
        "pod_partner_count": pod_partner_count,
        "store_markers": store_markers,
        "store_strong_markers": store_strong_markers,
        "store_families": store_families,
        "corroborated_stores": corroborated_stores,
        "all_t1_orig_dates": all_t1_orig_dates,
        "intra_rapid_rev_did": intra_rapid_rev_did,
        "cross_b2b_rev_did": cross_b2b_rev_did,
        "offhours_us_map": offhours_us_map,
    }


def _mwu_two_sided_p(xs: list[float], ys: list[float]) -> float | None:
    """Two-sided tie-corrected normal-approximation Mann-Whitney U p-value."""
    a = [x for x in xs if x is not None and not math.isnan(x)]
    b = [y for y in ys if y is not None and not math.isnan(y)]
    n1, n2 = len(a), len(b)
    if n1 < 3 or n2 < 3:
        return None
    comb = sorted([(v, 0) for v in a] + [(v, 1) for v in b], key=lambda t: t[0])
    n_tot = n1 + n2
    ranks = [0.0] * n_tot
    tie_corr = 0.0
    i = 0
    while i < n_tot:
        j = i
        while j + 1 < n_tot and comb[j + 1][0] == comb[i][0]:
            j += 1
        t = j - i + 1
        if t > 1:
            tie_corr += t * (t * t - 1)
        avg_r = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[k] = avg_r
        i = j + 1
    r1 = sum(r for r, (_, g) in zip(ranks, comb) if g == 0)
    u1 = r1 - n1 * (n1 + 1) / 2.0
    mu = n1 * n2 / 2.0
    var = (n1 * n2 / 12.0) * ((n_tot + 1.0) - (tie_corr / (n_tot * (n_tot - 1.0)) if n_tot > 1 else 0.0))
    if var <= 0:
        return 1.0
    z = abs(u1 - mu) / math.sqrt(var)
    return float(math.erfc(z / math.sqrt(2.0)))


def _fmt_p(p: float | None) -> float | None:
    if p is None or math.isnan(p):
        return None
    if p < 1e-4:
        return float(f"{p:.2e}")
    return round(p, 4)


def compute_campaign_analysis(
    con: duckdb.DuckDBPyConnection,
    networks: list[set[str]],
    corroborated_stores: set[str],
    snapshot_last_date: str,
) -> dict:
    """Post-network campaign segmentation, drip-vs-burst cadence, weekend rhythm, install-cohort
    clustering, local non-Tier-1 spillover, and unsupervised boundary check (§7.10).

    Requires `daily_id_bounds`, `period`, `app_dev`, `apps`, and `mem` to be populated in `con`.
    Dates and spacing are strictly downstream of Stage 1 and Stage 2 (never used in detection).
    """
    n_nets = len(networks)
    snap_end = datetime.date.fromisoformat(snapshot_last_date[:10])
    period_floor = datetime.date.fromisoformat(SINCE)
    completed_cutoff = datetime.date.fromisoformat(CAMPAIGN_COMPLETED_CUTOFF)

    # Load app metadata
    app_meta: dict[str, dict] = {}
    for handle, name, dev_name, launched_on, bfs, listing_status in con.execute("""
        SELECT handle, COALESCE(name, handle), COALESCE(developer_name, ''),
               launched_on, COALESCE(built_for_shopify, false), listing_status
        FROM apps
    """).fetchall():
        app_meta[handle] = {
            "app_name": name,
            "developer_name": dev_name,
            "launched_on": launched_on,
            "built_for_shopify": bool(bfs),
            "listed": listing_status == 200,
        }

    # Fetch all 2025+ live reviews with ID-recovered original posting date and intra-day clock
    raw_rows = con.execute("""
        SELECT
            p.id,
            p.app_handle,
            COALESCE(CASE WHEN b.d IS NOT NULL AND p.id <= b.end_id + 100 THEN b.d END, p.reviewed_on) AS id_date,
            CASE
                WHEN b.d IS NOT NULL AND b.end_id > b.start_id AND p.id <= b.end_id + 100
                THEN LEAST(1.0, GREATEST(0.0, (p.id - b.start_id) / (b.end_id - b.start_id)))
                ELSE 0.5
            END AS day_frac,
            p.usage_hours,
            p.rating,
            p.store,
            COALESCE(p.country, '?') AS country,
            p.default_name,
            COALESCE(ad.dev_key, '?' || p.app_handle) AS dev_key,
            COALESCE(NULLIF(m.network, -1), m.synced_network) AS net_id,
            (m.store IS NOT NULL) AS is_tier1
        FROM period p
        ASOF LEFT JOIN daily_id_bounds b ON p.id >= b.start_id
        LEFT JOIN app_dev ad ON ad.app_handle = p.app_handle
        LEFT JOIN mem m ON m.store = p.store
        ORDER BY p.app_handle, id_date, p.id
    """).fetchall()

    # Tuple layout: (rid, id_date, day_frac, t_cont, usage_hours, rating, store, country, default_name, dev_key, net_id, is_tier1)
    all_by_app: dict[str, list[tuple]] = collections.defaultdict(list)
    t1_by_net_app: dict[tuple[int, str], list[tuple]] = collections.defaultdict(list)
    t1_by_net_dev: dict[tuple[int, str], list[tuple]] = collections.defaultdict(list)
    t1_apps: set[str] = set()
    t1_total_by_net: collections.Counter[int] = collections.Counter()

    # Day-of-week & Network 2 Asia-window shift counters
    dow_counts: dict[str, collections.Counter[int]] = {
        "net0": collections.Counter(),
        "net1": collections.Counter(),
        "organic_all": collections.Counter(),
        "organic_us": collections.Counter(),
    }
    net2_dow_by_band: dict[str, collections.Counter[int]] = {
        "early_third": collections.Counter(),
        "mid": collections.Counter(),
        "late_sixth": collections.Counter(),
    }

    for row in raw_rows:
        rid, ah, id_d, df, uh, rating, store, country, def_name, dev_key, net_id, is_t1 = row
        t_cont = id_d.toordinal() + float(df)
        rec = (rid, id_d, float(df), t_cont, float(uh) if uh is not None else None, int(rating), store, country, bool(def_name), dev_key, int(net_id) if net_id is not None else -1, bool(is_t1))
        all_by_app[ah].append(rec)
        if is_t1:
            t1_apps.add(ah)
            t1_by_net_app[(rec[10], ah)].append(rec)
            t1_by_net_dev[(rec[10], dev_key)].append(rec)
            t1_total_by_net[rec[10]] += 1
            wd = id_d.weekday()
            if rec[10] == 0:
                dow_counts["net0"][wd] += 1
            elif rec[10] == 1:
                dow_counts["net1"][wd] += 1
                if df < 1.0 / 3.0:
                    net2_dow_by_band["early_third"][wd] += 1
                elif df < 5.0 / 6.0:
                    net2_dow_by_band["mid"][wd] += 1
                else:
                    net2_dow_by_band["late_sixth"][wd] += 1

    # Populate organic DOW strictly on apps with zero Tier 1 reviews
    for ah, revs in all_by_app.items():
        if ah in t1_apps:
            continue
        for rec in revs:
            wd = rec[1].weekday()
            dow_counts["organic_all"][wd] += 1
            if rec[7] == "United States":
                dow_counts["organic_us"][wd] += 1

    def split_waves(revs: list[tuple], gap_days: int) -> list[list[tuple]]:
        if not revs:
            return []
        ordered = sorted(revs, key=lambda r: (r[1], r[0]))
        waves: list[list[tuple]] = []
        cur = [ordered[0]]
        for r in ordered[1:]:
            if (r[1] - cur[-1][1]).days >= gap_days:
                waves.append(cur)
                cur = [r]
            else:
                cur.append(r)
        waves.append(cur)
        return waves

    def compute_wave_metrics(wave: list[tuple], ah: str) -> dict:
        n = len(wave)
        dates = [r[1] for r in wave]
        tcs = sorted(r[3] for r in wave)
        rids = sorted(r[0] for r in wave)
        d0, d1 = dates[0], dates[-1]
        span_days = (d1 - d0).days
        window_days = span_days + 1

        c_day = collections.Counter(dates)
        daily_cnts = [c_day[d0 + datetime.timedelta(days=k)] for k in range(window_days)]
        mean_c = n / window_days
        var_c = sum((x - mean_c) ** 2 for x in daily_cnts) / window_days
        fano_daily = var_c / mean_c if mean_c > 0 else float("nan")

        if window_days >= 14:
            n_wk = window_days // 7
            wk_cnts = [sum(daily_cnts[w * 7 : (w + 1) * 7]) for w in range(n_wk)]
            mw = sum(wk_cnts) / n_wk
            vw = sum((x - mw) ** 2 for x in wk_cnts) / n_wk
            fano_weekly = vw / mw if mw > 0 else float("nan")
        else:
            fano_weekly = float("nan")

        gaps_id = [rids[i] - rids[i - 1] for i in range(1, n)]
        mg_id = statistics.mean(gaps_id) if gaps_id else 0.0
        cv_id_gap = (statistics.stdev(gaps_id) / mg_id) if (len(gaps_id) > 1 and mg_id > 0) else float("nan")

        gaps_c = [tcs[i] - tcs[i - 1] for i in range(1, n)]
        mg_c = statistics.mean(gaps_c) if gaps_c else 0.0
        cv_cont = (statistics.stdev(gaps_c) / mg_c) if (len(gaps_c) > 1 and mg_c > 0) else float("nan")

        gaps_d = [(dates[i] - dates[i - 1]).days for i in range(1, n)]
        same_day_gap_pct = (100.0 * sum(1 for g in gaps_d if g == 0) / len(gaps_d)) if gaps_d else 0.0
        unique_days = len(c_day)
        unique_days_pct = 100.0 * unique_days / n
        max_per_day = max(c_day.values())
        weekend_pct = 100.0 * sum(1 for d in dates if d.weekday() >= 5) / n
        pct_five_star = 100.0 * sum(1 for r in wave if r[5] == 5) / n

        span_c = tcs[-1] - tcs[0]
        if n >= 3 and span_c > 0:
            u = [(x - tcs[0]) / span_c for x in tcs[1:-1]]
            m_u = len(u)
            ks_uniform = max(max(abs((i + 1) / m_u - ui), abs(i / m_u - ui)) for i, ui in enumerate(u))
        else:
            ks_uniform = float("nan")

        meta = app_meta.get(ah, {})
        launched = meta.get("launched_on")
        app_age_at_start = (d0 - launched).days if isinstance(launched, datetime.date) else None

        vuh = [(r[3], r[4] / 24.0) for r in wave if r[4] is not None]
        med_uh = statistics.median(x[1] for x in vuh) if vuh else float("nan")
        inst_spread_ratio = float("nan")
        usage_date_corr = float("nan")
        if len(vuh) >= 5:
            rts = [x[0] for x in vuh]
            uhs = [x[1] for x in vuh]
            its = [x[0] - x[1] for x in vuh]
            sr = statistics.stdev(rts)
            su = statistics.stdev(uhs)
            si = statistics.stdev(its)
            if sr > 0:
                inst_spread_ratio = si / sr
            if sr > 0 and su > 0:
                mr, mu = statistics.mean(rts), statistics.mean(uhs)
                usage_date_corr = sum((a - mr) * (b - mu) for a, b in zip(rts, uhs)) / ((len(vuh) - 1) * sr * su)

        if window_days <= 7:
            style = "short_blast"
        elif fano_daily < 0.75:
            style = "drip_feed"
        elif fano_daily <= 1.25:
            style = "steady"
        else:
            style = "bursty"

        return {
            "app_handle": ah,
            "n": n,
            "d0": d0,
            "d1": d1,
            "span_days": span_days,
            "window_days": window_days,
            "rate": n / window_days,
            "active_days": unique_days,
            "unique_days_pct": unique_days_pct,
            "max_per_day": max_per_day,
            "same_day_gap_pct": same_day_gap_pct,
            "weekend_pct": weekend_pct,
            "pct_five_star": pct_five_star,
            "fano_daily": fano_daily,
            "fano_weekly": fano_weekly,
            "cv_id_gap": cv_id_gap,
            "cv_cont": cv_cont,
            "ks_uniform": ks_uniform,
            "app_age_at_start": app_age_at_start,
            "med_usage_days": med_uh,
            "install_spread_ratio": inst_spread_ratio,
            "usage_date_corr": usage_date_corr,
            "cadence_style": style,
            "wave": wave,
        }

    # ---- 1. Build app-level Tier 1 campaign catalog (gap = CAMPAIGN_GAP_DAYS, N >= CAMPAIGN_MIN_REVIEWS)
    net_waves: dict[int, list[dict]] = {nid: [] for nid in range(n_nets)}
    campaigns_rows: list[dict] = []
    multi_wave_apps_by_net: dict[int, int] = {nid: 0 for nid in range(n_nets)}
    max_waves_by_net: dict[int, int] = {nid: 0 for nid in range(n_nets)}

    for (nid, ah), revs in sorted(t1_by_net_app.items()):
        if nid not in net_waves:
            continue
        waves = [w for w in split_waves(revs, CAMPAIGN_GAP_DAYS) if len(w) >= CAMPAIGN_MIN_REVIEWS]
        if not waves:
            continue
        if len(waves) >= 2:
            multi_wave_apps_by_net[nid] += 1
        max_waves_by_net[nid] = max(max_waves_by_net[nid], len(waves))
        meta = app_meta.get(ah, {})
        non_t1_revs = [r for r in all_by_app[ah] if not r[11]]
        for idx, w in enumerate(waves):
            m = compute_wave_metrics(w, ah)
            m["network_id"] = nid
            m["wave_num"] = idx + 1
            m["total_app_waves"] = len(waves)
            m["prev_wave_gap_days"] = (w[0][1] - waves[idx - 1][-1][1]).days if idx > 0 else None
            m["corroborated_reviews"] = sum(1 for r in w if r[6] in corroborated_stores)
            m["non_network_reviews"] = sum(1 for r in non_t1_revs if m["d0"] <= r[1] <= m["d1"])
            m["total_window_reviews"] = m["n"] + m["non_network_reviews"]
            net_waves[nid].append(m)

    # Sort deterministically and assign campaign_id (N1-001, N2-001, ...)
    for nid in range(n_nets):
        net_waves[nid].sort(key=lambda m: (-m["n"], m["d0"], m["app_handle"], m["wave_num"]))
        for k, m in enumerate(net_waves[nid], 1):
            cid = f"N{nid + 1}-{k:03d}"
            m["campaign_id"] = cid
            meta = app_meta.get(m["app_handle"], {})
            launched = meta.get("launched_on")
            campaigns_rows.append({
                "campaign_id": cid,
                "network_id": nid,
                "app_handle": m["app_handle"],
                "app_name": meta.get("app_name", m["app_handle"]),
                "app_url": f"https://apps.shopify.com/{m['app_handle']}/reviews",
                "developer_name": meta.get("developer_name", ""),
                "built_for_shopify": meta.get("built_for_shopify", False),
                "listed": meta.get("listed", False),
                "launched_on": launched.isoformat() if isinstance(launched, datetime.date) else "",
                "wave_num": m["wave_num"],
                "total_app_waves": m["total_app_waves"],
                "prev_wave_gap_days": "" if m["prev_wave_gap_days"] is None else m["prev_wave_gap_days"],
                "start_date": m["d0"].isoformat(),
                "end_date": m["d1"].isoformat(),
                "window_days": m["window_days"],
                "network_reviews": m["n"],
                "corroborated_reviews": m["corroborated_reviews"],
                "non_network_reviews": m["non_network_reviews"],
                "total_window_reviews": m["total_window_reviews"],
                "pct_five_star": round(m["pct_five_star"], 1),
                "active_days": m["active_days"],
                "max_per_day": m["max_per_day"],
                "reviews_per_day": round(m["rate"], 2),
                "same_day_gap_pct": round(m["same_day_gap_pct"], 1),
                "weekend_pct": round(m["weekend_pct"], 1),
                "fano_daily": "" if (m["window_days"] < 7 or math.isnan(m["fano_daily"])) else round(m["fano_daily"], 2),
                "cv_id_gap": "" if math.isnan(m["cv_id_gap"]) else round(m["cv_id_gap"], 2),
                "median_usage_days": "" if math.isnan(m["med_usage_days"]) else round(m["med_usage_days"], 1),
                "install_spread_ratio": "" if math.isnan(m["install_spread_ratio"]) else round(m["install_spread_ratio"], 2),
                "usage_date_corr": "" if math.isnan(m["usage_date_corr"]) else round(m["usage_date_corr"], 2),
                "cadence_style": m["cadence_style"],
            })

    # ---- 2. Organic waves (apps with zero Tier 1 reviews) for matched controls & short-blast baseline
    org_waves: list[dict] = []
    for ah, revs in sorted(all_by_app.items()):
        if ah in t1_apps:
            continue
        for w in split_waves(revs, CAMPAIGN_GAP_DAYS):
            if len(w) >= CAMPAIGN_MIN_REVIEWS:
                org_waves.append(compute_wave_metrics(w, ah))

    org_short_blast_n = sum(1 for w in org_waves if w["window_days"] <= 7)
    org_short_blast_pct = round(100.0 * org_short_blast_n / len(org_waves), 1) if org_waves else 0.0

    # ---- 3. Gap sensitivity (10d, 14d, 21d) at both app-level and developer-level
    gap_sensitivity = []
    for gd in (10, 14, 21):
        entry = {"gap_days": gd, "app_level": {}, "dev_level": {}}
        for nid in range(n_nets):
            tot_r = t1_total_by_net[nid]
            app_ws = [w for (n_i, _), rs in t1_by_net_app.items() if n_i == nid for w in split_waves(rs, gd) if len(w) >= CAMPAIGN_MIN_REVIEWS]
            dev_ws = [w for (n_i, _), rs in t1_by_net_dev.items() if n_i == nid for w in split_waves(rs, gd) if len(w) >= CAMPAIGN_MIN_REVIEWS]
            a_revs = sum(len(w) for w in app_ws)
            d_revs = sum(len(w) for w in dev_ws)
            entry["app_level"][str(nid)] = {
                "campaigns": len(app_ws),
                "reviews": a_revs,
                "reviews_pct": round(100.0 * a_revs / tot_r, 1) if tot_r else 0.0,
                "median_reviews": round(statistics.median(len(w) for w in app_ws), 1) if app_ws else 0.0,
                "median_window_days": round(statistics.median((w[-1][1] - w[0][1]).days + 1 for w in app_ws), 1) if app_ws else 0.0,
            }
            entry["dev_level"][str(nid)] = {
                "campaigns": len(dev_ws),
                "reviews": d_revs,
                "reviews_pct": round(100.0 * d_revs / tot_r, 1) if tot_r else 0.0,
            }
        gap_sensitivity.append(entry)

    # Developer-level multi-app stats at baseline gap
    dev_level_summary = {}
    for nid in range(n_nets):
        tot_r = t1_total_by_net[nid]
        dev_ws = [w for (n_i, _), rs in t1_by_net_dev.items() if n_i == nid for w in split_waves(rs, CAMPAIGN_GAP_DAYS) if len(w) >= CAMPAIGN_MIN_REVIEWS]
        d_revs = sum(len(w) for w in dev_ws)
        apps_per_dev: dict[str, int] = collections.Counter()
        for (n_i, ah), rs in t1_by_net_app.items():
            if n_i == nid and len(rs) >= CAMPAIGN_MIN_REVIEWS:
                apps_per_dev[rs[0][9]] += 1
        dev_level_summary[str(nid)] = {
            "campaigns": len(dev_ws),
            "reviews": d_revs,
            "reviews_pct": round(100.0 * d_revs / tot_r, 1) if tot_r else 0.0,
            "multi_app_developers_5p": sum(1 for c in apps_per_dev.values() if c >= 2),
        }

    # ---- 4. Regularity ("even spread") vs 5x (N, span)-matched organic waves & Bernoulli <=1/day null
    org_reg_pool = [w for w in org_waves if w["n"] >= 6 and w["span_days"] >= 5]
    org_reg_pool.sort(key=lambda w: (w["app_handle"], w["d0"]))

    def match_organic(targets: list[dict], mature_only: bool = False) -> list[dict]:
        pool = [
            w for w in org_reg_pool
            if (not mature_only or (w["app_age_at_start"] is not None and w["app_age_at_start"] >= CAMPAIGN_MATURE_APP_DAYS))
        ]
        matched: list[dict] = []
        for tw in targets:
            best = sorted(
                pool,
                key=lambda ow: (
                    abs(math.log(ow["n"] / tw["n"])) + abs(math.log(ow["span_days"] / tw["span_days"])),
                    ow["app_handle"],
                    ow["d0"],
                ),
            )[:CAMPAIGN_MATCHED_ORG_K]
            matched.extend(best)
        return matched

    reg_by_net = {}
    for nid in range(n_nets):
        tws = [
            w for w in net_waves[nid]
            if w["n"] >= CAMPAIGN_REGULARITY_MIN_N and w["span_days"] >= CAMPAIGN_REGULARITY_MIN_SPAN
        ]
        morg = match_organic(tws, mature_only=False)
        metrics_out = {}
        for key, ndig in (
            ("fano_daily", 2),
            ("fano_weekly", 2),
            ("cv_id_gap", 2),
            ("cv_cont", 2),
            ("same_day_gap_pct", 1),
            ("unique_days_pct", 1),
            ("ks_uniform", 3),
            ("weekend_pct", 1),
        ):
            a = [w[key] for w in tws if not math.isnan(w[key])]
            b = [w[key] for w in morg if not math.isnan(w[key])]
            metrics_out[key] = {
                "net_median": round(statistics.median(a), ndig) if a else None,
                "org_median": round(statistics.median(b), ndig) if b else None,
                "mwu_p": _fmt_p(_mwu_two_sided_p(a, b)),
            }

        def fano_buckets(arr: list[dict]) -> dict:
            k_tot = len(arr) or 1
            return {
                "pct_drip_lt075": round(100.0 * sum(w["fano_daily"] < 0.75 for w in arr) / k_tot, 1),
                "pct_mid_075_125": round(100.0 * sum(0.75 <= w["fano_daily"] <= 1.25 for w in arr) / k_tot, 1),
                "pct_burst_gt125": round(100.0 * sum(w["fano_daily"] > 1.25 for w in arr) / k_tot, 1),
            }

        reg_by_net[str(nid)] = {
            "waves": len(tws),
            "matched_organic_waves": len(morg),
            "median_n": round(statistics.median(w["n"] for w in tws), 1) if tws else 0.0,
            "median_span_days": round(statistics.median(w["span_days"] for w in tws), 1) if tws else 0.0,
            "median_rate": round(statistics.median(w["rate"] for w in tws), 2) if tws else 0.0,
            "metrics": metrics_out,
            "fano_buckets_net": fano_buckets(tws),
            "fano_buckets_org": fano_buckets(morg),
        }

    # Network 2 vs Uniform and vs hard <=1/day Bernoulli cap (deterministic RNG seed 42)
    rng = random.Random(42)
    n2_reg = [
        w for w in net_waves.get(1, [])
        if w["n"] >= CAMPAIGN_REGULARITY_MIN_N and w["span_days"] >= CAMPAIGN_REGULARITY_MIN_SPAN
    ]
    n2_unif_f, n2_unif_cv, n2_bern_f, n2_bern_cv = [], [], [], []
    n2_p_u_lt05 = 0
    for w in n2_reg:
        n_w, sp = w["n"], w["span_days"]
        win = sp + 1
        uf, ucv, bf, bcv = [], [], [], []
        interior = list(range(1, sp))
        for _ in range(CAMPAIGN_MC_TRIALS):
            pts = [0.0, float(sp)] + [rng.random() * sp for _ in range(n_w - 2)]
            pts.sort()
            idays = [0, sp] + [rng.randint(0, sp) for _ in range(n_w - 2)]
            cd = collections.Counter(idays)
            mc = n_w / win
            uf.append(sum((cd[k] - mc) ** 2 for k in range(win)) / (win * mc))
            gc = [pts[i] - pts[i - 1] for i in range(1, n_w)]
            ucv.append(statistics.stdev(gc) / statistics.mean(gc))
            if n_w <= win and len(interior) >= n_w - 2:
                chosen = [0, sp] + rng.sample(interior, n_w - 2)
                chosen.sort()
                bpts = [d + rng.random() for d in chosen]
                cdb = collections.Counter(chosen)
                bf.append(sum((cdb[k] - mc) ** 2 for k in range(win)) / (win * mc))
                gbc = [bpts[i] - bpts[i - 1] for i in range(1, n_w)]
                bcv.append(statistics.stdev(gbc) / statistics.mean(gbc))
        n2_unif_f.append(statistics.mean(uf))
        n2_unif_cv.append(statistics.mean(ucv))
        if bf:
            n2_bern_f.append(statistics.mean(bf))
            n2_bern_cv.append(statistics.mean(bcv))
        if sum(x <= w["fano_daily"] for x in uf) / CAMPAIGN_MC_TRIALS <= 0.05:
            n2_p_u_lt05 += 1

    net2_vs_cap = {
        "waves": len(n2_reg),
        "waves_fano_lt_1": sum(w["fano_daily"] < 1.0 for w in n2_reg),
        "waves_fano_lt_092": sum(w["fano_daily"] < 0.92 for w in n2_reg),
        "max_fano_observed": round(max(w["fano_daily"] for w in n2_reg), 2) if n2_reg else None,
        "median_fano_obs": round(statistics.median(w["fano_daily"] for w in n2_reg), 2) if n2_reg else None,
        "median_fano_uniform": round(statistics.median(n2_unif_f), 2) if n2_unif_f else None,
        "median_fano_bernoulli_1day": round(statistics.median(n2_bern_f), 2) if n2_bern_f else None,
        "median_cv_obs": round(statistics.median(w["cv_cont"] for w in n2_reg), 2) if n2_reg else None,
        "median_cv_uniform": round(statistics.median(n2_unif_cv), 2) if n2_unif_cv else None,
        "median_cv_bernoulli_1day": round(statistics.median(n2_bern_cv), 2) if n2_bern_cv else None,
        "waves_p_uniform_le_005": n2_p_u_lt05,
        "mc_trials": CAMPAIGN_MC_TRIALS,
    }

    # ---- 5. Mature-app install-date clustering & usage ramp (launched >= 60d before wave)
    install_mature_by_net = {}
    for nid in range(n_nets):
        tws = [
            w for w in net_waves[nid]
            if w["n"] >= CAMPAIGN_REGULARITY_MIN_N
            and w["span_days"] >= CAMPAIGN_REGULARITY_MIN_SPAN
            and w["app_age_at_start"] is not None
            and w["app_age_at_start"] >= CAMPAIGN_MATURE_APP_DAYS
        ]
        morg = match_organic(tws, mature_only=True)
        m_out = {}
        for key, ndig in (("install_spread_ratio", 2), ("usage_date_corr", 2), ("med_usage_days", 1)):
            a = [w[key] for w in tws if not math.isnan(w[key])]
            b = [w[key] for w in morg if not math.isnan(w[key])]
            m_out[key] = {
                "net_median": round(statistics.median(a), ndig) if a else None,
                "org_median": round(statistics.median(b), ndig) if b else None,
                "mwu_p": _fmt_p(_mwu_two_sided_p(a, b)),
            }
        a_ramp = sum(1 for w in tws if not math.isnan(w["usage_date_corr"]) and w["usage_date_corr"] > 0.5)
        b_ramp = sum(1 for w in morg if not math.isnan(w["usage_date_corr"]) and w["usage_date_corr"] > 0.5)
        install_mature_by_net[str(nid)] = {
            "waves": len(tws),
            "matched_organic_waves": len(morg),
            "metrics": m_out,
            "ramp_gt05_net": a_ramp,
            "ramp_gt05_net_pct": round(100.0 * a_ramp / len(tws), 1) if tws else 0.0,
            "ramp_gt05_org": b_ramp,
            "ramp_gt05_org_pct": round(100.0 * b_ramp / len(morg), 1) if morg else 0.0,
        }

    # ---- 6. Mature-app local ±60d non-Tier-1 spillover (Network 1 campaigns >= 5 reviews)
    n1_mature_by_app: dict[str, list[dict]] = collections.defaultdict(list)
    for w in net_waves.get(0, []):
        if w["app_age_at_start"] is not None and w["app_age_at_start"] >= CAMPAIGN_MATURE_APP_DAYS:
            n1_mature_by_app[w["app_handle"]].append(w)

    in_non, in_days, fl_non, fl_days = 0, 0, 0, 0
    in_5s, fl_5s, in_le7, in_uh_n, fl_le7, fl_uh_n = 0, 0, 0, 0, 0, 0
    spill_apps_tested = 0
    for ah, ws in sorted(n1_mature_by_app.items()):
        ld = app_meta[ah]["launched_on"]
        app_floor = max(period_floor, ld)
        camp_days: set[datetime.date] = set()
        flank_days_set: set[datetime.date] = set()
        for w in ws:
            for k in range(w["window_days"]):
                camp_days.add(w["d0"] + datetime.timedelta(days=k))
            for k in range(1, CAMPAIGN_FLANK_DAYS + 1):
                db = w["d0"] - datetime.timedelta(days=k)
                da = w["d1"] + datetime.timedelta(days=k)
                if db >= app_floor:
                    flank_days_set.add(db)
                if da <= snap_end:
                    flank_days_set.add(da)
        flank_days_set -= camp_days
        if len(flank_days_set) < 20:
            continue
        spill_apps_tested += 1
        in_days += len(camp_days)
        fl_days += len(flank_days_set)
        for r in all_by_app[ah]:
            if r[11]:  # skip Tier 1
                continue
            if r[1] in camp_days:
                in_non += 1
                if r[5] == 5:
                    in_5s += 1
                if r[4] is not None:
                    in_uh_n += 1
                    if r[4] <= 168.0:
                        in_le7 += 1
            elif r[1] in flank_days_set:
                fl_non += 1
                if r[5] == 5:
                    fl_5s += 1
                if r[4] is not None:
                    fl_uh_n += 1
                    if r[4] <= 168.0:
                        fl_le7 += 1

    in_rate = (100.0 * in_non / in_days) if in_days else 0.0
    fl_rate = (100.0 * fl_non / fl_days) if fl_days else 0.0
    local_spillover_mature = {
        "apps_tested": spill_apps_tested,
        "flank_days_each_side": CAMPAIGN_FLANK_DAYS,
        "inside_non_t1_reviews": in_non,
        "inside_days": in_days,
        "inside_rate_per_100d": round(in_rate, 2),
        "flank_non_t1_reviews": fl_non,
        "flank_days": fl_days,
        "flank_rate_per_100d": round(fl_rate, 2),
        "spillover_ratio": round(in_rate / fl_rate, 2) if fl_rate > 0 else None,
        "inside_pct_5star": round(100.0 * in_5s / in_non, 1) if in_non else 0.0,
        "flank_pct_5star": round(100.0 * fl_5s / fl_non, 1) if fl_non else 0.0,
        "inside_pct_le7d": round(100.0 * in_le7 / in_uh_n, 1) if in_uh_n else 0.0,
        "flank_pct_le7d": round(100.0 * fl_le7 / fl_uh_n, 1) if fl_uh_n else 0.0,
    }

    # ---- 7. Day-of-week distribution summary
    dow_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    dow_summary: dict[str, dict] = {}
    for k, cnt in dow_counts.items():
        tot = sum(cnt.values()) or 1
        pcts = [round(100.0 * cnt[i] / tot, 1) for i in range(7)]
        dow_summary[k] = {
            "total": sum(cnt.values()),
            "counts": [cnt[i] for i in range(7)],
            "pcts": pcts,
            "weekend_pct": round(100.0 * (cnt[5] + cnt[6]) / tot, 1),
        }
    dow_summary["labels"] = dow_names
    dow_summary["net2_by_id_band"] = {
        band: [cnt[i] for i in range(7)] for band, cnt in net2_dow_by_band.items()
    }

    # ---- 8. Suggestive round package size check (completed Net 1 waves, total_window_reviews in 12..60)
    def _binom_upper_p(k: int, n_tr: int, p0: float) -> float:
        if n_tr <= 0:
            return 1.0
        return sum(math.comb(n_tr, j) * (p0 ** j) * ((1.0 - p0) ** (n_tr - j)) for j in range(k, n_tr + 1))

    comp_n1_sizes = [
        w["total_window_reviews"]
        for w in net_waves.get(0, [])
        if w["d1"] <= completed_cutoff and 12 <= w["total_window_reviews"] <= 60
    ]
    comp_org_sizes = [
        w["n"] for w in org_waves if w["d1"] <= completed_cutoff and 12 <= w["n"] <= 60
    ]
    n1_m5 = sum(x % 5 == 0 for x in comp_n1_sizes)
    n1_m10 = sum(x % 10 == 0 for x in comp_n1_sizes)
    org_m5 = sum(x % 5 == 0 for x in comp_org_sizes)
    org_m10 = sum(x % 10 == 0 for x in comp_org_sizes)
    package_size_check = {
        "completed_cutoff": CAMPAIGN_COMPLETED_CUTOFF,
        "size_range": [12, 60],
        "net1_n": len(comp_n1_sizes),
        "net1_mod5_count": n1_m5,
        "net1_mod5_pct": round(100.0 * n1_m5 / len(comp_n1_sizes), 1) if comp_n1_sizes else 0.0,
        "net1_mod5_p": _fmt_p(_binom_upper_p(n1_m5, len(comp_n1_sizes), 0.20)),
        "net1_mod10_count": n1_m10,
        "net1_mod10_pct": round(100.0 * n1_m10 / len(comp_n1_sizes), 1) if comp_n1_sizes else 0.0,
        "net1_mod10_p": _fmt_p(_binom_upper_p(n1_m10, len(comp_n1_sizes), 0.10)),
        "net1_exact_20_count": sum(x == 20 for x in comp_n1_sizes),
        "org_n": len(comp_org_sizes),
        "org_mod5_pct": round(100.0 * org_m5 / len(comp_org_sizes), 1) if comp_org_sizes else 0.0,
        "org_mod10_pct": round(100.0 * org_m10 / len(comp_org_sizes), 1) if comp_org_sizes else 0.0,
    }

    # ---- 9. Unsupervised standalone-wave boundary check (explaining why we keep §8 no-watchlist policy)
    unsup_total, unsup_t1 = 0, 0
    f4_total, f4_t1 = 0, 0
    f5_total, f5_t1 = 0, 0
    for ah, revs in all_by_app.items():
        if len(revs) > 500:
            continue
        meta = app_meta.get(ah, {})
        ld = meta.get("launched_on")
        if not isinstance(ld, datetime.date):
            continue
        app_floor = max(period_floor, ld)
        for w in split_waves(revs, CAMPAIGN_GAP_DAYS):
            n_w = len(w)
            if n_w < 10:
                continue
            d0, d1 = w[0][1], w[-1][1]
            span = (d1 - d0).days
            if span < 7 or span > 180 or (d0 - ld).days < CAMPAIGN_MATURE_APP_DAYS:
                continue
            fl_lo = max(app_floor, d0 - datetime.timedelta(days=CAMPAIGN_FLANK_DAYS))
            fl_hi = min(snap_end, d1 + datetime.timedelta(days=CAMPAIGN_FLANK_DAYS))
            fl_d = (d0 - fl_lo).days + (fl_hi - d1).days
            if fl_d < 20:
                continue
            vuh = [(r[3], r[4] / 24.0) for r in w if r[4] is not None]
            if len(vuh) < 6:
                continue
            sr = statistics.stdev(x[0] for x in vuh)
            if sr <= 0:
                continue
            si = statistics.stdev(x[0] - x[1] for x in vuh)
            inst_rat = si / sr
            fl_r = sum(1 for r in revs if (fl_lo <= r[1] < d0) or (d1 < r[1] <= fl_hi))
            surge = (n_w / (span + 1)) / ((fl_r / fl_d) + 0.005)
            five_s = sum(1 for r in w if r[5] == 5) / n_w
            wknd = sum(1 for r in w if r[1].weekday() >= 5) / n_w
            c_d = collections.Counter(r[1] for r in w)
            mc = n_w / (span + 1)
            fano = sum((c_d[d0 + datetime.timedelta(days=k)] - mc) ** 2 for k in range(span + 1)) / ((span + 1) * mc)
            is_known_t1 = (sum(1 for r in w if r[11]) / n_w) >= 0.30
            unsup_total += 1
            if is_known_t1:
                unsup_t1 += 1
            if five_s >= 0.95 and surge >= 4.0 and inst_rat <= 2.0 and wknd >= 0.22:
                f4_total += 1
                if is_known_t1:
                    f4_t1 += 1
                if fano <= 0.85:
                    f5_total += 1
                    if is_known_t1:
                        f5_t1 += 1

    unsupervised_boundary = {
        "eligible_mature_waves": unsup_total,
        "known_tier1_waves": unsup_t1,
        "base_rate_pct": round(100.0 * unsup_t1 / unsup_total, 1) if unsup_total else 0.0,
        "four_feature_passing": f4_total,
        "four_feature_known_tier1": f4_t1,
        "four_feature_non_tier1": f4_total - f4_t1,
        "four_feature_precision_pct": round(100.0 * f4_t1 / f4_total, 1) if f4_total else 0.0,
        "four_feature_recall_pct": round(100.0 * f4_t1 / unsup_t1, 1) if unsup_t1 else 0.0,
        "plus_fano_passing": f5_total,
        "plus_fano_known_tier1": f5_t1,
        "plus_fano_precision_pct": round(100.0 * f5_t1 / f5_total, 1) if f5_total else 0.0,
    }

    # ---- 10. Catalog rollup & concrete examples
    by_net_catalog = {}
    tot_camps = 0
    tot_camp_revs = 0
    tot_all_t1 = sum(t1_total_by_net.values())
    for nid in range(n_nets):
        ws = net_waves[nid]
        revs_n = sum(w["n"] for w in ws)
        tot_r = t1_total_by_net[nid]
        tot_camps += len(ws)
        tot_camp_revs += revs_n
        sb = sum(1 for w in ws if w["window_days"] <= 7)
        style_cnt = collections.Counter(w["cadence_style"] for w in ws)
        by_net_catalog[str(nid)] = {
            "campaigns": len(ws),
            "reviews": revs_n,
            "reviews_pct": round(100.0 * revs_n / tot_r, 1) if tot_r else 0.0,
            "apps": len({w["app_handle"] for w in ws}),
            "developers": len({w["wave"][0][9] for w in ws}),
            "multi_wave_apps": multi_wave_apps_by_net[nid],
            "max_waves_on_app": max_waves_by_net[nid],
            "short_blast_campaigns": sb,
            "short_blast_pct": round(100.0 * sb / len(ws), 1) if ws else 0.0,
            "median_reviews": round(statistics.median(w["n"] for w in ws), 1) if ws else 0.0,
            "median_window_days": round(statistics.median(w["window_days"] for w in ws), 1) if ws else 0.0,
            "median_rate": round(statistics.median(w["rate"] for w in ws), 2) if ws else 0.0,
            "cadence_counts": {
                k: style_cnt.get(k, 0) for k in ("short_blast", "drip_feed", "steady", "bursty")
            },
        }

    # Pick clean notable drip-feed & burst examples dynamically from campaigns_rows
    n1_rows_10p = [r for r in campaigns_rows if r["network_id"] == 0 and r["network_reviews"] >= 10 and r["fano_daily"] != ""]
    top_drip = sorted(n1_rows_10p, key=lambda r: (r["fano_daily"], -r["network_reviews"]))[:5]
    top_burst = sorted(n1_rows_10p, key=lambda r: (-r["fano_daily"], -r["network_reviews"]))[:5]
    top_ramp = sorted(
        [r for r in n1_rows_10p if r["usage_date_corr"] != "" and r["usage_date_corr"] > 0.5],
        key=lambda r: (-r["usage_date_corr"], -r["network_reviews"]),
    )[:5]

    campaigns_summary = {
        "params": {
            "gap_days": CAMPAIGN_GAP_DAYS,
            "min_reviews": CAMPAIGN_MIN_REVIEWS,
            "regularity_min_n": CAMPAIGN_REGULARITY_MIN_N,
            "regularity_min_span_days": CAMPAIGN_REGULARITY_MIN_SPAN,
            "mature_app_min_age_days": CAMPAIGN_MATURE_APP_DAYS,
            "flank_days": CAMPAIGN_FLANK_DAYS,
            "matched_organic_k": CAMPAIGN_MATCHED_ORG_K,
        },
        "catalog": {
            "total_campaigns": tot_camps,
            "total_campaign_reviews": tot_camp_revs,
            "total_campaign_reviews_pct": round(100.0 * tot_camp_revs / tot_all_t1, 1) if tot_all_t1 else 0.0,
            "organic_waves_5p": len(org_waves),
            "organic_short_blast_campaigns": org_short_blast_n,
            "organic_short_blast_pct": org_short_blast_pct,
            "by_network": by_net_catalog,
            "developer_level": dev_level_summary,
            "gap_sensitivity": gap_sensitivity,
        },
        "regularity_vs_matched_organic": reg_by_net,
        "network2_vs_bernoulli_cap": net2_vs_cap,
        "day_of_week": dow_summary,
        "install_cohort_mature": install_mature_by_net,
        "local_spillover_mature": local_spillover_mature,
        "package_size_check": package_size_check,
        "unsupervised_boundary_check": unsupervised_boundary,
        "examples": {
            "net1_drip_feed": [
                {k: r[k] for k in ("campaign_id", "app_handle", "app_name", "start_date", "end_date", "window_days", "network_reviews", "fano_daily", "max_per_day")}
                for r in top_drip
            ],
            "net1_bursty": [
                {k: r[k] for k in ("campaign_id", "app_handle", "app_name", "start_date", "end_date", "window_days", "network_reviews", "fano_daily", "max_per_day")}
                for r in top_burst
            ],
            "net1_batch_install_ramp": [
                {k: r[k] for k in ("campaign_id", "app_handle", "app_name", "start_date", "end_date", "window_days", "network_reviews", "usage_date_corr", "install_spread_ratio")}
                for r in top_ramp
            ],
        },
    }

    return {
        "rows": campaigns_rows,
        "summary": campaigns_summary,
    }


def validate_stage1_groups(
    con: duckdb.DuckDBPyConnection,
    stage1_timing_rows: list[dict],
    stage1_networks: list[set[str]],
    stage1_followers: list[tuple[str, int, float, int]],
) -> tuple[list[int], list[int], dict[int, list[str]], dict[int, tuple[int, float, float]]]:
    """Stage-2 programmatic validation of Stage-1 graph groups (requires strong non-timing evidence).

    Because ordinary non-Tier-1 3+-developer pairs pass a simple same-week date-permutation screen
    on their own, cross-store timing is NOT used as a standalone Stage-2 admission gate. Instead, a
    Stage-1 group enters the headline validated Tier-1 set iff it triggers at least one strong
    non-timing network-level check:
      1. Explicit unpaid paid-review complaint (`SAID_SO`); OR
      2. Identical verbatim 5-star copy pair (>= 90 chars, <= 14d, different stores in the group); OR
      3. Off-hours US store-days (`us_store_days >= 30`, `< 15%` US midday peak, `>= 75%` Asia window).
    """
    n_g = len(stage1_networks)
    group_of: dict[str, int] = {}
    for gid, comp in enumerate(stage1_networks):
        for s in comp:
            group_of[s] = gid
    for s, cid, _, _ in stage1_followers:
        group_of[s] = cid

    # Build daily_id_bounds on 2025+ for Stage-2 US store-day validation.
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE _v_bounds AS
        WITH raw AS (SELECT reviewed_on AS d, quantile_cont(id, 0.50) AS q50 FROM reviews WHERE NOT edited AND reviewed_on >= '{SINCE}' GROUP BY 1),
        w AS (SELECT d, q50, lag(q50) OVER (ORDER BY d) AS pm, lead(q50) OVER (ORDER BY d) AS nm FROM raw),
        in_seq AS (SELECT r.id, r.reviewed_on AS d FROM reviews r JOIN w ON w.d = r.reviewed_on WHERE NOT r.edited AND (w.pm IS NULL OR r.id >= w.pm - 500) AND (w.nm IS NULL OR r.id <= w.nm + 500)),
        b AS (SELECT d, quantile_disc(id, 0.005) AS p005, quantile_disc(id, 0.995) AS p995 FROM in_seq GROUP BY 1)
        SELECT d, COALESCE((lag(p995) OVER (ORDER BY d) + p005) / 2.0, p005) AS start_id,
               COALESCE((p995 + lead(p005) OVER (ORDER BY d)) / 2.0, p995) AS end_id FROM b
    """)
    con.execute("CREATE OR REPLACE TEMP TABLE _v_mem (gid INT, store VARCHAR)")
    con.executemany("INSERT INTO _v_mem VALUES (?, ?)", [(gid, s) for s, gid in sorted(group_of.items())])

    # 1. Confessions per group (from period, respecting since/until/include_removed)
    said_sql = ", ".join(str(i) for i in SAID_SO)
    conf_gids = {r[0] for r in con.execute(f"SELECT DISTINCT m.gid FROM period r JOIN _v_mem m USING (store) WHERE r.id IN ({said_sql})").fetchall()}

    # 2. Verbatim identical 5★ copies (>= 90 chars, within 14d, same app, different stores in same group)
    norm = lambda t: re.sub(r"\W+", " ", t).strip().lower()
    copy_gids: set[int] = set()
    by_app_g: dict[tuple[int, str], list[tuple[str, datetime.date, str]]] = collections.defaultdict(list)
    for gid, ah, st, d, body in con.execute("""
        SELECT m.gid, p.app_handle, p.store, p.reviewed_on, p.body
        FROM period p JOIN _v_mem m USING (store)
        WHERE p.rating = 5 AND length(p.body) >= 90
    """).fetchall():
        by_app_g[(gid, ah)].append((st, d, norm(body)))
    for (gid, _), items in by_app_g.items():
        if gid in copy_gids or len(items) < 2:
            continue
        for (s1, d1, b1), (s2, d2, b2) in itertools.combinations(items, 2):
            if s1 != s2 and b1 == b2 and abs((d1 - d2).days) <= 14:
                copy_gids.add(gid)
                break

    # 3. US store-day off-hours check per group (requires >= 30 distinct US store-days)
    us_sd_g = {
        r[0]: (r[1], r[2], r[3])
        for r in con.execute("""
            WITH sd_u AS (
                SELECT m.gid, p.store, b.d,
                       median((p.id - b.start_id) / NULLIF(b.end_id - b.start_id, 0)) AS df
                FROM period p JOIN _v_mem m USING (store)
                ASOF JOIN _v_bounds b ON p.id >= b.start_id
                WHERE p.country = 'United States' AND NOT p.edited AND b.d = p.reviewed_on
                  AND p.id <= b.end_id + 100
                  AND (p.id - b.start_id) / NULLIF(b.end_id - b.start_id, 0) BETWEEN 0 AND 1
                GROUP BY 1, 2, 3
            )
            SELECT gid, count(*) AS nd,
                   round(100.0 * count(*) FILTER (WHERE df >= 0.5 AND df < 5.0/6.0) / count(*), 1) AS pct_peak,
                   round(100.0 * count(*) FILTER (WHERE df >= 5.0/6.0 OR df < 1.0/3.0) / count(*), 1) AS pct_asia
            FROM sd_u GROUP BY 1
        """).fetchall()
    }

    validated: list[int] = []
    excluded: list[int] = []
    reasons_map: dict[int, list[str]] = {}
    for gid in range(n_g):
        rsn = []
        if gid in conf_gids:
            rsn.append("paid_confession")
        if gid in copy_gids:
            rsn.append("verbatim_copy")
        nd, pk, asia = us_sd_g.get(gid, (0, 100.0, 0.0))
        if nd >= 30 and pk < 15.0 and asia >= 75.0:
            rsn.append("offhours_us_clock")
        reasons_map[gid] = rsn
        if rsn:
            validated.append(gid)
        else:
            excluded.append(gid)
    return validated, excluded, reasons_map, us_sd_g


# ---- Sensitivity grid --------------------------------------------------------------------------

def run_sensitivity_grid(
    con: duckdb.DuckDBPyConnection,
    *,
    validated_stats: dict | None = None,
    excluded_groups_count: int = 0,
    legacy: dict | None = None,
) -> list[dict]:
    """Evaluate sensitivity across parameter variations to verify Tier 1 results are stable."""
    specs = [
        ("stage1_all7", "Stage 1 only: all 7 groups before Stage-2 validation", dict()),
        ("no_merge", "Without target-developer group merging (Stage 1)", dict(group_merge_overlap=None)),
        ("core_only", "Rule 1 only, no Rule 2 synced stores (Stage 1)", dict(follow_min_devs=None, follow_surprise_min=None)),
        ("core_70", "Looser core score: S>=7.0 (Stage 1)", dict(core_surprise_min=7.0)),
        ("core_80", "Stricter core score: S>=8.0 (Stage 1)", dict(core_surprise_min=8.0)),
        ("core_90", "Strictest core score: S>=9.0 (Stage 1)", dict(core_surprise_min=9.0)),
        ("devs_4", "Stricter overlap: >= 4 shared developers (Stage 1)", dict(min_shared_devs=4)),
        ("strict_core_4_80", "Strictest core only: >= 4 devs & S>=8.0, no Rule 2 (Stage 1)", dict(min_shared_devs=4, core_surprise_min=8.0, follow_min_devs=None, follow_surprise_min=None)),
        ("follow_55", "Looser Rule 2: S>=5.5 (Stage 1)", dict(follow_surprise_min=5.5)),
        ("follow_65", "Stricter Rule 2: S>=6.5 (Stage 1)", dict(follow_surprise_min=6.5)),
        ("follow_3devs", "Stricter Rule 2: >= 3 target developers (Stage 1)", dict(follow_min_devs=3)),
        ("group_min_8", "Larger minimum group: >= 8 stores (Stage 1)", dict(group_min=8)),
        ("since_2026", "2026 reviews only, since 2026-01-01 (Stage 1)", dict(since="2026-01-01")),
        ("all_years", "All years, 2012-2026 (Stage 1)", dict(since="2012-01-01")),
        ("with_removed", "Also counting reviews that have since been removed (Stage 1)", dict(include_removed=True)),
    ]
    results = []
    if validated_stats is not None:
        st = validated_stats
        results.append({
            "scenario": "baseline",
            "description": f"Published baseline ({st['core_networks']} validated networks: S>={CORE_SURPRISE_MIN} core, S>={FOLLOW_SURPRISE_MIN} follow, excl. {excluded_groups_count} unvalidated Stage-1 clusters)",
            "min_shared_devs": MIN_SHARED_DEVS,
            "core_surprise_min": CORE_SURPRISE_MIN,
            "group_min": GROUP_MIN,
            "follow_min_devs": FOLLOW_MIN_DEVS,
            "follow_surprise_min": FOLLOW_SURPRISE_MIN,
            "since": SINCE,
            "counts_removed_reviews": False,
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
    if legacy is not None:
        for key, label, st in (
            ("legacy_7day", "First version: 7-day small-app rule (<=300 reviews, <=35% top dev)", legacy["leg_stats"]),
            ("bicm_union_legacy", "Combined union: validated Tier 1 OR first version (uses dates — not published)", legacy["union_stats"]),
        ):
            results.append({
                "scenario": key,
                "description": label,
                "min_shared_devs": "" if key == "legacy_7day" else MIN_SHARED_DEVS,
                "core_surprise_min": "" if key == "legacy_7day" else CORE_SURPRISE_MIN,
                "group_min": LEGACY_GROUP_MIN,
                "follow_min_devs": "" if key == "legacy_7day" else FOLLOW_MIN_DEVS,
                "follow_surprise_min": "" if key == "legacy_7day" else FOLLOW_SURPRISE_MIN,
                "since": SINCE,
                "counts_removed_reviews": False,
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


# ---- Computed plain-English notes for Stage-1 groups (100% derived from data) ------------------

def build_group_note(
    *,
    is_val: bool,
    info: dict,
    timing_row: dict,
    reasons: list[str],
    target_devs_count: int,
    dev_ctry_summary: str,
    us_sd_tuple: tuple[int, float, float],
    pct_le_2h: float,
) -> str:
    """Build an objective, data-derived description of a Stage-1 group with zero hand-typed numbers."""
    nd, pk, asia = us_sd_tuple
    ratio = timing_row.get("cross_ratio_vs_null", 0.0)
    cross_pct = timing_row.get("cross_le7d_pct", 0.0)
    null_pct = timing_row.get("null_le7d_pct", 0.0)
    intra_med = timing_row.get("intra_core_median_days", 0.0)
    if is_val:
        parts = []
        if target_devs_count <= 8 and info["pct_ge_4w"] >= 50.0:
            ctry_bit = f" ({dev_ctry_summary})" if dev_ctry_summary else ""
            parts.append(
                f"Concentrated network targeting {target_devs_count} developer accounts{ctry_bit}; "
                f"{info['pct_ge_4w']}% posted 4+ weeks after install ({info['pct_five_star']}% 5★)"
            )
        elif info["developers"] >= 50:
            parts.append(
                f"Large multi-developer network ({info['total_stores']} stores, {info['developers']} developers, "
                f"{info['pct_le_7d']}% within 7d of install)"
            )
        else:
            parts.append(
                f"Multi-developer network ({info['total_stores']} stores, {info['developers']} developers, "
                f"{info['pct_le_7d']}% within 7d of install, {info['pct_five_star']}% 5★)"
            )
        checks = []
        if "paid_confession" in reasons:
            checks.append("unpaid-review complaints")
        if "verbatim_copy" in reasons:
            checks.append("identical 5★ copies")
        if "offhours_us_clock" in reasons:
            checks.append(f"off-hours US clock ({asia}% Asia window vs {pk}% US peak across {nd} US store-days)")
        parts.append("Stage-2 checks passed: " + ", ".join(checks) + ".")
        return "; ".join(parts)

    ctry_bit = f" ({dev_ctry_summary})" if dev_ctry_summary else ""
    us_bit = f"{nd} US store-days ({asia}% Asia, {pk}% peak)" if nd > 0 else "0 US store-days"
    return (
        f"Excluded Stage-1 cluster ({info['total_stores']} stores; {target_devs_count} target developer accounts{ctry_bit}): "
        f"no unpaid-review complaint, identical 5★ copy, or >=30 off-hours US store-days "
        f"(same-week overlap {cross_pct}% vs {null_pct}% permuted [{ratio}×]; median gap {intra_med}d; {us_bit}). Not named."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", type=Path, default=repo_root() / "data", help="Directory containing apps.csv.zip & reviews_*.csv.zip")
    parser.add_argument("--out-dir", type=Path, default=repo_root() / "results", help="Output directory for JSON/CSV artifacts")
    parser.add_argument("--db", type=str, default=None, help="Optional persistent DuckDB path (defaults to in-memory)")
    parser.add_argument("--threads", type=int, default=6, help="DuckDB worker threads")
    parser.add_argument("--skip-shuffles", action="store_true", help="Skip 400 permutation tests (fast ~2 min run)")
    parser.add_argument("--skip-sensitivity", action="store_true", help="Skip parameter sensitivity grid")
    args = parser.parse_args()

    t_start = time.time()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Loading zipped CSV snapshot from {args.data_dir} ...", flush=True)
    con, snapshot = load_data_into_duckdb(args.data_dir, db_path=args.db, threads=args.threads)
    print(f"Loaded snapshot {snapshot} in {time.time() - t_start:.1f}s.", flush=True)

    setup_base_views(con, since=SINCE)

    # ---- Stage 1 detection (graph-only Rule 1 + Rule 2, date- and ID-free) ---------------------
    det = detect_networks(con)
    edges = det["edges"]
    stage1_networks = det["networks"]
    stage1_followers = det["followers"]
    stage1_core_set = set().union(*stage1_networks) if stage1_networks else set()
    stage1_all_set = stage1_core_set | {s for s, _, _, _ in stage1_followers}

    # Populate Stage-1 temp tables to evaluate independent network-level Stage-2 validation.
    con.execute("CREATE OR REPLACE TEMP TABLE core_mem (network INT, store VARCHAR)")
    con.executemany("INSERT INTO core_mem VALUES (?, ?)", [(i, s) for i, c in enumerate(stage1_networks) for s in sorted(c)])
    con.execute("CREATE OR REPLACE TEMP TABLE edge (s1 VARCHAR, s2 VARCHAR, surprise DOUBLE, best_r INT, shared_devs INT)")
    con.executemany("INSERT INTO edge VALUES (?, ?, ?, ?, ?)", edges)
    con.execute("CREATE OR REPLACE TEMP TABLE mem (network INT, synced_network INT, store VARCHAR, is_core BOOLEAN, follow_surprise DOUBLE, follow_devs INT)")
    con.executemany(
        "INSERT INTO mem VALUES (?, NULL, ?, true, NULL, NULL)",
        [(i, s) for i, c in enumerate(stage1_networks) for s in sorted(c)],
    )
    con.executemany(
        "INSERT INTO mem VALUES (-1, ?, ?, false, ?, ?)",
        [(cid, s, round(sc, 3), r) for s, cid, sc, r in stage1_followers],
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

    # ---- Stage 2 programmatic network validation (filters multi-handle studios & thin groups) ---
    print("Evaluating Stage-1 independent timing & Stage-2 network validation ...", flush=True)
    legacy_s1 = compute_legacy_7day(con, stage1_all_set, stage1_core_set, len(stage1_networks), len(edges))
    stage1_timing_rows, _ = compute_timing_check(con, edges, stage1_networks, stage1_followers, legacy_s1)
    val_old_ids, excl_old_ids, val_reasons, s1_us_sd = validate_stage1_groups(
        con, stage1_timing_rows, stage1_networks, stage1_followers
    )
    old_to_new = {old: new for new, old in enumerate(val_old_ids)}

    # Build network_groups.csv across ALL Stage-1 groups (validated=True first, then excluded=False)
    # so excluded clusters remain transparently documented as aggregate rows without naming their stores.
    group_rows = []
    for old_gid in val_old_ids + excl_old_ids:
        is_val = old_gid in old_to_new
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
                   round(100.0 * count(*) FILTER (WHERE usage_hours <= 2.0) / NULLIF(count(*) FILTER (WHERE usage_hours IS NOT NULL), 0), 1) AS pct_le_2h,
                   round(100.0 * count(*) FILTER (WHERE rating = 5 AND length(trim(COALESCE(body, ''))) >= 40 AND regexp_matches(body, '{BROCHURE_PATTERN}'))
                         / NULLIF(count(*) FILTER (WHERE rating = 5 AND length(trim(COALESCE(body, ''))) >= 40), 0), 1) AS pct_brochure,
                   min(reviewed_on) AS first_review,
                   max(reviewed_on) AS last_review
            FROM rv
            WHERE (is_core AND network = ?) OR (NOT is_core AND synced_network = ?)
        """, [old_gid, old_gid])
        pct_le_2h = float(info.pop("pct_le_2h") or 0.0)
        top_devs = con.execute("""
            SELECT COALESCE(developer_name, dev_key) AS dn, dev_key, count(*) AS n
            FROM rv
            WHERE (is_core AND network = ?) OR (NOT is_core AND synced_network = ?)
            GROUP BY 1, 2
            ORDER BY 3 DESC, 1 ASC
            LIMIT 3
        """, [old_gid, old_gid]).fetchall()
        top_ctry = con.execute("""
            SELECT COALESCE(country, '?'), count(DISTINCT store) AS n
            FROM rv
            WHERE (is_core AND network = ?) OR (NOT is_core AND synced_network = ?)
            GROUP BY 1
            ORDER BY 2 DESC, 1 ASC
            LIMIT 3
        """, [old_gid, old_gid]).fetchall()
        tdevs = sorted(det["target_lookup"].get(old_gid, {}).keys())
        dev_ctry_summary = ""
        if tdevs:
            dc_rows = con.execute("""
                WITH dc AS (
                    SELECT COALESCE(ad.dev_key, '?' || a.handle) AS dk,
                           first(COALESCE(NULLIF(trim(a.developer_country), ''), '?') ORDER BY (a.developer_country IS NULL), a.handle) AS ctry
                    FROM apps a LEFT JOIN app_dev ad ON ad.app_handle = a.handle
                    WHERE COALESCE(ad.dev_key, '?' || a.handle) = ANY(?)
                    GROUP BY 1
                )
                SELECT ctry, count(*) AS n FROM dc GROUP BY 1 ORDER BY 2 DESC, 1 ASC
            """, [tdevs]).fetchall()
            dev_ctry_summary = ", ".join(f"{n} {c}" for c, n in dc_rows)
        revs_n = info["reviews"] or 1
        nd_us, pk_us, asia_us = s1_us_sd.get(old_gid, (0, 100.0, 0.0))
        note = build_group_note(
            is_val=is_val,
            info=info,
            timing_row=stage1_timing_rows[old_gid],
            reasons=val_reasons[old_gid],
            target_devs_count=len(tdevs),
            dev_ctry_summary=dev_ctry_summary,
            us_sd_tuple=(nd_us, pk_us, asia_us),
            pct_le_2h=pct_le_2h,
        )
        group_rows.append({
            "network_id": old_to_new[old_gid] if is_val else "",
            "stage1_group_id": old_gid,
            "validated": is_val,
            "validation_reasons": ";".join(val_reasons[old_gid]),
            "target_devs_count": len(tdevs),
            "target_dev_countries": dev_ctry_summary,
            "us_store_days": nd_us,
            "us_pct_peak": pk_us,
            "us_pct_asia": asia_us,
            **info,
            "top_developers": ", ".join(f"{dn} ({round(100 * cnt / revs_n)}%)" for dn, _, cnt in top_devs) if is_val else "",
            "top_countries": ", ".join(f"{c} ({cnt})" for c, cnt in top_ctry),
            "note": note,
        })
    write_csv(
        args.out_dir / "network_groups.csv",
        [
            "network_id", "stage1_group_id", "validated", "validation_reasons",
            "core_stores", "synced_stores", "total_stores", "reviews", "apps",
            "developers", "countries", "pct_five_star", "pct_le_7d", "pct_ge_4w", "pct_brochure",
            "first_review", "last_review", "top_developers", "top_countries", "note",
        ],
        group_rows,
    )

    # ---- Switch to the validated Tier 1 networks for all store/review/app/headline tables -------
    networks = [stage1_networks[old] for old in val_old_ids]
    followers = [(s, old_to_new[cid], sc, r) for s, cid, sc, r in stage1_followers if cid in old_to_new]
    val_target_lookup = {old_to_new[old]: det["target_lookup"].get(old, {}) for old in val_old_ids}
    core_set = set().union(*networks) if networks else set()
    val_all_set = core_set | {s for s, _, _, _ in followers}
    excluded_stores = stage1_all_set - val_all_set

    con.execute("CREATE OR REPLACE TEMP TABLE core_mem (network INT, store VARCHAR)")
    con.executemany("INSERT INTO core_mem VALUES (?, ?)", [(i, s) for i, c in enumerate(networks) for s in sorted(c)])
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

    # ---- Corpus & headline totals (validated Tier 1 networks) -----------------------------------
    corpus = query_one(con, """
        SELECT count(*) AS reviews,
               count(DISTINCT app_handle) AS apps,
               count(DISTINCT store) AS stores,
               min(reviewed_on) AS first,
               max(reviewed_on) AS last
        FROM live
    """)
    corpus["total_reviews_incl_removed"] = query_one(con, "SELECT count(*) AS n FROM reviews")["n"]
    corpus["total_apps_with_reviews"] = query_one(con, "SELECT count(DISTINCT app_handle) AS n FROM reviews")["n"]
    corpus["total_stores_incl_removed"] = query_one(con, "SELECT count(DISTINCT store) AS n FROM rs")["n"]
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
    corpus["self_review_edges_excluded"] = query_one(con, """
        WITH x AS (
            SELECT DISTINCT p.store, COALESCE(ad.dev_key, '?' || p.app_handle) AS dk,
                   regexp_replace(lower(COALESCE(p.store_name, '')), '[^a-z0-9]+', '', 'g') AS ns,
                   regexp_replace(lower(COALESCE(a.developer_handle, '')), '[^a-z0-9]+', '', 'g') AS ndh,
                   regexp_replace(lower(COALESCE(a.developer_name, '')), '[^a-z0-9]+', '', 'g') AS ndn
            FROM period p LEFT JOIN app_dev ad ON ad.app_handle = p.app_handle JOIN apps a ON a.handle = p.app_handle
            WHERE NOT p.default_name
        )
        SELECT count(*) AS n FROM x WHERE length(ns) >= 4 AND (ns = ndh OR ns = ndn)
    """)["n"]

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
               count(*) FILTER (WHERE reviewed_on >= '{CRACKDOWN}' AND app_handle NOT IN (SELECT app_handle FROM gone_apps)) AS since_crackdown_listed,
               count(*) FILTER (WHERE reviewed_on >= '{CRACKDOWN}' AND app_handle IN (SELECT app_handle FROM gone_apps)) AS since_crackdown_delisted,
               count(*) FILTER (WHERE reviewed_on >= '2026-01-01') AS in_2026,
               count(DISTINCT app_handle) FILTER (WHERE built_for_shopify) AS bfs_apps_touched
        FROM rv
    """)
    totals["networks"] = len(networks)
    totals["largest_network"] = len(networks[0]) if networks else 0
    totals["network_sizes"] = [len(c) for c in networks]
    fol_counts = collections.Counter(cid for _, cid, _, _ in followers)
    totals["network_total_sizes"] = [len(networks[i]) + fol_counts.get(i, 0) for i in range(len(networks))]
    on_removed_apps = query_one(con, "SELECT count(*) AS reviews, count(DISTINCT app_handle) AS apps FROM rv WHERE app_handle IN (SELECT app_handle FROM gone_apps)")
    totals["reviews_on_removed_apps"] = on_removed_apps["reviews"]
    totals["removed_apps"] = on_removed_apps["apps"]
    gone_handles = {r[0] for r in con.execute("SELECT app_handle FROM gone_apps").fetchall()}

    all_groups = {
        "raw_groups": len(det["raw_networks"]),
        "stage1_groups": len(stage1_networks),
        "stage1_core_stores": len(stage1_core_set),
        "stage1_synced_stores": len(stage1_followers),
        "stage1_total_stores": len(stage1_all_set),
        "groups": len(networks),
        "stores": sum(len(c) for c in networks),
        "reviews": query_one(con, "SELECT count(*) AS n FROM period JOIN core_mem USING (store)")["n"],
        "excluded_groups": [
            {
                "stage1_group_id": r["stage1_group_id"],
                "core_stores": r["core_stores"],
                "synced_stores": r["synced_stores"],
                "total_stores": r["total_stores"],
                "reviews": r["reviews"],
                "developers": r["developers"],
                "target_devs_count": r["target_devs_count"],
                "target_dev_countries": r["target_dev_countries"],
                "us_store_days": r["us_store_days"],
                "note": r["note"],
            }
            for r in group_rows if not r["validated"]
        ],
    }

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
               count(rv.id) FILTER (WHERE rv.app_handle NOT IN (SELECT app_handle FROM gone_apps)) AS listed_reviews,
               count(rv.id) FILTER (WHERE rv.app_handle IN (SELECT app_handle FROM gone_apps)) AS delisted_reviews,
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
        ["month", "reviews", "listed_reviews", "delisted_reviews", "active_stores", "apps_reviewed", "after_crackdown"],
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
            min(rv.reviewed_on) AS first_review_2025_plus,
            max(rv.reviewed_on) AS last_review,
            COALESCE(max(cd.core_edges), 0) AS core_edges,
            COALESCE(max(ss.synced_core_partners), 0) AS synced_core_partners,
            COALESCE(max(ss.synced_shared_devs), 0) AS synced_shared_devs
        FROM mem m
        JOIN rv ON rv.store = m.store
        LEFT JOIN core_deg cd ON cd.store = m.store
        LEFT JOIN sync_stats ss ON ss.store = m.store
        LEFT JOIN rem ON rem.store = m.store
        GROUP BY m.store, m.is_core, m.network, m.synced_network, m.follow_surprise
        ORDER BY m.is_core DESC, COALESCE(m.network, -1) ASC, COALESCE(m.synced_network, 999) ASC, reviews_2025_plus DESC, m.store ASC
    """)
    # (network_stores.csv & network_edges.csv written below after review-ID forensics & pseudonymization)
    network_lookup = {s: i for i, c in enumerate(networks) for s in c}
    all_set = set(network_lookup) | {s for s, _, _, _ in followers}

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
    # (network_reviews.csv written below after review-ID forensics enrichment)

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
    # (network_apps.csv written below after clear-cut store & priority-audit enrichment)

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
            count(*) FILTER (WHERE net >= 0.3 * total AND a.built_for_shopify) AS leaning_bfs_no_min5,
            count(*) FILTER (WHERE net >= 5 AND net >= 0.5 * total AND a.built_for_shopify) AS majority_bfs,
            (SELECT count(*) FROM apps WHERE built_for_shopify AND listing_status = 200) AS bfs_total
        FROM app_net t
        JOIN apps a ON a.handle = t.app_handle
    """)

    bfs_2026 = query_one(con, """
        SELECT count(*) AS total_10p,
               count(*) FILTER (WHERE t.net >= 1) AS any_network,
               count(*) FILTER (WHERE t.net >= 5 AND t.net >= 0.3 * t.total) AS leaning,
               count(*) FILTER (WHERE t.net >= 0.3 * t.total) AS leaning_no_min5,
               count(*) FILTER (WHERE t.net >= 5 AND t.net >= 0.5 * t.total) AS majority,
               count(*) FILTER (WHERE (t.total - t.net) >= 10) AS non_net_10p_total,
               count(*) FILTER (WHERE (t.total - t.net) >= 10 AND t.net >= 5 AND t.net >= 0.3 * t.total) AS non_net_10p_leaning
        FROM app_net t
        JOIN apps a ON a.handle = t.app_handle
        WHERE a.built_for_shopify AND t.total >= 10 AND a.launched_on >= '2026-01-01'
    """)

    con.execute("CREATE OR REPLACE TEMP TABLE _s1_all (store VARCHAR)")
    con.executemany("INSERT INTO _s1_all VALUES (?)", [(s,) for s in sorted(stage1_all_set)])
    new_app_share = query_one(con, """
        SELECT count(*) AS total,
               count(*) FILTER (WHERE l.store IN (SELECT store FROM mem)) AS network,
               count(*) FILTER (WHERE l.store IN (SELECT store FROM core_mem)) AS core_only,
               count(*) FILTER (WHERE l.store IN (SELECT store FROM _s1_all)) AS stage1_all_network,
               count(DISTINCT l.app_handle) AS apps_2026_any_review,
               count(DISTINCT l.app_handle) FILTER (WHERE l.store IN (SELECT store FROM mem)) AS apps_2026_network_review
        FROM live l
        JOIN apps a ON a.handle = l.app_handle
        WHERE a.launched_on >= '2026-01-01'
          AND l.reviewed_on >= '2026-10-01'
          AND l.reviewed_on < '2026-12-01'
    """)
    top50_new = con.execute("""
        SELECT count(*) AS n
        FROM live l JOIN apps a ON a.handle = l.app_handle
        WHERE a.launched_on >= '2026-01-01' AND l.reviewed_on >= '2026-10-01' AND l.reviewed_on < '2026-12-01'
          AND l.store IN (SELECT store FROM mem)
        GROUP BY l.app_handle ORDER BY 1 DESC LIMIT 50
    """).fetchall()
    new_app_share["top50_apps_share_pct"] = round(100.0 * sum(r[0] for r in top50_new) / new_app_share["network"], 1) if new_app_share["network"] else 0.0
    new_app_share["windows"] = {
        "oct_nov": query_one(con, """
            SELECT count(*) AS total, count(*) FILTER (WHERE l.store IN (SELECT store FROM mem)) AS network
            FROM live l JOIN apps a ON a.handle = l.app_handle
            WHERE a.launched_on >= '2026-01-01' AND l.reviewed_on >= '2026-10-01' AND l.reviewed_on < '2026-12-01'
        """),
        "sep_nov": query_one(con, """
            SELECT count(*) AS total, count(*) FILTER (WHERE l.store IN (SELECT store FROM mem)) AS network
            FROM live l JOIN apps a ON a.handle = l.app_handle
            WHERE a.launched_on >= '2026-01-01' AND l.reviewed_on >= '2026-09-01' AND l.reviewed_on < '2026-12-01'
        """),
        "jul_nov": query_one(con, """
            SELECT count(*) AS total, count(*) FILTER (WHERE l.store IN (SELECT store FROM mem)) AS network
            FROM live l JOIN apps a ON a.handle = l.app_handle
            WHERE a.launched_on >= '2026-01-01' AND l.reviewed_on >= '2026-07-01' AND l.reviewed_on < '2026-12-01'
        """),
        "all_2026": query_one(con, """
            SELECT count(*) AS total, count(*) FILTER (WHERE l.store IN (SELECT store FROM mem)) AS network
            FROM live l JOIN apps a ON a.handle = l.app_handle
            WHERE a.launched_on >= '2026-01-01' AND l.reviewed_on >= '2026-01-01'
        """),
        "age_le_90d_oct": query_one(con, """
            SELECT count(*) AS total, count(*) FILTER (WHERE l.store IN (SELECT store FROM mem)) AS network
            FROM live l JOIN apps a ON a.handle = l.app_handle
            WHERE a.launched_on IS NOT NULL AND date_diff('day', a.launched_on, l.reviewed_on) BETWEEN 0 AND 90
              AND l.reviewed_on >= '2026-10-01' AND l.reviewed_on < '2026-11-01'
        """),
        "age_le_90d_nov": query_one(con, """
            SELECT count(*) AS total, count(*) FILTER (WHERE l.store IN (SELECT store FROM mem)) AS network
            FROM live l JOIN apps a ON a.handle = l.app_handle
            WHERE a.launched_on IS NOT NULL AND date_diff('day', a.launched_on, l.reviewed_on) BETWEEN 0 AND 90
              AND l.reviewed_on >= '2026-11-01' AND l.reviewed_on < '2026-12-01'
        """),
        "all_apps_oct_nov": query_one(con, """
            SELECT count(*) AS total, count(*) FILTER (WHERE l.store IN (SELECT store FROM mem)) AS network
            FROM live l
            WHERE l.reviewed_on >= '2026-10-01' AND l.reviewed_on < '2026-12-01'
        """),
    }
    for _wk, _wv in new_app_share["windows"].items():
        _wv["share_pct"] = round(100.0 * _wv["network"] / _wv["total"], 1) if _wv["total"] else 0.0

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
    cohort_non_net_10p = query_rows(con, """
        SELECT year(a.launched_on) AS year,
               count(*) AS apps,
               count(*) FILTER (WHERE t.net >= 0.3 * t.total) AS leaning,
               count(*) FILTER (WHERE t.net >= 0.5 * t.total) AS majority
        FROM app_net t
        JOIN apps a ON a.handle = t.app_handle
        WHERE (t.total - t.net) >= 10 AND a.launched_on >= '2021-01-01'
        GROUP BY 1
        ORDER BY 1
    """)
    cohort_2026_detail = query_one(con, """
        SELECT count(*) AS total_10p,
               count(*) FILTER (WHERE t.net >= 0.3 * t.total) AS leaning,
               count(*) FILTER (WHERE t.net >= 0.3 * t.total AND (t.total - t.net) < 10) AS leaning_lt10_non_net,
               count(*) FILTER (WHERE t.net >= 0.3 * t.total AND (t.total - t.net) < 5) AS leaning_lt5_non_net
        FROM app_net t
        JOIN apps a ON a.handle = t.app_handle
        WHERE t.total >= 10 AND a.launched_on >= '2026-01-01'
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
    cohort_sep_2026 = query_rows(con, """
        WITH y AS (
            SELECT app_handle,
                   count(*) AS total,
                   count(*) FILTER (WHERE store IN (SELECT store FROM mem)) AS net
            FROM live
            WHERE reviewed_on >= '2026-09-01'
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
        {"denominator": "non_network_10p", "launch_year": c["year"], "apps": c["apps"], "leaning_30pct": c["leaning"], "majority_50pct": c["majority"]}
        for c in cohort_non_net_10p
    ] + [
        {"denominator": "reviews_in_2026", "launch_year": c["year"], "apps": c["apps"], "leaning_30pct": c["leaning"], "majority_50pct": c["majority"]}
        for c in cohort_2026
    ] + [
        {"denominator": "reviews_since_2026_09", "launch_year": c["year"], "apps": c["apps"], "leaning_30pct": c["leaning"], "majority_50pct": c["majority"]}
        for c in cohort_sep_2026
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
               l.store, l.reviewed_on AS d, l.usage_text AS usage, l.id, l.edited
        FROM period l
        JOIN apps a ON a.handle = l.app_handle
        WHERE l.store IN ({trio_sql})
        ORDER BY l.app_handle, l.reviewed_on, l.id
    """)
    by_app_trio: dict[str, dict] = {}
    for r in trio_raw:
        entry = by_app_trio.setdefault(
            r["handle"],
            {"handle": r["handle"], "name": r["name"], "developer": r["developer"], "dates": {}, "usage": {}, "ids": {}, "edited": {}},
        )
        if r["store"] not in entry["dates"]:
            entry["dates"][r["store"]] = r["d"]
            entry["usage"][r["store"]] = r["usage"] or ""
            entry["ids"][r["store"]] = r["id"]
            entry["edited"][r["store"]] = bool(r["edited"])

    def trio_span(a: dict) -> int:
        ds = [datetime.date.fromisoformat(d) for d in a["dates"].values()]
        return (max(ds) - min(ds)).days

    apps_trio = sorted(by_app_trio.values(), key=lambda a: (-len(a["dates"]), trio_span(a) if len(a["dates"]) >= 2 else 9999, min(a["dates"].values()), a["handle"]))
    same_day_trio_apps = [a for a in apps_trio if len(a["dates"]) == 3 and trio_span(a) == 0 and len(set(a["usage"].values())) == 1]
    trio_summary = {
        "stores": [trio_by_store[s] for s in TRIO if s in trio_by_store],
        "total_distinct_apps": len(apps_trio),
        "shared_by_all": sum(1 for a in apps_trio if len(a["dates"]) == 3),
        "all3_within_7_days": sum(1 for a in apps_trio if len(a["dates"]) == 3 and trio_span(a) <= 7),
        "all3_same_day_same_install": len(same_day_trio_apps),
        "all3_same_day_unedited": sum(1 for a in same_day_trio_apps if not any(a["edited"].values())),
        "all3_same_day_edited_sync": sum(1 for a in same_day_trio_apps if any(a["edited"].values())),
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

    # ---- 5-star writing forensics (unmatched 2025+ AND matched Jul-Dec 2026 on 2026 apps) ------
    def writing_profile(where: str, *, matched: bool = False) -> dict:
        extra = ""
        if matched:
            extra = "AND p.reviewed_on >= '2026-07-01' AND a.launched_on >= '2026-01-01'"
        return query_one(con, f"""
            SELECT count(*) AS n,
                   100.0 * count(*) FILTER (WHERE regexp_matches(p.body, '{BROCHURE_PATTERN}')) / NULLIF(count(*), 0) AS pct_brochure,
                   100.0 * count(*) FILTER (WHERE regexp_matches(p.body, '(?i)\\b(support|customer service|team)\\b')) / NULLIF(count(*), 0) AS pct_support,
                   100.0 * count(*) FILTER (WHERE regexp_matches(p.body, '(?i)\\bthank')) / NULLIF(count(*), 0) AS pct_thanks,
                   100.0 * count(*) FILTER (WHERE p.body LIKE '%!%') / NULLIF(count(*), 0) AS pct_exclam,
                   100.0 * count(*) FILTER (WHERE p.usage_hours >= 24 AND p.usage_hours < 168) / NULLIF(count(p.usage_hours), 0) AS pct_1_7_days,
                   100.0 * count(*) FILTER (WHERE p.usage_hours < 720) / NULLIF(count(p.usage_hours), 0) AS pct_within_month
            FROM period p
            JOIN apps a ON a.handle = p.app_handle
            WHERE p.rating = 5 AND length(trim(COALESCE(p.body, ''))) >= 40 {extra} AND {where}
        """)

    # Overlapping (app, calendar-month) comparison weighted to Tier 1 cell counts so app/prompt mix
    # is held fixed rather than comparing against non-network apps.
    am_rows = con.execute(f"""
        SELECT p.app_handle, strftime(p.reviewed_on, '%Y-%m') AS ym,
               (p.store IN (SELECT store FROM mem)) AS is_net,
               regexp_matches(p.body, '{BROCHURE_PATTERN}') AS brochure,
               regexp_matches(p.body, '(?i)\\b(support|customer service|team)\\b') AS support,
               regexp_matches(p.body, '(?i)\\bthank') AS thanks,
               (p.body LIKE '%!%') AS exclam,
               (p.usage_hours >= 24 AND p.usage_hours < 168) AS d1_6,
               (p.usage_hours < 720) AS lt_30d,
               (p.usage_hours IS NOT NULL) AS has_u
        FROM period p
        WHERE p.rating = 5 AND length(trim(COALESCE(p.body, ''))) >= 40
    """).fetchall()
    am_cells: dict[tuple[str, str], list[list[tuple]]] = collections.defaultdict(lambda: [[], []])
    for ah, ym, is_net, br, sup, thk, exc, d16, lt30, hu in am_rows:
        am_cells[(ah, ym)][1 if is_net else 0].append((br, sup, thk, exc, d16, lt30, hu))
    ov_cells = 0
    ov_net_n = ov_oth_n = ov_net_u = 0
    ov_net = [0.0] * 6
    ov_oth = [0.0] * 6
    for oth_l, net_l in am_cells.values():
        if not oth_l or not net_l:
            continue
        ov_cells += 1
        w = len(net_l)
        ov_net_n += w
        ov_oth_n += len(oth_l)
        for k in range(4):
            ov_net[k] += sum(1 for x in net_l if x[k])
            ov_oth[k] += w * (sum(1 for x in oth_l if x[k]) / len(oth_l))
        nu = [x for x in net_l if x[6]]
        ou = [x for x in oth_l if x[6]]
        if nu and ou:
            wu = len(nu)
            ov_net_u += wu
            for k in (4, 5):
                ov_net[k] += sum(1 for x in nu if x[k])
                ov_oth[k] += wu * (sum(1 for x in ou if x[k]) / len(ou))

    def _am_dict(vals: list[float], n_all: int, n_u: int) -> dict:
        return {
            "n": n_all,
            "pct_brochure": round(100.0 * vals[0] / n_all, 1) if n_all else 0.0,
            "pct_support": round(100.0 * vals[1] / n_all, 1) if n_all else 0.0,
            "pct_thanks": round(100.0 * vals[2] / n_all, 1) if n_all else 0.0,
            "pct_exclam": round(100.0 * vals[3] / n_all, 1) if n_all else 0.0,
            "pct_1_7_days": round(100.0 * vals[4] / n_u, 1) if n_u else 0.0,
            "pct_within_month": round(100.0 * vals[5] / n_u, 1) if n_u else 0.0,
        }

    writing = {
        "network": writing_profile("p.store IN (SELECT store FROM mem)"),
        "everyone": writing_profile("p.store NOT IN (SELECT store FROM mem)"),
        "matched": {
            "network": writing_profile("p.store IN (SELECT store FROM mem)", matched=True),
            "everyone": writing_profile(
                "p.store NOT IN (SELECT store FROM mem) AND p.app_handle NOT IN (SELECT DISTINCT app_handle FROM rv)",
                matched=True,
            ),
        },
        "app_month_overlap": {
            "cells": ov_cells,
            "network_reviews_covered": ov_net_n,
            "other_reviews_in_cells": ov_oth_n,
            "network": _am_dict(ov_net, ov_net_n, ov_net_u),
            "everyone_weighted": _am_dict(ov_oth, ov_net_n, ov_net_u),
        },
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

    # (country_hops.csv written below after id_forensics so only corroborated names are published)
    country_hops_count_all = len(hop_groups)

    # ---- Word-for-word copies & shared wording (uncapped via 14-day sliding window + same-app) --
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
        r["ord"] = datetime.date.fromisoformat(r["d"]).toordinal()
        r["norm_body"] = re.sub(r"\W+", " ", r["body"]).strip().lower()
        by_app_c[r["app_handle"]].append(r)

    def shared_wording(by_app: dict[str, list[dict]], in_network: bool, *, allowed_apps: set[str] | None = None):
        tested, found = 0, []
        per_app: dict[str, list[int]] = {}
        for app_h, group in by_app.items():
            if allowed_apps is not None and app_h not in allowed_apps:
                continue
            sel = [r for r in group if r["in_network"] == in_network]
            if len(sel) < 2:
                continue
            sel.sort(key=lambda x: (x["ord"], x["id"]))
            seen: set[tuple[str, str]] = set()
            n_sel = len(sel)
            app_t = app_s = app_id = 0
            for i in range(n_sel):
                a = sel[i]
                oa = a["ord"]
                sa = a["store"]
                ra = a["runs"]
                lra = len(ra)
                for j in range(i + 1, n_sel):
                    b = sel[j]
                    gap = b["ord"] - oa
                    if gap > 14:
                        break
                    sb = b["store"]
                    if sa == sb:
                        continue
                    key = (sa, sb) if sa < sb else (sb, sa)
                    if key in seen:
                        continue
                    seen.add(key)
                    tested += 1
                    app_t += 1
                    lrb = len(b["runs"])
                    smaller = lra if lra < lrb else lrb
                    if smaller >= 5:
                        common = len(ra & b["runs"])
                        if common >= 5 and common >= 0.25 * smaller:
                            is_id = a["norm_body"] == b["norm_body"]
                            app_s += 1
                            if is_id:
                                app_id += 1
                            ordered = (a, b) if (a["d"], a["id"]) <= (b["d"], b["id"]) else (b, a)
                            found.append({
                                "overlap": common / smaller,
                                "identical": is_id,
                                "days_apart": gap,
                                "pair": ordered,
                            })
            if app_t > 0:
                per_app[app_h] = [app_t, app_s, app_id]
        return tested, found, per_app

    net_tested, net_found, net_per_app = shared_wording(by_app_c, True)
    rest_tested, rest_found, rest_per_app = shared_wording(by_app_c, False)
    # Stratified comparison strictly on apps that have >= 1 compared 14-day pair on BOTH sides.
    both_pair_apps = sorted(set(net_per_app.keys()) & set(rest_per_app.keys()))
    bp_net_t = sum(net_per_app[ah][0] for ah in both_pair_apps)
    bp_net_s = sum(net_per_app[ah][1] for ah in both_pair_apps)
    bp_net_id = sum(net_per_app[ah][2] for ah in both_pair_apps)
    bp_oth_t = sum(rest_per_app[ah][0] for ah in both_pair_apps)
    bp_oth_s = sum(rest_per_app[ah][1] for ah in both_pair_apps)
    bp_oth_id = sum(rest_per_app[ah][2] for ah in both_pair_apps)
    mh_s_num = mh_s_den = mh_id_num = mh_id_den = 0.0
    for ah in both_pair_apps:
        nt_, ns_, nid_ = net_per_app[ah]
        ot_, os_, oid_ = rest_per_app[ah]
        tot_ = nt_ + ot_
        mh_s_num += ns_ * (ot_ - os_) / tot_
        mh_s_den += (nt_ - ns_) * os_ / tot_
        mh_id_num += nid_ * (ot_ - oid_) / tot_
        mh_id_den += (nt_ - nid_) * oid_ / tot_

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
    # (verbatim_copies.csv written below after id_forensics pseudonymization)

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
        "same_apps": {
            "apps": len(both_pair_apps),
            "network_pairs_compared": bp_net_t,
            "network_shared": bp_net_s,
            "network_identical": bp_net_id,
            "everyone_pairs_compared": bp_oth_t,
            "everyone_shared": bp_oth_s,
            "everyone_identical": bp_oth_id,
            "mh_or_shared": round(mh_s_num / mh_s_den, 2) if mh_s_den > 0 else 0.0,
            "mh_or_identical": round(mh_id_num / mh_id_den, 2) if mh_id_den > 0 else 0.0,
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

    # ---- Removed-inclusive run with full Stage-2 validation -------------------------------------
    # Temporarily switch to removed-inclusive views, run Stage 1 + Stage 2 unchanged, then restore.
    setup_base_views(con, since=SINCE, include_removed=True)
    det_all = detect_networks(con)
    incl_nets = det_all["networks"]
    incl_foll = det_all["followers"]
    incl_edges = det_all["edges"]
    incl_core = set().union(*incl_nets) if incl_nets else set()
    incl_all = incl_core | {s for s, _, _, _ in incl_foll}
    con.execute("CREATE OR REPLACE TEMP TABLE core_mem (network INT, store VARCHAR)")
    con.executemany("INSERT INTO core_mem VALUES (?, ?)", [(i, s) for i, c in enumerate(incl_nets) for s in sorted(c)])
    con.execute("CREATE OR REPLACE TEMP TABLE edge (s1 VARCHAR, s2 VARCHAR, surprise DOUBLE, best_r INT, shared_devs INT)")
    con.executemany("INSERT INTO edge VALUES (?, ?, ?, ?, ?)", incl_edges)
    con.execute("CREATE OR REPLACE TEMP TABLE mem (network INT, synced_network INT, store VARCHAR, is_core BOOLEAN, follow_surprise DOUBLE, follow_devs INT)")
    con.executemany("INSERT INTO mem VALUES (?, NULL, ?, true, NULL, NULL)", [(i, s) for i, c in enumerate(incl_nets) for s in sorted(c)])
    con.executemany("INSERT INTO mem VALUES (-1, ?, ?, false, ?, ?)", [(cid, s, round(sc, 3), r) for s, cid, sc, r in incl_foll])
    con.execute("""
        CREATE OR REPLACE TEMP TABLE rv AS
        SELECT m.network, m.synced_network, m.is_core, l.*, a.name AS app_name, a.developer_name,
               COALESCE(ad.dev_key, '?' || l.app_handle) AS dev_key, a.launched_on, a.built_for_shopify
        FROM period l JOIN mem m USING (store) LEFT JOIN app_dev ad ON ad.app_handle = l.app_handle JOIN apps a ON a.handle = l.app_handle
    """)
    leg_incl = compute_legacy_7day(con, incl_all, incl_core, len(incl_nets), len(incl_edges))
    trows_incl, _ = compute_timing_check(con, incl_edges, incl_nets, incl_foll, leg_incl)
    incl_val_ids, _, _, _ = validate_stage1_groups(con, trows_incl, incl_nets, incl_foll)
    incl_val_core = set().union(*(incl_nets[gid] for gid in incl_val_ids)) if incl_val_ids else set()
    incl_val_foll = [(s, cid, sc, r) for s, cid, sc, r in incl_foll if cid in set(incl_val_ids)]
    incl_val_set = incl_val_core | {s for s, _, _, _ in incl_val_foll}

    # Restore live views and live validated Tier 1 temp tables before computing downstream metrics.
    setup_base_views(con, since=SINCE, include_removed=False)
    con.execute("CREATE OR REPLACE TEMP TABLE core_mem (network INT, store VARCHAR)")
    con.executemany("INSERT INTO core_mem VALUES (?, ?)", [(i, s) for i, c in enumerate(networks) for s in sorted(c)])
    con.execute("CREATE OR REPLACE TEMP TABLE edge (s1 VARCHAR, s2 VARCHAR, surprise DOUBLE, best_r INT, shared_devs INT)")
    con.executemany("INSERT INTO edge VALUES (?, ?, ?, ?, ?)", edges)
    con.execute("CREATE OR REPLACE TEMP TABLE mem (network INT, synced_network INT, store VARCHAR, is_core BOOLEAN, follow_surprise DOUBLE, follow_devs INT)")
    con.executemany("INSERT INTO mem VALUES (?, NULL, ?, true, NULL, NULL)", [(i, s) for i, c in enumerate(networks) for s in sorted(c)])
    con.executemany("INSERT INTO mem VALUES (-1, ?, ?, false, ?, ?)", [(cid, s, round(sc, 3), r) for s, cid, sc, r in followers])
    con.execute("""
        CREATE OR REPLACE TEMP TABLE rv AS
        SELECT m.network, m.synced_network, m.is_core, l.*, a.name AS app_name, a.developer_name,
               COALESCE(ad.dev_key, '?' || l.app_handle) AS dev_key, a.launched_on, a.built_for_shopify
        FROM period l JOIN mem m USING (store) LEFT JOIN app_dev ad ON ad.app_handle = l.app_handle JOIN apps a ON a.handle = l.app_handle
    """)
    con.execute("CREATE OR REPLACE TEMP TABLE mem_all (store VARCHAR)")
    con.executemany("INSERT INTO mem_all VALUES (?)", [(s,) for s in sorted(incl_val_set)])

    gone = "app_handle IN (SELECT app_handle FROM gone_apps)"
    status_sql = f"""
        count(*) AS reviews,
        count(*) FILTER (WHERE deleted_at IS NOT NULL) AS seen_removed,
        count(*) FILTER (WHERE deleted_at IS NULL AND {gone}) AS app_removed,
        count(*) FILTER (WHERE deleted_at IS NULL AND NOT {gone} AND last_seen_at >= TIMESTAMPTZ '{RECHECKED_SINCE}') AS seen_up,
        count(*) FILTER (WHERE deleted_at IS NULL AND NOT {gone} AND last_seen_at >= TIMESTAMPTZ '{RECHECKED_SINCE}' AND first_seen_at = last_seen_at) AS first_seen_in_recheck_window,
        count(*) FILTER (WHERE deleted_at IS NULL AND NOT {gone} AND last_seen_at < TIMESTAMPTZ '{RECHECKED_SINCE}') AS not_requested_again
    """
    captured = {
        "rechecked_since": RECHECKED_SINCE,
        "published_set": query_one(con, f"SELECT count(DISTINCT store) AS stores, {status_sql} FROM rs WHERE reviewed_on >= '{SINCE}' AND store IN (SELECT store FROM mem)"),
        "with_removed": {
            **query_one(con, f"SELECT count(DISTINCT store) AS stores, {status_sql} FROM rs WHERE reviewed_on >= '{SINCE}' AND store IN (SELECT store FROM mem_all)"),
            "core_stores": len(incl_val_core),
            "synced_stores": len(incl_val_foll),
            "networks": len(incl_val_ids),
            "stage1_networks": len(incl_nets),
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
    same_apps_by_month = query_rows(con, f"""
        WITH app_status AS (
            SELECT app_handle,
                   count(*) FILTER (WHERE deleted_at IS NULL AND last_seen_at < TIMESTAMPTZ '{RECHECKED_SINCE}') AS unknown,
                   count(*) FILTER (WHERE store IN (SELECT store FROM mem_all)) AS net_n
            FROM rs WHERE reviewed_on >= '{SINCE}' AND NOT {gone} GROUP BY 1
        ),
        sub AS (
            SELECT r.*, (r.store IN (SELECT store FROM mem_all)) AS is_net,
                   strftime(r.reviewed_on, '%Y-%m') AS ym
            FROM rs r JOIN app_status s USING (app_handle)
            WHERE r.reviewed_on >= '{SINCE}' AND s.unknown = 0 AND s.net_n > 0
        )
        SELECT ym AS bucket,
               count(*) FILTER (WHERE is_net) AS network_reviews,
               count(*) FILTER (WHERE is_net AND deleted_at IS NOT NULL) AS network_removed,
               count(*) FILTER (WHERE NOT is_net) AS other_reviews,
               count(*) FILTER (WHERE NOT is_net AND deleted_at IS NOT NULL) AS other_removed
        FROM sub GROUP BY 1 ORDER BY 1
    """)
    # Full within-app and app x month stratification on the wider validated set
    sa_detail_rows = con.execute(f"""
        WITH app_status AS (
            SELECT app_handle,
                   count(*) FILTER (WHERE deleted_at IS NULL AND last_seen_at < TIMESTAMPTZ '{RECHECKED_SINCE}') AS unknown,
                   count(*) FILTER (WHERE store IN (SELECT store FROM mem_all)) AS net_n
            FROM rs WHERE reviewed_on >= '{SINCE}' AND NOT {gone} GROUP BY 1
        )
        SELECT r.app_handle, strftime(r.reviewed_on, '%Y-%m') AS ym,
               (r.store IN (SELECT store FROM mem_all)) AS is_net,
               (r.deleted_at IS NOT NULL) AS is_del
        FROM rs r JOIN app_status s USING (app_handle)
        WHERE r.reviewed_on >= '{SINCE}' AND s.unknown = 0 AND s.net_n > 0
    """).fetchall()
    sa_by_app: dict[str, list[int]] = collections.defaultdict(lambda: [0, 0, 0, 0])
    sa_by_am: dict[tuple[str, str], list[int]] = collections.defaultdict(lambda: [0, 0, 0, 0])
    for ah, ym, is_net, is_del in sa_detail_rows:
        da = sa_by_app[ah]
        dm = sa_by_am[(ah, ym)]
        if is_net:
            da[0] += 1; dm[0] += 1
            if is_del: da[1] += 1; dm[1] += 1
        else:
            da[2] += 1; dm[2] += 1
            if is_del: da[3] += 1; dm[3] += 1
    obs_a, exp_a, cov_a = 0, 0.0, 0
    obs_a10, exp_a10, cov_a10 = 0, 0.0, 0
    mh_num, mh_den = 0.0, 0.0
    low_nr, low_nd, low_or, low_od = 0, 0, 0, 0
    hi_nr, hi_nd, hi_or, hi_od = 0, 0, 0, 0
    for ah, (nr_, nd_, or_, od_) in sa_by_app.items():
        if or_ > 0:
            obs_a += nd_; exp_a += nr_ * (od_ / or_); cov_a += nr_
            n_tot = nr_ + or_
            mh_num += nd_ * (or_ - od_) / n_tot
            mh_den += (nr_ - nd_) * od_ / n_tot
        if or_ >= 10:
            obs_a10 += nd_; exp_a10 += nr_ * (od_ / or_); cov_a10 += nr_
        sh = nr_ / (nr_ + or_)
        if sh < 0.10:
            low_nr += nr_; low_nd += nd_; low_or += or_; low_od += od_
        if sh >= 0.50:
            hi_nr += nr_; hi_nd += nd_; hi_or += or_; hi_od += od_
    obs_am, exp_am, cov_am = 0, 0.0, 0
    for (_, _), (nr_, nd_, or_, od_) in sa_by_am.items():
        if nr_ > 0 and or_ > 0:
            obs_am += nd_; exp_am += nr_ * (od_ / or_); cov_am += nr_
    live_t1_surv = query_one(con, f"""
        WITH app_status AS (
            SELECT app_handle,
                   count(*) FILTER (WHERE deleted_at IS NULL AND last_seen_at < TIMESTAMPTZ '{RECHECKED_SINCE}') AS unknown,
                   count(*) FILTER (WHERE store IN (SELECT store FROM mem)) AS net_n
            FROM rs WHERE reviewed_on >= '{SINCE}' AND NOT {gone} GROUP BY 1
        )
        SELECT count(DISTINCT r.app_handle) AS apps,
               count(*) FILTER (WHERE r.store IN (SELECT store FROM mem)) AS network_reviews,
               count(*) FILTER (WHERE r.store IN (SELECT store FROM mem) AND r.deleted_at IS NOT NULL) AS network_removed,
               count(*) FILTER (WHERE r.store NOT IN (SELECT store FROM mem)) AS other_reviews,
               count(*) FILTER (WHERE r.store NOT IN (SELECT store FROM mem) AND r.deleted_at IS NOT NULL) AS other_removed
        FROM rs r JOIN app_status s USING (app_handle)
        WHERE r.reviewed_on >= '{SINCE}' AND s.unknown = 0 AND s.net_n > 0
    """)
    sa_obj = captured["same_apps"]
    raw_net_rate = sa_obj["network_removed"] / sa_obj["network_reviews"] if sa_obj["network_reviews"] else 0.0
    raw_oth_rate = sa_obj["other_removed"] / sa_obj["other_reviews"] if sa_obj["other_reviews"] else 0.0
    exp_net_del = sum(
        row["network_reviews"] * (row["other_removed"] / row["other_reviews"])
        for row in same_apps_by_month if row["other_reviews"] > 0
    )
    sa_obj["raw_ratio"] = round(raw_net_rate / raw_oth_rate, 2) if raw_oth_rate > 0 else 0.0
    sa_obj["expected_network_removed_month_adj"] = round(exp_net_del, 1)
    sa_obj["month_adjusted_ratio"] = round(sa_obj["network_removed"] / exp_net_del, 2) if exp_net_del > 0 else 0.0
    sa_obj["same_app_obs"] = obs_a
    sa_obj["same_app_exp"] = round(exp_a, 1)
    sa_obj["same_app_covered"] = cov_a
    sa_obj["same_app_ratio"] = round(obs_a / exp_a, 2) if exp_a > 0 else 0.0
    sa_obj["mantel_haenszel_or"] = round(mh_num / mh_den, 2) if mh_den > 0 else 0.0
    sa_obj["same_app_10p_obs"] = obs_a10
    sa_obj["same_app_10p_exp"] = round(exp_a10, 1)
    sa_obj["same_app_10p_covered"] = cov_a10
    sa_obj["same_app_10p_ratio"] = round(obs_a10 / exp_a10, 2) if exp_a10 > 0 else 0.0
    sa_obj["same_app_month_obs"] = obs_am
    sa_obj["same_app_month_exp"] = round(exp_am, 1)
    sa_obj["same_app_month_covered"] = cov_am
    sa_obj["same_app_month_ratio"] = round(obs_am / exp_am, 2) if exp_am > 0 else 0.0
    sa_obj["low_share_lt10"] = {"network_removed": low_nd, "network_reviews": low_nr, "other_removed": low_od, "other_reviews": low_or}
    sa_obj["high_share_ge50"] = {"network_removed": hi_nd, "network_reviews": hi_nr, "other_removed": hi_od, "other_reviews": hi_or}
    sa_obj["live_tier1_survivorship"] = live_t1_surv
    sa_obj["by_month"] = same_apps_by_month
    cap_rows: dict[str, list[dict]] = collections.defaultdict(list)
    for r in query_rows(con, f"""
        SELECT l.id, l.app_handle, l.store, l.reviewed_on AS d, l.body, true AS in_network, l.deleted_at IS NOT NULL AS removed
        FROM rs l
        WHERE l.reviewed_on >= '{SINCE}' AND l.rating = 5 AND length(l.body) >= 90 AND l.store IN (SELECT store FROM mem_all)
        ORDER BY l.app_handle, l.id
    """):
        r["runs"] = four_word_runs(r["body"])
        r["ord"] = datetime.date.fromisoformat(r["d"]).toordinal()
        r["norm_body"] = re.sub(r"\W+", " ", r["body"]).strip().lower()
        cap_rows[r["app_handle"]].append(r)
    cap_tested, cap_found, _ = shared_wording(cap_rows, True)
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
    dispute_sql = ", ".join(f"'{a}'" for a in sorted(RAID_APPS | DISPUTE_APPS))
    install_inc_sql = ", ".join(str(i) for i in sorted(INSTALL_OR_INCENTIVE_IDS))
    one_star_totals = query_one(con, f"""
        SELECT count(*) AS total,
               count(*) FILTER (WHERE id IN ({said_ids_sql})) AS confessions,
               count(*) FILTER (
                   WHERE app_handle IN ({dispute_sql})
                     AND id NOT IN ({said_ids_sql})
                     AND id NOT IN ({install_inc_sql})
               ) AS raid_or_dispute,
               count(*) FILTER (
                   WHERE id IN ({install_inc_sql})
                     AND id NOT IN ({said_ids_sql})
               ) AS unpaid_install_or_incentive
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
    numbered_phone_revs = 0
    pk_phone_revs = 0
    generic_phone_revs = 0
    no_phone_revs = 0
    for s in said_rows:
        body = s["body"] or ""
        tokens = TOKEN_RE.findall(body)
        if tokens:
            numbered_phone_revs += 1
            if any(re.match(r"^(?:\+92 3\d\d|03\d\d )", prefix) for _, prefix in tokens):
                pk_phone_revs += 1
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
            if not phone_tokens:
                if "[PHONE]" in body_safe:
                    generic_phone_revs += 1
                    phone_tokens = ["[PHONE] (masked in snapshot)"]
                else:
                    no_phone_revs += 1
        confessions_csv.append({
            **{k: v for k, v in s.items() if k != "body"},
            "claim_type": "unpaid_payment_claimed",
            "phone_tokens": "; ".join(phone_tokens),
            "body_redacted": re.sub(r"\s*\n\s*", " ", body_safe).strip(),
        })
    write_csv(
        args.out_dir / "confessions.csv",
        [
            "review_id", "url", "in_set", "in_core", "claim_type", "store", "store_name", "country",
            "app_handle", "app_name", "built_for_shopify", "reviewed_on", "rating",
            "usage_text", "edited", "removed_at_snapshot", "phone_tokens", "body_redacted",
        ],
        confessions_csv,
    )

    network_said = [s for s in confessions_csv if s["in_set"]]
    confessors = sorted({s["store"] for s in network_said})
    all_said_stores = sorted({s["store"] for s in confessions_csv})
    # Activity-matched expectation: match each complaining store on its distinct dev count in sd.
    by_k_tot = collections.Counter(det["store_k"].values())
    by_k_t1 = collections.Counter(det["store_k"][st] for st in all_set if st in det["store_k"])
    exp_matched = sum(
        (by_k_t1[det["store_k"].get(st, 0)] / by_k_tot[det["store_k"].get(st, 0)])
        if by_k_tot.get(det["store_k"].get(st, 0), 0) > 0 else 0.0
        for st in all_said_stores
    )
    exp_uniform = len(all_said_stores) * totals["stores"] / corpus["period_stores"] if corpus["period_stores"] else 0.0
    said_summary = {
        "total_reviews": len(confessions_csv),
        "total_stores": len(all_said_stores),
        "stores_with_3p_devs": sum(1 for st in all_said_stores if det["store_k"].get(st, 0) >= 3),
        "network_reviews": len(network_said),
        "network_stores": len(confessors),
        "other_reviews": sum(1 for s in confessions_csv if not s["in_set"]),
        "other_stores": len({s["store"] for s in confessions_csv if not s["in_set"]}),
        "unpaid_explicit_reviews": len(confessions_csv),
        "unpaid_explicit_stores": len(all_said_stores),
        "unpaid_explicit_network_stores": len(confessors),
        "solicitation_only_reviews": 0,
        "expected_by_chance_matched": round(exp_matched, 2),
        "expected_by_chance_uniform": round(exp_uniform, 2),
        "removed_at_snapshot": sum(1 for s in confessions_csv if s["removed_at_snapshot"] is not None),
        "numbered_phone_reviews": numbered_phone_revs,
        "distinct_phone_tokens": len(shared_token_stores),
        "pakistani_phone_reviews": pk_phone_revs,
        "generic_masked_phone_reviews": generic_phone_revs,
        "no_phone_reviews": no_phone_revs,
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
        elif rid in INSTALL_OR_INCENTIVE_IDS:
            cat = "unpaid_install_or_incentive"
            if rid == 2008127:
                note = "Claims unpaid payment after installing the app on 200 client stores"
            elif rid == 2322376:
                note = "Claims unpaid payment for a requested installation/service"
            elif rid == 2451419:
                note = "Alleges the app owner solicited paid reviews (does not claim paid work; later edited to 5★ after capture)"
            else:
                note = "States the reviewer was offered an incentive to leave a positive review"
        elif ah == "chatifai":
            cat = "coordinated_1star_raid"
            note = "One of several 1-star reviews these stores posted on this app within three days; an earlier review here asks for an unpaid review fee"
        elif ah == "ai-autocomplete":
            cat = "coordinated_1star_raid"
            note = "One of several 1-star reviews these stores posted on this app on the same day"
        elif ah in ("decionis-checkout-gate", "sp-recovery-monkey"):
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
    # (one_star_audit.csv written below after id_forensics pseudonymization)

    # Remove legacy Tier-2 watchlist CSVs if present (lower-confidence watchlists intentionally omitted).
    for legacy_wl in ("watchlist_single_dev.csv", "watchlist_surges.csv"):
        (args.out_dir / legacy_wl).unlink(missing_ok=True)
    tiers_summary = {
        "tier1": {
            "groups": totals["networks"],
            "core_stores": totals["core_stores"],
            "synced_stores": totals["synced_stores"],
            "stores": totals["stores"],
            "reviews": totals["reviews"],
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

    # ---- Null permutation simulations (400 shuffles across 4 models, testing Stage 1) -----------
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
            "shuffle_hash": "independent_order_hash",
            **run_null_simulations(
                con,
                real_edges=edges,
                real_networks=stage1_networks,
                real_core_set=stage1_core_set,
                real_target_lookup=det["target_lookup"],
            ),
        }
        null_path.write_text(json.dumps(null_checks, indent=2, sort_keys=False) + "\n", encoding="utf-8")

    # ---- Exact BiCM consistency check (Stage 1) & Review-ID clock forensics (validated Tier 1) -
    print("Computing exact BiCM consistency check & review-ID clock forensics ...", flush=True)
    bicm_crosscheck = compute_exact_bicm_crosscheck(con, edges, stage1_core_set, det["store_k"], det["dev_n"], det["M"])
    id_forensics = compute_review_id_forensics(
        con, networks, followers, val_target_lookup, copy_csv_rows, det["store_k"]
    )

    corr_stores = id_forensics["corroborated_stores"]
    print("Computing post-network campaign segmentation & cadence checks ...", flush=True)
    campaigns_out = compute_campaign_analysis(con, networks, corr_stores, corpus["last"])
    write_csv(
        args.out_dir / "campaigns.csv",
        [
            "campaign_id", "network_id", "app_handle", "app_name", "app_url", "developer_name",
            "built_for_shopify", "listed", "launched_on", "wave_num", "total_app_waves",
            "prev_wave_gap_days", "start_date", "end_date", "window_days", "network_reviews",
            "corroborated_reviews", "non_network_reviews", "total_window_reviews",
            "pct_five_star", "active_days", "max_per_day", "reviews_per_day",
            "same_day_gap_pct", "weekend_pct", "fano_daily", "cv_id_gap",
            "median_usage_days", "install_spread_ratio", "usage_date_corr", "cadence_style",
        ],
        campaigns_out["rows"],
    )

    st_markers = id_forensics["store_markers"]
    st_strong_markers = id_forensics["store_strong_markers"]
    st_families = id_forensics["store_families"]
    pod_counts = id_forensics["pod_partner_count"]

    # Publication naming policy:
    # - All validated Tier 1 stores keep their public review-card display name (with identity caveat).
    # - Stores outside validated Tier 1 (in network_edges.csv) use x-<hex8> pseudonyms.
    def pub_store_info(store: str) -> tuple[str, str, str, bool]:
        if store in all_set:
            parts = store.split(" @ ", 1)
            return store, parts[0], (parts[1] if len(parts) == 2 else "?"), False
        ps, pn, pc = pseudonym_for(store, "x")
        return ps, pn, pc, True

    # Strongly-corroborated & multi-family slices of Oct-Nov 2026 new-app share + monthly 2026 series
    con.execute("CREATE OR REPLACE TEMP TABLE _corr_s (store VARCHAR, is_corr BOOLEAN, fams INT)")
    con.executemany(
        "INSERT INTO _corr_s VALUES (?, ?, ?)",
        [(s, s in corr_stores, len(st_families.get(s, []))) for s in sorted(all_set)],
    )
    nas_extra = query_one(con, """
        SELECT count(*) FILTER (WHERE cs.is_corr) AS corroborated,
               count(*) FILTER (WHERE cs.fams >= 2) AS two_families
        FROM live l
        JOIN apps a ON a.handle = l.app_handle
        LEFT JOIN _corr_s cs ON cs.store = l.store
        WHERE a.launched_on >= '2026-01-01'
          AND l.reviewed_on >= '2026-10-01'
          AND l.reviewed_on < '2026-12-01'
    """)
    new_app_share["corroborated"] = nas_extra["corroborated"]
    new_app_share["two_families"] = nas_extra["two_families"]
    monthly_2026_share = query_rows(con, """
        SELECT strftime(l.reviewed_on, '%Y-%m') AS month,
               count(*) AS total,
               count(*) FILTER (WHERE cs.store IS NOT NULL) AS network,
               count(*) FILTER (WHERE cs.is_corr) AS corroborated
        FROM live l
        JOIN apps a ON a.handle = l.app_handle
        LEFT JOIN _corr_s cs ON cs.store = l.store
        WHERE a.launched_on >= '2026-01-01' AND l.reviewed_on >= '2026-01-01'
        GROUP BY 1 ORDER BY 1
    """)
    for _mr in monthly_2026_share:
        _mr["share_pct"] = round(100.0 * _mr["network"] / _mr["total"], 1) if _mr["total"] else 0.0
        _mr["corroborated_pct"] = round(100.0 * _mr["corroborated"] / _mr["total"], 1) if _mr["total"] else 0.0
        _mr["partial"] = _mr["month"] == corpus["last"][:7]
    new_app_share["monthly_2026"] = monthly_2026_share

    # Pre-October 2026 time-split holdout sensitivity (fit Stage 1 + Stage 2 strictly on reviewed_on < 2026-10-01)
    setup_base_views(con, since=SINCE, until="2026-10-01")
    det_pre = detect_networks(con)
    pre_nets, pre_foll, pre_edges = det_pre["networks"], det_pre["followers"], det_pre["edges"]
    pre_core = set().union(*pre_nets) if pre_nets else set()
    pre_all = pre_core | {s for s, _, _, _ in pre_foll}
    con.execute("CREATE OR REPLACE TEMP TABLE core_mem (network INT, store VARCHAR)")
    con.executemany("INSERT INTO core_mem VALUES (?, ?)", [(i, s) for i, c in enumerate(pre_nets) for s in sorted(c)])
    con.execute("CREATE OR REPLACE TEMP TABLE edge (s1 VARCHAR, s2 VARCHAR, surprise DOUBLE, best_r INT, shared_devs INT)")
    con.executemany("INSERT INTO edge VALUES (?, ?, ?, ?, ?)", pre_edges)
    con.execute("CREATE OR REPLACE TEMP TABLE mem (network INT, synced_network INT, store VARCHAR, is_core BOOLEAN, follow_surprise DOUBLE, follow_devs INT)")
    con.executemany("INSERT INTO mem VALUES (?, NULL, ?, true, NULL, NULL)", [(i, s) for i, c in enumerate(pre_nets) for s in sorted(c)])
    con.executemany("INSERT INTO mem VALUES (-1, ?, ?, false, ?, ?)", [(cid, s, round(sc, 3), r) for s, cid, sc, r in pre_foll])
    pre_val_ids, _, _, _ = validate_stage1_groups(con, [{}] * len(pre_nets), pre_nets, pre_foll)
    pre_val_set = set().union(*(pre_nets[i] for i in pre_val_ids)) if pre_val_ids else set()
    pre_val_set |= {s for s, cid, _, _ in pre_foll if cid in set(pre_val_ids)}
    # Restore full live period views & validated mem tables
    setup_base_views(con, since=SINCE)
    con.execute("CREATE OR REPLACE TEMP TABLE core_mem (network INT, store VARCHAR)")
    con.executemany("INSERT INTO core_mem VALUES (?, ?)", [(i, s) for i, c in enumerate(networks) for s in sorted(c)])
    con.execute("CREATE OR REPLACE TEMP TABLE edge (s1 VARCHAR, s2 VARCHAR, surprise DOUBLE, best_r INT, shared_devs INT)")
    con.executemany("INSERT INTO edge VALUES (?, ?, ?, ?, ?)", edges)
    con.execute("CREATE OR REPLACE TEMP TABLE mem (network INT, synced_network INT, store VARCHAR, is_core BOOLEAN, follow_surprise DOUBLE, follow_devs INT)")
    con.executemany("INSERT INTO mem VALUES (?, NULL, ?, true, NULL, NULL)", [(i, s) for i, c in enumerate(networks) for s in sorted(c)])
    con.executemany("INSERT INTO mem VALUES (-1, ?, ?, false, ?, ?)", [(cid, s, round(sc, 3), r) for s, cid, sc, r in followers])
    con.execute("CREATE OR REPLACE TEMP TABLE _pre_oct (store VARCHAR)")
    con.executemany("INSERT INTO _pre_oct VALUES (?)", [(s,) for s in sorted(pre_val_set)])
    pre_oct_oct_nov = query_one(con, """
        SELECT count(*) AS total,
               count(*) FILTER (WHERE l.store IN (SELECT store FROM _pre_oct)) AS network
        FROM live l JOIN apps a ON a.handle = l.app_handle
        WHERE a.launched_on >= '2026-01-01' AND l.reviewed_on >= '2026-10-01' AND l.reviewed_on < '2026-12-01'
    """)
    new_app_share["pre_oct_holdout"] = {
        "fit_until": "2026-10-01",
        "validated_networks": len(pre_val_ids),
        "validated_stores": len(pre_val_set),
        "oct_nov_network_reviews": pre_oct_oct_nov["network"],
        "oct_nov_total_reviews": pre_oct_oct_nov["total"],
        "oct_nov_share_pct": round(100.0 * pre_oct_oct_nov["network"] / pre_oct_oct_nov["total"], 2) if pre_oct_oct_nov["total"] else 0.0,
    }

    for row in network_stores_rows:
        orig_s = row["store"]
        ms = st_markers.get(orig_s, [])
        sms = st_strong_markers.get(orig_s, [])
        fams = st_families.get(orig_s, [])
        ps, pn, pc, redacted = pub_store_info(orig_s)
        row["store"] = ps
        row["store_name"] = pn
        row["country"] = pc
        row["display_name_redacted"] = redacted
        row["strong_markers_count"] = len(sms)
        row["strong_markers"] = ";".join(sms)
        row["forensic_markers_count"] = len(ms)
        row["forensic_markers"] = ";".join(ms)
        row["evidence_families_count"] = len(fams)
        row["corroborated"] = orig_s in corr_stores
        row["pod_partners"] = pod_counts.get(orig_s, 0)
    write_csv(
        args.out_dir / "network_stores.csv",
        [
            "store", "store_name", "country", "display_name_redacted", "membership", "network_id", "synced_network_id",
            "follow_surprise_log10", "reviews_2025_plus", "apps_2025_plus", "devs_2025_plus",
            "five_star_reviews", "pct_five_star", "one_star_reviews", "removed_reviews",
            "first_review_2025_plus", "last_review", "core_edges",
            "synced_core_partners", "synced_shared_devs",
            "strong_markers_count", "strong_markers",
            "forensic_markers_count", "forensic_markers", "evidence_families_count", "corroborated", "pod_partners",
        ],
        network_stores_rows,
    )

    edge_rows = []
    for s1, s2, surp, best_r, sh_devs in edges:
        n1 = network_lookup.get(s1)
        n2 = network_lookup.get(s2)
        ps1 = pub_store_info(s1)[0]
        ps2 = pub_store_info(s2)[0]
        edge_rows.append({
            "store_1": ps1,
            "store_2": ps2,
            "shared_devs": sh_devs,
            "best_r": best_r,
            "surprise_log10": round(surp, 3),
            "both_in_core_networks": (n1 is not None and n2 is not None),
            "core_network_id": n1 if (n1 is not None and n1 == n2) else "",
            "both_in_set": (s1 in all_set and s2 in all_set),
            "both_in_stage1_groups": (s1 in stage1_core_set and s2 in stage1_core_set),
        })
    write_csv(
        args.out_dir / "network_edges.csv",
        ["store_1", "store_2", "shared_devs", "best_r", "surprise_log10", "both_in_core_networks", "core_network_id", "both_in_set", "both_in_stage1_groups"],
        edge_rows,
    )

    orig_dates = id_forensics["all_t1_orig_dates"]
    intra_did = id_forensics["intra_rapid_rev_did"]
    cross_did = id_forensics["cross_b2b_rev_did"]
    since_crackdown_listed_orig = 0
    for row in network_reviews_rows:
        orig_s = row["store"]
        rid = row["review_id"]
        od = orig_dates.get(rid)
        od_str = od.isoformat() if isinstance(od, datetime.date) else (od or "")
        row["id_orig_date"] = od_str
        delay = (datetime.date.fromisoformat(row["reviewed_on"]) - od).days if isinstance(od, datetime.date) else 0
        row["edit_delay_days"] = delay if (row["edited"] and delay >= 2) else 0
        row["intra_rapid_did"] = intra_did.get(rid, "")
        row["cross_b2b_did"] = cross_did.get(rid, "")
        row["from_corroborated_store"] = orig_s in corr_stores
        if not row["deleted_at"] and row["app_listed"] and (od_str or row["reviewed_on"]) >= CRACKDOWN:
            since_crackdown_listed_orig += 1
        ps, pn, pc, _ = pub_store_info(orig_s)
        row["store"] = ps
        row["store_name"] = pn
        row["country"] = pc
    totals["since_crackdown_listed_orig_date"] = since_crackdown_listed_orig
    write_csv(
        args.out_dir / "network_reviews.csv",
        [
            "review_id", "url", "app_handle", "app_name", "developer_name",
            "built_for_shopify", "app_listed", "store", "store_name", "country",
            "membership", "network_id", "synced_network_id", "rating", "reviewed_on", "edited",
            "usage_text", "usage_hours", "body_chars", "deleted_at",
            "id_orig_date", "edit_delay_days", "intra_rapid_did", "cross_b2b_did", "from_corroborated_store",
        ],
        network_reviews_rows,
    )

    # Pseudonymize any uncorroborated store names in verbatim_copies.csv & one_star_audit.csv
    for row in copy_csv_rows:
        row["store_1"] = pub_store_info(row["store_1"])[0]
        row["store_2"] = pub_store_info(row["store_2"])[0]
    write_csv(
        args.out_dir / "verbatim_copies.csv",
        [
            "app_handle", "app_name", "app_listed", "identical", "overlap", "days_apart",
            "review_id_1", "url_1", "store_1", "country_1", "date_1", "usage_1",
            "review_id_2", "url_2", "store_2", "country_2", "date_2", "usage_2", "excerpt",
        ],
        copy_csv_rows,
    )

    for row in audit_rows:
        row["store"] = pub_store_info(row["store"])[0]
    write_csv(
        args.out_dir / "one_star_audit.csv",
        ["review_id", "url", "reviewed_on", "app_handle", "app_name", "store", "removed_at_snapshot", "category", "notes", "body_redacted"],
        audit_rows,
    )

    # Country-hops CSV: publish ONLY store keys that are themselves in validated Tier 1,
    # keeping only names with >= 2 Tier-1 keys (zero non-Tier-1 stores).
    pub_hop_groups = []
    for h in hop_groups:
        kept_entries = [e for e in h["entries"] if f"{h['store_name']} @ {e['country']}" in all_set]
        if len(kept_entries) >= 2:
            pub_hop_groups.append({
                "store_name": h["store_name"],
                "total": sum(e["n"] for e in kept_entries),
                "entries": kept_entries,
            })
    country_hop_csv = []
    for h in pub_hop_groups:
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

    cc_rev_by_app = collections.Counter(
        r["app_handle"] for r in network_reviews_rows
        if not r["deleted_at"] and r["from_corroborated_store"]
    )
    for row in network_apps_rows:
        cc_n = cc_rev_by_app.get(row["app_handle"], 0)
        row["corroborated_reviews"] = cc_n
        row["priority_audit"] = bool(
            row["listed"]
            and row["network_reviews"] >= 5
            and row["pct_network"] >= 50.0
            and cc_n >= 3
        )
    write_csv(
        args.out_dir / "network_apps.csv",
        [
            "app_handle", "app_name", "app_url", "developer_name", "launched_on",
            "built_for_shopify", "listed", "total_live_reviews", "network_reviews", "network_stores",
            "pct_network", "avg_rating", "first_network_review", "last_network_review",
            "corroborated_reviews", "priority_audit",
        ],
        network_apps_rows,
    )

    # Pseudonymize any non-corroborated store names in operator_pods.csv and summary top_pairs
    for row in id_forensics["pod_rows"]:
        row["store_1"] = pub_store_info(row["store_1"])[0]
        row["store_2"] = pub_store_info(row["store_2"])[0]
    id_forensics["summary"]["operator_pods"]["top_pairs"] = id_forensics["pod_rows"][:12]
    write_csv(
        args.out_dir / "operator_pods.csv",
        [
            "network_id", "store_1", "store_2", "country_1", "country_2",
            "distinct_days", "diff_dev_days", "events", "avg_did", "min_did",
        ],
        id_forensics["pod_rows"],
    )

    actionable_summary = {
        **id_forensics["actionable"],
        "priority_audit_apps": sum(1 for r in network_apps_rows if r["priority_audit"]),
        "priority_audit_bfs_apps": sum(1 for r in network_apps_rows if r["priority_audit"] and r["built_for_shopify"]),
        "priority_audit_reviews": sum(r["network_reviews"] for r in network_apps_rows if r["priority_audit"]),
        "incidental_1_2_review_apps": sum(1 for r in network_apps_rows if r["network_reviews"] <= 2),
    }

    # ---- Legacy 7-day baseline comparison & independent §7.7 timing check (validated + excluded)
    print("Computing legacy 7-day baseline comparison & validated timing check ...", flush=True)
    legacy = compute_legacy_7day(con, val_all_set, core_set, len(networks), len(edges))
    val_timing_rows, timing_summary = compute_timing_check(con, edges, networks, followers, legacy)
    # Publish all Stage-1 groups in timing_check.csv: validated first, then excluded.
    combined_timing_rows = []
    for row in val_timing_rows:
        old_gid = val_old_ids[row["network_id"]]
        combined_timing_rows.append({"validated": True, "stage1_group_id": old_gid, **row})
    for old_gid in excl_old_ids:
        er = dict(stage1_timing_rows[old_gid])
        er["network_id"] = ""
        combined_timing_rows.append({"validated": False, "stage1_group_id": old_gid, **er})
    write_csv(
        args.out_dir / "timing_check.csv",
        [
            "network_id", "stage1_group_id", "validated", "total_stores", "core_stores", "core_edges",
            "legacy_overlap_stores", "legacy_excluded_stores",
            "dev_overlaps", "cross_le7d_count", "cross_le7d_pct", "cross_median_days",
            "cross_edges_3p_le7d", "null_le7d_mean", "null_le7d_pct", "null_le7d_max",
            "cross_ratio_vs_null", "cross_z_score",
            "null_edges_3p_le7d_mean", "null_edges_3p_le7d_max",
            "intra_stores_k3p", "intra_median_days_all", "intra_le1d_pct_all", "intra_le7d_pct_all",
            "intra_core_gaps", "intra_core_median_days", "intra_core_sameday_pct",
            "intra_core_le1d_pct", "intra_core_le7d_pct",
        ],
        combined_timing_rows,
    )

    # ---- Sensitivity grid -----------------------------------------------------------------------
    if not args.skip_sensitivity:
        print("Running parameter sensitivity grid ...", flush=True)
        val_sens_stats = _stats_for_store_set(
            con, val_all_set, core_set, core_networks=len(networks), edges_count=len(edges)
        )
        sens_rows = run_sensitivity_grid(
            con,
            validated_stats=val_sens_stats,
            excluded_groups_count=len(excl_old_ids),
            legacy=legacy,
        )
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
    hop_by_name = {h["store_name"]: h for h in pub_hop_groups}
    live_checks = {
        "snapshot": snapshot,
        "confessions": [
            {
                "review_id": s["review_id"], "app_handle": s["app_handle"], "app_name": s["app_name"],
                "store_name": s["store_name"], "country": s["country"], "rating": s["rating"],
                "reviewed_on": s["reviewed_on"], "in_set": s["in_set"],
                "claim_type": s["claim_type"],
                "seen_removed": s["removed_at_snapshot"] is not None,
            }
            for s in confessions_csv
        ],
        "identical_pairs": [
            {k: r[k] for k in ("app_handle", "app_name", "days_apart", "review_id_1", "store_1", "date_1", "usage_1", "review_id_2", "store_2", "date_2", "usage_2", "excerpt")}
            for r in copy_csv_rows if r["identical"] and r["app_listed"]
        ],
        "same_day_trio": [
            {
                "app_handle": a["handle"], "app_name": a["name"], "date": a["dates"][TRIO[0]], "usage_text": a["usage"][TRIO[0]],
                "all_edited": any(a["edited"].values()),
                "reviews": [{"store": s, "review_id": a["ids"][s], "edited": a["edited"][s]} for s in TRIO],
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
        "cohort_non_net_10p": cohort_non_net_10p,
        "cohort_2026_detail": cohort_2026_detail,
        "cohort_2026": cohort_2026,
        "cohort_sep_2026": cohort_sep_2026,
        "writing": writing,
        "copies": copies_summary,
        "country_hops_count": len(pub_hop_groups),
        "country_hops_count_all": country_hops_count_all,
        "removed": removed,
        "captured": captured,
        "one_star_totals": one_star_totals,
        "one_star_together": one_star_together,
        "said": said_summary,
        "trio": trio_summary,
        "example_app": example_app_summary,
        "legacy_comparison": legacy["summary"],
        "timing": timing_summary,
        "bicm_crosscheck": bicm_crosscheck,
        "id_forensics": id_forensics["summary"],
        "campaigns": campaigns_out["summary"],
        "actionable": actionable_summary,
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
        f"{totals['synced_stores']} synced; {actionable_summary['corroborated_stores']} corroborated) | "
        f"{totals['reviews']:,} reviews ({100 * totals['five_star'] / totals['reviews']:.1f}% 5★) | "
        f"{totals['apps']} apps | {totals['developers']} developers | "
        f"{totals['since_crackdown_listed']:,} listed ({totals['since_crackdown']:,} incl. delisted) after {CRACKDOWN}"
    )
    print(
        f"BFS 2026: {bfs_2026['leaning']}/{bfs_2026['total_10p']} ({100 * bfs_2026['leaning'] / bfs_2026['total_10p']:.1f}%) at 30%+ & >=5 net "
        f"(non-net 10+: {bfs_2026['non_net_10p_leaning']}/{bfs_2026['non_net_10p_total']}) | "
        f"All BFS: {apps_counts['leaning_bfs']}/{apps_counts['bfs_total']} at 30%+ & >=5 net ({apps_counts['leaning_bfs_no_min5']} without >=5)"
    )
    print(
        f"NEW 2026: {cohort_all[-1]['leaning']}/{cohort_all[-1]['apps']} ({100 * cohort_all[-1]['leaning'] / cohort_all[-1]['apps']:.1f}%) "
        f"(non-net 10+: {cohort_non_net_10p[-1]['leaning']}/{cohort_non_net_10p[-1]['apps']}) | "
        f"Oct-Nov share: {new_app_share['network']:,}/{new_app_share['total']:,} ({100 * new_app_share['network'] / new_app_share['total']:.1f}%; "
        f"corroborated: {new_app_share['corroborated']:,}/{new_app_share['total']:,} = {100 * new_app_share['corroborated'] / new_app_share['total']:.1f}%)"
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

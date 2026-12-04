#!/usr/bin/env python3
"""Build explorer/data.js, the data behind explorer/index.html (the dashboard) and
explorer/slides.html (the post slides).

Everything comes from this repository:
  data/      the snapshot (masked reviews and apps)
  results/   the published results (stores, links, tables, summary)

Definitions ("live", the 2025+ period, small apps, the store key) are imported from
scripts/analyze.py, so every number shown is computed the same way as in the write-up. The script
stops if a figure it recomputes disagrees with results/.

    python explorer/build.py        (from the repository root, after pip install -r requirements.txt)
"""

from __future__ import annotations

import collections
import csv
import datetime
import json
import math
import re
import sys
from pathlib import Path

import networkx as nx
import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
RESULTS = REPO / "results"
DATA = REPO / "data"
sys.path.insert(0, str(REPO / "scripts"))

import analyze  # noqa: E402
import masking  # noqa: E402

EPOCH = datetime.date(2012, 1, 1)
BIG_APP = 400  # apps with more live reviews get a monthly series instead of one point per review
INSTALL_BUCKETS = [  # (label, lower bound in hours); Shopify shows "7 days" as 168 hours
    ("Under 1 hour", 0),
    ("1–23 hours", 1),
    ("1–6 days", 24),
    ("7–29 days", 168),
    ("1–2 months", 720),
    ("3–12 months", 2160),
    ("A year or more", 8760),
]


def read_csv(name: str) -> list[dict]:
    with (RESULTS / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def day(d) -> int:
    if isinstance(d, str):
        d = datetime.date.fromisoformat(d[:10])
    return (d - EPOCH).days


def check(label: str, got, want) -> None:
    if got != want:
        raise SystemExit(f"[MISMATCH] {label}: computed {got!r}, published {want!r}")
    print(f"  ok  {label}: {got}")


def layout_network(stores: list[dict], net_edges: list[tuple[int, int, int]], partners: dict[int, list[tuple[int, int]]]) -> dict[int, tuple[float, float]]:
    """Network 0 in the middle, the smaller networks around it, rule-2 stores settled next to the
    network stores they reviewed alongside. Deterministic (fixed seeds)."""
    by_net: dict[int, list[int]] = collections.defaultdict(list)
    for s in stores:
        if s["core"]:
            by_net[s["net"]].append(s["i"])

    local: dict[int, dict[int, np.ndarray]] = {}
    for nid, nodes in by_net.items():
        node_set = set(nodes)
        g = nx.Graph()
        g.add_nodes_from(nodes)
        for a, b, w in net_edges:
            if a in node_set and b in node_set:
                g.add_edge(a, b, weight=math.sqrt(w))
        # Merged networks can contain 2+ Rule-1 components; bridge them via their real shared-developer pairs
        # so spring_layout keeps the whole network cohesive instead of pushing subcomponents apart.
        if not nx.is_connected(g):
            for a in nodes:
                for b, w in partners.get(a, []):
                    if b in node_set and not g.has_edge(a, b):
                        g.add_edge(a, b, weight=0.35 * math.sqrt(w))
            if not nx.is_connected(g):
                hub = max(nodes, key=lambda v: g.degree(v))
                for comp in nx.connected_components(g):
                    if hub not in comp:
                        rep = max(comp, key=lambda v: g.degree(v))
                        g.add_edge(hub, rep, weight=0.15)
        n = len(nodes)
        pos = nx.spring_layout(g, k=1.15 / math.sqrt(n), iterations=900, seed=7 + nid, weight="weight")
        arr = np.array([pos[v] for v in nodes])
        arr -= np.median(arr, axis=0)
        dists = np.sqrt((arr ** 2).sum(axis=1))
        scale = float(np.percentile(dists, 96)) if n >= 20 else float(dists.max())
        scale = scale or 1.0
        arr /= scale
        # Gently pull any extreme outlier inside 1.15 radius so it never shrinks the cluster visually
        for k in range(len(arr)):
            d = float(np.hypot(arr[k, 0], arr[k, 1]))
            if d > 1.15:
                arr[k] *= 1.15 / d
        local[nid] = {v: arr[k] for k, v in enumerate(nodes)}

    def cluster_radius(n: int) -> float:
        return 0.95 * math.sqrt(n)

    centers: dict[int, np.ndarray] = {0: np.zeros(2)}
    r0 = cluster_radius(len(by_net[0]))
    others = sorted(r for r in by_net if r != 0)
    orbit = r0 + 6.8
    for k, nid in enumerate(others):
        ang = -math.pi / 2 + 2 * math.pi * k / len(others)
        # an ellipse, wider than tall, so the picture fills a page that is wider than tall
        centers[nid] = np.array([math.cos(ang) * orbit * 1.48, math.sin(ang) * orbit * 1.05])

    pos: dict[int, np.ndarray] = {}
    for nid, nodes in by_net.items():
        rad = cluster_radius(len(nodes))
        for v in nodes:
            pos[v] = centers[nid] + local[nid][v] * rad

    # Rule-2 stores: start at the weighted centre of their partners, then a small force simulation
    # with the core network stores held still (pull towards partners, push away from every other dot).
    synced = [s["i"] for s in stores if not s["core"]]
    rng = np.random.default_rng(11)
    for v in synced:
        sn = stores[v].get("syncedNet", -1)
        ps = [(p, w) for p, w in partners.get(v, []) if p in pos and stores[p]["core"] and (sn < 0 or stores[p]["net"] == sn)][:6]
        if not ps:
            ps = [(p, w) for p, w in partners.get(v, []) if p in pos][:6]
        if ps:
            c = sum(pos[p] * w for p, w in ps) / sum(w for _, w in ps)
        else:
            c = np.zeros(2)
        pos[v] = c + rng.normal(0, 1.5, 2)

    fixed = np.array([pos[v] for v in pos if v not in set(synced)])
    mov = np.array([pos[v] for v in synced])
    tgt = []
    for v in synced:
        sn = stores[v].get("syncedNet", -1)
        t = [(pos[p], w) for p, w in partners.get(v, []) if p in pos and stores[p]["core"] and (sn < 0 or stores[p]["net"] == sn)][:6]
        if not t:
            t = [(pos[p], w) for p, w in partners.get(v, []) if p in pos and stores[p]["core"]][:6]
        tgt.append(t)
    for step in range(600):
        cool = 1.0 - step / 600
        force = np.zeros_like(mov)
        for k in range(len(mov)):
            for q, w in tgt[k]:
                force[k] += (q - mov[k]) * 0.012 * math.sqrt(w)
        allpts = np.vstack([fixed, mov])
        for k in range(len(mov)):
            d = mov[k] - allpts
            dist2 = (d ** 2).sum(axis=1) + 1e-6
            near = dist2 < 9.0
            near[len(fixed) + k] = False
            force[k] += (d[near] / dist2[near][:, None]).sum(axis=0) * 0.22
        mov += np.clip(force, -0.6, 0.6) * (0.4 + 0.6 * cool)
    for k, v in enumerate(synced):
        pos[v] = mov[k]
    return {v: (round(float(p[0]), 3), round(float(p[1]), 3)) for v, p in pos.items()}


def main() -> None:
    print("Loading the published snapshot ...")
    con, snapshot = analyze.load_data_into_duckdb(DATA)
    analyze.setup_base_views(con)
    summary = json.loads((RESULTS / "summary.json").read_text(encoding="utf-8"))
    null_file = RESULTS / "null_simulations.json"
    nulls = json.loads(null_file.read_text(encoding="utf-8")) if null_file.exists() else summary["checks"]
    check("snapshot", snapshot, summary["snapshot"])

    # ---- Stores and membership -------------------------------------------------------------------
    store_rows = read_csv("network_stores.csv")
    store_rows.sort(key=lambda s: (s["membership"] != "core", int(s["network_id"]) if s["network_id"] else 99, -int(s["reviews_2025_plus"]), s["store"]))
    sidx = {s["store"]: i for i, s in enumerate(store_rows)}
    con.execute("CREATE OR REPLACE TEMP TABLE mem (store VARCHAR, network INT, synced_network INT, is_core BOOLEAN)")
    con.executemany(
        "INSERT INTO mem VALUES (?, ?, ?, ?)",
        [(s["store"], int(s["network_id"]) if s["network_id"] else -1, int(s["synced_network_id"]) if s.get("synced_network_id") else -1, s["membership"] == "core") for s in store_rows],
    )
    con.execute("CREATE OR REPLACE TEMP TABLE rv AS SELECT l.* FROM period l JOIN mem USING (store)")
    check("live reviews by these stores", con.execute("SELECT count(*) FROM rv").fetchone()[0], summary["totals"]["reviews"])

    confession_rows = read_csv("confessions.csv")
    confessor_stores = {c["store"] for c in confession_rows if c["in_set"] == "True"}
    hop_names = {h["store_name"] for h in read_csv("country_hops.csv")}

    stores = []
    for i, s in enumerate(store_rows):
        stores.append({
            "i": i,
            "key": s["store"],
            "name": s["store_name"],
            "country": s["country"],
            "core": s["membership"] == "core",
            "net": int(s["network_id"]) if s["network_id"] else -1,
            "syncedNet": int(s["synced_network_id"]) if s.get("synced_network_id") else -1,
            "reviews": int(s["reviews_2025_plus"]),
            "apps": int(s["apps_2025_plus"]),
            "devs": int(s["devs_2025_plus"]),
            "five": int(s["five_star_reviews"]),
            "one": int(s["one_star_reviews"]),
            "removed": int(s["removed_reviews"]),
            "firstEver": s["first_review_ever"],
            "first": s["first_review_2025_plus"],
            "last": s["last_review"],
            "links": int(s["core_edges"]),
            "paid": s["store"] in confessor_stores,
            "hop": s["store_name"] in hop_names,
        })

    # ---- Links: rule 1 pairs, and every pair of Tier-1 stores sharing >=1 developer (deg <= MAX_DEV_DEG)
    edge_rows = read_csv("network_edges.csv")
    net_edges = []
    for e in edge_rows:
        if e["both_in_set"] == "True":
            net_edges.append((sidx[e["store_1"]], sidx[e["store_2"]], int(e["shared_devs"])))
    pair_rows = con.execute(f"""
        WITH x AS (
            SELECT sd.store, sd.dev_key
            FROM sd
            JOIN (SELECT dev_key FROM sd GROUP BY 1 HAVING count(*) BETWEEN 2 AND {analyze.MAX_DEV_DEG}) dv USING (dev_key)
            WHERE sd.store IN (SELECT store FROM mem)
        )
        SELECT a.store, b.store, count(*) AS n
        FROM x a
        JOIN x b ON a.dev_key = b.dev_key AND a.store < b.store
        GROUP BY 1, 2
    """).fetchall()
    together = [(sidx[a], sidx[b], n) for a, b, n in pair_rows]
    partners: dict[int, list[tuple[int, int]]] = collections.defaultdict(list)
    for a, b, n in together:
        partners[a].append((b, n))
        partners[b].append((a, n))
    for v in partners:
        partners[v].sort(key=lambda t: (-t[1], t[0]))
    # Every rule-1 link must reappear with the same shared-developer count.
    tmap = {(min(a, b), max(a, b)): n for a, b, n in together}
    bad = [(a, b, w) for a, b, w in net_edges if tmap.get((min(a, b), max(a, b))) != w]
    check("rule-1 links reproduced", len(net_edges) - len(bad), len(net_edges))
    # Rule-2 partner counts within each synced store's followed network must match network_stores.csv.
    mism = 0
    for s, row in zip(stores, store_rows):
        if not s["core"]:
            sn = s["syncedNet"]
            n_core = sum(1 for p, _ in partners[s["i"]] if stores[p]["core"] and stores[p]["net"] == sn)
            if n_core != int(row["synced_core_partners"]):
                mism += 1
    check("rule-2 partner counts reproduced", mism, 0)

    print("Laying out the network ...")
    pos = layout_network(stores, [(a, b, w) for a, b, w in net_edges if stores[a]["core"] and stores[b]["core"]], partners)
    for s in stores:
        s["x"], s["y"] = pos[s["i"]]

    # ---- Apps ------------------------------------------------------------------------------------
    app_rows = read_csv("network_apps.csv")
    bfs_rows = {b["app_handle"]: b for b in read_csv("bfs_apps.csv")}
    aidx = {a["app_handle"]: i for i, a in enumerate(app_rows)}
    con.execute("CREATE OR REPLACE TEMP TABLE ah (h VARCHAR)")
    con.executemany("INSERT INTO ah VALUES (?)", [(h,) for h in aidx])
    tl_rows = con.execute("""
        SELECT l.app_handle, l.reviewed_on, l.rating, (rv.id IS NOT NULL) AS net
        FROM live l
        JOIN ah ON ah.h = l.app_handle
        LEFT JOIN rv ON rv.id = l.id
        ORDER BY l.app_handle, l.reviewed_on, l.id
    """).fetchall()
    per_app: dict[str, list] = collections.defaultdict(list)
    for h, d, r, g in tl_rows:
        per_app[h].append((d, r, int(g)))
    apps = []
    bad_totals = 0
    for i, a in enumerate(app_rows):
        h = a["app_handle"]
        pts = per_app[h]
        if len(pts) != int(a["total_live_reviews"]) or sum(p[2] for p in pts) != int(a["network_reviews"]):
            bad_totals += 1
        if len(pts) <= BIG_APP:
            series = {"kind": "points", "v": [[day(d), r, g] for d, r, g in pts]}
        else:
            months: dict[str, list[int]] = collections.OrderedDict()
            for d, r, g in pts:
                m = d.strftime("%Y-%m")
                months.setdefault(m, [0, 0])
                months[m][0] += 1
                months[m][1] += g
            series = {"kind": "months", "v": [[m, t, g] for m, (t, g) in months.items()]}
        b = bfs_rows.get(h)
        apps.append({
            "i": i,
            "h": h,
            "name": a["app_name"],
            "dev": a["developer_name"] or "",
            "launched": a["launched_on"],
            "bfs": a["built_for_shopify"] == "True",
            "listed": a["listed"] == "True",
            "total": int(a["total_live_reviews"]),
            "net": int(a["network_reviews"]),
            "netStores": int(a["network_stores"]),
            "pct": float(a["pct_network"]),
            "first": a["first_network_review"],
            "last": a["last_network_review"],
            "bfs30": bool(b and b["is_30pct_plus_5p"] == "True"),
            "bfs50": bool(b and b["is_50pct_plus_5p"] == "True"),
            "new10": bool(a["launched_on"] and a["launched_on"] >= "2026-01-01" and int(a["total_live_reviews"]) >= 10),
            "series": series,
        })
    check("app timelines match network_apps.csv", bad_totals, 0)

    # ---- Reviews by these stores (live and removed), with their masked text -----------------------
    review_rows = read_csv("network_reviews.csv")
    bodies = dict(con.execute("""
        SELECT r.id, COALESCE(r.body, '')
        FROM reviews r
        WHERE r.id IN (SELECT id FROM rs JOIN mem USING (store) WHERE reviewed_on >= '2025-01-01')
    """).fetchall())
    copy_rows = read_csv("verbatim_copies.csv")
    copy_ids, identical_ids = set(), set()
    for c in copy_rows:
        ids = (int(c["review_id_1"]), int(c["review_id_2"]))
        copy_ids.update(ids)
        if c["identical"] == "True":
            identical_ids.update(ids)
    paid_ids = {int(c["review_id"]) for c in confession_rows}
    reviews = []
    for r in review_rows:
        rid = int(r["review_id"])
        reviews.append({
            "id": rid,
            "a": aidx.get(r["app_handle"], -1),
            "s": sidx[r["store"]],
            "r": int(r["rating"]),
            "d": r["reviewed_on"],
            "u": r["usage_text"],
            "h": float(r["usage_hours"]) if r["usage_hours"] else None,
            "e": r["edited"] == "True",
            "x": bool(r["deleted_at"]),
            "gone": r["app_listed"] != "True",
            "paid": rid in paid_ids,
            "copy": 2 if rid in identical_ids else (1 if rid in copy_ids else 0),
            "b": bodies.get(rid, ""),
        })
    missing_app = sum(1 for r in reviews if r["a"] < 0 and not r["x"])
    check("live reviews whose app is in network_apps.csv", missing_app, 0)
    # removed reviews can be on apps that only have removed network reviews; keep them with their names
    extra_apps = {}
    for r, row in zip(reviews, review_rows):
        if r["a"] < 0:
            h = row["app_handle"]
            if h not in extra_apps:
                extra_apps[h] = len(apps)
                apps.append({
                    "i": len(apps), "h": h, "name": row["app_name"], "dev": row["developer_name"] or "",
                    "launched": "", "bfs": row["built_for_shopify"] == "True", "listed": row["app_listed"] == "True",
                    "total": 0, "net": 0, "netStores": 0, "pct": 0.0, "first": "", "last": "",
                    "bfs30": False, "bfs50": False, "new10": False, "series": {"kind": "points", "v": []}, "onlyRemoved": True,
                })
            r["a"] = extra_apps[h]

    # ---- Figures the dashboard shows that are not in summary.json --------------------------------
    five = dict(((bool(g), (n, f)) for g, n, f in con.execute("""
        SELECT store IN (SELECT store FROM mem), count(*), count(*) FILTER (WHERE rating = 5)
        FROM period GROUP BY 1
    """).fetchall()))
    check("five-star reviews by these stores", five[True][1], summary["totals"]["five_star"])

    case = " ".join(f"WHEN usage_hours < {INSTALL_BUCKETS[k + 1][1]} THEN {k}" for k in range(len(INSTALL_BUCKETS) - 1))
    hist = {True: [0] * len(INSTALL_BUCKETS), False: [0] * len(INSTALL_BUCKETS)}
    for g, b, n in con.execute(f"""
        SELECT store IN (SELECT store FROM mem), CASE {case} ELSE {len(INSTALL_BUCKETS) - 1} END, count(*)
        FROM period
        WHERE rating = 5 AND length(trim(COALESCE(body, ''))) >= 40 AND usage_hours IS NOT NULL
        GROUP BY 1, 2
    """).fetchall():
        hist[bool(g)][b] = n
    w = summary["writing"]
    check("install-time histogram, these stores, 1–6 days %", round(100 * hist[True][2] / sum(hist[True]), 6), round(w["network"]["pct_1_7_days"], 6))
    check("install-time histogram, other stores, 1–6 days %", round(100 * hist[False][2] / sum(hist[False]), 6), round(w["everyone"]["pct_1_7_days"], 6))

    monthly_all = dict(con.execute("SELECT strftime(reviewed_on, '%Y-%m'), count(*) FROM period GROUP BY 1").fetchall())

    # ---- 2026 launch context (why only 280 new apps reached 10+ reviews) -------------------------
    n26 = con.execute("""
        WITH a26 AS (
            SELECT a.handle,
                   a.listing_status = 200 AS listed,
                   count(l.id) AS total,
                   count(l.id) FILTER (WHERE l.store IN (SELECT store FROM mem)) AS net
            FROM apps a
            LEFT JOIN live l ON l.app_handle = a.handle
            WHERE a.launched_on >= '2026-01-01'
            GROUP BY 1, 2
        )
        SELECT
            count(*) FILTER (WHERE listed) AS listed,
            count(*) FILTER (WHERE listed AND total = 0) AS listed_zero,
            count(*) FILTER (WHERE total >= 10) AS apps_10p,
            count(*) FILTER (WHERE total >= 10 AND net >= 0.3 * total) AS lean_10p,
            count(*) FILTER (WHERE total >= 10 AND net >= 0.5 * total) AS maj_10p
        FROM a26
    """).fetchone()
    c26_pub = next(c for c in summary["cohort"] if c["year"] == 2026)
    check("2026 apps with 10+ reviews", n26[2], c26_pub["apps"])
    check("2026 apps with 10+ reviews, 30%+ from these stores", n26[3], c26_pub["leaning"])
    new2026 = {"listed": n26[0], "listedZero": n26[1], "apps10p": n26[2], "lean10p": n26[3], "maj10p": n26[4]}

    # ---- Example app and trio --------------------------------------------------------------------
    ex = summary["example_app"]
    ex_pts = per_app[ex["handle"]]
    check("example app reviews", len(ex_pts), ex["held_live_reviews"])

    trio_rows = read_csv("trio_checklist.csv")
    trio_keys = [t["store"] for t in summary["trio"]["stores"]]
    trio = []
    for t in trio_rows:
        cells = []
        for prefix in ("luxora", "keebs", "rachaello"):
            if t[f"{prefix}_date"]:
                m = re.search(r"/reviews/(\d+)", t[f"{prefix}_url"])
                cells.append([t[f"{prefix}_date"], t[f"{prefix}_usage"], int(m.group(1)) if m else None])
            else:
                cells.append(None)
        trio.append({
            "a": aidx.get(t["app_handle"], -1),
            "h": t["app_handle"],
            "name": t["app_name"],
            "dev": t["developer_name"],
            "all3": t["shared_by_all_3"] == "True",
            "w7": t["within_7_days"] == "True",
            "same": t["same_day_same_install"] == "True",
            "span": int(t["span_days"]) if t["span_days"] else None,
            "cells": cells,
        })
    check("trio apps shared by all three", sum(t["all3"] for t in trio), summary["trio"]["shared_by_all"])

    # ---- Evidence tables ---------------------------------------------------------------------------
    confessions = []
    for c in confession_rows:
        confessions.append({
            "id": int(c["review_id"]),
            "s": sidx.get(c["store"], -1),
            "store": c["store_name"],
            "country": c["country"],
            "core": c["in_core"] == "True",
            "a": aidx.get(c["app_handle"], -1),
            "app": c["app_name"],
            "d": c["reviewed_on"],
            "u": c["usage_text"],
            "removed": bool(c["removed_at_snapshot"]),
            "phones": sorted(set(re.findall(r"PHONE-\d+", c["phone_tokens"]))),
            "b": c["body_redacted"],
        })
    copies = []
    for c in copy_rows:
        copies.append({
            "a": aidx.get(c["app_handle"], -1),
            "app": c["app_name"],
            "listed": c["app_listed"] == "True",
            "same": c["identical"] == "True",
            "overlap": float(c["overlap"]),
            "days": int(c["days_apart"]),
            "sides": [
                {"id": int(c[f"review_id_{k}"]), "s": sidx.get(c[f"store_{k}"], -1), "store": c[f"store_{k}"].split(" @ ")[0],
                 "country": c[f"country_{k}"], "d": c[f"date_{k}"], "u": c[f"usage_{k}"],
                 "b": bodies.get(int(c[f"review_id_{k}"])) or c["excerpt"]}
                for k in (1, 2)
            ],
        })
    hops = collections.OrderedDict()
    for h in read_csv("country_hops.csv"):
        hops.setdefault(h["store_name"], []).append({
            "country": h["country"], "n": int(h["country_reviews"]), "first": h["first_review"],
            "last": h["last_review"], "id": int(h["sample_review_id"]), "sd": h["sample_date"],
        })
    one_star = [{
        "id": int(o["review_id"]), "d": o["reviewed_on"], "a": aidx.get(o["app_handle"], -1), "app": o["app_name"],
        "s": sidx.get(o["store"], -1), "cat": o["category"], "note": o["notes"], "removed": bool(o["removed_at_snapshot"]),
        "b": o["body_redacted"],
    } for o in read_csv("one_star_audit.csv")]

    payload = {
        "snapshot": snapshot,
        "summary": summary,
        "nulls": nulls,
        "stores": stores,
        "edges": net_edges,
        "together": [[a, b, n] for a, b, n in together],
        "apps": apps,
        "reviews": reviews,
        "five": {"net": five[True], "others": five[False]},
        "install": {"labels": [b[0] for b in INSTALL_BUCKETS], "net": hist[True], "others": hist[False]},
        "monthlyAll": monthly_all,
        "new2026": new2026,
        "monthly": [{"m": m["month"], "n": int(m["reviews"]), "stores": int(m["active_stores"]), "apps": int(m["apps_reviewed"])} for m in read_csv("monthly_volume.csv")],
        "cohorts": [{"basis": c["denominator"], "year": int(c["launch_year"]), "apps": int(c["apps"]), "lean": int(c["leaning_30pct"]), "major": int(c["majority_50pct"])} for c in read_csv("cohorts.csv")],
        "sensitivity": read_csv("sensitivity.csv"),
        "networkGroups": read_csv("network_groups.csv"),
        "watchlistSingleDev": read_csv("watchlist_single_dev.csv"),
        "watchlistSurges": read_csv("watchlist_surges.csv"),
        "trio": trio,
        "trioKeys": [sidx[k] for k in trio_keys],
        "confessions": confessions,
        "copies": copies,
        "hops": [{"name": k, "countries": v} for k, v in hops.items()],
        "oneStar": one_star,
        "epoch": EPOCH.isoformat(),
    }

    # ---- Nothing unmasked may leave this script ----------------------------------------------------
    token = re.compile(r"\[(?:PHONE|EMAIL)-\d+:[^\]]*\]")
    texts = [r["b"] for r in reviews] + [c["b"] for c in confessions] + [s["b"] for c in copies for s in c["sides"]] + [o["b"] for o in one_star]
    leaks = [t[:80] for t in texts if masking.EMAIL_RE.search(token.sub("", t)) or masking.phone_spans(token.sub("", t))]
    check("unmasked emails or phone numbers", len(leaks), 0)

    out = HERE / "data.js"
    out.write_text("window.SFR = " + json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str) + ";\n", encoding="utf-8")
    print(f"Wrote {out} ({out.stat().st_size / 1024:.0f} KB): {len(stores)} stores, {len(net_edges)} links, "
          f"{len(together)} co-review pairs, {len(apps)} apps, {len(reviews)} reviews")


if __name__ == "__main__":
    main()

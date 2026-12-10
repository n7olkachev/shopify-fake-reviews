#!/usr/bin/env python3
"""Build explorer/data.js, the data behind explorer/index.html (the interactive report
and data explorer).

Everything comes from this repository:
  data/      the snapshot (masked reviews and apps)
  results/   the published results (stores, links, tables, summary)

Definitions ("live", the 2025+ period, small apps, the store key) are imported from
scripts/analyze.py, so every number shown is computed the same way as in the write-up. The script
stops if a figure it recomputes disagrees with results/.

    python explorer/build.py        (from the repository root, after pip install -r requirements.txt)
"""

from __future__ import annotations

import base64
import collections
import csv
import datetime
import json
import math
import re
import statistics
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


def build_compare_2026(
    con,
    summary: dict,
    sidx: dict[str, int],
    aidx: dict[str, int],
    raw_to_pub: dict[str, str],
    copy_ids: set[int],
    identical_ids: set[int],
    store_rows: list[dict],
    app_rows: list[dict],
) -> dict:
    """Compute the 2026 clean-vs-Tier-1-heavy comparison, flywheel test, and side-by-side app cards."""
    print("Computing 2026 clean vs. Tier-1 comparison ...")
    snap_date = datetime.date.fromisoformat(summary["snapshot"][:10])
    det = analyze.detect_networks(con)
    s1_all = set()
    for g in det["networks"]:
        s1_all |= g
    for st, _, _, _ in det["followers"]:
        s1_all.add(st)
    t1_raw = set(raw_to_pub.keys())
    excl_s1 = s1_all - t1_raw
    check(
        "excluded Stage-1 stores reproduced",
        len(excl_s1),
        summary["all_groups"]["stage1_total_stores"] - summary["totals"]["stores"],
    )

    con.execute("CREATE OR REPLACE TEMP TABLE _excl_s1 (store VARCHAR)")
    con.executemany("INSERT INTO _excl_s1 VALUES (?)", [(s,) for s in excl_s1])

    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE _daily_bounds AS
        WITH raw AS (
            SELECT reviewed_on AS d, quantile_cont(id, 0.50) AS q50
            FROM reviews WHERE NOT edited AND reviewed_on >= '{analyze.SINCE}'
            GROUP BY 1
        ),
        w AS (
            SELECT d, q50, lag(q50) OVER (ORDER BY d) AS prev_med, lead(q50) OVER (ORDER BY d) AS next_med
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

    store_cc_raw = {
        raw_s: (store_rows[sidx[pub_s]]["corroborated"] == "True")
        for raw_s, pub_s in raw_to_pub.items()
    }
    con.execute("CREATE OR REPLACE TEMP TABLE _t1_cc (store VARCHAR, cc BOOLEAN)")
    con.executemany("INSERT INTO _t1_cc VALUES (?, ?)", list(store_cc_raw.items()))

    heavy_t1_handles = [
        a["app_handle"]
        for a in app_rows
        if float(a["pct_network"]) >= 30.0 and int(a["network_reviews"]) >= 5
    ]
    con.execute("CREATE OR REPLACE TEMP TABLE _heavy_t1 (app_handle VARCHAR)")
    con.executemany("INSERT INTO _heavy_t1 VALUES (?)", [(h,) for h in heavy_t1_handles])

    con.execute("""
        CREATE OR REPLACE TEMP TABLE _all_live AS
        SELECT l.*,
               ad.dev_key,
               (m.store IS NOT NULL) AS is_t1,
               COALESCE(NULLIF(m.network, -1), m.synced_network, -1) AS net_id,
               COALESCE(tc.cc, false) AS is_corrob,
               (e.store IS NOT NULL) AS is_excl_s1
        FROM live l
        LEFT JOIN app_dev ad ON ad.app_handle = l.app_handle
        LEFT JOIN mem m ON m.store = l.store
        LEFT JOIN _t1_cc tc ON tc.store = l.store
        LEFT JOIN _excl_s1 e ON e.store = l.store
    """)
    con.execute("CREATE OR REPLACE TEMP TABLE _alc AS SELECT app_handle, count(*) AS n_live FROM _all_live GROUP BY 1")
    con.execute("""
        CREATE OR REPLACE TEMP TABLE _sp AS
        SELECT l.store,
               count(*) AS st_revs,
               count(DISTINCT l.app_handle) FILTER (WHERE alc.n_live <= 100) AS st_small100,
               count(DISTINCT l.app_handle) FILTER (WHERE l.app_handle IN (SELECT app_handle FROM _heavy_t1)) AS st_heavy_t1
        FROM _all_live l
        LEFT JOIN _alc alc ON alc.app_handle = l.app_handle
        WHERE NOT l.default_name
        GROUP BY 1
    """)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE _dp AS
        WITH ar AS (
            SELECT app_handle,
                   count(*) AS live_revs,
                   count(*) FILTER (WHERE reviewed_on < DATE '2026-01-01') AS pre26_revs,
                   count(*) FILTER (WHERE is_t1) AS t1_revs
            FROM _all_live GROUP BY 1
        )
        SELECT ad.dev_key,
               count(*) FILTER (WHERE a.launched_on < DATE '2026-01-01' OR COALESCE(ar.pre26_revs, 0) > 0) AS true_pre26_apps,
               COALESCE(sum(ar.pre26_revs), 0) AS true_pre26_revs,
               count(*) FILTER (WHERE a.launched_on >= DATE '2026-01-01' AND a.listing_status = 200) AS apps_2026,
               COALESCE(sum(ar.t1_revs), 0) AS dev_t1_revs,
               count(*) FILTER (WHERE COALESCE(ar.t1_revs, 0) >= 5 AND COALESCE(ar.live_revs, 0) > 0 AND 100.0 * ar.t1_revs / ar.live_revs >= 30) AS dev_heavy_t1_apps
        FROM apps a
        JOIN app_dev ad ON ad.app_handle = a.handle
        LEFT JOIN ar ON ar.app_handle = a.handle
        GROUP BY 1
    """)

    # 2026 listed launch funnel
    fn_row = con.execute("""
        WITH a26 AS (
            SELECT a.handle, a.built_for_shopify, COALESCE(alc.n_live, 0) AS n
            FROM apps a LEFT JOIN _alc alc ON alc.app_handle = a.handle
            WHERE a.launched_on >= DATE '2026-01-01' AND a.listing_status = 200
        )
        SELECT count(*),
               count(*) FILTER (WHERE n = 0),
               count(*) FILTER (WHERE n BETWEEN 1 AND 9),
               count(*) FILTER (WHERE n >= 10),
               count(*) FILTER (WHERE n >= 25),
               count(*) FILTER (WHERE n >= 50),
               count(*) FILTER (WHERE n >= 100),
               count(*) FILTER (WHERE built_for_shopify AND n >= 10)
        FROM a26
    """).fetchone()
    funnel = {
        "listed": fn_row[0], "zero": fn_row[1], "r1_9": fn_row[2],
        "r10p": fn_row[3], "r25p": fn_row[4], "r50p": fn_row[5], "r100p": fn_row[6],
        "bfs10p": fn_row[7],
    }

    # Pull all listed 2026 apps with >= 10 live reviews and their reviews
    con.execute("""
        CREATE OR REPLACE TEMP TABLE _revs_282 AS
        SELECT l.*,
               b.d AS id_date,
               COALESCE(b.d, l.reviewed_on) AS orig_date,
               (l.id - b.start_id) / NULLIF(b.end_id - b.start_id, 0) AS day_frac,
               date_diff('day', b.d, l.reviewed_on) AS date_shift_days,
               sp.st_revs, sp.st_small100, sp.st_heavy_t1,
               EXISTS (
                   SELECT 1 FROM _all_live l2
                   WHERE l2.store = l.store AND l2.dev_key = l.dev_key
                     AND l2.app_handle != l.app_handle AND NOT l.default_name
               ) AS st_same_dev
        FROM _all_live l
        JOIN apps a ON a.handle = l.app_handle
        ASOF LEFT JOIN _daily_bounds b ON l.id >= b.start_id
        LEFT JOIN _sp sp ON sp.store = l.store
        WHERE a.launched_on >= DATE '2026-01-01' AND a.listing_status = 200
          AND l.app_handle IN (
              SELECT l0.app_handle FROM _all_live l0 JOIN apps a0 ON a0.handle = l0.app_handle
              WHERE a0.launched_on >= DATE '2026-01-01' AND a0.listing_status = 200
              GROUP BY 1 HAVING count(*) >= 10
          )
    """)

    meta_rows = con.execute("""
        SELECT a.handle, a.name, a.developer_name, a.developer_country, a.launched_on,
               a.built_for_shopify, a.categories,
               dp.true_pre26_apps, dp.true_pre26_revs, dp.apps_2026, dp.dev_t1_revs, dp.dev_heavy_t1_apps
        FROM apps a
        JOIN app_dev ad ON ad.app_handle = a.handle
        JOIN _dp dp ON dp.dev_key = ad.dev_key
        WHERE a.handle IN (SELECT DISTINCT app_handle FROM _revs_282)
    """).fetchall()
    meta_cols = [c[0] for c in con.description]
    meta_by_h = {r[0]: dict(zip(meta_cols, r)) for r in meta_rows}
    check("listed 2026 apps with 10+ live reviews", len(meta_by_h), funnel["r10p"])

    revs_by_h: dict[str, list[dict]] = collections.defaultdict(list)
    r_cur = con.execute("""
        SELECT app_handle, id, rating, reviewed_on, orig_date, edited, body, store_name, country, store,
               default_name, usage_text, usage_hours, day_frac, date_shift_days,
               is_t1, net_id, is_corrob, is_excl_s1, st_revs, st_small100, st_heavy_t1, st_same_dev
        FROM _revs_282
        ORDER BY app_handle, orig_date, id
    """)
    r_cols = [c[0] for c in r_cur.description]
    for row in r_cur.fetchall():
        d = dict(zip(r_cols, row))
        revs_by_h[d["app_handle"]].append(d)

    brochure_re = re.compile(analyze.BROCHURE_PATTERN)
    support_re = re.compile(
        r"(?i)\b(support|customer service|helped|helpful team|responsive|live chat|chat support|"
        r"quick response|fast response|resolved|fixed|kundenservice|kundensupport|assistenza|"
        r"service client|soporte|atendimento|obsługa)\b"
    )
    non_en_re = re.compile(
        r"(?i)\b(und|sehr|super app|danke|funktioniert|wir|sind|très|merci|pour|avec|nous|est|"
        r"une|application|parfait|muy|excelente|para|con|aplicación|ottima|molto|grazie|bardzo|"
        r"świetna|aplikacja|polecam|muito|obrigado|geweldig|zeer|bedankt)\b|"
        r"[äöüßéèêàçñíóúąćęłńśźżа-яА-Я一-龥ぁ-んァ-ン가-힣]"
    )
    eu_re = re.compile(r"(?i)(widerruf|withdrawal|garan|eu warranty|eu guarantee|retractly|eudrop)")
    known_ext_brands = {"chatgpt", "trustpilot", "xero-6", "cart-by-breeze", "inpost-4", "reddit-ads", "bidnamic"}
    red_ocean_topics = {
        "Upsell / Bundles / Cart / Discounts",
        "SEO / AI-AEO / Content",
        "Storefront UX / Variants / Wishlist / Merch",
        "Marketing / Reviews / Loyalty / Quiz",
    }
    west_ctry = {"US", "DE", "GB", "CA", "FR", "AU", "NL", "ES", "AT", "PL", "SE", "DK", "NZ", "IE", "IT", "CH", "BE", "FI", "NO", "EE", "LT", "CZ", "RO", "PT", "HR", "BG", "CY"}
    south_asia_ctry = {"IN", "PK", "BD", "LK"}
    east_se_asia_ctry = {"VN", "HK", "CN", "SG", "TW", "JP", "KR", "MY", "ID", "PH", "TH"}

    def classify_topic(h: str, name: str, cat1: str, is_eu: bool) -> str:
        s = f"{h} {name} {cat1}".lower()
        if is_eu or any(w in s for w in ("gdpr", "cookie", "consent", "privacy", "legal", "age verif")):
            return "Compliance / Legal"
        if any(w in s for w in ("upsell", "bundle", "cart", "free gift", "bogo", "discount", "cross-sell", "cross sell", "volume", "quantity break")):
            return "Upsell / Bundles / Cart / Discounts"
        if any(w in s for w in ("seo", "aeo", "chatgpt", "openai", "llms", "ai visibility", "ai search", "schema", "alt text", "blog")):
            return "SEO / AI-AEO / Content"
        if any(w in s for w in ("whatsapp", "chat", "chatbot", "helpdesk", "inbox")):
            return "Chat / WhatsApp / AI Support"
        if any(w in s for w in ("cod", "shipping", "delivery", "pickup", "inpost", "fulfill", "order", "track", "courier", "invoice", "printer", "purchase order", "inventory", "stock")):
            return "Orders / Shipping / Inventory / Ops"
        if any(w in s for w in ("swatch", "variant", "size chart", "wishlist", "option", "customizer", "try-on", "try on", "product page", "banner", "popup", "pop-up", "section", "page builder", "flipbook")):
            return "Storefront UX / Variants / Wishlist / Merch"
        if any(w in s for w in ("loyalty", "reward", "review", "ugc", "email", "sms", "marketing", "affiliate", "referral", "quiz", "survey")):
            return "Marketing / Reviews / Loyalty / Quiz"
        if any(w in s for w in ("b2b", "wholesale", "pricing", "fee", "surcharge", "currency", "translate", "translation", "market", "redirect", "geo", "lock")):
            return "B2B / Pricing / Markets / Translation"
        return "Other"

    cutoff_30d = snap_date - datetime.timedelta(days=30)
    cutoff_60d = snap_date - datetime.timedelta(days=60)
    prio_handles = {a["app_handle"] for a in app_rows if a["priority_audit"] == "True"}

    recs = []
    for h, m in meta_by_h.items():
        revs = revs_by_h[h]
        n = len(revs)
        t1_n = sum(1 for r in revs if r["is_t1"])
        non_t1_n = n - t1_n
        pct_t1 = 100.0 * t1_n / n
        excl_s1_n = sum(1 for r in revs if r["is_excl_s1"])
        cc_n = sum(1 for r in revs if r["is_corrob"])

        cats = []
        if m["categories"]:
            try:
                cats = [c.get("name", "") for c in json.loads(m["categories"])]
            except Exception:
                pass
        cat1 = cats[0] if cats else "Other"
        is_eu = bool(eu_re.search(m["name"] or "") or eu_re.search(h))
        true_pre26_apps = int(m["true_pre26_apps"] or 0)
        if h in ("judgeme-email", "appstle-pickup-delivery"):
            true_pre26_apps = max(true_pre26_apps, 1)

        avg_r = sum(r["rating"] for r in revs) / n
        pct_5s = 100.0 * sum(1 for r in revs if r["rating"] == 5) / n
        u_days = [r["usage_hours"] / 24.0 for r in revs if r["usage_hours"] is not None]
        med_u = statistics.median(u_days) if u_days else None
        pct_le_7d = 100.0 * sum(1 for u in u_days if u <= 7.0) / len(u_days) if u_days else None
        pct_gt_30d = 100.0 * sum(1 for u in u_days if u > 30.0) / len(u_days) if u_days else None

        bodies = [(r["body"] or "").strip() for r in revs]
        non_empty = [b for b in bodies if b]
        pct_star_only = 100.0 * sum(1 for b in bodies if not b) / n
        pct_short_50 = 100.0 * sum(1 for b in bodies if len(b) < 50) / n
        pct_long_150 = 100.0 * sum(1 for b in bodies if len(b) >= 150) / n
        med_chars = statistics.median([len(b) for b in bodies])
        pct_brochure = 100.0 * sum(1 for b in non_empty if brochure_re.search(b)) / len(non_empty) if non_empty else 0.0
        pct_support = 100.0 * sum(1 for b in non_empty if support_re.search(b)) / len(non_empty) if non_empty else 0.0
        pct_non_en = 100.0 * sum(1 for b in non_empty if non_en_re.search(b)) / len(non_empty) if non_empty else 0.0
        bc = collections.Counter(re.sub(r"\s+", " ", b.lower()) for b in non_empty if len(b) >= 50)
        dup_bodies = sum(v - 1 for v in bc.values() if v > 1)

        dates = sorted(r["orig_date"] for r in revs if r["orig_date"] is not None)
        wknd_pct = 100.0 * sum(1 for d in dates if d.weekday() >= 5) / len(dates)
        active_months = len({(d.year, d.month) for d in dates})
        max14 = 0
        j = 0
        for i in range(len(dates)):
            while j < len(dates) and (dates[j] - dates[i]).days <= 13:
                j += 1
            if j - i > max14:
                max14 = j - i
        pct_peak_14d = 100.0 * max14 / n
        days_to_10th = (dates[9] - m["launched_on"]).days if m["launched_on"] and len(dates) >= 10 else None
        l30 = sum(1 for r in revs if r["reviewed_on"] >= cutoff_30d)
        l30_nt1 = sum(1 for r in revs if r["reviewed_on"] >= cutoff_30d and not r["is_t1"])
        l60_nt1 = sum(1 for r in revs if r["reviewed_on"] >= cutoff_60d and not r["is_t1"])
        t1_dates = [r["reviewed_on"] for r in revs if r["is_t1"]]
        last_t1_date = max(t1_dates) if t1_dates else None

        ids = sorted(r["id"] for r in revs)
        b2b_set = set()
        for i in range(n):
            if (i > 0 and ids[i] - ids[i - 1] <= 5) or (i < n - 1 and ids[i + 1] - ids[i] <= 5):
                b2b_set.add(ids[i])
        pct_b2b = 100.0 * len(b2b_set) / n

        us_clk = [
            r["day_frac"] for r in revs
            if r["country"] == "United States" and not r["edited"] and r["date_shift_days"] == 0
            and r["day_frac"] is not None and 0.0 <= r["day_frac"] <= 1.0
        ]
        us_asia = 100.0 * sum(1 for f in us_clk if f >= 5.0 / 6.0 or f < 1.0 / 3.0) / len(us_clk) if len(us_clk) >= 5 else None
        us_peak = 100.0 * sum(1 for f in us_clk if 0.5 <= f < 5.0 / 6.0) / len(us_clk) if len(us_clk) >= 5 else None

        nd = [r for r in revs if not r["default_name"]]
        pct_1rev = 100.0 * sum(1 for r in nd if (r["st_revs"] or 1) == 1) / len(nd) if nd else None
        med_st_revs = statistics.median([r["st_revs"] or 1 for r in nd]) if nd else None
        pct_serial3 = 100.0 * sum(1 for r in nd if (r["st_small100"] or 0) >= 3) / len(nd) if nd else None
        pct_same_dev = 100.0 * sum(1 for r in nd if r["st_same_dev"]) / len(nd) if nd else None
        nd_nt1 = [r for r in nd if not r["is_t1"]]
        pct_nt1_t1adj = 100.0 * sum(1 for r in nd_nt1 if (r["st_heavy_t1"] or 0) > 0) / len(nd_nt1) if nd_nt1 else None
        pct_edited = 100.0 * sum(1 for r in revs if r["edited"]) / n
        n_countries = len({r["country"] for r in revs if r["country"]})

        suspect = False
        if t1_n == 0:
            if (
                (excl_s1_n >= 3 and (100.0 * excl_s1_n / n) >= 8.0)
                or int(m["dev_heavy_t1_apps"] or 0) >= 1
                or (pct_nt1_t1adj or 0.0) >= 20.0
                or ((pct_same_dev or 0.0) >= 70.0 and pct_5s == 100.0 and (pct_1rev or 100.0) <= 10.0 and int(m["true_pre26_revs"] or 0) < 500)
                or (pct_b2b >= 25.0 and pct_5s == 100.0 and n <= 50)
                or (dup_bodies >= 1 and pct_5s == 100.0)
            ):
                suspect = True

        if pct_t1 >= 30.0:
            seg = "t1_heavy"
        elif t1_n > 0:
            seg = "light"
        elif suspect:
            seg = "suspect"
        else:
            seg = "clean"

        if is_eu:
            arch = "eu"
        elif h in known_ext_brands:
            arch = "brand"
        elif true_pre26_apps >= 1:
            arch = "studio"
        else:
            arch = "indie"

        recs.append({
            "h": h, "name": m["name"], "dev": m["developer_name"] or "", "devCountry": m["developer_country"] or "",
            "launched": m["launched_on"].isoformat() if m["launched_on"] else "",
            "bfs": bool(m["built_for_shopify"]), "cat": cat1, "topic": classify_topic(h, m["name"] or "", cat1, is_eu),
            "is_eu": is_eu, "seg": seg, "arch": arch, "prio": h in prio_handles,
            "true_pre26_apps": true_pre26_apps, "true_pre26_revs": int(m["true_pre26_revs"] or 0),
            "total": n, "net": t1_n, "nonT1": non_t1_n, "cc": cc_n, "pctNet": round(pct_t1, 1),
            "avgRating": round(avg_r, 2), "pct5": round(pct_5s, 1),
            "medU": round(med_u, 1) if med_u is not None else None,
            "pctLe7": round(pct_le_7d, 1) if pct_le_7d is not None else None,
            "pctGt30": round(pct_gt_30d, 1) if pct_gt_30d is not None else None,
            "wknd": round(wknd_pct, 1), "peak14": round(pct_peak_14d, 1), "months": active_months,
            "daysTo10": days_to_10th if (days_to_10th is not None and days_to_10th >= 0) else None,
            "l30": l30, "l30NonT1": l30_nt1, "l60NonT1": l60_nt1, "lastT1": last_t1_date,
            "starOnly": round(pct_star_only, 1), "short50": round(pct_short_50, 1), "long150": round(pct_long_150, 1),
            "medChars": int(round(med_chars)), "support": round(pct_support, 1), "brochure": round(pct_brochure, 1),
            "nonEn": round(pct_non_en, 1), "oneRev": round(pct_1rev, 1) if pct_1rev is not None else None,
            "medStRevs": round(med_st_revs, 1) if med_st_revs is not None else None,
            "serial3": round(pct_serial3, 1) if pct_serial3 is not None else None,
            "b2b": round(pct_b2b, 1), "edited": round(pct_edited, 1), "nCountries": n_countries,
            "usPeak": round(us_peak, 1) if us_peak is not None else None,
            "usAsia": round(us_asia, 1) if us_asia is not None else None,
            "_b2b_set": b2b_set,
        })

    def seg_summary(sub: list[dict]) -> dict:
        return {
            "apps": len(sub),
            "reviews": sum(x["total"] for x in sub),
            "r25p": sum(1 for x in sub if x["total"] >= 25),
            "r50p": sum(1 for x in sub if x["total"] >= 50),
            "r100p": sum(1 for x in sub if x["total"] >= 100),
            "bfs": sum(1 for x in sub if x["bfs"]),
        }

    segments = {k: seg_summary([r for r in recs if r["seg"] == k]) for k in ("clean", "light", "suspect", "t1_heavy")}
    clean_all = [r for r in recs if r["seg"] == "clean"]
    clean_noneu = [r for r in clean_all if not r["is_eu"]]
    clean_indie = [r for r in clean_all if r["arch"] == "indie"]
    bad_30 = [r for r in recs if r["seg"] == "t1_heavy"]
    bad_50 = [r for r in bad_30 if r["pctNet"] >= 50.0]

    archetypes = []
    for k, label in (
        ("indie", "First-time 2026 developers"),
        ("studio", "Existing Shopify studios"),
        ("eu", "EU legal-compliance wave"),
        ("brand", "Known external brands"),
    ):
        sub = [r for r in clean_all if r["arch"] == k]
        archetypes.append({
            "key": k, "label": label, "apps": len(sub),
            "medRevs": round(statistics.median(x["total"] for x in sub), 1) if sub else 0,
            "reviews": sum(x["total"] for x in sub),
            "r25p": sum(1 for x in sub if x["total"] >= 25),
            "r50p": sum(1 for x in sub if x["total"] >= 50),
            "bfs": sum(1 for x in sub if x["bfs"]),
        })

    def med_f(grp: list[dict], fld: str):
        vals = [x[fld] for x in grp if x[fld] is not None]
        return round(statistics.median(vals), 1) if vals else None

    def mwu_f(g1: list[dict], g2: list[dict], fld: str):
        xs = [float(x[fld]) for x in g1 if x[fld] is not None]
        ys = [float(x[fld]) for x in g2 if x[fld] is not None]
        return analyze._fmt_p(analyze._mwu_two_sided_p(xs, ys))

    ro_clean = [r for r in clean_noneu if r["topic"] in red_ocean_topics]
    ro_indie = [r for r in clean_indie if r["topic"] in red_ocean_topics]
    ro_bad = [r for r in bad_30 if r["topic"] in red_ocean_topics]

    def group_metrics(grp: list[dict]) -> dict:
        js = [x for x in grp if x["launched"] <= "2026-09-30"]
        return {
            "n": len(grp),
            "medTotal": med_f(grp, "total"),
            "medNonT1": med_f(grp, "nonT1"),
            "pctBfs": round(100.0 * sum(1 for x in grp if x["bfs"]) / len(grp), 1) if grp else 0.0,
            "pct50p": round(100.0 * sum(1 for x in grp if x["total"] >= 50) / len(grp), 1) if grp else 0.0,
            "pctEstab": round(100.0 * sum(1 for x in grp if x["true_pre26_apps"] >= 1 or x["arch"] == "brand") / len(grp), 1) if grp else 0.0,
            "daysTo10": med_f(grp, "daysTo10"),
            "medU": med_f(grp, "medU"),
            "pctLe7": med_f(grp, "pctLe7"),
            "pctGt30": med_f(grp, "pctGt30"),
            "wknd": med_f(grp, "wknd"),
            "peak14": med_f(grp, "peak14"),
            "months": med_f(grp, "months"),
            "starOnly": med_f(grp, "starOnly"),
            "short50": med_f(grp, "short50"),
            "long150": med_f(grp, "long150"),
            "medChars": med_f(grp, "medChars"),
            "support": med_f(grp, "support"),
            "brochure": med_f(grp, "brochure"),
            "nonEn": med_f(grp, "nonEn"),
            "oneRev": med_f(grp, "oneRev"),
            "medStRevs": med_f(grp, "medStRevs"),
            "serial3": med_f(grp, "serial3"),
            "b2b": med_f(grp, "b2b"),
            "edited": med_f(grp, "edited"),
            "usPeak": med_f(grp, "usPeak"),
            "usAsia": med_f(grp, "usAsia"),
            "jsN": len(js),
            "jsZeroL30NonT1": round(100.0 * sum(1 for x in js if x["l30NonT1"] == 0) / len(js), 1) if js else 0.0,
            "jsZeroL60NonT1": round(100.0 * sum(1 for x in js if x["l60NonT1"] == 0) / len(js), 1) if js else 0.0,
            "js5pL30NonT1": round(100.0 * sum(1 for x in js if x["l30NonT1"] >= 5) / len(js), 1) if js else 0.0,
            "jsMedL30NonT1": round(statistics.median(x["l30NonT1"] for x in js), 1) if js else 0.0,
            "jsMeanL30NonT1": round(sum(x["l30NonT1"] for x in js) / len(js), 2) if js else 0.0,
        }

    p_fields = ("nonT1", "daysTo10", "medU", "pctLe7", "pctGt30", "wknd", "peak14", "months", "starOnly", "short50", "support", "brochure", "nonEn", "oneRev", "medStRevs", "serial3", "b2b", "edited", "usPeak")
    diff = {
        "cleanAll": group_metrics(clean_noneu),
        "cleanIndie": group_metrics(clean_indie),
        "bad30": group_metrics(bad_30),
        "bad50": group_metrics(bad_50),
        "roClean": group_metrics(ro_clean),
        "roIndie": group_metrics(ro_indie),
        "roBad": group_metrics(ro_bad),
        "pIndieVsBad30": {f: mwu_f(clean_indie, bad_30, f) for f in p_fields},
        "pRoCleanVsBad": {f: mwu_f(ro_clean, ro_bad, f) for f in p_fields},
    }

    # Flywheel / Post-campaign flatline
    ended_bad = [r for r in bad_30 if r["lastT1"] is not None and r["lastT1"] < cutoff_30d]
    active_bad = [r for r in bad_30 if r["lastT1"] is not None and r["lastT1"] >= cutoff_30d]
    ended_js = [r for r in ended_bad if r["launched"] <= "2026-09-30"]
    clean_js = [r for r in clean_noneu if r["launched"] <= "2026-09-30"]
    indie_js = [r for r in clean_indie if r["launched"] <= "2026-09-30"]
    bad_js = [r for r in bad_30 if r["launched"] <= "2026-09-30"]
    flywheel = {
        "cutoff": cutoff_30d.isoformat(),
        "cleanAll": {
            "n": len(clean_js), "zeroL30": round(100.0 * sum(1 for x in clean_js if x["l30NonT1"] == 0) / len(clean_js), 1),
            "zeroL60": round(100.0 * sum(1 for x in clean_js if x["l60NonT1"] == 0) / len(clean_js), 1),
            "fivePlusL30": round(100.0 * sum(1 for x in clean_js if x["l30NonT1"] >= 5) / len(clean_js), 1),
            "medL30": round(statistics.median(x["l30NonT1"] for x in clean_js), 1),
            "meanL30": round(sum(x["l30NonT1"] for x in clean_js) / len(clean_js), 2),
            "medLaunch": sorted(x["launched"] for x in clean_js)[len(clean_js) // 2],
        },
        "cleanIndie": {
            "n": len(indie_js), "zeroL30": round(100.0 * sum(1 for x in indie_js if x["l30NonT1"] == 0) / len(indie_js), 1),
            "zeroL60": round(100.0 * sum(1 for x in indie_js if x["l60NonT1"] == 0) / len(indie_js), 1),
            "fivePlusL30": round(100.0 * sum(1 for x in indie_js if x["l30NonT1"] >= 5) / len(indie_js), 1),
            "medL30": round(statistics.median(x["l30NonT1"] for x in indie_js), 1),
            "meanL30": round(sum(x["l30NonT1"] for x in indie_js) / len(indie_js), 2),
        },
        "badActive": {
            "n": len(active_bad), "zeroL30": round(100.0 * sum(1 for x in active_bad if x["l30NonT1"] == 0) / len(active_bad), 1),
            "medL30": round(statistics.median(x["l30NonT1"] for x in active_bad), 1),
            "meanL30": round(sum(x["l30NonT1"] for x in active_bad) / len(active_bad), 2),
        },
        "badEnded": {
            "n": len(ended_bad), "zeroL30": round(100.0 * sum(1 for x in ended_bad if x["l30NonT1"] == 0) / len(ended_bad), 1),
            "le1L30": round(100.0 * sum(1 for x in ended_bad if x["l30NonT1"] <= 1) / len(ended_bad), 1),
            "medL30": round(statistics.median(x["l30NonT1"] for x in ended_bad), 1),
            "meanL30": round(sum(x["l30NonT1"] for x in ended_bad) / len(ended_bad), 2),
            "medLaunch": sorted(x["launched"] for x in ended_js)[len(ended_js) // 2] if ended_js else "",
        },
        "pIndieVsBad30": analyze._fmt_p(analyze._mwu_two_sided_p([float(x["l30NonT1"]) for x in indie_js], [float(x["l30NonT1"]) for x in bad_js])),
    }

    # Developer region breakdown (myth-buster)
    def region_split(grp: list[dict]) -> dict:
        w = sum(1 for x in grp if x["devCountry"] in west_ctry)
        sa = sum(1 for x in grp if x["devCountry"] in south_asia_ctry)
        ea = sum(1 for x in grp if x["devCountry"] in east_se_asia_ctry)
        ot = len(grp) - w - sa - ea
        n = max(1, len(grp))
        return {
            "n": len(grp),
            "west": round(100.0 * w / n, 1), "southAsia": round(100.0 * sa / n, 1),
            "eastSeAsia": round(100.0 * ea / n, 1), "other": round(100.0 * ot / n, 1),
        }

    regions = {
        "cleanAll": region_split(clean_noneu),
        "cleanIndie": region_split(clean_indie),
        "bad30": region_split(bad_30),
    }

    # Curated same-category 2026 matchups (every right-side app is already priority_audit=True in network_apps.csv)
    pairs = [
        {
            "id": "discounts-upsells",
            "label": "Discounts & upsells",
            "blurb": "Both are Built for Shopify apps launched in 2026 with about 100 reviews. DiscountOS gets reviews from multi-month users in 32 countries describing real campaigns; Pro Upsells gets 1-day reviews claiming instant sales lifts, 59% from Network 1.",
            "clean": "remix-discount",
            "net": "pro-upsells-cross-sell",
        },
        {
            "id": "out-of-stock",
            "label": "Out-of-stock tools",
            "blurb": "Launched one week apart in Feb 2026 with ~50 reviews each and the same 30-day typical usage. Hide & Push Down draws first-time reviewers across 22 countries; Restock Lab gets 78% of its reviews from Network 2’s US-listed fleet (0% first-time reviewers, posting on Asia daytime hours).",
            "clean": "hide-push-down-out-of-stock",
            "net": "outofstocklabs",
        },
        {
            "id": "purchase-orders",
            "label": "Purchase orders",
            "blurb": "Same narrow category. Stockroom grows steadily with star-only clicks, named support praise, and 3–4 month users; SupplyKit got 16 of its 17 reviews from Network 1 over 18 days, then went completely quiet.",
            "clean": "stock-room",
            "net": "supplykit",
        },
        {
            "id": "variants-options",
            "label": "Product options",
            "blurb": "Both are Built for Shopify apps from first-time 2026 developers. Nova Variant Images gets half its reviews from first-time reviewers and 56% mention support; SmartOptions gets 91% from Network 1, half on weekends, with zero support mentions.",
            "clean": "nova-multiple-variant-images",
            "net": "smartoptions",
        },
        {
            "id": "ai-seo",
            "label": "AI SEO tools",
            "blurb": "Soro has a realistic mix of ratings (74% five-star, German 4-star feedback, star-only clicks, 15 reviews in the last month); DeepLumen got two Network 1 waves separated by two months of silence, including near-identical reviews a day apart.",
            "clean": "soro",
            "net": "deeplumen-ai-seo-optimizer",
        },
        {
            "id": "local-booking",
            "label": "Maps & booking",
            "blurb": "MAPMIGO is a solo German developer’s breakout (149 reviews, 5% weekends, 61% praising live-chat support); Genie Appointment Booking gets 84% from Network 1, including back-to-back reviews with consecutive Shopify IDs.",
            "clean": "mapmigo",
            "net": "genie-appointment-booking",
        },
    ]

    curated_clean_hs = [p["clean"] for p in pairs]
    extra_clean_hs = [
        "reversia", "post-purchase-upsell-hero", "scalechart", "wishlist-fade-my-wishlists",
        "magic-wishlist", "kite-pickup-delivery-date", "flash-cart-drawer", "pixel-for-openai-ads",
        "inpost-4", "judgeme-email", "gptlab", "essential-free-gifts", "wishlist-monk",
        "tek-labs-bundle", "eu-widerrufsbutton", "xero-6", "trustpilot", "chatgpt",
    ]
    rec_by_h = {r["h"]: r for r in recs}

    def pack_app(r: dict) -> dict:
        h = r["h"]
        revs = revs_by_h[h]
        b2b_set = r["_b2b_set"]
        # Full timeline points (downsample/month-aggregate only if > 400 revs, e.g. eu-widerrufsbutton)
        if len(revs) <= BIG_APP:
            pts = [[day(x["reviewed_on"]), int(x["rating"]), 1 if x["is_t1"] else 0] for x in revs]
            series = {"kind": "points", "v": pts}
        else:
            months: dict[str, list[int]] = collections.OrderedDict()
            for x in revs:
                mk = x["reviewed_on"].strftime("%Y-%m")
                months.setdefault(mk, [0, 0])
                months[mk][0] += 1
                if x["is_t1"]:
                    months[mk][1] += 1
            series = {"kind": "months", "v": [[mk, tot, g] for mk, (tot, g) in months.items()]}

        # 6 newest live reviews — unfiltered chronological order, matching apps.shopify.com page 1
        newest = sorted(revs, key=lambda x: (x["reviewed_on"], x["id"]), reverse=True)[:6]
        recent = []
        for x in newest:
            body = (x["body"] or "").strip()
            tags = []
            if not body:
                tags.append("star_only")
            else:
                if support_re.search(body):
                    tags.append("support")
                if brochure_re.search(body):
                    tags.append("brochure")
                if non_en_re.search(body):
                    tags.append("non_en")
            if x["usage_hours"] is not None and x["usage_hours"] >= 720:
                tags.append("long_u")
            if x["id"] in identical_ids:
                tags.append("ident")
            elif x["id"] in copy_ids:
                tags.append("copy")
            if x["id"] in b2b_set and x["is_t1"]:
                tags.append("b2b")
            pub_s = raw_to_pub.get(x["store"])
            si = sidx.get(pub_s, -1) if pub_s else -1
            recent.append({
                "id": int(x["id"]),
                "d": x["reviewed_on"].isoformat(),
                "r": int(x["rating"]),
                "store": x["store_name"] or "",
                "country": x["country"] or "",
                "u": x["usage_text"] or "",
                "b": body,
                "net": int(x["net_id"]) if x["is_t1"] else -1,
                "cc": bool(x["is_corrob"]),
                "s": si,
                "tags": tags,
            })

        return {
            "h": h, "name": r["name"], "dev": r["dev"], "devC": r["devCountry"],
            "launched": r["launched"], "bfs": r["bfs"], "cat": r["cat"], "arch": r["arch"],
            "ai": aidx.get(h, -1), "prio": r["prio"],
            "total": r["total"], "net": r["net"], "nonT1": r["nonT1"], "cc": r["cc"], "pctNet": r["pctNet"],
            "avgR": r["avgRating"], "pct5": r["pct5"],
            "medU": r["medU"], "pctLe7": r["pctLe7"], "pctGt30": r["pctGt30"],
            "wknd": r["wknd"], "peak14": r["peak14"], "months": r["months"],
            "l30": r["l30"], "l30NonT1": r["l30NonT1"],
            "starOnly": r["starOnly"], "short50": r["short50"], "medChars": r["medChars"],
            "support": r["support"], "brochure": r["brochure"], "nonEn": r["nonEn"],
            "oneRev": r["oneRev"], "medStRevs": r["medStRevs"], "b2b": r["b2b"], "edited": r["edited"],
            "nCountries": r["nCountries"],
            "series": series,
            "recent": recent,
        }

    clean_pool_hs = []
    for h in curated_clean_hs + extra_clean_hs:
        if h in rec_by_h and rec_by_h[h]["seg"] == "clean" and h not in clean_pool_hs:
            clean_pool_hs.append(h)
    clean_apps = [pack_app(rec_by_h[h]) for h in clean_pool_hs]

    net_pool = sorted([r for r in recs if r["prio"]], key=lambda x: (-x["total"], x["h"]))
    net_apps = [pack_app(r) for r in net_pool]
    check("curated matchups present in pools", sum(1 for p in pairs if p["clean"] in clean_pool_hs and any(n["h"] == p["net"] for n in net_apps)), len(pairs))

    return {
        "funnel": funnel,
        "segments": segments,
        "archetypes": archetypes,
        "diff": diff,
        "flywheel": flywheel,
        "regions": regions,
        "pairs": pairs,
        "cleanApps": clean_apps,
        "netApps": net_apps,
    }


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
    if len(others) == 1:
        nid1 = others[0]
        r1 = cluster_radius(len(by_net[nid1]))
        # Side-by-side horizontal composition when there are two networks
        centers[nid1] = np.array([r0 + r1 + 10.5, 0.0])
    else:
        orbit = r0 + 6.8
        for k, nid in enumerate(others):
            ang = -math.pi / 2 + 2 * math.pi * k / len(others)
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
    review_rows = read_csv("network_reviews.csv")
    # Map raw store key (in data/) -> published store key (raw for corroborated, u-<hash8> for uncorroborated)
    rev_pub_map = {int(r["review_id"]): r["store"] for r in review_rows}
    raw_to_pub: dict[str, str] = {}
    for rid, raw_s in con.execute("SELECT id, store FROM rs WHERE id = ANY(?)", [list(rev_pub_map.keys())]).fetchall():
        raw_to_pub[raw_s] = rev_pub_map[rid]
    pub_to_raw = {pub: raw for raw, pub in raw_to_pub.items()}
    check("raw->pub store mapping covers all Tier 1 stores", len(pub_to_raw), len(store_rows))
    con.execute("CREATE OR REPLACE TEMP TABLE mem (store VARCHAR, pub_store VARCHAR, network INT, synced_network INT, is_core BOOLEAN)")
    con.executemany(
        "INSERT INTO mem VALUES (?, ?, ?, ?, ?)",
        [(pub_to_raw[s["store"]], s["store"], int(s["network_id"]) if s["network_id"] else -1, int(s["synced_network_id"]) if s.get("synced_network_id") else -1, s["membership"] == "core") for s in store_rows],
    )
    con.execute("CREATE OR REPLACE TEMP TABLE rv AS SELECT l.* FROM period l JOIN mem USING (store)")
    check("live reviews by these stores", con.execute("SELECT count(*) FROM rv").fetchone()[0], summary["totals"]["reviews"])

    confession_rows = read_csv("confessions.csv")
    confessor_stores = {c["store"] for c in confession_rows if c["in_set"] == "True"}
    hop_names = {h["store_name"] for h in read_csv("country_hops.csv")}
    pod_rows = read_csv("operator_pods.csv")
    store_pods: dict[int, list] = collections.defaultdict(list)
    operator_pods = []
    for p in pod_rows:
        i1, i2 = sidx[p["store_1"]], sidx[p["store_2"]]
        dd, ddd, ev, avg_d, nid = int(p["distinct_days"]), int(p["diff_dev_days"]), int(p["events"]), float(p["avg_did"]), int(p["network_id"])
        operator_pods.append([i1, i2, dd, ddd, ev, avg_d, nid])
        store_pods[i1].append([i2, dd, avg_d, ddd])
        store_pods[i2].append([i1, dd, avg_d, ddd])
    for v in store_pods:
        store_pods[v].sort(key=lambda t: (-t[1], t[2], t[0]))
    check("operator pod pairs", len(operator_pods), summary["id_forensics"]["operator_pods"]["real_pairs"])

    stores = []
    for i, s in enumerate(store_rows):
        hms = [x for x in (s.get("forensic_markers") or "").split(";") if x]
        sms = [x for x in (s.get("strong_markers") or "").split(";") if x]
        stores.append({
            "i": i,
            "key": s["store"],
            "name": s["store_name"],
            "country": s["country"],
            "redacted": s.get("display_name_redacted") == "True",
            "core": s["membership"] == "core",
            "net": int(s["network_id"]) if s["network_id"] else -1,
            "syncedNet": int(s["synced_network_id"]) if s.get("synced_network_id") else -1,
            "reviews": int(s["reviews_2025_plus"]),
            "apps": int(s["apps_2025_plus"]),
            "devs": int(s["devs_2025_plus"]),
            "five": int(s["five_star_reviews"]),
            "one": int(s["one_star_reviews"]),
            "removed": int(s["removed_reviews"]),
            "first": s["first_review_2025_plus"],
            "last": s["last_review"],
            "links": int(s["core_edges"]),
            "paid": s["store"] in confessor_stores,
            "hop": s["store_name"] in hop_names,
            "hm": int(s["forensic_markers_count"]),
            "sm": int(s.get("strong_markers_count") or 0),
            "fam": int(s["evidence_families_count"]),
            "hms": hms,
            "sms": sms,
            "cc": s["corroborated"] == "True",
            "pods": store_pods.get(i, []),
        })
    check("corroborated stores", sum(s["cc"] for s in stores), summary["actionable"]["corroborated_stores"])

    # ---- Links: rule 1 pairs, and every pair of Tier-1 stores sharing >=1 developer (deg <= MAX_DEV_DEG)
    edge_rows = read_csv("network_edges.csv")
    net_edges = []
    for e in edge_rows:
        if e["both_in_set"] == "True":
            net_edges.append((sidx[e["store_1"]], sidx[e["store_2"]], int(e["shared_devs"])))
    pair_rows = con.execute(f"""
        WITH x AS (
            SELECT m.pub_store AS store, sd.dev_key
            FROM sd
            JOIN mem m ON m.store = sd.store
            JOIN (SELECT dev_key FROM sd GROUP BY 1 HAVING count(*) BETWEEN 2 AND {analyze.MAX_DEV_DEG}) dv USING (dev_key)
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
            "ccRevs": int(a["corroborated_reviews"]),
            "prio": a["priority_audit"] == "True",
            "series": series,
        })
    check("app timelines match network_apps.csv", bad_totals, 0)
    check("priority audit apps", sum(a["prio"] for a in apps), summary["actionable"]["priority_audit_apps"])

    # ---- Reviews by these stores (live and removed), with their masked text -----------------------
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
        ed_delay = int(r["edit_delay_days"]) if r.get("edit_delay_days") else 0
        si = sidx[r["store"]]
        body_txt = bodies.get(rid, "")
        reviews.append({
            "id": rid,
            "a": aidx.get(r["app_handle"], -1),
            "s": si,
            "r": int(r["rating"]),
            "d": r["reviewed_on"],
            "u": r["usage_text"],
            "h": float(r["usage_hours"]) if r["usage_hours"] else None,
            "e": r["edited"] == "True",
            "x": bool(r["deleted_at"]),
            "gone": r["app_listed"] != "True",
            "paid": rid in paid_ids,
            "copy": 2 if rid in identical_ids else (1 if rid in copy_ids else 0),
            "origD": r["id_orig_date"] if (r.get("id_orig_date") and r["id_orig_date"] != r["reviewed_on"]) else "",
            "edDelay": ed_delay,
            "iDid": int(r["intra_rapid_did"]) if r.get("intra_rapid_did") else 0,
            "cDid": int(r["cross_b2b_did"]) if r.get("cross_b2b_did") else 0,
            "ccStore": r.get("from_corroborated_store") == "True",
            "b": body_txt,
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
                    "bfs30": False, "bfs50": False, "new10": False, "ccRevs": 0, "prio": False, "series": {"kind": "points", "v": []}, "onlyRemoved": True,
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

    # ---- Hero dotgrid: Oct–Nov 2026 live reviews on 2026 apps, ordered by Shopify review ID ------
    hero_rows = con.execute("""
        SELECT l.id, (l.store IN (SELECT store FROM mem)) AS is_net
        FROM live l
        JOIN apps a ON a.handle = l.app_handle
        WHERE a.launched_on >= '2026-01-01'
          AND l.reviewed_on >= '2026-10-01'
          AND l.reviewed_on < '2026-12-01'
        ORDER BY l.id
    """).fetchall()
    check("hero dotgrid total reviews", len(hero_rows), summary["new_app_share"]["total"])
    check("hero dotgrid network reviews", sum(1 for _, g in hero_rows if g), summary["new_app_share"]["network"])
    hero_bytes = bytearray((len(hero_rows) + 7) // 8)
    for k, (_, is_net) in enumerate(hero_rows):
        if is_net:
            hero_bytes[k >> 3] |= 1 << (k & 7)
    nov1_id = con.execute("""
        SELECT quantile_cont(id, 0.05)
        FROM live
        WHERE reviewed_on = '2026-11-01' AND NOT edited
    """).fetchone()[0]
    hero_grid = {
        "n": len(hero_rows),
        "bits": base64.b64encode(bytes(hero_bytes)).decode("ascii"),
        "nov1": sum(1 for rid, _ in hero_rows if rid < nov1_id),
    }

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
            "claimType": c.get("claim_type", "unpaid_payment_claimed"),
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
    campaigns = []
    for c in read_csv("campaigns.csv"):
        campaigns.append({
            "id": c["campaign_id"],
            "net": int(c["network_id"]),
            "a": aidx[c["app_handle"]],
            "w": int(c["wave_num"]),
            "totW": int(c["total_app_waves"]),
            "gap": int(c["prev_wave_gap_days"]) if c["prev_wave_gap_days"] else None,
            "d0": c["start_date"],
            "d1": c["end_date"],
            "days": int(c["window_days"]),
            "n": int(c["network_reviews"]),
            "cc": int(c["corroborated_reviews"]),
            "non": int(c["non_network_reviews"]),
            "p5": float(c["pct_five_star"]),
            "ad": int(c["active_days"]),
            "maxD": int(c["max_per_day"]),
            "rate": float(c["reviews_per_day"]),
            "sameD": float(c["same_day_gap_pct"]),
            "wknd": float(c["weekend_pct"]),
            "fano": float(c["fano_daily"]) if c["fano_daily"] != "" else None,
            "cv": float(c["cv_id_gap"]) if c["cv_id_gap"] != "" else None,
            "uh": float(c["median_usage_days"]) if c["median_usage_days"] != "" else None,
            "instR": float(c["install_spread_ratio"]) if c["install_spread_ratio"] != "" else None,
            "rRu": float(c["usage_date_corr"]) if c["usage_date_corr"] != "" else None,
            "style": c["cadence_style"],
        })
    check("campaigns count", len(campaigns), summary["campaigns"]["catalog"]["total_campaigns"])
    check("campaign reviews sum", sum(c["n"] for c in campaigns), summary["campaigns"]["catalog"]["total_campaign_reviews"])

    compare_2026 = build_compare_2026(
        con, summary, sidx, aidx, raw_to_pub, copy_ids, identical_ids, store_rows, app_rows
    )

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
        "heroGrid": hero_grid,
        "new2026": new2026,
        "monthly": [{"m": m["month"], "n": int(m["reviews"]), "listed": int(m["listed_reviews"]), "delisted": int(m["delisted_reviews"]), "stores": int(m["active_stores"]), "apps": int(m["apps_reviewed"])} for m in read_csv("monthly_volume.csv")],
        "cohorts": [{"basis": c["denominator"], "year": int(c["launch_year"]), "apps": int(c["apps"]), "lean": int(c["leaning_30pct"]), "major": int(c["majority_50pct"])} for c in read_csv("cohorts.csv")],
        "sensitivity": read_csv("sensitivity.csv"),
        "networkGroups": read_csv("network_groups.csv"),
        "timingCheck": read_csv("timing_check.csv"),
        "operatorPods": operator_pods,
        "campaigns": campaigns,
        "compare2026": compare_2026,
        "trio": trio,
        "trioKeys": [sidx[k] for k in trio_keys],
        "confessions": confessions,
        "copies": copies,
        "hops": [{"name": k, "countries": v} for k, v in hops.items()],
        "oneStar": one_star,
        "epoch": EPOCH.isoformat(),
    }

    # ---- Nothing unmasked or leaked may leave this script ------------------------------------------
    token = re.compile(r"\[(?:PHONE|EMAIL)-\d+:[^\]]*\]")
    cmp_texts = [
        rv["b"]
        for lst in (compare_2026["cleanApps"], compare_2026["netApps"])
        for ap in lst
        for rv in ap["recent"]
    ]
    texts = [r["b"] for r in reviews] + [c["b"] for c in confessions] + [s["b"] for c in copies for s in c["sides"]] + [o["b"] for o in one_star] + cmp_texts
    leaks = [t[:80] for t in texts if masking.EMAIL_RE.search(token.sub("", t)) or masking.phone_spans(token.sub("", t))]
    check("unmasked emails or phone numbers", len(leaks), 0)
    excl_dev_leaks = sum(1 for g in payload["networkGroups"] if g["validated"] != "True" and g.get("top_developers"))
    check("developer names on excluded Stage-1 clusters", excl_dev_leaks, 0)

    out = HERE / "data.js"
    out.write_text("window.SFR = " + json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str) + ";\n", encoding="utf-8")
    print(f"Wrote {out} ({out.stat().st_size / 1024:.0f} KB): {len(stores)} stores, {len(net_edges)} links, "
          f"{len(together)} co-review pairs, {len(apps)} apps, {len(reviews)} reviews")


if __name__ == "__main__":
    main()

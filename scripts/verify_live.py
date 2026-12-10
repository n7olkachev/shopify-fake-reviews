#!/usr/bin/env python3
"""Check published rows against the live Shopify App Store (Python standard library only).

Fetches public pages on https://apps.shopify.com and compares them with the rows in results/,
so the confessions, copy-paste pairs, country switches and the three-store example can be
checked without trusting the dataset in data/.

Usage:
    python3 scripts/verify_live.py                       # the examples in results/live_checks.json
    python3 scripts/verify_live.py --sample 15           # plus 15 random rows of results/network_reviews.csv
    python3 scripts/verify_live.py --only copies --all-copies   # every identical pair, not only five
    python3 scripts/verify_live.py --only sample --sample 20 --seed 42

Labels:
    [OK] [IDENTICAL]   the live page agrees with the published row
    [GONE]             HTTP 404: the review is no longer on Shopify (a 404 does not say who removed it)
    [EDITED]           the live page shows an "Edited" date that differs from the captured date,
                       so its text or rating may no longer be what was captured
    [UNCHECKED]        any other HTTP status (for example 429 after too many requests)
    [MISMATCH]         a review that is still up, and not edited since capture, contradicts the row

The exit status is 1 only if there is a [MISMATCH]. Reviews leave Shopify and get edited all the
time, so [GONE] and [EDITED] lines are expected; the captured text of those reviews is in data/.
"""

from __future__ import annotations

import argparse
import collections
import csv
import datetime
import html
import json
import random
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

UA = "shopify-fake-reviews-verifier/1.0 (+https://github.com/n7olkachev/shopify-fake-reviews)"


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def squash(text: str | None) -> str:
    """Collapse runs of whitespace: Shopify shows 'Ziyai  Store', the dataset holds 'Ziyai Store'."""
    return " ".join((text or "").split())


def normalize_text(text: str) -> str:
    return re.sub(r"\W+", " ", text or "").strip().lower()


MASK_TOKEN_RE = re.compile(r"\[(?:PHONE|EMAIL|NAME|STORE)[^\]]*\]")


def text_matches_captured(live_body: str, captured_masked: str) -> bool:
    """Verify the live body matches the captured (possibly masked) text, not merely a keyword."""
    if not captured_masked:
        return True
    stripped = MASK_TOKEN_RE.sub(" ", captured_masked)
    cap_words = [w for w in normalize_text(stripped).split() if len(w) >= 4]
    live_words = set(normalize_text(live_body).split())
    if not cap_words:
        return bool(normalize_text(live_body))
    matched = sum(1 for w in cap_words if w in live_words)
    return matched >= max(1, int(0.75 * len(cap_words)))


def strip_tags(fragment: str) -> str:
    txt = re.sub(r"</p>\s*<p[^>]*>", "\n", fragment, flags=re.I)
    txt = re.sub(r"<br\s*/?>", "\n", txt, flags=re.I)
    txt = re.sub(r"<[^>]+>", "", txt)
    return html.unescape(txt).strip()


_refused = 0  # requests in a row that Shopify answered with 429 even after a pause


def fetch_url(url: str, timeout: int = 20) -> tuple[int, str]:
    """Return (status, body). On 429 waits a minute and tries once more; status 0 means the request failed.

    Shopify allows roughly one request every two to three seconds per address, less at some hours.
    After three refusals in a row the run stops instead of hammering on.
    """
    global _refused
    for attempt in (1, 2):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                _refused = 0
                return resp.status, resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as err:
            if err.code == 429:
                if attempt == 1:
                    print("  (429 from Shopify: waiting 60 s)", flush=True)
                    time.sleep(60)
                    continue
                _refused += 1
                if _refused >= 3:
                    raise SystemExit("Shopify keeps answering 429 (too many requests) for this address. Try again later, or with a larger --delay.")
                return 429, ""
            _refused = 0
            return err.code, ""
        except (urllib.error.URLError, TimeoutError):
            return 0, ""
    return 0, ""


def fetch_review(review_id: int, delay: float) -> dict:
    url = f"https://apps.shopify.com/reviews/{review_id}"
    status, page = fetch_url(url)
    if delay > 0:
        time.sleep(delay)
    if status != 200:
        return {"id": review_id, "url": url, "status": status, "live": False}

    m_app = re.search(r'<meta\s+property="og:url"\s+content="https://apps\.shopify\.com/([^"/?#]+)"', page)
    app_handle = m_app.group(1) if m_app else None

    # The review card sits just before the share button that carries data-review-id.
    # Five inline SVG stars can take about 11 KB, so look well back.
    marker = f'data-review-id="{review_id}"'
    pos = page.find(marker)
    before = page[max(0, pos - 24000):pos] if pos != -1 else page
    after = page[pos:pos + 1800] if pos != -1 else ""

    ratings = re.findall(r'aria-label="([1-5]) out of 5 stars"', before)
    rating = int(ratings[-1]) if ratings else None

    dates = re.findall(
        r'<div class="tw-text-body-xs tw-text-fg-tertiary">\s*(Edited\s+)?([A-Z][a-z]+ \d{1,2}, \d{4})\s*</div>',
        before,
    )
    reviewed_on = None
    edited = False
    if dates:
        ed_flag, date_str = dates[-1]
        edited = bool(ed_flag)
        try:
            reviewed_on = datetime.datetime.strptime(date_str, "%B %d, %Y").date().isoformat()
        except ValueError:
            reviewed_on = date_str

    bodies = re.findall(r'<div[^>]*data-truncate-content-copy[^>]*>(.*?)</div>', before, flags=re.S)
    body = strip_tags(bodies[-1]) if bodies else ""

    stores = re.findall(r'<span[^>]*class="[^"]*tw-text-ellipsis[^"]*"[^>]*title="([^"]+)"', before)
    store_name = squash(html.unescape(stores[-1])) if stores else None

    country = None
    usage_text = None
    m_meta = re.search(r"</button>\s*</div>(.*?)<div[^>]*data-merchant-review-reply", after, flags=re.S)
    if m_meta:
        divs = [strip_tags(x) for x in re.findall(r"<div[^>]*>(.*?)</div>", m_meta.group(1), flags=re.S)]
        divs = [d for d in divs if d]
        if len(divs) >= 2:
            country, usage_text = divs[0], divs[1]
        elif divs and "using the app" in divs[0].lower():
            usage_text = divs[0]
        elif divs:
            country = divs[0]

    return {
        "id": review_id,
        "url": url,
        "status": status,
        "live": True,
        "app_handle": app_handle,
        "rating": rating,
        "reviewed_on": reviewed_on,
        "edited": edited,
        "store_name": store_name,
        "country": country,
        "usage_text": usage_text,
        "body": body,
    }


def fetch_app_rating(handle: str, delay: float) -> dict:
    url = f"https://apps.shopify.com/{handle}/reviews"
    status, page = fetch_url(url)
    if delay > 0:
        time.sleep(delay)
    if status != 200:
        return {"handle": handle, "url": url, "status": status, "live": False}
    rv = re.search(r'"ratingValue":\s*"?([\d.]+)', page)
    rc = re.search(r'"ratingCount":\s*"?(\d+)', page)
    return {
        "handle": handle,
        "url": url,
        "status": status,
        "live": True,
        "rating": rv.group(1) if rv else None,
        "count": int(rc.group(1)) if rc else None,
        "built_for_shopify_on_page": "Built for Shopify" in page,
    }


def missing(reviews: list[dict]) -> str | None:
    """'gone' if any review is a 404, 'unchecked' if any failed otherwise, None if all are up."""
    if any(not r["live"] and r["status"] == 404 for r in reviews):
        return "gone"
    if any(not r["live"] for r in reviews):
        return "unchecked"
    return None


def edited_since_capture(live: dict, captured_date: str) -> bool:
    return bool(live.get("edited")) and live.get("reviewed_on") != captured_date


def check_confessions(res_dir: Path, delay: float) -> collections.Counter:
    print("\n=== 1. Reviews in which a store says it is owed money for reviews (results/confessions.csv) ===")
    c: collections.Counter = collections.Counter()
    for r in csv.DictReader((res_dir / "confessions.csv").open(encoding="utf-8")):
        rid = int(r["review_id"])
        live = fetch_review(rid, delay)
        where = "caught store" if r["in_set"] == "True" else "outside the caught stores"
        gap = missing([live])
        if gap:
            c[gap] += 1
            note = " (already gone at the snapshot)" if r["removed_at_snapshot"] else ""
            print(f"  [{gap.upper()} {live['status']}] {rid} ({where}) {r['store']} on {r['app_handle']}{note}")
            continue
        if edited_since_capture(live, r["reviewed_on"]):
            c["edited"] += 1
            print(f"  [EDITED]      {rid} ({where}) {r['store']}: now 'Edited {live['reviewed_on']}', {live['rating']}★")
            continue
        body_ok = text_matches_captured(live["body"], r.get("body_redacted", ""))
        date_ok = live["reviewed_on"] == r["reviewed_on"]
        core_match = live["app_handle"] == r["app_handle"] and live["rating"] == int(r["rating"]) and date_ok and body_ok
        same_name = live["store_name"] == squash(r["store_name"])
        if core_match and same_name:
            c["ok"] += 1
            print(f"  [OK]          {rid} ({where}) {live['store_name']} ({live['country']}) · {live['rating']}★ on {live['app_handle']} ({live['reviewed_on']}) · text match: {body_ok} · {live['url']}")
        elif core_match and not same_name:
            c["renamed"] += 1
            print(f"  [RENAMED]     {rid} ({where}) store changed {r['store_name']!r} -> {live['store_name']!r}; app, rating, date & text still match")
        else:
            c["mismatch"] += 1
            print(
                f"  [MISMATCH]    {rid} expected ({r['app_handle']}, {r['store_name']}, {r['rating']}★, {r['reviewed_on']}, text_match=True) "
                f"got ({live['app_handle']}, {live['store_name']}, {live['rating']}★, {live['reviewed_on']}, text_match={body_ok})"
            )
    return c


def check_copies(checks: dict, delay: float, all_copies: bool = False) -> collections.Counter:
    pairs = checks["identical_pairs"]
    rows = pairs if all_copies else pairs[:5]
    print(f"\n=== 2. The same review text from two stores ({len(rows)} of {len(pairs)} identical pairs; results/verbatim_copies.csv) ===")
    c: collections.Counter = collections.Counter()
    for r in rows:
        a = fetch_review(int(r["review_id_1"]), delay)
        b = fetch_review(int(r["review_id_2"]), delay)
        gap = missing([a, b])
        if gap:
            c[gap] += 1
            print(f"  [{gap.upper()}]        {r['app_handle']}: {a['id']} (HTTP {a['status']}) & {b['id']} (HTTP {b['status']})")
            continue
        edited = [x["id"] for x, captured in ((a, r["date_1"]), (b, r["date_2"])) if edited_since_capture(x, captured)]
        if edited:
            c["edited"] += 1
            print(f"  [EDITED]      {r['app_handle']}: {a['id']} & {b['id']} edited since capture: {edited}")
            continue
        same_text = normalize_text(a["body"]) == normalize_text(b["body"]) and len(a["body"]) > 50
        excerpt_ok = text_matches_captured(a["body"], r.get("excerpt", ""))
        meta_ok = (
            a["app_handle"] == r["app_handle"]
            and b["app_handle"] == r["app_handle"]
            and a["rating"] == 5
            and b["rating"] == 5
            and a["reviewed_on"] == r["date_1"]
            and b["reviewed_on"] == r["date_2"]
        )
        diff_store = (a["store_name"], a["country"]) != (b["store_name"], b["country"])
        if same_text and excerpt_ok and meta_ok and diff_store:
            c["ok"] += 1
            s1_lbl = r["store_1"].split(" @ ")[0] if r["store_1"].startswith("u-") else a["store_name"]
            s2_lbl = r["store_2"].split(" @ ")[0] if r["store_2"].startswith("u-") else b["store_name"]
            print(
                f"  [IDENTICAL]   {r['app_handle']}: {a['id']} ({s1_lbl} @ {a['country']}, {a['usage_text']}) == "
                f"{b['id']} ({s2_lbl} @ {b['country']}, {b['usage_text']})"
            )
        else:
            c["mismatch"] += 1
            print(
                f"  [MISMATCH]    {r['app_handle']}: {a['id']} vs {b['id']} "
                f"(same_text={same_text}, excerpt_ok={excerpt_ok}, meta_ok={meta_ok}, diff_store={diff_store})"
            )
    return c


def check_trio(checks: dict, delay: float) -> collections.Counter:
    print("\n=== 3. Three stores, same app, same day, same time since install ===")
    c: collections.Counter = collections.Counter()
    for t in checks["same_day_trio"]:
        handle, captured = t["app_handle"], t["date"]
        fetched = [fetch_review(r["review_id"], delay) for r in t["reviews"]]
        gap = missing(fetched)
        if gap:
            c[gap] += 1
            print(f"  [{gap.upper()}]        {handle}: HTTP {[x['status'] for x in fetched]}")
            continue
        if any(edited_since_capture(x, captured) for x in fetched):
            c["edited"] += 1
            print(f"  [EDITED]      {handle}: dates now {[x['reviewed_on'] for x in fetched]}")
            continue
        dates = {x["reviewed_on"] for x in fetched}
        usages = {x["usage_text"] for x in fetched}
        handles = {x["app_handle"] for x in fetched}
        stores = [x["store_name"] for x in fetched]
        if handles == {handle} and dates == {captured} and usages == {t["usage_text"]} and len(set(stores)) == 3:
            c["ok"] += 1
            ed_note = " (synchronized edit)" if t.get("all_edited") else ""
            print(f"  [OK]          {handle}: {', '.join(stores)}: all three on {captured}{ed_note} ({t['usage_text']})")
        else:
            c["mismatch"] += 1
            print(f"  [MISMATCH]    {handle}: handles={handles}, dates={dates}, usages={usages}, stores={stores}")
    return c


def check_hops(checks: dict, delay: float) -> collections.Counter:
    print("\n=== 4. One store name shown under two countries ===")
    c: collections.Counter = collections.Counter()
    for h in checks["country_hops"]:
        name = h["store_name"]
        first, second = h["reviews"]
        a = fetch_review(first["review_id"], delay)
        b = fetch_review(second["review_id"], delay)
        gap = missing([a, b])
        if gap:
            c[gap] += 1
            print(f"  [{gap.upper()}]        {name}: {a['id']} (HTTP {a['status']}) & {b['id']} (HTTP {b['status']})")
            continue
        if a["store_name"] == squash(name) and b["store_name"] == squash(name) and (a["country"], b["country"]) == (first["country"], second["country"]):
            c["ok"] += 1
            print(f"  [OK]          {name}: {a['id']} shows {a['country']} ({a['reviewed_on']}) | {b['id']} shows {b['country']} ({b['reviewed_on']})")
        else:
            c["mismatch"] += 1
            print(f"  [MISMATCH]    {name}: got ({a['store_name']} @ {a['country']}) vs ({b['store_name']} @ {b['country']})")
    return c


def check_apps(checks: dict, delay: float) -> collections.Counter:
    print("\n=== 5. Listings: the worked example and Built for Shopify apps (rating and count as shown today) ===")
    c: collections.Counter = collections.Counter()
    for h in checks["listings"]:
        info = fetch_app_rating(h, delay)
        if not info["live"]:
            c["gone" if info["status"] == 404 else "unchecked"] += 1
            print(f"  [HTTP {info['status']}]   {h}")
        elif info["rating"] is not None:
            c["ok"] += 1
            badge = " [Built for Shopify]" if info["built_for_shopify_on_page"] else ""
            print(f"  [OK]          {h}: {info['rating']}★ from {info['count']} ratings{badge} ({info['url']})")
        else:
            c["unchecked"] += 1
            print(f"  [UNCHECKED]   {h}: page loaded but no rating found in it")
    return c


def check_random_sample(res_dir: Path, n: int, seed: int | None, delay: float) -> collections.Counter:
    print(f"\n=== 6. {n} random rows of results/network_reviews.csv: reviews not seen removed, on apps still listed (seed={seed}) ===")
    rows = [r for r in csv.DictReader((res_dir / "network_reviews.csv").open(encoding="utf-8")) if not r["deleted_at"] and r["app_listed"] == "True"]
    picks = random.Random(seed).sample(rows, min(n, len(rows)))
    c: collections.Counter = collections.Counter()
    for r in picks:
        rid = int(r["review_id"])
        live = fetch_review(rid, delay)
        what = f"{rid} {r['store']} on {r['app_handle']} ({r['reviewed_on']})"
        gap = missing([live])
        if gap:
            c[gap] += 1
            print(f"  [{gap.upper()} {live['status']}]  {what}")
            continue
        if edited_since_capture(live, r["reviewed_on"]):
            c["edited"] += 1
            print(f"  [EDITED]      {what}: now 'Edited {live['reviewed_on']}', {live['rating']}★")
            continue
        is_pseudo = r["store_name"].startswith("u-")
        core_ok = live["app_handle"] == r["app_handle"] and live["rating"] == int(r["rating"])
        name_ok = is_pseudo or live["store_name"] == squash(r["store_name"])
        ctry_ok = (live["country"] or "?") == (r["country"] or "?")
        if core_ok and name_ok and ctry_ok:
            c["ok"] += 1
            lbl = r["store_name"] if is_pseudo else live["store_name"]
            print(f"  [OK]          {rid} {lbl} @ {live['country']} · {live['rating']}★ on {live['app_handle']} ({live['reviewed_on']})")
        elif core_ok and (not name_ok or not ctry_ok):
            c["renamed"] += 1
            print(f"  [RENAMED]     {rid} store/country changed: expected {r['store_name']} @ {r['country']}, live {live['store_name']} @ {live['country']} ({live['rating']}★ on {live['app_handle']})")
        else:
            c["mismatch"] += 1
            print(
                f"  [MISMATCH]    {rid} expected ({r['app_handle']}, {r['store_name']} @ {r['country']}, {r['rating']}★) "
                f"got ({live['app_handle']}, {live['store_name']} @ {live['country']}, {live['rating']}★)"
            )
    return c


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--only",
        nargs="+",
        choices=["confessions", "copies", "trio", "hops", "apps", "sample"],
        default=None,
        help="Run only these checks",
    )
    parser.add_argument("--sample", type=int, default=0, help="Also check this many random rows of results/network_reviews.csv")
    parser.add_argument("--seed", type=int, default=None, help="Seed for --sample")
    parser.add_argument("--all-copies", action="store_true", help="Check every identical pair, not only the first five")
    parser.add_argument("--delay", type=float, default=2.5, help="Seconds to wait between requests (default 2.5)")
    args = parser.parse_args()

    sys.stdout.reconfigure(line_buffering=True)
    res_dir = repo_root() / "results"
    checks = json.loads((res_dir / "live_checks.json").read_text(encoding="utf-8"))
    print(f"published snapshot: {checks['snapshot']}")
    selected = set(args.only) if args.only else {"confessions", "copies", "trio", "hops", "apps"}
    if args.sample > 0:
        selected.add("sample")

    total: collections.Counter = collections.Counter()
    if "confessions" in selected:
        total += check_confessions(res_dir, args.delay)
    if "copies" in selected:
        total += check_copies(checks, args.delay, all_copies=args.all_copies)
    if "trio" in selected:
        total += check_trio(checks, args.delay)
    if "hops" in selected:
        total += check_hops(checks, args.delay)
    if "apps" in selected:
        total += check_apps(checks, args.delay)
    if "sample" in selected:
        total += check_random_sample(res_dir, args.sample if args.sample > 0 else 10, args.seed, args.delay)

    print(
        f"\nSUMMARY: {total['ok']} agree with the published rows | {total['renamed']} renamed/moved | {total['gone']} gone (404) | "
        f"{total['edited']} edited since capture | {total['unchecked']} could not be checked | {total['mismatch']} mismatches"
    )
    if total["mismatch"] > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()

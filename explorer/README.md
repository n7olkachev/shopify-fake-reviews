# Explorer

The interactive report and data explorer behind the repository, deployed to GitHub Pages at [n7olkachev.github.io/shopify-fake-reviews](https://n7olkachev.github.io/shopify-fake-reviews/).

Open `explorer/index.html` in a browser. It needs no server and no internet connection: every figure and table is computed from `explorer/data.js`, and fonts are bundled under `explorer/fonts/`.

## The report

| | Section | Figures and tables |
|---|---|---|
| — | Title, summary, data line | Figure 1: the 5,732 reviews on 2026 apps in Oct–Nov 2026, one square each; the 961 red ones are from the 539 Tier 1 stores (469 from 108 strongly corroborated stores; hover to read) |
| — | Key findings | Six numbered findings |
| 1 | How the stores were found | Figure 2: how two stores get linked; Stage 1 + non-timing Stage 2 validation; the published research |
| 2 | Could it be chance? | Figure 3: the real data and 400 Stage-1 Rule 1 graph shuffles; Figure 4: 15 alternative Stage-1 settings |
| 3 | Two validated networks, two distinct operating styles | Figure 5: the network map; Table 1: the two validated networks (+ aggregate summary of 5 excluded Stage-1 clusters) |
| 4 | Checks Stage 1 never used | Figure 6: a complaint; Table 2: the 15 complaining stores; Figures 7–9: independent timing, overlapping app×month descriptive profile, install-age distribution; Figures 10–12: three stores in lockstep, shared wording, identical copies; Figure 13: daily review-ID distribution (store-days, target-developer control, bursts, co-firing pairs vs schedule-preserving nulls); Figure 14: bounded campaigns, day-of-week rhythm, and within-campaign spacing |
| 5 | New apps are hit hardest | Table 3: full Jan–Nov 2026 monthly share; Figures 15–18: launch year, Built for Shopify (both cohort cuts), one app up close, surviving monthly volume; Figures 19–20: clean 2026 apps vs. Tier-1-heavy diff, post-campaign flywheel check, and interactive same-category side-by-side matchups; strongly corroborated triage list |
| 6 | What this analysis does not show | |
| 7 | Data, code and verification | |
| — | References | |

Each figure and table has an anchor (for example `#/#fig-map` or `#/#tbl-complainers`; clicking a figure number links to it).

## The data pages

**Networks**, **Campaigns**, **Compare 2026**, **Apps**, **Stores**, **Reviews** and **Method**: both networks, 226 bounded campaigns, an interactive side-by-side 2026 comparator (clean winners vs. priority-audit listings), all 721 apps, all 539 stores (with their public review-card display names), and every review linking directly to apps.shopify.com, plus the full method, timing checks, sensitivity runs, deletion breakdowns, and every one-star review.

Networks are numbered 1 and 2 here. In `results/network_stores.csv` the same validated networks have `network_id` 0 and 1. Five smaller Stage-1 clusters (`validated=False` in `results/network_groups.csv`, with stores and developers omitted) did not pass our second-stage check and are excluded from the store pages.

## Rebuild `data.js`

From the repository root:

```bash
python explorer/build.py
```

This writes `explorer/data.js` from `data/` and `results/` using the definitions in `scripts/analyze.py`. It stops if any recomputed figure disagrees with `results/`, or if an email address or phone number would be left unmasked. `scripts/rebuild.sh` runs it for every new snapshot.

## Files

```text
index.html        report shell, metadata and navigation
style.css         report and data-page styles
data.js           generated dataset (written by build.py)
build.py          data/ + results/ -> data.js
og-card.png       Open Graph preview card (1200×630 at 2×)
js/core.js        data indexes, formatting, shared components, tooltip, router
js/charts.js      the charts
js/report.js      the report
js/pages.js       networks, network, campaigns, compare, apps, app, stores, store, reviews, method
fonts/            Inter and Newsreader (SIL Open Font License 1.1, see OFL-*.txt)
```

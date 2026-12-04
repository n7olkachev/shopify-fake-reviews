# Explorer

A dashboard of the results, and the slides for posts. Both are built from this repository's `data/` and `results/`.

## Open the dashboard

Open `explorer/index.html` in a browser. It needs no server and no internet connection.

- **Overview**: the whole case, from top to bottom.
- **Rings**, **Apps**, **Stores**, **Reviews**: every ring, app, store and review, each with its own page and a link to the review on apps.shopify.com.
- **Method**: the rules, the luck test, other settings, the groups left out, and every 1-star review.

Rings are numbered 1 to 13 here. In `results/ring_stores.csv` the same rings have `ring_id` 0 to 12.

## Rebuild the data

From the repository root:

```bash
python explorer/build.py
```

This writes `explorer/data.js` from `data/` and `results/`, using the definitions in `scripts/analyze.py`. It stops if a number it recomputes doesn't match `results/`, or if an email address or phone number would be left unmasked. `scripts/rebuild.sh` runs it for every new snapshot.

## Slides for posts

Open `explorer/slides.html`: 13 slides (1080×1350, 4:5), one at a time, in the same light editorial style as the dashboard. → ← or click to move, G for all slides, F for full screen; `#3` at the end of the address opens slide 3. They follow the same order as the dashboard's argument: the finding, the step-by-step method, the shuffle and cutoff checks, the 13 rings, blind checks on unused signals, the stores complaining they weren't paid, three stores up close, reworded and word-for-word copies, one app before and after, which apps get these reviews, the monthly trend, and what it doesn't prove. Every number and quote is read from `data.js` by `slides.js`; nothing is typed in by hand. `slides-viewer.js` does the flipping.

To export them:

```bash
node explorer/slides.mjs                      # writes the three below to explorer/slides/
node explorer/slides.mjs --credit "@handle"   # the same, with a name or handle in every footer
```

- `review-rings-slides.html`: the same slides in one file, nothing else needed. Open it, send it, or put it on any web host.
- `slide-01.png` … `slide-13.png`: 2160×2700 (the slides at 2×), for X.
- `slides.pdf`: one slide per page. LinkedIn only takes a swipeable carousel as an uploaded PDF document.

It needs Google Chrome (set `CHROME=/path/to/chrome` if it isn't found) and Node 22 or newer. Phone numbers stay masked as they are in `data/`.

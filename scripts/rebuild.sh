#!/usr/bin/env bash
# Maintainers: rebuild data/, results/ and the documents from a private copy of the crawler's
# tables, then check everything.   ./scripts/rebuild.sh <snapshot dir> [--fast]
#   <snapshot dir> holds reviews.csv.gz, apps.csv.gz and SNAPSHOT (see export_dataset.py)
#   --fast skips the 1,300 reshuffles (the chance test is then missing from the documents)
set -euo pipefail
cd "$(dirname "$0")/.."
SRC="${1:?usage: scripts/rebuild.sh <snapshot dir> [--fast]}"
PY="${PYTHON:-python3}"
"$PY" scripts/masking.py
"$PY" scripts/export_dataset.py --src "$SRC"
if [ "${2:-}" = "--fast" ]; then
  "$PY" scripts/analyze.py --skip-shuffles
else
  "$PY" scripts/analyze.py
fi
"$PY" scripts/render_docs.py
"$PY" explorer/build.py
if [ "${2:-}" = "--fast" ]; then "$PY" scripts/verify.py; else "$PY" scripts/verify.py --full; fi

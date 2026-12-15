#!/bin/bash
# No installation or schedule activation without the user's explicit action.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
DATA="$HOME/Library/Application Support/PathLattice"
mkdir -p "$DATA"
chmod 700 "$DATA"
REG="$DATA/registry.xlsx"
CFG="$DATA/sources.json"
GRAPH="$DATA/canonical-graph.json"
if ! command -v python3 >/dev/null; then
  echo "Python 3.10+ is required."; exit 1
fi
PY=python3
if [[ -x "$DATA/venv/bin/python" ]]; then PY="$DATA/venv/bin/python"; fi
"$PY" -c 'import sys, openpyxl; assert sys.version_info >= (3,10), "Python 3.10+ required"'
if [[ ! -f "$REG" || ! -f "$CFG" || ! -f "$GRAPH" ]]; then
  echo "Copy the original workbook to $REG, the canonical graph JSON to $GRAPH, and review $CFG first."
  echo "See docs/pathlattice-local.md. No sources were contacted."
  exit 2
fi
if [[ "${1:-}" == "--resume" ]]; then
  RUN_ID=$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))["run_id"])' "$DATA/current-run.json")
  shift
  set -- --run-id "$RUN_ID" "$@"
fi
caffeinate -i "$PY" -u -m src.pathlattice_local --registry "$REG" --config "$CFG" --graph "$GRAPH" --data-dir "$DATA" "$@" 2>&1 | tee -a "$DATA/run.log"

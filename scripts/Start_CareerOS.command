#!/bin/bash
# Explicit stage selection. No scheduling, emails, applications or cloud deployment.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
PL="$HOME/Library/Application Support/PathLattice"
GL="$HOME/Library/Application Support/GenLead"
CO="$HOME/Library/Application Support/CareerOS"
PUB="$HOME/Library/Application Support/PathLattice/PublicHandoff"
mkdir -p "$PL" "$GL" "$CO" "$PUB"
chmod 700 "$PL" "$GL" "$CO" "$PUB"
PY=python3
if [[ -x "$CO/venv/bin/python" ]]; then PY="$CO/venv/bin/python"; fi
"$PY" -c 'import sys,openpyxl; assert sys.version_info >= (3,10)'
case "${1:-}" in
  pathlattice)
    shift
    exec caffeinate -i "$PY" -u -m src.pathlattice_local --registry "$PL/registry.xlsx" --graph "$PL/canonical-graph.json" --config "$PL/sources.json" --data-dir "$PL" "$@"
    ;;
  import-public-test)
    SNAPSHOT="${2:?Supply downloaded official-acceptance.json path}"
    exec "$PY" -m src.pathlattice_snapshot --snapshot "$SNAPSHOT" --registry "$PL/registry.xlsx" --graph "$PL/canonical-graph.json" --data-dir "$PL"
    ;;
  publish)
    RUN="${2:?Supply PathLattice run ID}"
    [[ "$RUN" =~ ^[A-Za-z0-9_-]{1,80}$ ]] || exit 2
    exec "$PY" -m src.careeros_local publish --checkpoint "$PL/checkpoint-$RUN.json" --reviews "$PL/public-reviews.json" --output "$PUB/signals.json"
    ;;
  research)
    RUN="${2:?Supply GenLead run ID}"
    [[ "$RUN" =~ ^[A-Za-z0-9_-]{1,80}$ ]] || exit 2
    shift 2
    exec caffeinate -i "$PY" -u -m src.careeros_local research --manifest "$GL/sources.json" --ledger "$CO/CareerOS_V14_Live_Ledger.xlsx" --hints "$PUB/signals.json" --run-id "$RUN" --data-dir "$GL" --private-inbox "$CO/review-inbox.sqlite" "$@"
    ;;
  *) echo "Usage: bash scripts/Start_CareerOS.command pathlattice [--run-id ID] | import-public-test SNAPSHOT_JSON | publish PATHLATTICE_RUN_ID | research GENLEAD_RUN_ID [--budget N]"; exit 2 ;;
esac

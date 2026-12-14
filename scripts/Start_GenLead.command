#!/bin/bash
# Local-only launcher. No external installations or paid services.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
DATA="$HOME/Library/Application Support/GenLead"
mkdir -p "$DATA"
chmod 700 "$DATA"
if ! command -v python3 >/dev/null; then
  echo "Python 3.10+ is required. Install from python.org (free)."
  exit 1
fi
python3 -c 'import sys; assert sys.version_info >= (3,10), "Python 3.10+ required"'
if [[ ! -f "$DATA/sources.json" ]]; then
  printf '[]\n' > "$DATA/sources.json"
fi
if [[ ! -f "$DATA/suppression.json" ]]; then
  printf '{"emails":[],"employers":[]}\n' > "$DATA/suppression.json"
fi
if [[ ! -s "$DATA/run-id" ]]; then
  python3 -c 'import uuid; print(uuid.uuid4())' > "$DATA/run-id"
fi
RUN_ID="$(cat "$DATA/run-id")"
if [[ "${1:-}" == "--status" ]]; then
  exec python3 -m src.genlead_free status --state "$DATA/state.sqlite" --run-id "$RUN_ID"
fi
python3 - "$DATA/sources.json" <<'PY'
import json,sys
with open(sys.argv[1]) as f: sources=json.load(f)
if not sources:
    sys.exit("No approved sources configured. Add permitted employer career pages to sources.json before running.")
PY
LOCK="$DATA/worker.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  echo "Worker lock exists. Check for a running GenLead process before removing a stale lock."
  exit 1
fi
trap 'rmdir "$LOCK"' EXIT
echo "Run ID: $RUN_ID"
echo "Private state: $DATA"
echo "Keep this Mac awake and online. Ctrl-C stops the worker; restart resumes."
caffeinate -i python3 -u -m src.genlead_free run --state "$DATA/state.sqlite" --run-id "$RUN_ID" --manifest "$DATA/sources.json" --suppression "$DATA/suppression.json" 2>&1 | tee -a "$DATA/run.log"

#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
export PYTHONPATH="$PWD/python/src:$PWD/python/tests"
export PYTHONDONTWRITEBYTECODE=1
python_bin="${PYTHON_BIN:-python3}"
case "${1:-}" in
    "") start=2024-01; end=2024-01; expected=744 ;;
    --five-years) start=2021-01; end=2025-12; expected=43824 ;;
    *) echo 'usage: bash scripts/check_history_audit.sh [--five-years]' >&2; exit 2 ;;
esac
if (( $# > 1 )); then exit 2; fi

"$python_bin" -m unittest discover -s python/tests -p 'test_history*.py' -v
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT

echo "Generating synthetic BTCUSDT candles for $start through $end"
"$python_bin" - "$tmp" "$start" "$end" <<'PY'
import sys
from pathlib import Path
from test_history_audit import sample

sample(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
PY

for pass in first second; do
    "$python_bin" -m dirac_research.history_audit \
        --root "$tmp" --symbol BTCUSDT --interval 1h \
        --start "$start" --end "$end" --output "$tmp/$pass.json"
done
cmp "$tmp/first.json" "$tmp/second.json"
"$python_bin" - "$tmp/first.json" "$expected" <<'PY'
import json
import sys
from pathlib import Path

doc = json.loads(Path(sys.argv[1]).read_bytes())
expected = int(sys.argv[2])
if (doc["totals"]["paired"] != expected or doc["totals"]["expected"] != expected
        or doc["execution_authorized"] is not False or doc["trade_recommendations"] is not False):
    raise SystemExit("Unexpected history coverage or authority")
print(f"PASS: {expected:,} paired synthetic hours and byte-identical replay.")
PY

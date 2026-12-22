#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PYTHON_BIN="${PYTHON_BIN:-python3}"
export PYTHONPATH="$ROOT_DIR/python/src${PYTHONPATH:+:$PYTHONPATH}"

"$PYTHON_BIN" -m unittest discover \
    -s python/tests \
    -p 'test_spread_*.py' \
    -v

mkdir -p artifacts/spread-research
RUN_DIR="$(mktemp -d artifacts/spread-research/run.XXXXXX)"

ARGS=(
    --spot fixtures/spread-spot.csv
    --perpetual fixtures/spread-perpetual.csv
    --funding fixtures/funding-events.csv
    --costs fixtures/spread-costs.json
    --quantity 1
    --entry-bps 10
    --exit-bps 2
    --latency-bars 1
    --max-hold-bars 99
    --interval 1h
)

"$PYTHON_BIN" -m dirac_research.spread_research \
    "${ARGS[@]}" \
    --output "$RUN_DIR/first.json"

"$PYTHON_BIN" -m dirac_research.spread_research \
    "${ARGS[@]}" \
    --output "$RUN_DIR/second.json" \
    > /dev/null

cmp "$RUN_DIR/first.json" "$RUN_DIR/second.json"

"$PYTHON_BIN" - "$RUN_DIR/first.json" <<'PY'
import json
import sys
from pathlib import Path

report = json.loads(Path(sys.argv[1]).read_text())

assert report["closed"] == 1
assert report["censored"] == 1
assert report["fully_priced_closed"] == 0
assert report["closed_net_economic_surplus"] is None
assert report["trade_recommendations"] is False
PY

printf '\nPASS: spread economics and identical replay. Evidence: %s\n' \
    "$RUN_DIR"

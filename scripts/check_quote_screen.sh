#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PYTHON_BIN="${PYTHON_BIN:-python3}"
export PYTHONPATH="$ROOT_DIR/python/src${PYTHONPATH:+:$PYTHONPATH}"

"$PYTHON_BIN" -m unittest discover \
    -s python/tests \
    -p 'test_quote_*.py' \
    -v

mkdir -p artifacts/quote-screen
RUN_DIR="$(mktemp -d artifacts/quote-screen/run.XXXXXX)"

ARGS=(
    --contracts fixtures/quote-contracts.json
    --rules fixtures/quote-screen-rules.json
    --costs fixtures/spread-costs.json
    --quotes fixtures/quote-pairs.csv
)

"$PYTHON_BIN" -m dirac_research.quote_screen_cli \
    "${ARGS[@]}" \
    --output "$RUN_DIR/first.json"

"$PYTHON_BIN" -m dirac_research.quote_screen_cli \
    "${ARGS[@]}" \
    --output "$RUN_DIR/second.json"

cmp "$RUN_DIR/first.json" "$RUN_DIR/second.json"

"$PYTHON_BIN" - "$RUN_DIR/first.json" <<'PY'
import json
import sys
from pathlib import Path

report = json.loads(
    Path(sys.argv[1]).read_text(encoding="utf-8")
)

assert report["observations"] == 5
assert report["scenario_passes"] == 1
assert not report["execution_authorized"]
assert not report["trade_recommendations"]

first = report["records"][0]
assert first["matched_base_atoms"] == 1000000
assert first["spot_lots"] == 1000
assert first["perpetual_lots"] == 100
PY

printf '\nPASS: bid/ask scenario screening and identical replay. Evidence: %s\n' \
    "$RUN_DIR"

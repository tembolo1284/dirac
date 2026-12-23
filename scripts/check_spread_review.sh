#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PYTHON_BIN="${PYTHON_BIN:-python3}"
export PYTHONPATH="$ROOT_DIR/python/src${PYTHONPATH:+:$PYTHONPATH}"

"$PYTHON_BIN" -m unittest discover \
    -s python/tests \
    -p 'test_review_*.py' \
    -v

mkdir -p artifacts/spread-review
RUN_DIR="$(mktemp -d artifacts/spread-review/run.XXXXXX)"

"$PYTHON_BIN" - \
    fixtures/spread-review-plan.json \
    "$RUN_DIR/plan.json" <<'PY'
import json
import sys
from pathlib import Path

plan = json.loads(
    Path(sys.argv[1]).read_text(encoding="utf-8")
)

# Use an interior split for the short synthetic fixture.
plan["split_ms"] = 1704081600000

Path(sys.argv[2]).write_text(
    json.dumps(plan, indent=2) + "\n",
    encoding="utf-8",
)
PY

ARGS=(
    --spot fixtures/spread-spot.csv
    --perpetual fixtures/spread-perpetual.csv
    --funding fixtures/spread-review-funding.csv
    --costs fixtures/spread-costs.json
    --plan "$RUN_DIR/plan.json"
    --policy fixtures/spread-review-policy.json
)

"$PYTHON_BIN" -m dirac_research.review_sweep \
    "${ARGS[@]}" \
    --output "$RUN_DIR/first.json"

"$PYTHON_BIN" -m dirac_research.review_sweep \
    "${ARGS[@]}" \
    --output "$RUN_DIR/second.json"

cmp "$RUN_DIR/first.json" "$RUN_DIR/second.json"
cmp "$RUN_DIR/first.md" "$RUN_DIR/second.md"

"$PYTHON_BIN" - "$RUN_DIR/first.json" <<'PY'
import json
import sys
from pathlib import Path

report = json.loads(
    Path(sys.argv[1]).read_text(encoding="utf-8")
)

assert report["status"] == "rejected"
assert len(report["scenarios"]) == 3
assert not report["execution_authorized"]

assert all(
    scenario["review"]["reasons"]
    for scenario in report["scenarios"]
)
PY

printf '\nPASS: historical review gates and identical replay. Evidence: %s\n' \
    "$RUN_DIR"

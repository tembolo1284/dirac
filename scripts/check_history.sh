#!/usr/bin/env bash
set -euo pipefail

DIRAC_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIRAC_ROOT"

PYTHON_BIN="${PYTHON_BIN:-python3}"

export PYTHONPATH="$DIRAC_ROOT/python/src${PYTHONPATH:+:$PYTHONPATH}"

printf '\nRunning historical-data tests\n'

"$PYTHON_BIN" -m unittest discover \
    -s python/tests \
    -p 'test_history*.py' \
    -v

printf '\nRunning synthetic premium study\n'

"$PYTHON_BIN" -m dirac_research.history_study \
    --spot fixtures/history-spot.csv \
    --perpetual fixtures/history-perpetual.csv \
    --interval 1h \
    --lookback 2 \
    --output artifacts/history-smoke/premium.csv

printf '\nPASS: historical-data offline checks completed.\n'

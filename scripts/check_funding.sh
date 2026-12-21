#!/usr/bin/env bash
set -euo pipefail

DIRAC_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIRAC_ROOT"

PYTHON_BIN="${PYTHON_BIN:-python3}"

export PYTHONPATH="$DIRAC_ROOT/python/src${PYTHONPATH:+:$PYTHONPATH}"

"$PYTHON_BIN" -m unittest discover \
    -s python/tests \
    -p 'test_funding.py' \
    -v

"$PYTHON_BIN" -m unittest discover \
    -s python/tests \
    -p 'test_episode_study.py' \
    -v

"$PYTHON_BIN" -m dirac_research.episode_study \
    --premium fixtures/premium-episodes.csv \
    --funding fixtures/funding-events.csv \
    --interval 1h \
    --output artifacts/funding-smoke/episodes.csv

printf '\nPASS: funding and episode research checks completed.\n'

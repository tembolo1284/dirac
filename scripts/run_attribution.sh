#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
export PYTHONPATH="$PWD/python/src" PYTHONDONTWRITEBYTECODE=1
py=${PYTHON_BIN:-$PWD/.venv/bin/python}
mkdir -p artifacts/attribution
run=$(mktemp -d artifacts/attribution/run.XXXXXXXX)
"$py" -m dirac_research.attribution "$@" --output "$run/report.json"

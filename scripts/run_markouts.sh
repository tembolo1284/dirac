#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
export PYTHONPATH="$PWD/python/src" PYTHONDONTWRITEBYTECODE=1
py=${PYTHON_BIN:-$PWD/.venv/bin/python}
mkdir -p artifacts/markouts
run=$(mktemp -d artifacts/markouts/run.XXXXXXXX)
"$py" -m dirac_research.markouts "$@" --output "$run/report.json"

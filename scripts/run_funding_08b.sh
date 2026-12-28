#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD/python/src" PYTHONDONTWRITEBYTECODE=1
py=${PYTHON_BIN:-$HOME/rust-workspace/dirac/.venv/bin/python}
exec "$py" -u -m dirac_research.funding_panel "$@"

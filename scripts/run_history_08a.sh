#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
export PYTHONPATH="$PWD/python/src" PYTHONDONTWRITEBYTECODE=1
py=${PYTHON_BIN:-$HOME/rust-workspace/dirac/.venv/bin/python}
exec "$py" -u -m dirac_research.history_panel --root "$HOME/dirac-data/batch08a" "$@"

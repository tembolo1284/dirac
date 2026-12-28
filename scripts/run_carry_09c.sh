#!/usr/bin/env bash
set -euo pipefail
umask 077
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
export PYTHONPATH="$root/python/src" PYTHONDONTWRITEBYTECODE=1
py=${PYTHON_BIN:-$HOME/rust-workspace/dirac/.venv/bin/python}
exec "$py" -P -u -m dirac_research.carry_sensitivity "$@"

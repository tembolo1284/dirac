#!/usr/bin/env bash
set -euo pipefail
umask 077
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$root"
py=${PYTHON_BIN:-"$root/.venv/bin/python"}
if [[ ! -x "$py" ]]; then py="$HOME/rust-workspace/dirac/.venv/bin/python"; fi
export PYTHONPATH="$root/python/src" PYTHONDONTWRITEBYTECODE=1
exec "$py" -P -m dirac_research.research_archive "$@"

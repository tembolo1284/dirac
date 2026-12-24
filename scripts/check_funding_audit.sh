#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
export PYTHONPATH="$PWD/python/src"
export PYTHONDONTWRITEBYTECODE=1
py="${PYTHON_BIN:-$PWD/.venv/bin/python}"
if [[ ! -x "$py" && -z "${PYTHON_BIN:-}" ]]; then py=python3; fi
"$py" -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else "Python 3.11+ required")'
"$py" -m unittest discover -s python/tests -p 'test_funding_audit.py' -v
"$py" -m unittest discover -s python/tests
(cd fixtures/gate1 && sha256sum --strict -c SHA256SUMS)

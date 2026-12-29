#!/usr/bin/env bash
set -euo pipefail

DIRAC_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIRAC_ROOT"

PYTHON_BIN="${PYTHON_BIN:-python3}"

command -v cargo >/dev/null
command -v "$PYTHON_BIN" >/dev/null

"$PYTHON_BIN" - <<'PY'
import sys

if sys.version_info < (3, 11):
    raise SystemExit("Dirac requires Python 3.11 or later.")
PY

printf '\nChecking Rust formatting\n'
cargo fmt --all -- --check

printf '\nRunning Rust tests\n'
cargo test --locked --workspace --all-targets

printf '\nRunning Clippy\n'
cargo clippy --locked --workspace --all-targets -- -D warnings

printf '\nRunning Python tests\n'
PYTHONPATH="$DIRAC_ROOT/python/src${PYTHONPATH:+:$PYTHONPATH}" \
    "$PYTHON_BIN" -m unittest discover -s python/tests -v

printf '\nComparing basis implementations\n'
"$PYTHON_BIN" scripts/verify_basis.py

printf '\nComparing carry implementations\n'
"$PYTHON_BIN" scripts/verify_carry.py

printf '\nComparing synthetic spot exits\n'
"$PYTHON_BIN" scripts/verify_exits.py

printf '\nRunning cost-bound proposal example\n'
cargo run --locked --quiet -p dirac-intent --example costed_basis

printf '\nPASS: Dirac offline milestone checks completed.\n'

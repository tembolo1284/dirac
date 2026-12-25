#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
py=${PYTHON_BIN:-"$PWD/.venv/bin/python"}
export PYTHONPATH="$PWD/python/src"
export PYTHONDONTWRITEBYTECODE=1

if [[ ${1:-} == --demo ]]; then
    if (( $# != 1 )); then echo "Use --demo alone." >&2; exit 2; fi
    tmp=$(mktemp -d)
    trap 'rm -rf -- "$tmp"' EXIT
    echo "Synthetic January replay, z threshold 1.25"
    PYTHONPATH="$PYTHONPATH:$PWD/python/tests" "$py" - "$tmp" <<'PY'
import sys
from pathlib import Path
from test_convergence import demo
demo(Path(sys.argv[1]))
PY
    for pass in a b; do
        "$py" -m dirac_research.convergence --batch03 "$tmp" \
            --z-threshold 1.25 --output "$tmp/$pass.json"
    done
    cmp "$tmp/a.json" "$tmp/b.json"
    echo "PASS: byte-identical synthetic replay"
    exit 0
fi

if (( $# == 0 )); then
    shopt -s nullglob
    reports=(artifacts/history/batch03.*/report.json)
    if (( ${#reports[@]} != 1 )); then
        echo "Expected one Batch 03 report. Found ${#reports[@]}." >&2
        for f in "${reports[@]}"; do echo "  $f" >&2; done
        echo "Use --batch03 DIR, explicit --market arguments, or --demo." >&2
        exit 2
    fi
    set -- --batch03 "$(dirname -- "${reports[0]}")"
fi
mkdir -p artifacts/convergence
run=$(mktemp -d artifacts/convergence/run.XXXXXXXX)
"$py" -m dirac_research.convergence "$@" --output "$run/report.json"

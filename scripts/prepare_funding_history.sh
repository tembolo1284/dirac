#!/usr/bin/env bash
# Explicit download into a fresh directory. No keys or account needed.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
if (( $# != 4 )); then
    echo "Usage: bash $0 SYMBOL START_MONTH END_MONTH OUTPUT_DIR" >&2
    exit 2
fi
symbol=$1
start=$2
end=$3
root=$4
export PYTHONPATH="$PWD/python/src"
py="${PYTHON_BIN:-$PWD/.venv/bin/python}"
"$py" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'
mkdir -p -- "$(dirname -- "$root")"
if [[ -e "$root" || -L "$root" ]]; then
    root=$(mktemp -d -- "$root.XXXXXXXX")
else
    mkdir -- "$root"
fi
echo "Funding directory: $root"
"$py" -m dirac_research.funding_download --symbol "$symbol" \
    --start "$start" --end "$end" --output "$root"
"$py" -m dirac_research.funding_normalize "$root/funding-manifest.json" \
    --output "$root/funding.csv"
echo "Prepared $root/funding-manifest.json and $root/funding.csv"

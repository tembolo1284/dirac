#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

if (( $# > 1 )) || [[ $# == 1 && $1 != --committed ]]; then
    echo "Usage: bash scripts/check_gate1.sh [--committed]" >&2
    exit 2
fi

# Check the complete set before the exporter can populate missing files.
fix=fixtures/gate1
manifest=e98b264a1210f6a11d8d8e326ee8251a7f0ea4a8cca4c8d00c8fccc7ae447eae
(
    cd "$fix"
    printf '%s  SHA256SUMS\n' "$manifest" | sha256sum --strict -c -
    sha256sum --strict -c SHA256SUMS
)

if [[ ${1:-} == --committed ]]; then
    commit="$(git rev-parse --verify HEAD)"
    state="$(git status --porcelain --untracked-files=normal)"
    if [[ -n $state ]]; then
        printf 'Use a clean Dirac checkout for --committed.\n%s\n' "$state" >&2
        exit 1
    fi
    files=(rust-toolchain.toml docs/roadmap.md docs/gate1.md
           scripts/check_gate1.sh scripts/export_gate1_fixtures.sh
           scripts/check_paper_day.sh scripts/verify_paper_day.py
           "$fix/SHA256SUMS")
    while read -r _ name; do
        files+=("$fix/$name")
    done < "$fix/SHA256SUMS"
    for path in "${files[@]}"; do
        git cat-file blob "$commit:$path" | cmp -- "$path" -
    done
    printf 'Verified Gate 1 files at Dirac commit %s\n' "$commit"
fi

version="$(rustc --version)"
echo "$version"
[[ $version == "rustc 1.97.0 "* ]] || {
    echo "Expected Rust 1.97.0. Check rustup overrides." >&2
    exit 1
}

bash scripts/check_paper_day.sh
bash scripts/export_gate1_fixtures.sh

PYTHONPATH="$PWD/scripts" "${PYTHON_BIN:-python3}" - \
    cargo run --offline --locked --quiet \
    --manifest-path integrations/paper/Cargo.toml --example day_handoff -- <<'PY'
import json
from pathlib import Path
import subprocess
import sys

from verify_paper_day import verify

root = Path("fixtures/gate1")
case = json.loads(Path("fixtures/paper-loop-case.json").read_bytes())
negative = json.loads((root / "negative-cases.json").read_bytes())
run = "paper-run-001"
account = "paper-account-001"
now2 = 1704067201001000000


def inspect(name, now, *, scope=run, buyer=account, error=None):
    result = subprocess.run(
        [*sys.argv[1:], "inspect", root / name, scope, buyer, str(now), "1000000000"],
        capture_output=True, text=True,
    )
    if error is None:
        if result.returncode:
            raise SystemExit(f"Replay failed for {name}\n{result.stderr}")
        return result.stdout.splitlines()
    if (
        result.returncode != 1
        or result.stdout
        or f"Error: {error}" not in result.stderr.splitlines()
    ):
        raise SystemExit(f"Expected {error} for {name}, got {result}")
    print(f"Rejected {name} for {scope}/{buyer} as {error}")


for seq, now in [("2", now2), ("7", 1704067208001000000)]:
    name = f"day-sequence-{seq}.json"
    doc = json.loads((root / name).read_bytes())
    verify(doc, dict(case, selected_sequence=seq))
    lines = inspect(name, now)
    expected = {f"Proposal: {doc['proposal_id']}", f"Sequence: {seq}"}
    if not expected.issubset(lines):
        raise SystemExit(f"Unexpected replay identity for {name}")

for label, error in {
    "altered": "Basis(InconsistentProposal)",
    "legacy": "InvalidDocument",
    "expired": "Expired",
    "stale": "StaleInput",
}.items():
    entry = negative[label]
    inspect(entry["file"], entry["replay_now_ns"], error=error)

inspect("day-sequence-2.json", now2, scope="wrong-run", error="WrongScope")
inspect("day-sequence-2.json", now2, buyer="wrong-account", error="WrongScope")
PY

echo "PASS: Dirac Gate 1 producer checks. Two accepted, six rejected."
echo "Run riskrt external intake separately. No reservation or submission."

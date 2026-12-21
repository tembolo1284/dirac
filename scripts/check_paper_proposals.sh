#!/usr/bin/env bash
set -euo pipefail

DIRAC_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIRAC_ROOT"

MANIFEST="integrations/paper/Cargo.toml"
PYTHON_BIN="${PYTHON_BIN:-python3}"

command -v cargo >/dev/null
command -v "$PYTHON_BIN" >/dev/null

if [[ ! -f integrations/paper/Cargo.lock ]]; then
    printf '%s\n' \
        'Paper workspace lockfile is missing.' \
        'Run: cargo generate-lockfile --offline --manifest-path integrations/paper/Cargo.toml' >&2
    exit 1
fi

cargo fmt \
    --manifest-path "$MANIFEST" \
    --all \
    -- --check

cargo test \
    --offline \
    --locked \
    --manifest-path "$MANIFEST" \
    --all-targets

cargo clippy \
    --offline \
    --locked \
    --manifest-path "$MANIFEST" \
    --all-targets \
    -- -D warnings

mkdir -p artifacts/paper-proposals

PAPER_RUN_DIR="$(mktemp -d artifacts/paper-proposals/run.XXXXXX)"

cargo run \
    --offline \
    --locked \
    --quiet \
    --manifest-path "$MANIFEST" \
    --example replay_proposal \
    > "$PAPER_RUN_DIR/first.csv"

cargo run \
    --offline \
    --locked \
    --quiet \
    --manifest-path "$MANIFEST" \
    --example replay_proposal \
    > "$PAPER_RUN_DIR/second.csv"

cmp "$PAPER_RUN_DIR/first.csv" "$PAPER_RUN_DIR/second.csv"

"$PYTHON_BIN" - "$PAPER_RUN_DIR/first.csv" <<'PY'
import csv
import hashlib
import sys
from pathlib import Path

with Path(sys.argv[1]).open(newline="") as stream:
    rows = list(csv.DictReader(stream))

assert len(rows) == 7, "expected seven decisions"

proposals = [
    row for row in rows
    if row["status"] == "Proposed"
]

assert [int(row["sequence"]) for row in proposals] == [2, 7]

digest = hashlib.sha256(
    Path("fixtures/paper-quotes.csv").read_bytes()
).hexdigest()

for row in rows:
    assert row["environment"] == "paper"
    assert row["venue"] == "planck"
    assert row["dataset_sha256"] == digest

for row in proposals:
    assert len(row["proposal_id"]) == 64
    assert int(row["quantity_lots"]) == 10_000
    assert int(row["limit_price_ticks"]) == 9_000_000
    assert (
        int(row["valid_until_ns"])
        - int(row["created_at_ns"])
        == 5_000_000_000
    )

assert len({row["proposal_id"] for row in proposals}) == 2

print("PASS: seven decisions, two paper proposals, identical replay.")
PY

printf 'Evidence directory: %s\n' "$PAPER_RUN_DIR"

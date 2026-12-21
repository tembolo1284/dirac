#!/usr/bin/env bash
set -euo pipefail

DIRAC_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIRAC_ROOT"

MANIFEST="integrations/paper/Cargo.toml"
PYTHON_BIN="${PYTHON_BIN:-python3}"

command -v cargo >/dev/null
command -v "$PYTHON_BIN" >/dev/null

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

mkdir -p artifacts/paper-handoff

HANDOFF_RUN_DIR="$(mktemp -d artifacts/paper-handoff/run.XXXXXX)"
HANDOFF_PATH="$HANDOFF_RUN_DIR/proposal.json"

cargo run \
    --offline \
    --locked \
    --quiet \
    --manifest-path "$MANIFEST" \
    --example paper_handoff \
    -- export "$HANDOFF_PATH"

cargo run \
    --offline \
    --locked \
    --quiet \
    --manifest-path "$MANIFEST" \
    --example paper_handoff \
    -- export "$HANDOFF_PATH"

cargo run \
    --offline \
    --locked \
    --quiet \
    --manifest-path "$MANIFEST" \
    --example paper_handoff \
    -- inspect \
    "$HANDOFF_PATH" \
    paper-run-001 \
    paper-account-001

"$PYTHON_BIN" - "$HANDOFF_PATH" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

document = json.loads(
    Path(sys.argv[1]).read_text(encoding="utf-8")
)

assert document["schema"] == "dirac-paper-handoff-v1"
assert document["environment"] == "paper"
assert document["venue"] == "planck"
assert document["input_mode"] == "recorded-replay"
assert document["selected_sequence"] == "2"
assert document["quantity_lots"] == "10000"
assert document["limit_price_ticks"] == "9000000"

for name in (
    "selected_sequence",
    "quantity_lots",
    "limit_price_ticks",
    "created_at_ns",
    "valid_until_ns",
):
    assert isinstance(document[name], str)

assert len(document["proposal_id"]) == 64

actual = hashlib.sha256(
    document["recorded_csv"].encode("utf-8")
).hexdigest()

assert actual == document["source"]["dataset_sha256"]

assert (
    int(document["valid_until_ns"])
    - int(document["created_at_ns"])
    == 5_000_000_000
)

print("PASS: independently checked artifact metadata and input checksum.")
PY

printf '\nPASS: reproducible paper handoff checks completed.\n'
printf 'Artifact: %s\n' "$HANDOFF_PATH"

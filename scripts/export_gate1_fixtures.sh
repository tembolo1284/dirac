#!/usr/bin/env bash

# Produce reproducible Dirac Gate 1 fixtures.
# No venue, execution approval or risk access.

set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"

cd "$ROOT"

mkdir -p fixtures/gate1

work="$(mktemp -d)"

trap 'rm -rf -- "$work"' EXIT

RUN=(
    cargo run
    --offline
    --locked
    --quiet
    --manifest-path integrations/paper/Cargo.toml
    --example day_handoff
    --
)

"${RUN[@]}" export \
    "$work/day-sequence-2.json" 2

"${RUN[@]}" export \
    "$work/day-sequence-7.json" 7

"${RUN[@]}" inspect \
    "$work/day-sequence-2.json" \
    paper-run-001 \
    paper-account-001 \
    1704067201001000000 \
    1000000000

"${RUN[@]}" inspect \
    "$work/day-sequence-7.json" \
    paper-run-001 \
    paper-account-001 \
    1704067208001000000 \
    1000000000

python3 - "$work" <<'PY'
from pathlib import Path
import json
import sys

root = Path(sys.argv[1])

source = root / "day-sequence-2.json"

data = json.loads(
    source.read_bytes()
)

# Expiry depends on the independently supplied
# replay clock. Preserve the original bytes.
(root / "expired.json").write_bytes(
    source.read_bytes()
)

(root / "legacy-v1.json").write_text(
    json.dumps(
        data["recorded_basis"],
        indent=2,
    ) + "\n",
    encoding="utf-8",
)

data["recorded_basis"]["quantity_lots"] = "10001"

(root / "altered.json").write_text(
    json.dumps(data, indent=2) + "\n",
    encoding="utf-8",
)

(root / "negative-cases.json").write_text(
    json.dumps({
        "expired": {
            "file": "expired.json",
            "replay_now_ns": 1704067206001000000,
        },
        "stale": {
            "file": "day-sequence-2.json",
            "replay_now_ns": 1704067202000000001,
        },
        "altered": {
            "file": "altered.json",
            "replay_now_ns": 1704067201001000000,
        },
        "legacy": {
            "file": "legacy-v1.json",
            "replay_now_ns": 1704067201001000000,
        },
    }, indent=2) + "\n",
    encoding="utf-8",
)
PY

(
    cd "$work"

    sha256sum \
        day-sequence-2.json \
        day-sequence-7.json \
        expired.json \
        altered.json \
        legacy-v1.json \
        negative-cases.json \
        > SHA256SUMS
)

files=(
    day-sequence-2.json
    day-sequence-7.json
    expired.json
    altered.json
    legacy-v1.json
    negative-cases.json
    SHA256SUMS
)

# Publishing is idempotent. A discrepancy
# requires explicit review rather than replacement.

for name in "${files[@]}"; do
    if [[ -e "fixtures/gate1/$name" ]]; then
        cmp \
            "$work/$name" \
            "fixtures/gate1/$name"
    fi
done

for name in "${files[@]}"; do
    if [[ ! -e "fixtures/gate1/$name" ]]; then
        cp -- \
            "$work/$name" \
            "fixtures/gate1/$name"
    fi
done

(
    cd fixtures/gate1
    sha256sum -c SHA256SUMS
)

echo "Gate 1 artifacts verified."

echo "No approval, reservation or order issued."

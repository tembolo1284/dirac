#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

MANIFEST="integrations/planck-intake/Cargo.toml"
PYTHON_BIN="${PYTHON_BIN:-python3}"

if [[ ! -f integrations/planck-intake/Cargo.lock ]]; then
    echo "Run: cargo generate-lockfile --offline --manifest-path $MANIFEST" >&2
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

mkdir -p artifacts/planck-intake
RUN_DIR="$(mktemp -d artifacts/planck-intake/run.XXXXXX)"

cargo run \
    --offline \
    --locked \
    --quiet \
    --manifest-path integrations/paper/Cargo.toml \
    --example day_handoff \
    -- export "$RUN_DIR/day.json" 2

RUN=(
    cargo run
    --offline
    --locked
    --quiet
    --manifest-path "$MANIFEST"
    --example bind_day
    --
)

"${RUN[@]}" \
    "$RUN_DIR/day.json" \
    "$RUN_DIR/first.json"

"${RUN[@]}" \
    "$RUN_DIR/day.json" \
    "$RUN_DIR/second.json"

cmp "$RUN_DIR/first.json" "$RUN_DIR/second.json"

"$PYTHON_BIN" scripts/verify_planck_intake.py \
    "$RUN_DIR/day.json" \
    "$RUN_DIR/first.json" \
    fixtures/paper-loop-case.json

printf '\nPASS: paper-only Planck intake and identical binding. Evidence: %s\n' \
    "$RUN_DIR"

#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

MANIFEST="integrations/paper/Cargo.toml"
PYTHON_BIN="${PYTHON_BIN:-python3}"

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

mkdir -p artifacts/paper-day
RUN_DIR="$(mktemp -d artifacts/paper-day/run.XXXXXX)"

RUN=(
    cargo run
    --offline
    --locked
    --quiet
    --manifest-path "$MANIFEST"
    --example day_handoff
    --
)

"${RUN[@]}" export "$RUN_DIR/first.json" 2
"${RUN[@]}" export "$RUN_DIR/second.json" 2

cmp "$RUN_DIR/first.json" "$RUN_DIR/second.json"

"${RUN[@]}" inspect \
    "$RUN_DIR/first.json" \
    paper-run-001 \
    paper-account-001 \
    1704067201001000000 \
    1000000000

if "${RUN[@]}" inspect \
    "$RUN_DIR/first.json" \
    paper-run-001 \
    paper-account-001 \
    1704067203001000000 \
    1000000000
then
    echo "ERROR: stale replay unexpectedly admitted" >&2
    exit 1
fi

"${RUN[@]}" export "$RUN_DIR/sequence-7.json" 7

"$PYTHON_BIN" scripts/verify_paper_day.py \
    "$RUN_DIR/first.json" \
    fixtures/paper-loop-case.json

printf '\nPASS: explicit DAY proposal and stale replay checks. Evidence: %s\n' \
    "$RUN_DIR"

#!/usr/bin/env bash
set -euo pipefail

DIRAC_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIRAC_ROOT"

MANIFEST="integrations/spot/Cargo.toml"

command -v cargo >/dev/null

for required in \
    ../pauli/crates/pauli-core/Cargo.toml \
    ../pauli/crates/pauli-intent/Cargo.toml \
    ../riskrt/crates/riskrt-crypto/Cargo.toml \
    ../riskrt/integrations/pauli/Cargo.toml
do
    if [[ ! -f "$required" ]]; then
        printf 'Missing sibling dependency: %s\n' "$required" >&2
        exit 1
    fi
done

if [[ ! -f integrations/spot/Cargo.lock ]]; then
    printf '%s\n' \
        'Integration lockfile is missing.' \
        'Run: cargo generate-lockfile --offline --manifest-path integrations/spot/Cargo.toml' >&2
    exit 1
fi

printf '\nChecking integration formatting\n'
cargo fmt \
    --manifest-path "$MANIFEST" \
    --all \
    -- --check

printf '\nRunning integration tests\n'
cargo test \
    --offline \
    --locked \
    --manifest-path "$MANIFEST" \
    --all-targets

printf '\nRunning integration Clippy\n'
cargo clippy \
    --offline \
    --locked \
    --manifest-path "$MANIFEST" \
    --all-targets \
    -- -D warnings

printf '\nRunning durable offline demonstration\n'
cargo run \
    --offline \
    --locked \
    --manifest-path "$MANIFEST" \
    --example durable_spot

printf '\nPASS: Dirac standalone spot integration checks completed.\n'

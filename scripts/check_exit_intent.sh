#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

export CARGO_NET_OFFLINE=true PYTHONDONTWRITEBYTECODE=1

m=integrations/exit-intent/Cargo.toml
args=(--offline --locked --manifest-path "$m")

cargo fmt --manifest-path "$m" --all -- --check
cargo test "${args[@]}" --all-targets
cargo clippy "${args[@]}" --all-targets -- -D warnings

out=$(mktemp -d)
trap 'rm -f "$out/reviews.jsonl"; rmdir "$out"' EXIT

cargo run "${args[@]}" --quiet --example acceptance > "$out/reviews.jsonl"

"${PYTHON_BIN:-python3}" -P scripts/verify_exit_intent.py \
    "$out/reviews.jsonl"

(cd fixtures/exit10c1 && sha256sum --strict -c SHA256SUMS)

cmp "$out/reviews.jsonl" fixtures/exit10c1/reviews.jsonl
"${PYTHON_BIN:-python3}" -P scripts/verify_exit_journal.py

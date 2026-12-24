# Gate 1 — Direct DAY intake

Dirac supplies the original bytes in `fixtures/gate1/`. riskrt uses
`DayHandoff::from_json` and `reproduce_for` to read them. No venue,
credentials, approval or reservation is needed.

## Fixed inputs

Use `dirac-paper-day-handoff-v2`, `paper-run-001`, `paper-account-001`
and a maximum replay age of 1,000,000,000 ns. Both proposals buy 10,000
BTC-USD lots at 9,000,000 ticks with `limit-day` and `post_only=false`.
One lot is one satoshi and one tick is USD 0.01 per BTC.

| Sequence | Replay clock in ns | DAY proposal ID |
| --- | --- | --- |
| 2 | 1704067201001000000 | `7879b57e2b2a8465ee6f405f01ef6bb96eeb917932f358025b27b2f014933310` |
| 7 | 1704067208001000000 | `0f31350bbd4125fcfd67a94113ea8a2cb91c93d0e5c79cd8795f34a64e725b03` |

The raw file digests live in `fixtures/gate1/SHA256SUMS`. The nested v1
proposal explains the recorded inputs. Only the outer DAY proposal is
eligible for paper review.

## Dirac producer

Run `bash scripts/check_gate1.sh` locally. After committing, run
`bash scripts/check_gate1.sh --committed` from a clean Dirac checkout.
The latter compares the release files with Git blobs at HEAD.

The check verifies the manifest before calling the exporter, runs paper
formatting, tests and strict Clippy, then compares fresh exports and
checks both identities. Expect two admissions and six refusals.

- Altered quantity and standalone v1 must fail reproduction or decoding.
- Expiry uses the original sequence 2 bytes at the exclusive deadline.
- Staleness uses a source age of one second plus one nanosecond.
- Wrong run and wrong account must each fail independently.

## riskrt consumer

From the Dirac root with sibling riskrt, Pauli and Planck checkouts,
run the following in Bash. Cargo needs its locked dependencies cached.

```bash
(
    set -euo pipefail
    fix="$PWD/fixtures/gate1"
    cd ../riskrt
    manifest=integrations/planck/Cargo.toml
    export CARGO_TARGET_DIR="$PWD/integrations/planck/target"
    args=(--offline --locked --manifest-path "$manifest")
    cargo fmt --manifest-path "$manifest" --all -- --check
    cargo test "${args[@]}" --all-targets
    cargo clippy "${args[@]}" --all-targets -- -D warnings
    cargo build "${args[@]}" --example dirac_gate1
    python3 scripts/dirac_planck_risk_lab.py --intake-only \
        --sequence-2 "$fix/day-sequence-2.json" \
        --sequence-7 "$fix/day-sequence-7.json"
)
```

Check `result.json` for external input and passed intake. Check both
identities and file digests in `intake.json`. Approval, reservation,
submission and live trading must all be false.

Retain riskrt refusal evidence for altered, legacy, expired, stale and
missing input. Use the replay clocks in `negative-cases.json` with
`--replay-2-ns`. Missing input must fail without generating a substitute.
The riskrt reader tests cover wrong run and account.

## Closeout

Record clean commit IDs, toolchain, commands, fixture hashes, test results
and receipt paths in [Faraday evidence](../../faraday/docs/integration_evidence.md).
Only mark Gate 1 closed once both producer and consumer checks are recorded.
Gate 2 uses these same bytes. Its execution and recovery evidence comes
from the pinned Faraday runner.

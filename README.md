# Dirac

A Rust and Python adaptive trading engine for market analysis,
specialist strategies, and risk controlled execution.

Dirac is named after physicist Paul Dirac. Its signal processing
direction also connects to the Dirac delta and Fourier analysis.

## Current milestone

The initial implementation replays a single instrument through a
deterministic momentum baseline and emits target positions as CSV.

Implemented:

- Validated two-sided quotes.
- Integer tick prices and integer lot quantities.
- Half-tick midpoint precision.
- Sequence and timestamp ordering checks.
- Momentum decisions with a spread filter.
- Rust replay CLI.
- Independent Python reference.
- Shared input and expected-output fixtures.

This baseline verifies the decision pipeline. It has no demonstrated
trading edge.

## Requirements

- Rust 1.85 or later, edition 2024.
- Python 3.11 or later.

The Rust implementation has no third-party dependencies.
The Python reference uses only the standard library.

## Layout

- `crates/dirac-core`: quotes and position intentions.
- `crates/dirac-strategy`: deterministic strategy logic.
- `apps/dirac-replay`: CSV replay executable.
- `python/src/dirac_research`: research and reference implementations.
- `python/tests`: reference behavior checks.
- `fixtures`: synthetic quotes and expected decisions.
- `docs`: architecture and roadmap documents to follow.

## Build and test

Run from the repository root:

```bash
cargo fmt --all
cargo test --workspace
cargo clippy --workspace --all-targets -- -D warnings

PYTHONPATH=python/src python3 -m unittest discover \
    -s python/tests \
    -v
```

Commit the generated `Cargo.lock` with the application.

## Replay and compare

```bash
mkdir -p artifacts

cargo run --quiet -p dirac-replay -- fixtures/quotes.csv \
    > artifacts/rust-decisions.csv

PYTHONPATH=python/src python3 -m dirac_research.reference \
    fixtures/quotes.csv \
    > artifacts/python-decisions.csv

diff -u fixtures/expected.csv artifacts/rust-decisions.csv
diff -u fixtures/expected.csv artifacts/python-decisions.csv
diff -u artifacts/rust-decisions.csv artifacts/python-decisions.csv
```

All three comparisons should produce no output and exit successfully.

Each replay reports its quote count to standard error. Standard output
contains only decision CSV.

A replay error produces a nonzero exit status. Output may contain a
partial prefix when an error occurs; only use output from successful runs.

## Input contract

The exact header is:

```csv
sequence,timestamp_ns,bid_ticks,ask_ticks,bid_lots,ask_lots
```

The format contains plain integer fields without CSV quoting.
Blank data rows are invalid.

Each input file represents exactly one instrument and one sequence
domain. A new replay process starts fresh strategy state.

- Sequence and timestamp are unsigned 64-bit integers.
- Sequence must strictly increase.
- Timestamps must not decrease; equal timestamps are permitted.
- Prices are positive signed 64-bit integers.
- Bid must not exceed ask.
- Both displayed quantities must be positive unsigned 64-bit integers.
- Sequence gaps are permitted by this baseline.

Before live use, the market data adapter must enforce synchronization,
continuity, freshness, and recovery requirements.

## Strategy behavior

Defaults:

- Price movement threshold: one tick.
- Target magnitude: one lot.
- Maximum spread: two ticks.

For eligible quotes, compare the current midpoint with the previous
eligible midpoint:

- First eligible quote: flat target with `Warmup`.
- Rise of at least one tick: target `+1`.
- Fall of at least one tick: target `-1`.
- Smaller movement: target `0`.
- Spread above two ticks: target `0` and clear the price reference.
- First eligible quote after a wide spread: warm up again.

Wide spreads preserve ordering state. Rejected inputs change no state.

A target of `+1` means desired holdings of one lot. Repeated `+1`
targets do not mean repeatedly buying one lot.

A flat target expresses desired holdings of zero. Actual liquidation
requires order construction, risk approval, submission, and fills.

## Planned system connections

The intended execution path is:

1. Maxwell or a validated market data adapter supplies observations.
2. Dirac emits a strategy position target.
3. An execution planner considers actual positions and working orders.
4. riskrt approves or rejects the resulting order proposal.
5. Pauli submits approved venue orders.
6. Execution updates reconcile orders, positions, and accounting.

Additional roles:

- Planck: controlled matching and execution integration tests.
- ferrumquant: reusable quantitative calculations.
- ferrumlog: durable decision and execution audit records.
- ferrumdesk: positions, decisions, and operational controls.
- Faraday: deployment and integration test orchestration.

These external adapters are planned and are not implemented in this
initial milestone.

## Crypto product handling

Integer lots can represent fractional asset quantities. For example,
the meaning of one lot comes from the product's configured lot size.

Before connecting venue execution, the integration contract must carry
product identity, tick size, lot size, and applicable order constraints.

Derivatives additionally require explicit contract sizing, exposure,
margin, and position semantics. They must not inherit spot assumptions.

## Next milestones

1. Product identity and metadata contracts.
2. Recorded replay inputs with explicit feed health.
3. Causal rolling features and additional strategy baselines.
4. Position and working-order reconciliation.
5. riskrt and Pauli adapters against their verified interfaces.
6. End-to-end simulation and shadow operation.
7. Regime selection and out-of-sample evaluation.
8. Spectral features and learned coordination, measured against baselines.

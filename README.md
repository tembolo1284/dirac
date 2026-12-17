# Dirac

A Rust and Python crypto relative-value engine for basis analysis,
carry estimation, and reproducible multi-leg proposals.

The initial focus is fixed-income-style relative value between an
underlying crypto asset and its derivatives.

## Offline milestone

The current source supports:

- Deterministic market replay.
- Spot versus linear dated-futures basis.
- Matched underlying exposure in integer lots.
- Quote freshness, synchronization, and timestamp-skew checks.
- Fee, financing, and capital-cost estimates.
- Identified proposals with validity windows.
- Reproducible cost assumptions bound to proposals.
- Bounded in-memory duplicate protection for review.
- Independent Python calculations.
- Shared Rust/Python fixtures.

These components operate offline. External risk and execution adapters
are not implemented.

## Requirements

- Rustup with the toolchain in `rust-toolchain.toml`.
- Python 3.11 or later.
- Bash for the combined check script.

Rust is pinned to 1.85.0 for this milestone.

The runtime crates have no third-party dependencies.
The Python research calculations use the standard library.

## Verify everything

From the repository root:

```bash
cargo fmt --all
bash scripts/check.sh
```

If Cargo reports that the lockfile needs updating after workspace
changes, run:

```bash
cargo generate-lockfile
```

Then rerun the checks and commit `Cargo.lock`.

The check script verifies formatting without modifying source.

## Examples

Original momentum replay:

```bash
cargo run -p dirac-replay -- fixtures/quotes.csv
```

Synthetic basis analysis:

```bash
cargo run -p dirac-rv --example cash_and_carry
```

Financing and capital costs:

```bash
cargo run -p dirac-rv --example financing
```

Identified offline review:

```bash
cargo run -p dirac-intent --example review_queue
```

Proposal with bound financing assumptions:

```bash
cargo run -p dirac-intent --example costed_basis
```

## Cross-language verification

```bash
python3 scripts/verify_basis.py
python3 scripts/verify_carry.py
```

These verify fourteen basis outcomes and six carry-cost cases.

## Workspace

- `dirac-core`: common quote and intention types.
- `dirac-strategy`: original momentum regression baseline.
- `dirac-rv`: basis analysis, carry costs, and event replay.
- `dirac-intent`: proposal identity, provenance, and offline review.
- `dirac-replay`: original single-instrument replay CLI.
- `python`: independent research calculations.
- `fixtures`: shared deterministic inputs and expected results.
- `scripts`: verification and source-packaging tools.

## Intended integrations

- Maxwell: validated market observations and replay.
- ferrumquant: quantitative models and valuation.
- riskrt: independent portfolio and order risk approval.
- Pauli: destination submission and execution reconciliation.
- Planck: controlled matching and integration tests.
- ferrumdesk: operational and accounting views.
- ferrumlog: durable audit records.
- Faraday: deployment and failure-test orchestration.

Adapters must follow the current interfaces of those projects.

## Economic interpretation

Examples use synthetic products, prices, fees, and financing assumptions.

A basis candidate is an economic estimate, not an executable guarantee.

Capital opportunity costs are economic hurdles rather than venue cash
payments. Net value after these costs is an estimated economic surplus.

No profitable trading edge has been established.

## Documentation

- [Architecture](docs/architecture.md)
- [Basis replay](docs/basis-replay.md)
- [Carry costs](docs/carry-costs.md)
- [Proposal review](docs/proposals.md)
- [Offline milestone](docs/milestone-1.md)
- [Integration handoff](docs/integration-handoff.md)
- [Roadmap](docs/roadmap.md)

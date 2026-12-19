# Standalone spot integration

The optional `integrations/spot` workspace connects a separately
constructed Dirac standalone spot proposal to Pauli's immutable intent
and riskrt's durable offline reviewer.

## Repository layout

The integration expects sibling checkouts:

```text
rust-workspace/
    dirac/
    pauli/
    riskrt/
```

The normal Dirac workspace does not require these sibling repositories.

## Setup

From the Dirac repository root:

```bash
cargo generate-lockfile \
    --offline \
    --manifest-path integrations/spot/Cargo.toml

cargo fmt \
    --manifest-path integrations/spot/Cargo.toml \
    --all

bash scripts/check_spot.sh
```

Commit `integrations/spot/Cargo.lock`.

If offline dependency resolution fails, inspect the missing dependency
or toolchain error before changing versions.

## Run the demonstration

```bash
cargo run \
    --offline \
    --locked \
    --manifest-path integrations/spot/Cargo.toml \
    --example durable_spot
```

The example uses synthetic account and market inputs.

Expected behavior:

1. Create a standalone BTC/USD proposal.
2. Verify Dirac and Pauli identity and unit compatibility.
3. Construct an immutable post-only GTC limit intent.
4. Independently assess risk and journal a reservation.
5. Restart and recover the reservation.
6. Prepare the order locally and durably consume approval.
7. Restart and recover the consumed state.
8. Reject repeated consumption.

The example prepares USD 9.00 of limit-price notional using synthetic
USD 10.00 available cash.

The journal is created in a uniquely allocated temporary directory.
The example removes that directory when it exits normally.

## Scope

Supported product families:

- BTC/USD spot.
- ETH/USD spot.
- SOL/USD spot.

The initial worked fixture and integration scenarios use BTC/USD.

Only post-only GTC limit instructions are constructed.

The fixture is an integration test, not a trading signal or a current
venue product specification.

No environment files or API keys are read.
No order is submitted to Coinbase.
No live execution authority is established.

## Exact units

The bridge compares the economic size of each lot and price tick using
integer cross multiplication.

Matching raw integer counts alone is insufficient.

For example, ten thousand lots of 0.00000001 BTC must not be confused
with ten thousand lots of 0.00000010 BTC.

Pauli also validates its minimum quantity and canonical spot identity.
riskrt independently checks the normalized order against policy units.

## Time conversion

Dirac proposal times use nanoseconds.
The current riskrt review context uses Unix seconds.

The bridge:

- Validates age and expiry in nanoseconds.
- Rounds review time upward to whole seconds.
- Rounds the exclusive proposal deadline downward to whole seconds.
- Rejects windows without a remaining conservative representation.
- Rejects snapshot observations that exceed the original nanosecond time.

This can reject otherwise valid fractional-second windows.

All supplied clocks must refer to the same Unix-time domain. A caller
must not pass a process-relative monotonic timestamp as Unix time.

## Risk and execution boundaries

The adapter uses riskrt's existing DurableReviewer.

Risk review independently checks policy, portfolio observations,
available resources, and order economics.

The bridge does not collect or authenticate those observations.

The post-only flag is an order instruction. It does not establish
that the selected price is currently passive or that an order will fill.

The durable reviewer returns an offline prepared object after consumption.
Venue admission, submission, uncertainty, and reconciliation remain
separate execution responsibilities.

Consumed approvals must not be recreated or automatically retried as
new approvals after an execution uncertainty.

## Basis trades

This integration has no basis-proposal conversion.

A spot leg belonging to a basis trade must not be relabeled standalone
to route it through this adapter.

Full basis execution requires futures exposure, margin, collateral,
multi-leg reservations, and temporary unhedged-exposure modeling.

## Checks

Existing bridge tests cover:

- Exact identity and unit mapping.
- Unsupported futures classification.
- Positive quantities and prices.
- Conservative time conversion.
- Proposal age and expiry.
- Insufficient cash.
- Future-dated evidence.
- Durable recovery and single-use consumption.

Additional rejection tests cover:

- Risk kill switch.
- Wrong portfolio.
- Stale evidence.
- Risk-unit mismatch.
- Changed immutable order fields.
- Unavailable sell inventory.
- Invalid approval lifetime.
- Expired proposals.

Rejection scenarios check that the committed journal sequence does not
advance.

## Milestone

The standalone offline integration milestone requires:

- `bash scripts/check.sh` succeeds.
- `bash scripts/check_spot.sh` succeeds.
- The durable demonstration completes successfully.

This establishes the tested offline path, not live trading readiness.

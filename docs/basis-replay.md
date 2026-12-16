# Basis replay and independent reference

This milestone processes interleaved spot and futures observations.

Rust and Python independently calculate the results and compare against
a shared synthetic fixture.

## Run checks

From the repository root:

```bash
cargo fmt --all

cargo test --workspace --all-targets

cargo clippy --workspace --all-targets -- -D warnings

PYTHONPATH=python/src python3 -m unittest discover \
    -s python/tests \
    -v

python3 scripts/verify_basis.py
```

Use `--all-targets` so the tests inside Rust examples also run.

Expected verification message:

```text
PASS: Rust and Python match all 14 expected basis outcomes.
```

Successful verification writes:

- `artifacts/basis/rust.csv`
- `artifacts/basis/python.csv`

## Run implementations separately

```bash
cargo run --quiet -p dirac-rv --example basis_replay -- \
    fixtures/basis-events.csv

PYTHONPATH=python/src python3 -m dirac_research.basis_replay \
    fixtures/basis-events.csv
```

These commands write result CSV to standard output.

## Synthetic products

The demonstration uses:

- Spot: `SYNTH-BTC-USD-SPOT`
- Future: `SYNTH-BTC-USD-90D`

One spot lot represents 0.001 BTC.
One futures contract represents 0.01 BTC.

One quote atom represents one USD cent.
One price tick represents one USD cent per whole BTC.

The analyzer therefore proposes ten spot lots against one futures
contract.

These definitions are synthetic and are not venue specifications.

## Event format

The exact header is:

```csv
event_ns,instrument_id,sequence,timestamp_ns,bid_ticks,ask_ticks,bid_lots,ask_lots,synchronized
```

Fields:

- `event_ns`: time at which the engine evaluates this event.
- `instrument_id`: one of the configured pair's product identifiers.
- `sequence`: increasing sequence within that instrument's stream.
- `timestamp_ns`: normalized quote observation time.
- `bid_ticks`, `ask_ticks`: integer prices in product ticks.
- `bid_lots`, `ask_lots`: displayed quantities in product lots.
- `synchronized`: `1` for eligible feed state, `0` for unavailable state.

The parser supports plain unquoted fields.

All times use nanoseconds in the same clock domain.

Evaluation time may stay equal across events but cannot decrease.
Quote sequence must strictly increase within each instrument.
Quote timestamps cannot decrease within each instrument.

## Replay state

The engine retains one latest observation for each leg.

It waits until both instruments have observations, then analyzes the
latest pair after every accepted event.

An unsynchronized observation replaces the previously cached observation.
The engine cannot keep using the old healthy book after learning that
the feed is unavailable.

Structural input failures leave replay state unchanged:

- Unknown instrument.
- Backward evaluation time.
- Duplicate or backward instrument sequence.
- Backward instrument quote timestamp.

These failures stop the CSV replay.

Market-health and economic validation failures produce rejection rows:

- Unsynchronized book.
- Stale or future-dated quote.
- Excessive cross-leg timestamp skew.
- Expired or near-expiry future.
- Insufficient displayed quantity.
- Incompatible sizing or arithmetic failure.

An accepted event remains cached even when analysis rejects the pair.

## Result meanings

### Waiting

Only one leg has arrived.

### Candidate

The matched spread meets the configured estimated net-profit threshold.

A candidate is an analysis result. Repeated candidate rows do not
represent repeated trades.

### BelowThreshold

The pair is valid but its estimated edge is insufficient.

The row includes gross spread, costs, and estimated net value.

### Rejected

The pair cannot currently be evaluated as an eligible opportunity.
The status includes the rejection reason.

## Fixture scenarios

The fourteen events exercise:

1. Waiting for the second leg.
2. Positive basis after estimated costs.
3. Zero net carry after costs.
4. A wider positive basis.
5. Loss of feed synchronization.
6. Recovery with a newer synchronized observation.
7. Stale spot data after time advances.
8. A fresh spot observation restoring eligibility.
9. Negative gross basis.
10. Positive basis returning.
11. Insufficient spot ask quantity.
12. Displayed liquidity recovery.
13. Excessive timestamp skew despite individually fresh quotes.
14. A refreshed spot quote restoring timestamp alignment.

## Cost assumptions

Each analysis uses the same demonstration cost estimate:

- Spot entry fee: 100 quote atoms.
- Futures entry fee: 100 quote atoms.
- Financing: 500 quote atoms.
- Collateral opportunity cost: 100 quote atoms.
- Exit and settlement reserve: 200 quote atoms.

Total: 1,000 quote atoms, or USD 10.

These are fixed scenario inputs, not a venue fee schedule or a financing
forecast. Real research must recalculate costs for trade size, remaining
tenor, account terms, and product conventions.

## Scope

This replay evaluates a configured pair using best-price observations.

It does not simulate orders, fills, margin calls, settlement, or realized
P&L. It does not connect to Coinbase, riskrt, or Pauli.

Feed adapters must handle sequence gaps, session changes, reconnects,
clock normalization, and synchronization before publishing eligible
observations.

The current synthetic input requires positive two-sided quantities.
A future live market-state contract must also represent empty books and
explicit feed invalidation without requiring a normal quote.

Next work should establish product metadata and proposal contracts
against the actual Pauli and riskrt interfaces.

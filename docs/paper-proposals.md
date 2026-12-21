# Deterministic paper proposals

## Integration deliverable

This workspace advances Dirac's part of the shared paper milestone:

- Consume pinned recorded input.
- Produce deterministic spot proposals.
- Preserve model, configuration, input, and execution-scope provenance.
- Distinguish paper replay from live admission.

It does not implement the complete paper lifecycle.

## Setup

From the Dirac repository root:

```bash
cargo generate-lockfile \
    --offline \
    --manifest-path integrations/paper/Cargo.toml

cargo fmt \
    --manifest-path integrations/paper/Cargo.toml \
    --all

bash scripts/check_paper_proposals.sh
```

Commit `integrations/paper/Cargo.lock`.

The optional workspace depends on existing Dirac domain types and sha2.
It does not depend on a Pauli or riskrt checkout.

The normal Dirac and spot-integration checks remain separate.

## Scenario

The fixture contains seven synthetic BTC/USD book observations.

The controlled generator proposes a fixed-size buy when:

- The recorded feed state is replaying.
- Source-to-receive delay is within configuration.
- The spread is within configuration.
- The calculated limit price is positive.

The limit is the recorded bid minus a configured tick offset.

This rule exists to exercise the paper integration. It is not an alpha
model or a recommendation policy established by research.

Expected proposed source sequences: 2 and 7.

Other observations are suppressed for recovery, staleness, disconnect,
wide spread, or excessive receive delay.

## Exact economics

The synthetic instrument defines:

- 100,000,000 underlying atoms per BTC.
- One underlying atom per lot.
- 100 quote atoms per USD.
- One quote atom per price tick per BTC.

A proposal of 10,000 lots at 9,000,000 price ticks represents:

- 0.0001 BTC.
- A USD 90,000 limit price per BTC.
- USD 9.00 limit notional before fees.

The generator does not assess account affordability or risk.

## Explicit scope

Every proposal has fixed semantics in this model version:

- Environment: paper.
- Execution venue: Planck.
- Purpose: controlled scenario.
- Side: buy.
- Instruction: post-only GTC.
- Input mode: recorded replay.

There is no live environment option or Coinbase transport.

These declarations must still be enforced by the future execution
adapter. The proposal is not a risk approval.

## Provenance and identity

A proposal retains:

- Run and account scope.
- Model version.
- Strategy configuration.
- Instrument metadata and specification version.
- Dataset identity and SHA-256.
- Source venue label.
- Stream identifier and generation.
- Input sequence.
- Source timestamp and recorded receive timestamp.
- Quote prices, sizes, and feed state.
- Proposal creation and expiry.

The proposal identifier hashes a versioned canonical encoding of these
inputs and the resulting order constraints.

The same inputs produce the same identifier.

Changing run scope intentionally changes identity. The orchestrator must
persist and reuse a run ID across retries and recovery.

Different IDs do not prove different economic opportunities. Portfolio
and order admission remain responsible for preventing duplicate exposure.

Checksums and deterministic identifiers establish internal reproducibility.
They do not authenticate the producer or prove that declared source
metadata is genuine.

## Time and replay

Both timestamps use Unix nanoseconds in a common normalized clock domain.

The recorded receive timestamp acts as virtual proposal creation time.
No current wall clock is used during generation.

Receive time cannot precede source time.

Sequences strictly increase within the declared stream generation.
Source and receive timestamps cannot move backward.

A generation change requires a new dataset descriptor and replay instance.

Historical proposal validity is meaningful within the paper virtual-time
scenario. It must never satisfy a current live freshness check.

## Data format boundary

This is a bounded fixture format for recorded two-sided quotes.

It is not the historical candle format and is not yet Maxwell's
production normalized contract.

It requires positive prices and quantities even on unavailable rows.
A future feed adapter must represent invalidation and empty books using
the actual source contract.

No order book is reconstructed from candles.

## Validation

The checks cover:

- Complete proposal reproducibility.
- Dataset checksum binding.
- Run, account, generation, and specification identity.
- Feed-state suppression.
- Receive-delay and spread filters.
- Input ordering.
- Invalid timestamps and configuration.
- Byte-identical diagnostic output across two runs.

The CSV emitted by the example is diagnostic evidence.
It is not a versioned cross-service execution message.

## Shared milestone dependencies

The first shared paper scenario can select source sequence 2.

Sequence 7 provides another distinct candidate after the first lifecycle
has completed. It does not itself establish permission for another order.

Pauli and Faraday must supply the actual Planck execution scenario.

riskrt's portfolio owner must apply partial fills and fees exactly once,
retain appropriate coverage, reconcile cancellation, and recover state.

The shared acceptance test still needs:

1. Proposal and immutable paper intent.
2. Independent risk approval.
3. Partial fill.
4. Cancellation of the remainder.
5. Portfolio and reservation reconciliation.
6. Duplicate evidence with no accounting change.
7. Restart recovery.
8. Correct admission for the next approved paper order.

Before adding those adapters, inspect their current source and coordinate
environment, account, operation, and instrument identity.

## Research track

Funding and relative-value research continues separately.

Successful execution tests do not establish strategy profitability.
Successful historical research does not establish execution readiness.

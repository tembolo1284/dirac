# Dirac roadmap

Source delivery and successful verification are separate milestones.
Run the local checks before treating any delivered source as validated.

## 1. Deterministic baseline

Source delivered:

- Validated single-instrument quotes.
- Momentum baseline.
- Rust CSV replay.
- Python reference.
- Shared input and expected decisions.

Verification:

- Rust tests and linting.
- Python tests.
- Matching Rust and Python decisions.

## 2. Dated-futures basis analysis

Source delivered:

- Explicit instrument units.
- Compatible spot and linear dated-futures products.
- Exact underlying hedge matching.
- Market identity, age, synchronization, and skew checks.
- Best-price displayed quantity checks.
- Conservative accounting-unit rounding.
- Explicit estimated carry costs.
- Two-leg candidates.

Verification:

- Basis behavioral tests.
- Worked example arithmetic.

## 3. Independent basis reference and replay

Source delivered:

- Exact Python basis reference.
- Interleaved spot and futures event replay.
- Shared fourteen-event fixture.
- Expected economic and rejection outcomes.
- Cross-language verification script.

Verification:

- Rust tests including example targets.
- Python reference tests.
- All fourteen expected outcomes match both implementations.

## 4. Identified proposals and offline review

Source delivered by the current batch:

- Proposal and strategy identifiers.
- Explicit account routing scope.
- Creation and validity windows.
- Recorded instrument, market, configuration, and cost inputs.
- Candidate integrity checks.
- Revalidation before local review.
- Bounded in-memory duplicate protection.
- Exclusive local review reservation.
- Retained closed identifiers.
- Offline demonstration and behavioral tests.

Verification:

- Proposal integrity and tamper tests.
- Account, expiry, age, and stale-market checks.
- Duplicate and conflicting-identifier checks.
- Registry capacity and transition checks.

This milestone does not issue risk approvals or submit orders.

## 5. Product and integration contract inspection

Next integration work:

- Inspect current Pauli and riskrt source interfaces.
- Verify product metadata and account-routing types.
- Define a versioned proposal exchange format.
- Map instrument identifiers and accounting units explicitly.
- Establish durable proposal identity and audit requirements.
- Define approval scope, expiry, and revocation behavior.
- Define position and working-order inputs.

Do not infer external APIs from crate names or earlier examples.

## 6. Portfolio-aware execution planning

- Reconcile actual positions and working orders.
- Convert desired spreads into incremental order proposals.
- Prevent economic duplicates across different proposal identifiers.
- Refresh executable prices and cost assumptions.
- Model collateral and margin requirements.
- Limit temporary unhedged exposure.
- Require authentic independent risk approval.

## 7. Durable execution simulation

- Persistent intent and submission journal.
- Restart recovery.
- Coordinated multi-leg execution state.
- Partial-fill and reject handling.
- Cancellation and hedge completion.
- Reconciliation with destination order state.
- Accounting and P&L attribution.
- Failure scenarios orchestrated by Faraday.

## 8. Recorded-market shadow analysis

- Observe compatible products without submitting orders.
- Record executable-side basis and quantities.
- Apply account-specific cost estimates.
- Track subsequent basis behavior.
- Estimate realized spread outcomes and required capital.
- Evaluate multiple market and funding conditions.

## 9. Additional relative-value strategies

Research order:

1. Dated futures calendar spreads.
2. Spot-perpetual funding carry.
3. Perpetual versus dated-futures carry.
4. Cross-asset carry with explicit hedge assumptions.
5. Options-forward parity.
6. Volatility surface relative value.

Perpetual contracts require explicit funding cash-flow models.
Options require settlement-aware valuation and Greek exposure models.

## 10. Adaptive allocation

After establishing economic and execution baselines:

- Funding persistence estimation.
- Liquidity and funding regime detection.
- Capital allocation across eligible spreads.
- Comparison with transparent fixed rules.
- Spectral features and learned models evaluated out of sample.

Evaluate improvements after execution costs, financing, margin,
collateral requirements, and operational failures.

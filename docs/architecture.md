# Dirac architecture

Dirac analyzes relative value and proposes economically related legs.

The initial strategy direction is spot-derivative basis, funding carry,
calendar spreads, and eventually options relative value.

## Current components

### dirac-core

Shared quote and position-intention types.

Quotes use integer prices and quantities. This crate does not define
venue product specifications.

### dirac-strategy

The original momentum baseline.

It remains useful for deterministic replay and regression checks.

### dirac-rv

Relative-value product metadata, market observations, basis analysis,
and multi-leg proposals.

The initial analyzer supports long spot and short compatible linear
dated futures.

### dirac-replay

Single-instrument CSV replay for the original baseline.

It does not yet replay the relative-value analyzer.

### Python research package

An independent reference for the original momentum baseline.

A separate basis reference and historical study tools will follow.

## Unit model

Every product specifies:

- Underlying asset.
- Quote currency.
- Base atoms per whole underlying unit.
- Quote atoms per whole quote-currency unit.
- Underlying atoms per tradable lot or contract.
- Price tick size in quote atoms per whole underlying unit.
- Product kind and, where applicable, expiry.

Both legs must share asset and accounting-unit definitions.

Example:

- One whole BTC is 100,000,000 base atoms.
- One whole USD is 100 quote atoms.
- A spot lot of 100,000 base atoms is 0.001 BTC.
- A futures contract of 1,000,000 base atoms is 0.01 BTC.
- Ten spot lots hedge one futures contract.

Instrument metadata in the example is synthetic.

## Basis analysis

The analyzer:

1. Validates product compatibility and configuration.
2. Checks time remaining to expiry.
3. Checks instrument identity and synchronized market state.
4. Checks quote age and timestamp skew.
5. Matches underlying exposure exactly in integer lots.
6. Checks displayed best-price quantities.
7. Values spot purchases at the ask.
8. Values futures sales at the bid.
9. Deducts supplied whole-trade estimated costs.
10. Returns metrics and, if the threshold is met, a two-leg proposal.

A negative or insufficient estimated edge is a normal analysis result.
Invalid inputs and failed operational checks return explicit errors.

## Economic interpretation

The gross terminal spread estimate is the futures sale notional minus
the spot purchase cost, for matched underlying exposure.

This assumes compatible terminal exposure. Actual settlement-index
differences, spot disposal costs, contract conventions, and other
residual risks require further modeling.

Futures sale notional is not upfront cash proceeds.

Costs currently enter as explicit nonnegative quote-currency amounts:

- Spot entry fee.
- Futures entry fee.
- Financing over the holding period.
- Collateral opportunity cost.
- Exit and settlement reserve.

The caller must estimate these amounts for the proposed quantity and
holding period. The analyzer does not infer them or verify their realism.

Gross annualized basis is an indicative display measure using a
365-day year. It is not return on margin or total committed capital.

Integer arithmetic controls the candidate decision. Floating point
is used only to display annualized basis.

## Market time and health

Quote timestamps must use a common normalized clock domain.

A future adapter must establish:

- Feed synchronization.
- Sequence continuity.
- Recovery completion.
- Timestamp normalization.
- Instrument metadata correctness.

The analyzer checks the supplied synchronized flag and quote timestamps.
It cannot independently prove feed health from one observation.

Two fresh quotes are not necessarily simultaneous or executable.

## Proposal lifecycle

The intended lifecycle is:

1. Dirac produces a spread candidate.
2. An execution planner reconciles holdings and working orders.
3. riskrt evaluates the proposed trade and temporary leg exposure.
4. Pauli submits approved orders.
5. Execution updates reconcile fills and residual exposure.
6. Accounting attributes realized results.

These connections are not implemented by this batch.

Repeated evaluations can produce the same candidate. A future planner
must prevent duplicate execution and assign durable proposal identities.

Displayed depth and limit prices do not guarantee fills. Execution must
handle partial fills, rejects, cancellation, and hedge completion.

## Initial boundaries

Supported:

- Long spot and short linear dated futures.
- Same underlying and quote currency.
- Exact underlying lot matching.
- Best-price displayed liquidity checks.
- Caller-supplied cost estimates.

Future work:

- Inventory and working-order awareness.
- Product-specific settlement conventions.
- Margin and collateral schedules.
- Funding payments.
- Perpetual contracts.
- Inverse contracts.
- Options.
- Multi-level execution estimates.
- Durable proposal identities and execution state.

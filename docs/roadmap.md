# Dirac roadmap

## Milestone 1: Offline research-to-proposal pipeline

Source delivered:

- Integer quote validation.
- Deterministic replay.
- Spot versus linear dated-futures basis.
- Exact underlying hedge matching.
- Market health and freshness checks.
- Explicit fee and carry calculations.
- Independent Python references.
- Shared basis and carry fixtures.
- Identified proposals and validity windows.
- Bound financing assumptions and reproducible economics.
- Bounded in-memory review registry.
- Combined local verification.
- GitHub CI workflow.

Completion requires:

- Passing `bash scripts/check.sh`.
- Review of the worked economic examples.
- A successful CI run after pushing the source.

## Milestone 2: Verified product and risk integration

Prerequisite: inspect current Dirac, Pauli, and riskrt source.

Objectives:

- Map actual product and account metadata.
- Preserve all accounting scales and contract conventions.
- Define a versioned full-proposal exchange format.
- Preserve cost assumptions through review and audit.
- Use actual riskrt request and approval types.
- Reconcile positions and working orders.
- Suppress economically duplicate proposals.
- Run offline adapter and shadow-analysis scenarios.

## Milestone 3: Durable execution simulation

- Persistent proposal and submission identity.
- Review and execution restart recovery.
- Authentic approval validation.
- Multi-leg execution state.
- Partial-fill and reject handling.
- Cancellation and hedge completion.
- Margin and collateral stress.
- Accounting reconciliation.
- Faraday failure scenarios.

## Milestone 4: Recorded-market research

- Real compatible spot and futures observations.
- Account-specific fees and financing assumptions.
- Realistic execution and settlement models.
- Capital and margin requirements.
- Walk-forward evaluation.
- P&L attribution separating basis, funding, fees, and hedge residuals.

## Milestone 5: Additional relative-value strategies

Research candidates:

1. Dated futures calendar spreads.
2. Spot-perpetual funding carry.
3. Perpetual versus dated-futures carry.
4. Cross-asset carry with explicit hedge assumptions.
5. Options-forward parity.
6. Volatility surface relative value.

Add strategies only after their product economics and execution
requirements are represented explicitly.

## Milestone 6: Adaptive allocation

- Funding persistence estimation.
- Liquidity and funding regime detection.
- Capital allocation across eligible opportunities.
- Transparent baseline comparisons.
- Out-of-sample evaluation of spectral and learned features.

Complexity must improve results after costs, capital requirements, and
operational constraints.

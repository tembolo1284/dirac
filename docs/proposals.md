# Identified proposals and offline review

The `dirac-intent` crate wraps a basis candidate in an identified proposal
and manages a bounded local review lifecycle.

## Run

```bash
cargo run -p dirac-intent --example review_queue
```

The example:

1. Builds a synthetic basis proposal.
2. Recomputes its economics.
3. Registers the proposal.
4. Recognizes an identical registration as a duplicate.
5. Reserves it for local review.
6. Revalidates before review begins.
7. Closes the review entry.

No network requests, risk approvals, or order submissions occur.

## Proposal contents

Each proposal contains:

- Producer-assigned proposal identifier.
- Strategy identifier.
- Account routing scope.
- Creation and expiry times.
- Both instrument specifications.
- Both original market observations.
- Analysis configuration.
- Estimated costs.
- The resulting matched-leg candidate.

The snapshot allows the original analysis to be reproduced.

## Identity

The producer must reuse the same proposal ID when retrying the same work.

Registering identical content under an existing ID is idempotent.

Registering different content under an existing ID is an error.

A different ID is treated as different work. The registry does not detect
economic duplicates that have different identifiers.

A later planner must also reconcile positions and working orders so
repeated candidate observations do not create repeated exposure.

## Integrity validation

The candidate is recomputed from its recorded inputs and compared with
the supplied candidate.

This detects inconsistencies between a candidate and its snapshot.

It is not cryptographic authentication. A caller that replaces both the
inputs and candidate consistently can create another internally valid
proposal. Producer authentication and durable audit records require
additional integration.

## Time validation

The proposal creation time must equal the snapshot evaluation time.

The proposal validity window must end after creation and no later than
the future's expiry.

At review time:

- Account routing scope must match.
- Creation cannot be in the future.
- Review time must be strictly before the validity deadline.
- Proposal age must not exceed the review policy.
- The original observations must still satisfy freshness checks.
- The future must still satisfy expiry and remaining-tenor checks.

The same recorded quotes are checked at the later review time.
This does not retrieve refreshed market data.

Costs remain the recorded estimates. Later execution planning must
refresh relevant prices, financing, fees, margin, and other assumptions.

All timestamps must share a normalized clock domain.

## Review states

- Registered: proposal is retained but unclaimed.
- Reserved: a local worker has claimed review work.
- InReview: local review processing has begun.
- Closed: work is no longer eligible for reservation.

Allowed operations:

- Registered to Reserved: validate and reserve.
- Reserved to Registered: release before processing.
- Reserved to InReview: revalidate and begin review.
- Any state to Closed: stop processing.
- Closed to Closed: idempotent close.

There is no approval state in this registry.

A failed reservation or review validation leaves state unchanged.

## Capacity and persistence

Capacity bounds the number of retained proposals.

Closed entries remain present as identifier tombstones and continue
counting against capacity.

When full, the registry rejects new IDs. It does not silently discard
duplicate history.

This implementation is in memory and designed for a single owner.
It does not persist across process restarts or coordinate multiple
processes.

Durable review delivery, crash recovery, worker ownership, and execution
idempotency remain future work.

## Integration boundary

This crate prepares economic proposals for independent review.

Before a trade can be submitted, later components must establish:

- Actual account and venue product mappings.
- Existing positions and working orders.
- Fresh executable prices.
- Margin and collateral sufficiency.
- Portfolio and temporary unhedged-leg limits.
- Authentic, current risk approval.
- Durable submission identity and reconciliation.

The account scope here is a routing label, not an authorization token.

The actual riskrt and Pauli interfaces must be inspected before
implementing adapters.

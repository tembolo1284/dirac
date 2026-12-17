# Milestone 1: Offline basis research-to-proposal pipeline

## Goal

Reproduce market analysis, carry costs, and an identified matched-leg
proposal without connecting to a trading venue.

## Acceptance command

```bash
cargo fmt --all
bash scripts/check.sh
```

Completion requires successful local execution of every check.

A successful GitHub CI run provides a separate clean-runner check after
the source is pushed.

## Acceptance evidence

- Rust tests pass across workspace targets.
- Clippy passes with warnings denied.
- Python reference tests pass.
- Both languages match fourteen expected basis outcomes.
- Both languages match six expected carry cases.
- The bound-cost proposal example reproduces its economics.

The new example should report:

- Ten spot lots.
- One futures contract.
- Gross spread: 2,000 quote atoms.
- Borrowed interest: 987 quote atoms.
- Spot capital hurdle: 198 quote atoms.
- Total estimated cost: 1,610 quote atoms.
- Estimated economic surplus: 390 quote atoms.

In this scenario, one quote atom is one USD cent.

## Bound cost provenance

`CostedBasisInputs` contains the instruments, observations, and analysis
configuration.

The costed proposal builder derives:

- Matched underlying quantity.
- Spot purchase notional.
- Futures sale notional.
- Holding period to futures expiry.

The caller supplies:

- Financed spot principal.
- Separately allocated collateral.
- Entry fee rates.
- Financing and capital-hurdle rates.
- Exit and settlement reserve.

The resulting wrapper retains the assumptions, cost estimate, and
identified basis proposal.

Integrity validation recomputes both costs and the resulting candidate.

## Revalidation semantics

Review revalidation checks the original economic record and proposal
eligibility at the supplied review time.

Recorded rates and costs remain the original assumptions. Revalidation
does not obtain current financing quotes or market data.

When conditions or assumptions change, construct a new proposal and
retain the prior record.

## Registry boundary

The existing review registry stores `BasisProposal`, not the full costed
wrapper.

The application must retain the full wrapper and validate it before
routing the inner proposal into review.

The example demonstrates this application-level requirement.

A future exchange format and durable store must preserve the full
cost provenance.

## What completion means

The offline plumbing and example calculations have passed the defined
verification checks.

It does not establish:

- Historical profitability.
- Realistic fill performance.
- Destination product eligibility.
- Borrowing availability.
- Sufficient margin or collateral.
- Durable crash recovery.
- Authentic risk approval.
- Live execution readiness.

## Next milestone

Connect real product metadata and account observations through verified
Pauli and riskrt interfaces, beginning with offline adapters and shadow
analysis.

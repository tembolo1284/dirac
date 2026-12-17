# Financing, fees, and capital costs

The carry model replaces manually estimated cost amounts with explicit
rate and capital assumptions.

It is a reusable calculation. Existing basis fixtures retain their
original fixed cost inputs.

## Run

```bash
cargo run -p dirac-rv --example financing

python3 scripts/verify_carry.py
```

## Accounting units

All amounts use the same quote-currency atom as the basis analysis.

For example, if one quote atom is one USD cent:

- 100,000 quote atoms means USD 1,000.
- 1,000 quote atoms means USD 10.

Rates use integer basis points:

- 10 bps is 0.10%.
- 400 bps is 4%.
- 500 bps is 5%.

Fee rates apply once to entry notional.
Annual rates accrue over the specified holding period.

## Cost components

### Spot entry fee

Spot purchase notional multiplied by the spot fee rate.

### Futures entry fee

Futures entry notional multiplied by the futures fee rate.

Futures notional is a fee calculation base, not upfront sale proceeds.

### Borrowed spot interest

The financed portion of the spot purchase multiplied by the annual
financing rate and holding-period fraction.

### Spot cash opportunity cost

The unfinanced portion of the spot purchase multiplied by the annual
own-capital hurdle and holding-period fraction.

This is an economic hurdle rather than an exchange cash payment.

Using your own cash does not make capital economically free.

### Collateral opportunity cost

Separately allocated collateral multiplied by its annual hurdle and
holding-period fraction.

The supplied collateral amount must represent capital allocated in
addition to the spot purchase capital. Do not count the same capital
twice if an actual margin arrangement recognizes the spot asset.

This model does not calculate margin requirements or collateral offsets.

### Exit and settlement reserve

An explicit nonnegative amount for exit and settlement costs.

It should reflect the strategy's intended exit mechanics. Do not charge
unnecessary trades, and do not omit costs required by the selected
settlement convention.

## Formula

Annual charges use simple accrual:

```text
charge =
    principal
    * annual_rate_bps
    * holding_period_ns
    / (10,000 * nanoseconds_in_365_days)
```

Each component rounds upward to the next quote atom.

This rounding is an economic screening convention. It does not reproduce
every venue's invoice or funding-rounding rules.

The Rust implementation uses checked integer arithmetic.
The Python reference uses exact rational arithmetic and explicit bounds.

## Compatibility with CarryCosts

The existing `CarryCosts.financing` bucket receives:

- Borrowed spot interest.
- Spot cash opportunity cost.

`CostEstimate` separately exposes both amounts.

The existing collateral opportunity-cost field remains separate.

Because capital hurdles are included, net value after these costs is an
economic surplus estimate. It should not be labeled realized cash P&L.

## Integration pattern

For a prospective trade:

1. Determine matched underlying quantities.
2. Calculate executable-side entry notionals.
3. Determine financed spot principal.
4. Determine separately allocated collateral.
5. Set the holding horizon from the strategy and contract terms.
6. Supply account-specific fee and rate assumptions.
7. Calculate `CostEstimate`.
8. Pass its `carry_costs` into basis analysis.

The caller must ensure that the supplied notionals and holding period
match the candidate being analyzed.

This batch does not automatically bind cost inputs into proposal
snapshots. Until that integration is added, retain and review the
assumptions alongside the proposal.

## Limits

The initial model assumes:

- Nonnegative fees without rebates.
- Fixed simple annual rates.
- Constant financed principal.
- Constant separately allocated collateral.
- No compounding.
- No financing-rate term structure.
- No collateral interest receipts.
- No perpetual funding payments.

It does not forecast financing rates or prove borrowing availability.

Margin increases, variation-margin liquidity, liquidation, settlement
index mismatch, and execution risk require separate treatment.

## Verification

The shared fixture covers:

- Annual financing.
- Partial financing over ninety days.
- Cash-funded spot with an explicit capital hurdle.
- Fractional charges and upward rounding.
- Zero rates.
- Higher financing and collateral assumptions.

Run:

```bash
cargo test --workspace --all-targets

PYTHONPATH=python/src python3 -m unittest discover \
    -s python/tests \
    -v

python3 scripts/verify_carry.py
```

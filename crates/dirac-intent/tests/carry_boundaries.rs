use dirac_rv::RvError;
use dirac_rv::basis::YEAR_NS;
use dirac_rv::carry::{CostInputs, estimate_costs};

fn inputs() -> CostInputs {
    CostInputs {
        spot_entry_notional: 100,
        futures_entry_notional: 100,
        financed_spot_quote_atoms: 0,
        collateral_quote_atoms: 0,
        holding_period_ns: YEAR_NS,
        spot_entry_fee_bps: 0,
        futures_entry_fee_bps: 0,
        annual_financing_bps: 0,
        annual_spot_cash_hurdle_bps: 0,
        annual_collateral_hurdle_bps: 0,
        exit_reserve_quote_atoms: 0,
    }
}

#[test]
fn large_principal_with_zero_rates_has_zero_cost() {
    let estimate = estimate_costs(CostInputs {
        spot_entry_notional: u128::MAX,
        futures_entry_notional: u128::MAX,
        financed_spot_quote_atoms: u128::MAX,
        collateral_quote_atoms: u128::MAX,
        ..inputs()
    })
    .unwrap();

    assert_eq!(estimate.carry_costs.total().unwrap(), 0);
}

#[test]
fn hundred_percent_fee_is_the_notional() {
    let estimate = estimate_costs(CostInputs {
        spot_entry_fee_bps: 10_000,
        futures_entry_fee_bps: 10_000,
        ..inputs()
    })
    .unwrap();

    assert_eq!(estimate.carry_costs.spot_entry_fee, 100);
    assert_eq!(estimate.carry_costs.futures_entry_fee, 100);
}

#[test]
fn exact_fraction_does_not_add_an_extra_atom() {
    let estimate = estimate_costs(CostInputs {
        spot_entry_notional: 10_000,
        spot_entry_fee_bps: 1,
        ..inputs()
    })
    .unwrap();

    assert_eq!(estimate.carry_costs.spot_entry_fee, 1);
}

#[test]
fn unused_borrowing_rate_does_not_charge_cash_funded_spot() {
    let estimate = estimate_costs(CostInputs {
        annual_financing_bps: u64::MAX,
        ..inputs()
    })
    .unwrap();

    assert_eq!(estimate.borrowed_spot_interest, 0);
    assert_eq!(estimate.carry_costs.total().unwrap(), 0);
}

#[test]
fn fee_multiplication_overflow_is_reported() {
    let result = estimate_costs(CostInputs {
        spot_entry_notional: u128::MAX,
        spot_entry_fee_bps: 2,
        ..inputs()
    });

    assert_eq!(result, Err(RvError::ArithmeticOverflow));
}

#[test]
fn longer_holding_period_does_not_reduce_cost() {
    let short = CostInputs {
        financed_spot_quote_atoms: 100,
        annual_financing_bps: 500,
        holding_period_ns: YEAR_NS / 365,
        ..inputs()
    };

    let long = CostInputs {
        holding_period_ns: YEAR_NS,
        ..short
    };

    let short_cost = estimate_costs(short).unwrap().carry_costs.total().unwrap();

    let long_cost = estimate_costs(long).unwrap().carry_costs.total().unwrap();

    assert!(long_cost >= short_cost);
    assert_eq!(long_cost, 5);
}

use dirac_rv::RvError;
use dirac_rv::basis::YEAR_NS;
use dirac_rv::carry::{CostInputs, estimate_costs};

fn inputs() -> CostInputs {
    CostInputs {
        spot_entry_notional: 100_000,
        futures_entry_notional: 102_000,
        financed_spot_quote_atoms: 100_000,
        collateral_quote_atoms: 20_000,
        holding_period_ns: YEAR_NS,
        spot_entry_fee_bps: 10,
        futures_entry_fee_bps: 5,
        annual_financing_bps: 500,
        annual_spot_cash_hurdle_bps: 400,
        annual_collateral_hurdle_bps: 300,
        exit_reserve_quote_atoms: 200,
    }
}

#[test]
fn calculates_annual_financing_and_fees() {
    let estimate = estimate_costs(inputs()).unwrap();

    assert_eq!(estimate.carry_costs.spot_entry_fee, 100);
    assert_eq!(estimate.carry_costs.futures_entry_fee, 51);
    assert_eq!(estimate.borrowed_spot_interest, 5_000);
    assert_eq!(estimate.spot_cash_opportunity_cost, 0);
    assert_eq!(estimate.carry_costs.collateral_opportunity_cost, 600);
    assert_eq!(estimate.carry_costs.total().unwrap(), 5_951);
}

#[test]
fn separates_borrowed_and_own_capital() {
    let estimate = estimate_costs(CostInputs {
        financed_spot_quote_atoms: 80_000,
        collateral_quote_atoms: 10_000,
        holding_period_ns: YEAR_NS / 365 * 90,
        ..inputs()
    })
    .unwrap();

    assert_eq!(estimate.borrowed_spot_interest, 987);
    assert_eq!(estimate.spot_cash_opportunity_cost, 198);
    assert_eq!(estimate.carry_costs.financing, 1_185);
    assert_eq!(estimate.carry_costs.collateral_opportunity_cost, 74);
    assert_eq!(estimate.carry_costs.total().unwrap(), 1_610);
}

#[test]
fn cash_funded_spot_still_has_a_capital_hurdle() {
    let estimate = estimate_costs(CostInputs {
        financed_spot_quote_atoms: 0,
        holding_period_ns: YEAR_NS / 365 * 90,
        ..inputs()
    })
    .unwrap();

    assert_eq!(estimate.borrowed_spot_interest, 0);
    assert_eq!(estimate.spot_cash_opportunity_cost, 987);
    assert_eq!(estimate.carry_costs.total().unwrap(), 1_486);
}

#[test]
fn rounds_each_positive_charge_upward() {
    let estimate = estimate_costs(CostInputs {
        spot_entry_notional: 1,
        futures_entry_notional: 1,
        financed_spot_quote_atoms: 1,
        collateral_quote_atoms: 1,
        holding_period_ns: 1,
        spot_entry_fee_bps: 1,
        futures_entry_fee_bps: 1,
        annual_financing_bps: 1,
        annual_spot_cash_hurdle_bps: 1,
        annual_collateral_hurdle_bps: 1,
        exit_reserve_quote_atoms: 0,
    })
    .unwrap();

    assert_eq!(estimate.carry_costs.total().unwrap(), 4);
}

#[test]
fn zero_rates_produce_no_rate_based_cost() {
    let estimate = estimate_costs(CostInputs {
        spot_entry_fee_bps: 0,
        futures_entry_fee_bps: 0,
        annual_financing_bps: 0,
        annual_spot_cash_hurdle_bps: 0,
        annual_collateral_hurdle_bps: 0,
        exit_reserve_quote_atoms: 7,
        ..inputs()
    })
    .unwrap();

    assert_eq!(estimate.carry_costs.total().unwrap(), 7);
}

#[test]
fn rejects_invalid_inputs() {
    for invalid in [
        CostInputs {
            spot_entry_notional: 0,
            ..inputs()
        },
        CostInputs {
            holding_period_ns: 0,
            ..inputs()
        },
        CostInputs {
            financed_spot_quote_atoms: 100_001,
            ..inputs()
        },
        CostInputs {
            spot_entry_fee_bps: 10_001,
            ..inputs()
        },
    ] {
        assert_eq!(estimate_costs(invalid), Err(RvError::InvalidConfiguration));
    }
}

#[test]
fn reports_intermediate_overflow() {
    let result = estimate_costs(CostInputs {
        spot_entry_notional: u128::MAX,
        financed_spot_quote_atoms: u128::MAX,
        annual_financing_bps: 2,
        ..inputs()
    });

    assert_eq!(result, Err(RvError::ArithmeticOverflow));
}

#[test]
fn reports_total_cost_overflow() {
    let result = estimate_costs(CostInputs {
        exit_reserve_quote_atoms: u128::MAX,
        ..inputs()
    });

    assert_eq!(result, Err(RvError::ArithmeticOverflow));
}

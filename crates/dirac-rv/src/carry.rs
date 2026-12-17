//! Explicit fee, financing, and capital-cost estimates.
//!
//! Rates are supplied assumptions, not market forecasts.
//! Interest uses simple accrual and a fixed 365-day year.

use crate::RvError;
use crate::basis::{CarryCosts, YEAR_NS};

const BPS_PER_UNIT: u128 = 10_000;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct CostInputs {
    pub spot_entry_notional: u128,
    pub futures_entry_notional: u128,
    pub financed_spot_quote_atoms: u128,
    pub collateral_quote_atoms: u128,
    pub holding_period_ns: u64,
    pub spot_entry_fee_bps: u32,
    pub futures_entry_fee_bps: u32,
    pub annual_financing_bps: u64,
    pub annual_spot_cash_hurdle_bps: u64,
    pub annual_collateral_hurdle_bps: u64,
    pub exit_reserve_quote_atoms: u128,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct CostEstimate {
    pub carry_costs: CarryCosts,
    pub borrowed_spot_interest: u128,
    pub spot_cash_opportunity_cost: u128,
}

/// Checked multiplication followed by conservative upward rounding.
fn rounded_charge(
    principal: u128,
    rate: u128,
    time_multiplier: u128,
    denominator: u128,
) -> Result<u128, RvError> {
    let numerator = principal
        .checked_mul(rate)
        .and_then(|value| value.checked_mul(time_multiplier))
        .ok_or(RvError::ArithmeticOverflow)?;

    let whole = numerator / denominator;

    if numerator % denominator == 0 {
        Ok(whole)
    } else {
        whole.checked_add(1).ok_or(RvError::ArithmeticOverflow)
    }
}

fn fee(notional: u128, fee_bps: u32) -> Result<u128, RvError> {
    rounded_charge(notional, u128::from(fee_bps), 1, BPS_PER_UNIT)
}

fn annual_charge(
    principal: u128,
    annual_bps: u64,
    holding_period_ns: u64,
) -> Result<u128, RvError> {
    rounded_charge(
        principal,
        u128::from(annual_bps),
        u128::from(holding_period_ns),
        BPS_PER_UNIT * u128::from(YEAR_NS),
    )
}

pub fn estimate_costs(inputs: CostInputs) -> Result<CostEstimate, RvError> {
    if inputs.spot_entry_notional == 0
        || inputs.futures_entry_notional == 0
        || inputs.holding_period_ns == 0
        || inputs.financed_spot_quote_atoms > inputs.spot_entry_notional
        || inputs.spot_entry_fee_bps > 10_000
        || inputs.futures_entry_fee_bps > 10_000
    {
        return Err(RvError::InvalidConfiguration);
    }

    let spot_cash = inputs.spot_entry_notional - inputs.financed_spot_quote_atoms;

    let borrowed_spot_interest = annual_charge(
        inputs.financed_spot_quote_atoms,
        inputs.annual_financing_bps,
        inputs.holding_period_ns,
    )?;

    let spot_cash_opportunity_cost = annual_charge(
        spot_cash,
        inputs.annual_spot_cash_hurdle_bps,
        inputs.holding_period_ns,
    )?;

    // The existing financing bucket holds total spot carrying cost.
    // The estimate retains its borrowed and own-capital components.
    let spot_carry = borrowed_spot_interest
        .checked_add(spot_cash_opportunity_cost)
        .ok_or(RvError::ArithmeticOverflow)?;

    let carry_costs = CarryCosts {
        spot_entry_fee: fee(inputs.spot_entry_notional, inputs.spot_entry_fee_bps)?,
        futures_entry_fee: fee(inputs.futures_entry_notional, inputs.futures_entry_fee_bps)?,
        financing: spot_carry,
        collateral_opportunity_cost: annual_charge(
            inputs.collateral_quote_atoms,
            inputs.annual_collateral_hurdle_bps,
            inputs.holding_period_ns,
        )?,
        exit_and_settlement_reserve: inputs.exit_reserve_quote_atoms,
    };

    carry_costs.total()?;

    Ok(CostEstimate {
        carry_costs,
        borrowed_spot_interest,
        spot_cash_opportunity_cost,
    })
}

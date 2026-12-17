use std::error::Error;

use dirac_rv::basis::YEAR_NS;
use dirac_rv::carry::{CostInputs, estimate_costs};

fn main() -> Result<(), Box<dyn Error>> {
    // Quote atoms are USD cents.
    // Spot purchase: USD 1,000.
    // Futures entry notional: USD 1,020.
    let base = CostInputs {
        spot_entry_notional: 100_000,
        futures_entry_notional: 102_000,
        financed_spot_quote_atoms: 100_000,
        collateral_quote_atoms: 20_000,
        holding_period_ns: YEAR_NS / 365 * 90,
        spot_entry_fee_bps: 10,
        futures_entry_fee_bps: 5,
        annual_financing_bps: 500,
        annual_spot_cash_hurdle_bps: 400,
        annual_collateral_hurdle_bps: 300,
        exit_reserve_quote_atoms: 200,
    };

    for (name, financed_spot_quote_atoms) in [
        ("borrowed spot", 100_000),
        ("partly borrowed spot", 80_000),
        ("cash-funded spot", 0),
    ] {
        let estimate = estimate_costs(CostInputs {
            financed_spot_quote_atoms,
            ..base
        })?;

        let total = estimate.carry_costs.total()?;
        let gross_spread = 2_000_i128;
        let net = gross_spread - i128::try_from(total)?;

        println!("{name}");
        println!("  borrowed interest: {}", estimate.borrowed_spot_interest);
        println!(
            "  spot capital hurdle: {}",
            estimate.spot_cash_opportunity_cost
        );
        println!("  total cost: {total}");
        println!("  estimated net after capital hurdles: {net}");
    }

    Ok(())
}

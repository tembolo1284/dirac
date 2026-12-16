use std::error::Error;

use dirac_core::Quote;
use dirac_rv::basis::{BasisAnalysis, BasisConfig, CarryCosts, analyze_cash_and_carry};
use dirac_rv::instrument::{InstrumentKind, InstrumentSpec};
use dirac_rv::market::MarketQuote;

fn main() -> Result<(), Box<dyn Error>> {
    const SECOND_NS: u64 = 1_000_000_000;
    const DAY_NS: u64 = 86_400 * SECOND_NS;

    let now_ns = 1_000 * SECOND_NS;

    // Quote atoms are USD cents.
    // Price ticks are one cent per whole BTC.
    // Spot lots are 0.001 BTC; futures contracts are 0.01 BTC.
    let spot = InstrumentSpec {
        id: "SYNTH-BTC-USD-SPOT".into(),
        base_asset: "BTC".into(),
        quote_asset: "USD".into(),
        base_atoms_per_unit: 100_000_000,
        quote_atoms_per_unit: 100,
        base_atoms_per_lot: 100_000,
        price_tick_quote_atoms: 1,
        kind: InstrumentKind::Spot,
    };

    let future = InstrumentSpec {
        id: "SYNTH-BTC-USD-90D".into(),
        base_atoms_per_lot: 1_000_000,
        kind: InstrumentKind::LinearDatedFuture {
            expiry_ns: now_ns + 90 * DAY_NS,
        },
        ..spot.clone()
    };

    let spot_market = MarketQuote {
        instrument_id: spot.id.clone(),
        quote: Quote::new(101, now_ns, 9_999_900, 10_000_000, 100, 100)?,
        synchronized: true,
    };

    let futures_market = MarketQuote {
        instrument_id: future.id.clone(),
        quote: Quote::new(501, now_ns, 10_200_000, 10_200_100, 10, 10)?,
        synchronized: true,
    };

    let config = BasisConfig {
        futures_contracts: 1,
        now_ns,
        max_quote_age_ns: SECOND_NS,
        max_quote_skew_ns: SECOND_NS,
        min_remaining_ns: DAY_NS,
        min_net_profit_quote_atoms: 100,
    };

    // Entire proposed holding-period costs, in USD cents.
    let costs = CarryCosts {
        spot_entry_fee: 100,
        futures_entry_fee: 100,
        financing: 500,
        collateral_opportunity_cost: 100,
        exit_and_settlement_reserve: 200,
    };

    let analysis =
        analyze_cash_and_carry(&spot, &future, &spot_market, &futures_market, config, costs)?;

    match analysis {
        BasisAnalysis::BelowThreshold(metrics) => {
            println!("below threshold");
            println!("{metrics:#?}");
        }
        BasisAnalysis::Candidate(proposal) => {
            println!("candidate spread requiring risk review");
            println!("{:#?}", proposal.legs);

            let metrics = &proposal.metrics;

            println!(
                "spot purchase: {} quote atoms",
                metrics.spot_purchase_quote_atoms
            );
            println!(
                "gross spread: {} quote atoms",
                metrics.gross_spread_quote_atoms
            );
            println!(
                "estimated costs: {} quote atoms",
                metrics.estimated_cost_quote_atoms
            );
            println!(
                "estimated net: {} quote atoms",
                metrics.estimated_net_quote_atoms
            );
            println!(
                "indicative gross annualized basis: {:.2} bps",
                metrics.gross_annualized_basis_bps()
            );
        }
    }

    Ok(())
}

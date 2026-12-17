use dirac_core::Quote;
use dirac_intent::costed::{CostAssumptions, CostedBasisInputs};
use dirac_intent::proposal::ProposalContext;
use dirac_rv::basis::BasisConfig;
use dirac_rv::instrument::{InstrumentKind, InstrumentSpec};
use dirac_rv::market::MarketQuote;

pub const NOW_NS: u64 = 1_000_000_000_000;
pub const ACCOUNT: &str = "offline-basis-account";

pub fn scenario() -> (ProposalContext, CostedBasisInputs, CostAssumptions) {
    const SECOND_NS: u64 = 1_000_000_000;
    const DAY_NS: u64 = 86_400 * SECOND_NS;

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
            expiry_ns: NOW_NS + 90 * DAY_NS,
        },
        ..spot.clone()
    };

    let inputs = CostedBasisInputs {
        spot_market: MarketQuote {
            instrument_id: spot.id.clone(),
            quote: Quote::new(101, NOW_NS, 9_999_900, 10_000_000, 100, 100).unwrap(),
            synchronized: true,
        },
        futures_market: MarketQuote {
            instrument_id: future.id.clone(),
            quote: Quote::new(501, NOW_NS, 10_200_000, 10_200_100, 10, 10).unwrap(),
            synchronized: true,
        },
        spot,
        future,
        config: BasisConfig {
            futures_contracts: 1,
            now_ns: NOW_NS,
            max_quote_age_ns: SECOND_NS,
            max_quote_skew_ns: SECOND_NS / 2,
            min_remaining_ns: DAY_NS,
            min_net_profit_quote_atoms: 100,
        },
    };

    let context = ProposalContext {
        proposal_id: "costed-basis-0001".into(),
        strategy_id: "dated-basis-v1".into(),
        account_scope: ACCOUNT.into(),
        created_at_ns: NOW_NS,
        valid_until_ns: NOW_NS + SECOND_NS / 2,
    };

    let assumptions = CostAssumptions {
        financed_spot_quote_atoms: 80_000,
        collateral_quote_atoms: 10_000,
        spot_entry_fee_bps: 10,
        futures_entry_fee_bps: 5,
        annual_financing_bps: 500,
        annual_spot_cash_hurdle_bps: 400,
        annual_collateral_hurdle_bps: 300,
        exit_reserve_quote_atoms: 200,
    };

    (context, inputs, assumptions)
}

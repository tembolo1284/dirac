use dirac_core::Quote;
use dirac_rv::RvError;
use dirac_rv::basis::{BasisAnalysis, BasisConfig, CarryCosts, Side, analyze_cash_and_carry};
use dirac_rv::instrument::{InstrumentKind, InstrumentSpec};
use dirac_rv::market::MarketQuote;

const SECOND_NS: u64 = 1_000_000_000;
const DAY_NS: u64 = 86_400 * SECOND_NS;
const NOW_NS: u64 = 1_000 * SECOND_NS;

struct Fixture {
    spot: InstrumentSpec,
    future: InstrumentSpec,
    spot_market: MarketQuote,
    futures_market: MarketQuote,
    config: BasisConfig,
    costs: CarryCosts,
}

impl Fixture {
    fn new() -> Self {
        let spot = InstrumentSpec {
            id: "TEST-SPOT".into(),
            base_asset: "BTC".into(),
            quote_asset: "USD".into(),
            base_atoms_per_unit: 100_000_000,
            quote_atoms_per_unit: 100,
            base_atoms_per_lot: 100_000,
            price_tick_quote_atoms: 1,
            kind: InstrumentKind::Spot,
        };

        let future = InstrumentSpec {
            id: "TEST-FUTURE".into(),
            base_atoms_per_lot: 1_000_000,
            kind: InstrumentKind::LinearDatedFuture {
                expiry_ns: NOW_NS + 90 * DAY_NS,
            },
            ..spot.clone()
        };

        Self {
            spot_market: MarketQuote {
                instrument_id: spot.id.clone(),
                quote: Quote::new(1, NOW_NS, 9_999_900, 10_000_000, 100, 100).unwrap(),
                synchronized: true,
            },
            futures_market: MarketQuote {
                instrument_id: future.id.clone(),
                quote: Quote::new(9, NOW_NS, 10_200_000, 10_200_100, 10, 10).unwrap(),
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
            costs: CarryCosts {
                spot_entry_fee: 100,
                futures_entry_fee: 100,
                financing: 500,
                collateral_opportunity_cost: 100,
                exit_and_settlement_reserve: 200,
            },
        }
    }

    fn analyze(&self) -> Result<BasisAnalysis, RvError> {
        analyze_cash_and_carry(
            &self.spot,
            &self.future,
            &self.spot_market,
            &self.futures_market,
            self.config,
            self.costs,
        )
    }
}

#[test]
fn matches_underlying_and_uses_executable_sides() {
    let fixture = Fixture::new();

    let BasisAnalysis::Candidate(proposal) = fixture.analyze().unwrap() else {
        panic!("expected a candidate");
    };

    assert_eq!(proposal.legs[0].side, Side::Buy);
    assert_eq!(proposal.legs[0].lots, 10);
    assert_eq!(proposal.legs[0].limit_price_ticks, 10_000_000);

    assert_eq!(proposal.legs[1].side, Side::Sell);
    assert_eq!(proposal.legs[1].lots, 1);
    assert_eq!(proposal.legs[1].limit_price_ticks, 10_200_000);

    assert_eq!(proposal.metrics.base_atoms, 1_000_000);
    assert_eq!(proposal.metrics.spot_purchase_quote_atoms, 100_000);
    assert_eq!(proposal.metrics.futures_sale_notional_quote_atoms, 102_000);
    assert_eq!(proposal.metrics.gross_spread_quote_atoms, 2_000);
    assert_eq!(proposal.metrics.estimated_cost_quote_atoms, 1_000);
    assert_eq!(proposal.metrics.estimated_net_quote_atoms, 1_000);

    let annualized = proposal.metrics.gross_annualized_basis_bps();
    assert!((annualized - 811.111_111).abs() < 0.000_001);
}

#[test]
fn costs_can_eliminate_the_opportunity() {
    let mut fixture = Fixture::new();
    fixture.costs.financing = 5_000;

    let BasisAnalysis::BelowThreshold(metrics) = fixture.analyze().unwrap() else {
        panic!("expected the candidate to fail its threshold");
    };

    assert_eq!(metrics.estimated_net_quote_atoms, -3_500);
}

#[test]
fn threshold_is_inclusive() {
    let mut fixture = Fixture::new();
    fixture.config.min_net_profit_quote_atoms = 1_000;

    assert!(matches!(fixture.analyze(), Ok(BasisAnalysis::Candidate(_))));

    fixture.config.min_net_profit_quote_atoms = 1_001;

    assert!(matches!(
        fixture.analyze(),
        Ok(BasisAnalysis::BelowThreshold(_))
    ));
}

#[test]
fn rejects_inexact_underlying_hedge() {
    let mut fixture = Fixture::new();
    fixture.spot.base_atoms_per_lot = 300_000;

    assert_eq!(fixture.analyze(), Err(RvError::InexactHedge));
}

#[test]
fn rejects_insufficient_spot_ask_depth() {
    let mut fixture = Fixture::new();

    fixture.spot_market.quote = Quote::new(1, NOW_NS, 9_999_900, 10_000_000, 100, 9).unwrap();

    assert_eq!(fixture.analyze(), Err(RvError::InsufficientLiquidity));
}

#[test]
fn rejects_insufficient_futures_bid_depth() {
    let mut fixture = Fixture::new();
    fixture.config.futures_contracts = 2;

    fixture.futures_market.quote = Quote::new(9, NOW_NS, 10_200_000, 10_200_100, 1, 10).unwrap();

    assert_eq!(fixture.analyze(), Err(RvError::InsufficientLiquidity));
}

#[test]
fn rejects_unhealthy_or_mismatched_books() {
    let mut fixture = Fixture::new();
    fixture.spot_market.synchronized = false;

    assert_eq!(fixture.analyze(), Err(RvError::UnsynchronizedBook));

    fixture.spot_market.synchronized = true;
    fixture.spot_market.instrument_id = "OTHER-SPOT".into();

    assert_eq!(fixture.analyze(), Err(RvError::InstrumentMismatch));
}

#[test]
fn rejects_stale_quotes() {
    let mut fixture = Fixture::new();

    fixture.spot_market.quote =
        Quote::new(1, NOW_NS - 2 * SECOND_NS, 9_999_900, 10_000_000, 100, 100).unwrap();

    assert_eq!(fixture.analyze(), Err(RvError::StaleQuote));
}

#[test]
fn rejects_future_timestamps() {
    let mut fixture = Fixture::new();

    fixture.spot_market.quote = Quote::new(1, NOW_NS + 1, 9_999_900, 10_000_000, 100, 100).unwrap();

    assert_eq!(fixture.analyze(), Err(RvError::FutureTimestamp));
}

#[test]
fn rejects_excessive_cross_leg_quote_skew() {
    let mut fixture = Fixture::new();

    fixture.spot_market.quote =
        Quote::new(1, NOW_NS - SECOND_NS, 9_999_900, 10_000_000, 100, 100).unwrap();

    assert_eq!(fixture.analyze(), Err(RvError::ExcessiveQuoteSkew));
}

#[test]
fn rejects_expired_and_near_expiry_futures() {
    let mut fixture = Fixture::new();

    fixture.future.kind = InstrumentKind::LinearDatedFuture { expiry_ns: NOW_NS };

    assert_eq!(fixture.analyze(), Err(RvError::ExpiredFuture));

    fixture.future.kind = InstrumentKind::LinearDatedFuture {
        expiry_ns: NOW_NS + SECOND_NS,
    };

    assert_eq!(fixture.analyze(), Err(RvError::TooNearExpiry));
}

#[test]
fn rejects_mismatched_assets_and_units() {
    let mut fixture = Fixture::new();
    fixture.future.base_asset = "ETH".into();

    assert_eq!(fixture.analyze(), Err(RvError::IncompatibleProducts));

    fixture.future.base_asset = "BTC".into();
    fixture.future.quote_atoms_per_unit = 1_000_000;

    assert_eq!(fixture.analyze(), Err(RvError::IncompatibleProducts));
}

#[test]
fn rejects_invalid_configuration() {
    let mut fixture = Fixture::new();
    fixture.config.futures_contracts = 0;

    assert_eq!(fixture.analyze(), Err(RvError::InvalidConfiguration));
}

#[test]
fn reports_cost_overflow() {
    let mut fixture = Fixture::new();
    fixture.costs.financing = u128::MAX;

    assert_eq!(fixture.analyze(), Err(RvError::ArithmeticOverflow));
}

#[test]
fn rounds_fractional_quote_atoms_conservatively() {
    let mut fixture = Fixture::new();

    fixture.spot.base_atoms_per_unit = 3;
    fixture.future.base_atoms_per_unit = 3;
    fixture.spot.base_atoms_per_lot = 1;
    fixture.future.base_atoms_per_lot = 1;
    fixture.costs = CarryCosts::default();
    fixture.config.min_net_profit_quote_atoms = 1;

    fixture.spot_market.quote = Quote::new(1, NOW_NS, 9, 10, 100, 100).unwrap();

    fixture.futures_market.quote = Quote::new(9, NOW_NS, 10, 11, 100, 100).unwrap();

    let BasisAnalysis::BelowThreshold(metrics) = fixture.analyze().unwrap() else {
        panic!("rounding must not create an opportunity");
    };

    assert_eq!(metrics.spot_purchase_quote_atoms, 4);
    assert_eq!(metrics.futures_sale_notional_quote_atoms, 3);
    assert_eq!(metrics.gross_spread_quote_atoms, -1);
}

//! Long-spot, short-linear-futures basis analysis.
//!
//! This calculates a terminal spread estimate. A futures sale does not
//! provide its full notional as cash at entry.
//!
//! Financing, collateral requirements, settlement mismatch, and execution
//! uncertainty must be modeled outside the gross price difference.

use dirac_core::Quote;

use crate::RvError;
use crate::instrument::{InstrumentSpec, validate_basis_pair};
use crate::market::MarketQuote;

pub const YEAR_NS: u64 = 365 * 24 * 60 * 60 * 1_000_000_000;

/// Estimated costs for the full trade and holding period.
///
/// Every amount uses the pair's common quote-currency atom.
/// All entries are nonnegative deductions.
///
/// Income is deliberately not assumed in this initial implementation.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct CarryCosts {
    pub spot_entry_fee: u128,
    pub futures_entry_fee: u128,
    pub financing: u128,
    pub collateral_opportunity_cost: u128,
    pub exit_and_settlement_reserve: u128,
}

impl CarryCosts {
    pub fn total(self) -> Result<u128, RvError> {
        [
            self.spot_entry_fee,
            self.futures_entry_fee,
            self.financing,
            self.collateral_opportunity_cost,
            self.exit_and_settlement_reserve,
        ]
        .into_iter()
        .try_fold(0_u128, |total, cost| {
            total.checked_add(cost).ok_or(RvError::ArithmeticOverflow)
        })
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct BasisConfig {
    pub futures_contracts: u64,
    pub now_ns: u64,
    pub max_quote_age_ns: u64,
    pub max_quote_skew_ns: u64,
    pub min_remaining_ns: u64,
    pub min_net_profit_quote_atoms: u128,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Side {
    Buy,
    Sell,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ProposedLeg {
    pub instrument_id: String,
    pub side: Side,
    pub lots: u64,
    pub limit_price_ticks: i64,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BasisMetrics {
    pub base_atoms: u128,
    pub spot_lots: u64,
    pub futures_contracts: u64,
    pub remaining_ns: u64,
    pub spot_purchase_quote_atoms: u128,
    pub futures_sale_notional_quote_atoms: u128,
    pub gross_spread_quote_atoms: i128,
    pub estimated_cost_quote_atoms: u128,
    pub estimated_net_quote_atoms: i128,
}

impl BasisMetrics {
    /// Indicative gross annualized basis on spot purchase notional.
    ///
    /// Uses a fixed 365-day year. Floating point is for display only.
    /// This is not return on margin or on total committed capital.
    pub fn gross_annualized_basis_bps(&self) -> f64 {
        self.gross_spread_quote_atoms as f64 / self.spot_purchase_quote_atoms as f64
            * YEAR_NS as f64
            / self.remaining_ns as f64
            * 10_000.0
    }
}

/// An economic proposal, requiring subsequent risk approval.
///
/// Leg prices are observed limit prices, not fill guarantees.
/// There is no assumption of atomic execution across the two legs.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SpreadProposal {
    pub evaluated_at_ns: u64,
    pub spot_sequence: u64,
    pub futures_sequence: u64,
    pub legs: [ProposedLeg; 2],
    pub metrics: BasisMetrics,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum BasisAnalysis {
    BelowThreshold(BasisMetrics),
    Candidate(SpreadProposal),
}

/// Calculate a notional in quote atoms.
///
/// Spot purchases round up and futures sale notionals round down.
/// This avoids creating positive edge from fractional accounting atoms.
fn notional(
    price_ticks: i64,
    tick_quote_atoms: u64,
    base_atoms: u128,
    base_atoms_per_unit: u64,
    round_up: bool,
) -> Result<u128, RvError> {
    let price = u128::try_from(price_ticks).map_err(|_| RvError::InvalidInstrument)?;

    let numerator = price
        .checked_mul(u128::from(tick_quote_atoms))
        .and_then(|value| value.checked_mul(base_atoms))
        .ok_or(RvError::ArithmeticOverflow)?;

    let denominator = u128::from(base_atoms_per_unit);
    let whole = numerator / denominator;

    if round_up && numerator % denominator != 0 {
        whole.checked_add(1).ok_or(RvError::ArithmeticOverflow)
    } else {
        Ok(whole)
    }
}

fn signed(value: u128) -> Result<i128, RvError> {
    i128::try_from(value).map_err(|_| RvError::ArithmeticOverflow)
}

fn validate_quotes(
    spot: &InstrumentSpec,
    future: &InstrumentSpec,
    spot_market: &MarketQuote,
    futures_market: &MarketQuote,
    config: BasisConfig,
) -> Result<(), RvError> {
    spot_market.validate_for(spot, config.now_ns, config.max_quote_age_ns)?;
    futures_market.validate_for(future, config.now_ns, config.max_quote_age_ns)?;

    let skew_ns = spot_market
        .quote
        .timestamp_ns()
        .abs_diff(futures_market.quote.timestamp_ns());

    if skew_ns > config.max_quote_skew_ns {
        return Err(RvError::ExcessiveQuoteSkew);
    }

    Ok(())
}

fn validate_depth(
    spot_quote: Quote,
    futures_quote: Quote,
    spot_lots: u64,
    futures_contracts: u64,
) -> Result<(), RvError> {
    if spot_lots > spot_quote.ask_lots() || futures_contracts > futures_quote.bid_lots() {
        return Err(RvError::InsufficientLiquidity);
    }

    Ok(())
}

pub fn analyze_cash_and_carry(
    spot: &InstrumentSpec,
    future: &InstrumentSpec,
    spot_market: &MarketQuote,
    futures_market: &MarketQuote,
    config: BasisConfig,
    costs: CarryCosts,
) -> Result<BasisAnalysis, RvError> {
    let expiry_ns = validate_basis_pair(spot, future)?;

    if config.futures_contracts == 0
        || config.min_remaining_ns == 0
        || config.min_net_profit_quote_atoms == 0
    {
        return Err(RvError::InvalidConfiguration);
    }

    let remaining_ns = expiry_ns
        .checked_sub(config.now_ns)
        .filter(|remaining| *remaining > 0)
        .ok_or(RvError::ExpiredFuture)?;

    if remaining_ns < config.min_remaining_ns {
        return Err(RvError::TooNearExpiry);
    }

    validate_quotes(spot, future, spot_market, futures_market, config)?;

    let base_atoms = u128::from(config.futures_contracts)
        .checked_mul(u128::from(future.base_atoms_per_lot))
        .ok_or(RvError::ArithmeticOverflow)?;

    let spot_lot_atoms = u128::from(spot.base_atoms_per_lot);

    if base_atoms % spot_lot_atoms != 0 {
        return Err(RvError::InexactHedge);
    }

    let spot_lots =
        u64::try_from(base_atoms / spot_lot_atoms).map_err(|_| RvError::ArithmeticOverflow)?;

    validate_depth(
        spot_market.quote,
        futures_market.quote,
        spot_lots,
        config.futures_contracts,
    )?;

    let spot_purchase = notional(
        spot_market.quote.ask_ticks(),
        spot.price_tick_quote_atoms,
        base_atoms,
        spot.base_atoms_per_unit,
        true,
    )?;

    let future_sale = notional(
        futures_market.quote.bid_ticks(),
        future.price_tick_quote_atoms,
        base_atoms,
        future.base_atoms_per_unit,
        false,
    )?;

    let gross_spread = signed(future_sale)?
        .checked_sub(signed(spot_purchase)?)
        .ok_or(RvError::ArithmeticOverflow)?;

    let total_cost = costs.total()?;

    let net = gross_spread
        .checked_sub(signed(total_cost)?)
        .ok_or(RvError::ArithmeticOverflow)?;

    let metrics = BasisMetrics {
        base_atoms,
        spot_lots,
        futures_contracts: config.futures_contracts,
        remaining_ns,
        spot_purchase_quote_atoms: spot_purchase,
        futures_sale_notional_quote_atoms: future_sale,
        gross_spread_quote_atoms: gross_spread,
        estimated_cost_quote_atoms: total_cost,
        estimated_net_quote_atoms: net,
    };

    if net <= 0
        || u128::try_from(net).map_err(|_| RvError::ArithmeticOverflow)?
            < config.min_net_profit_quote_atoms
    {
        return Ok(BasisAnalysis::BelowThreshold(metrics));
    }

    Ok(BasisAnalysis::Candidate(SpreadProposal {
        evaluated_at_ns: config.now_ns,
        spot_sequence: spot_market.quote.sequence(),
        futures_sequence: futures_market.quote.sequence(),
        legs: [
            ProposedLeg {
                instrument_id: spot.id.clone(),
                side: Side::Buy,
                lots: spot_lots,
                limit_price_ticks: spot_market.quote.ask_ticks(),
            },
            ProposedLeg {
                instrument_id: future.id.clone(),
                side: Side::Sell,
                lots: config.futures_contracts,
                limit_price_ticks: futures_market.quote.bid_ticks(),
            },
        ],
        metrics,
    }))
}

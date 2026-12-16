//! Event-driven replay for a single spot-futures pair.
//!
//! Structural input errors stop replay.
//! Economic and market-health rejections are ordinary replay outcomes.

use std::error::Error;
use std::fmt;

use crate::RvError;
use crate::basis::{BasisAnalysis, BasisConfig, CarryCosts, analyze_cash_and_carry};
use crate::instrument::{InstrumentSpec, validate_basis_pair};
use crate::market::MarketQuote;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct MarketEvent {
    pub evaluated_at_ns: u64,
    pub market: MarketQuote,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ReplayOutcome {
    WaitingForPair,
    Rejected(RvError),
    Evaluated(Box<BasisAnalysis>),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ReplayError {
    UnknownInstrument,
    BackwardEvaluationTime,
    NonIncreasingSequence,
    BackwardQuoteTimestamp,
}

impl fmt::Display for ReplayError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let message = match self {
            Self::UnknownInstrument => "unknown replay instrument",
            Self::BackwardEvaluationTime => "event evaluation time cannot move backward",
            Self::NonIncreasingSequence => "instrument sequence must strictly increase",
            Self::BackwardQuoteTimestamp => "instrument quote timestamp cannot move backward",
        };

        f.write_str(message)
    }
}

impl Error for ReplayError {}

pub struct BasisReplay {
    spot: InstrumentSpec,
    future: InstrumentSpec,
    config: BasisConfig,
    costs: CarryCosts,
    spot_market: Option<MarketQuote>,
    futures_market: Option<MarketQuote>,
    last_evaluation_ns: Option<u64>,
}

impl BasisReplay {
    pub fn new(
        spot: InstrumentSpec,
        future: InstrumentSpec,
        config: BasisConfig,
        costs: CarryCosts,
    ) -> Result<Self, RvError> {
        validate_basis_pair(&spot, &future)?;

        if config.futures_contracts == 0
            || config.min_remaining_ns == 0
            || config.min_net_profit_quote_atoms == 0
        {
            return Err(RvError::InvalidConfiguration);
        }

        costs.total()?;

        Ok(Self {
            spot,
            future,
            config,
            costs,
            spot_market: None,
            futures_market: None,
            last_evaluation_ns: None,
        })
    }

    /// Accept one market observation and evaluate the latest pair.
    ///
    /// Sequence numbers belong to individual instruments.
    /// Gaps are permitted; the adapter must establish synchronization.
    ///
    /// Structural errors leave replay state unchanged.
    /// Accepted observations remain cached even when analysis rejects them.
    pub fn on_event(&mut self, event: MarketEvent) -> Result<ReplayOutcome, ReplayError> {
        if self
            .last_evaluation_ns
            .is_some_and(|previous| event.evaluated_at_ns < previous)
        {
            return Err(ReplayError::BackwardEvaluationTime);
        }

        let is_spot = if event.market.instrument_id == self.spot.id {
            true
        } else if event.market.instrument_id == self.future.id {
            false
        } else {
            return Err(ReplayError::UnknownInstrument);
        };

        let previous = if is_spot {
            self.spot_market.as_ref()
        } else {
            self.futures_market.as_ref()
        };

        if let Some(previous) = previous {
            if event.market.quote.sequence() <= previous.quote.sequence() {
                return Err(ReplayError::NonIncreasingSequence);
            }

            if event.market.quote.timestamp_ns() < previous.quote.timestamp_ns() {
                return Err(ReplayError::BackwardQuoteTimestamp);
            }
        }

        self.last_evaluation_ns = Some(event.evaluated_at_ns);

        if is_spot {
            self.spot_market = Some(event.market);
        } else {
            self.futures_market = Some(event.market);
        }

        let (Some(spot_market), Some(futures_market)) = (&self.spot_market, &self.futures_market)
        else {
            return Ok(ReplayOutcome::WaitingForPair);
        };

        let config = BasisConfig {
            now_ns: event.evaluated_at_ns,
            ..self.config
        };

        Ok(
            match analyze_cash_and_carry(
                &self.spot,
                &self.future,
                spot_market,
                futures_market,
                config,
                self.costs,
            ) {
                Ok(analysis) => ReplayOutcome::Evaluated(Box::new(analysis)),
                Err(error) => ReplayOutcome::Rejected(error),
            },
        )
    }
}

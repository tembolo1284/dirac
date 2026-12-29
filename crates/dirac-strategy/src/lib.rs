//! Deterministic baseline strategies.
//!
//! Each instance processes one instrument in sequence order.

pub mod exit;

use std::error::Error;
use std::fmt;

use dirac_core::{DecisionReason, PositionIntent, Quote};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum StrategyError {
    InvalidConfiguration,
    NonIncreasingSequence,
    BackwardTimestamp,
}

impl fmt::Display for StrategyError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let message = match self {
            Self::InvalidConfiguration => {
                "threshold and target must be positive; spread limit cannot be negative"
            }
            Self::NonIncreasingSequence => "quote sequence must increase",
            Self::BackwardTimestamp => "quote timestamp cannot move backward",
        };

        f.write_str(message)
    }
}

impl Error for StrategyError {}

#[derive(Debug, Clone, Copy)]
pub struct MomentumConfig {
    pub threshold_ticks: i64,
    pub target_lots: i64,
    pub max_spread_ticks: i64,
}

impl Default for MomentumConfig {
    fn default() -> Self {
        Self {
            threshold_ticks: 1,
            target_lots: 1,
            max_spread_ticks: 2,
        }
    }
}

/// A one-step momentum baseline for one instrument.
///
/// Price changes are measured between consecutive eligible quotes.
/// A wide spread clears the price reference and emits a flat target.
/// The next eligible quote warms up the reference again.
///
/// Every successfully accepted quote advances ordering state.
/// Rejected quotes leave all state unchanged.
pub struct Momentum {
    config: MomentumConfig,
    last_accepted: Option<Quote>,
    reference_midpoint_x2: Option<i128>,
}

impl Momentum {
    pub fn new(config: MomentumConfig) -> Result<Self, StrategyError> {
        if config.threshold_ticks <= 0 || config.target_lots <= 0 || config.max_spread_ticks < 0 {
            return Err(StrategyError::InvalidConfiguration);
        }

        Ok(Self {
            config,
            last_accepted: None,
            reference_midpoint_x2: None,
        })
    }

    /// Sequence gaps are permitted by this baseline.
    ///
    /// A live adapter must independently enforce feed continuity,
    /// synchronization, freshness, and recovery requirements.
    pub fn on_quote(&mut self, quote: Quote) -> Result<PositionIntent, StrategyError> {
        if let Some(previous) = self.last_accepted {
            if quote.sequence() <= previous.sequence() {
                return Err(StrategyError::NonIncreasingSequence);
            }

            if quote.timestamp_ns() < previous.timestamp_ns() {
                return Err(StrategyError::BackwardTimestamp);
            }
        }

        let midpoint_x2 = quote.midpoint_x2();
        let threshold_x2 = i128::from(self.config.threshold_ticks) * 2;

        let (target_lots, reason, next_reference) =
            if quote.spread_ticks() > self.config.max_spread_ticks {
                (0, DecisionReason::WideSpread, None)
            } else {
                let (target, reason) = match self.reference_midpoint_x2 {
                    None => (0, DecisionReason::Warmup),
                    Some(previous_midpoint_x2) => {
                        let change_x2 = midpoint_x2 - previous_midpoint_x2;

                        if change_x2 >= threshold_x2 {
                            (self.config.target_lots, DecisionReason::RisingPrice)
                        } else if change_x2 <= -threshold_x2 {
                            (-self.config.target_lots, DecisionReason::FallingPrice)
                        } else {
                            (0, DecisionReason::BelowThreshold)
                        }
                    }
                };

                (target, reason, Some(midpoint_x2))
            };

        self.last_accepted = Some(quote);
        self.reference_midpoint_x2 = next_reference;

        Ok(PositionIntent {
            sequence: quote.sequence(),
            timestamp_ns: quote.timestamp_ns(),
            target_lots,
            reason,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn quote(sequence: u64, timestamp_ns: u64, bid: i64, ask: i64) -> Quote {
        Quote::new(sequence, timestamp_ns, bid, ask, 10, 10).unwrap()
    }

    fn strategy() -> Momentum {
        Momentum::new(MomentumConfig::default()).unwrap()
    }

    #[test]
    fn emits_long_short_and_flat_targets() {
        let mut strategy = strategy();

        let warmup = strategy.on_quote(quote(1, 100, 100, 101)).unwrap();
        assert_eq!(warmup.reason, DecisionReason::Warmup);

        let rising = strategy.on_quote(quote(2, 200, 101, 102)).unwrap();
        assert_eq!(rising.target_lots, 1);
        assert_eq!(rising.reason, DecisionReason::RisingPrice);

        let falling = strategy.on_quote(quote(3, 300, 100, 101)).unwrap();
        assert_eq!(falling.target_lots, -1);
        assert_eq!(falling.reason, DecisionReason::FallingPrice);

        let unchanged = strategy.on_quote(quote(4, 400, 100, 101)).unwrap();
        assert_eq!(unchanged.target_lots, 0);
        assert_eq!(unchanged.reason, DecisionReason::BelowThreshold);
    }

    #[test]
    fn preserves_half_tick_threshold_precision() {
        let mut strategy = strategy();

        strategy.on_quote(quote(1, 100, 100, 101)).unwrap();

        // Midpoint rises by half a tick, below the one-tick threshold.
        let decision = strategy.on_quote(quote(2, 200, 100, 102)).unwrap();

        assert_eq!(decision.target_lots, 0);
        assert_eq!(decision.reason, DecisionReason::BelowThreshold);
    }

    #[test]
    fn rejected_quote_does_not_change_state() {
        let mut strategy = strategy();

        strategy.on_quote(quote(1, 100, 100, 101)).unwrap();

        assert_eq!(
            strategy.on_quote(quote(1, 200, 200, 201)),
            Err(StrategyError::NonIncreasingSequence)
        );

        assert_eq!(
            strategy.on_quote(quote(2, 99, 200, 201)),
            Err(StrategyError::BackwardTimestamp)
        );

        let decision = strategy.on_quote(quote(2, 200, 101, 102)).unwrap();
        assert_eq!(decision.target_lots, 1);
    }

    #[test]
    fn wide_spread_preserves_ordering_and_requires_warmup() {
        let mut strategy = strategy();

        strategy.on_quote(quote(1, 100, 100, 101)).unwrap();

        let wide = strategy.on_quote(quote(2, 200, 100, 110)).unwrap();
        assert_eq!(wide.target_lots, 0);
        assert_eq!(wide.reason, DecisionReason::WideSpread);

        assert_eq!(
            strategy.on_quote(quote(2, 300, 110, 111)),
            Err(StrategyError::NonIncreasingSequence)
        );

        assert_eq!(
            strategy.on_quote(quote(3, 199, 110, 111)),
            Err(StrategyError::BackwardTimestamp)
        );

        let warmup = strategy.on_quote(quote(3, 300, 110, 111)).unwrap();
        assert_eq!(warmup.reason, DecisionReason::Warmup);

        let rising = strategy.on_quote(quote(4, 400, 111, 112)).unwrap();
        assert_eq!(rising.target_lots, 1);
    }

    #[test]
    fn accepts_equal_timestamps_with_increasing_sequences() {
        let mut strategy = strategy();

        strategy.on_quote(quote(1, 100, 100, 101)).unwrap();

        let decision = strategy.on_quote(quote(2, 100, 101, 102)).unwrap();
        assert_eq!(decision.target_lots, 1);
    }

    #[test]
    fn rejects_invalid_configuration() {
        for config in [
            MomentumConfig {
                threshold_ticks: 0,
                ..MomentumConfig::default()
            },
            MomentumConfig {
                target_lots: 0,
                ..MomentumConfig::default()
            },
            MomentumConfig {
                max_spread_ticks: -1,
                ..MomentumConfig::default()
            },
        ] {
            assert!(matches!(
                Momentum::new(config),
                Err(StrategyError::InvalidConfiguration)
            ));
        }
    }
}

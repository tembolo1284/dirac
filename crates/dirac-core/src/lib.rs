//! Shared market data and strategy decision types.

use std::error::Error;
use std::fmt;

/// Prices are integer ticks. Quantities are integer lots.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Quote {
    sequence: u64,
    timestamp_ns: u64,
    bid_ticks: i64,
    ask_ticks: i64,
    bid_lots: u64,
    ask_lots: u64,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum QuoteError {
    NonPositivePrice,
    CrossedBook,
    EmptySide,
}

impl fmt::Display for QuoteError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let message = match self {
            Self::NonPositivePrice => "quote prices must be positive",
            Self::CrossedBook => "bid price exceeds ask price",
            Self::EmptySide => "both quote sides must have positive quantity",
        };

        f.write_str(message)
    }
}

impl Error for QuoteError {}

impl Quote {
    pub fn new(
        sequence: u64,
        timestamp_ns: u64,
        bid_ticks: i64,
        ask_ticks: i64,
        bid_lots: u64,
        ask_lots: u64,
    ) -> Result<Self, QuoteError> {
        if bid_ticks <= 0 || ask_ticks <= 0 {
            return Err(QuoteError::NonPositivePrice);
        }

        if bid_ticks > ask_ticks {
            return Err(QuoteError::CrossedBook);
        }

        if bid_lots == 0 || ask_lots == 0 {
            return Err(QuoteError::EmptySide);
        }

        Ok(Self {
            sequence,
            timestamp_ns,
            bid_ticks,
            ask_ticks,
            bid_lots,
            ask_lots,
        })
    }

    pub fn sequence(self) -> u64 {
        self.sequence
    }

    pub fn timestamp_ns(self) -> u64 {
        self.timestamp_ns
    }

    pub fn bid_ticks(self) -> i64 {
        self.bid_ticks
    }

    pub fn ask_ticks(self) -> i64 {
        self.ask_ticks
    }

    pub fn bid_lots(self) -> u64 {
        self.bid_lots
    }

    pub fn ask_lots(self) -> u64 {
        self.ask_lots
    }

    pub fn spread_ticks(self) -> i64 {
        self.ask_ticks - self.bid_ticks
    }

    /// Twice the midpoint, preserving half-tick precision.
    ///
    /// Widen before addition to avoid overflowing an i64.
    pub fn midpoint_x2(self) -> i128 {
        i128::from(self.bid_ticks) + i128::from(self.ask_ticks)
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DecisionReason {
    Warmup,
    RisingPrice,
    FallingPrice,
    BelowThreshold,
    WideSpread,
}

/// A desired position, not an order or evidence of a fill.
///
/// The execution layer must compare this target with actual holdings
/// and outstanding orders, then obtain independent risk approval.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PositionIntent {
    pub sequence: u64,
    pub timestamp_ns: u64,
    pub target_lots: i64,
    pub reason: DecisionReason,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_crossed_quotes() {
        let result = Quote::new(1, 0, 102, 101, 10, 10);

        assert_eq!(result, Err(QuoteError::CrossedBook));
    }

    #[test]
    fn preserves_half_tick_midpoint() {
        let quote = Quote::new(1, 0, 100, 101, 10, 10).unwrap();

        assert_eq!(quote.midpoint_x2(), 201);
        assert_eq!(quote.spread_ticks(), 1);
    }

    #[test]
    fn midpoint_handles_large_prices() {
        let quote = Quote::new(1, 0, i64::MAX - 1, i64::MAX, 1, 1).unwrap();

        assert_eq!(quote.midpoint_x2(), i128::from(i64::MAX) * 2 - 1);
    }
}

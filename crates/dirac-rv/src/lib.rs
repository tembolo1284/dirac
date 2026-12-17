//! Relative-value analysis and multi-leg trade proposals.

pub mod basis;
pub mod carry;
pub mod instrument;
pub mod market;
pub mod replay;

use std::error::Error;
use std::fmt;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RvError {
    InvalidInstrument,
    IncompatibleProducts,
    InvalidConfiguration,
    InstrumentMismatch,
    UnsynchronizedBook,
    FutureTimestamp,
    StaleQuote,
    ExcessiveQuoteSkew,
    ExpiredFuture,
    TooNearExpiry,
    InexactHedge,
    InsufficientLiquidity,
    ArithmeticOverflow,
}

impl fmt::Display for RvError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let message = match self {
            Self::InvalidInstrument => "invalid instrument metadata",
            Self::IncompatibleProducts => {
                "products must be compatible spot and linear dated futures"
            }
            Self::InvalidConfiguration => "invalid basis configuration",
            Self::InstrumentMismatch => "quote instrument does not match product metadata",
            Self::UnsynchronizedBook => "market book is not synchronized",
            Self::FutureTimestamp => "quote timestamp exceeds evaluation time",
            Self::StaleQuote => "quote exceeds the permitted age",
            Self::ExcessiveQuoteSkew => "spot and futures quote timestamps are too far apart",
            Self::ExpiredFuture => "future has expired",
            Self::TooNearExpiry => "future is too close to expiry",
            Self::InexactHedge => "requested futures position cannot be matched in spot lots",
            Self::InsufficientLiquidity => "displayed best-price quantity is insufficient",
            Self::ArithmeticOverflow => "relative-value arithmetic overflow",
        };

        f.write_str(message)
    }
}

impl Error for RvError {}

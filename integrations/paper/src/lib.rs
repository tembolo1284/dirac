//! Deterministic paper proposals from pinned recorded quotes.
//!
//! This workspace produces only paper-scoped proposal objects.
//! It provides no approval issuance or order transport.

#![forbid(unsafe_code)]

pub mod day;
pub mod freshness;
pub mod handoff;
pub mod model;
pub mod replay;
pub mod store;
pub mod strategy;

use std::error::Error;
use std::fmt;

pub use handoff::{HandoffError, PaperHandoff};
pub use model::{
    FeedState, PaperProposal, RecordedQuote, RunScope, SourceMetadata, StrategyConfig,
};
pub use replay::{RecordedDataset, dataset_sha256};
pub use strategy::{Decision, SkipReason, propose_at};

pub const MODEL_VERSION: &str = "controlled-spot-buy-v1";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PaperError {
    InvalidSource,
    InvalidRun,
    InvalidConfiguration,
    InvalidInput,
    InvalidCsv,
    InvalidOrdering,
    ChecksumMismatch,
    UnknownRecord,
    ArithmeticOverflow,
}

impl fmt::Display for PaperError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "paper proposal error: {self:?}")
    }
}

impl Error for PaperError {}

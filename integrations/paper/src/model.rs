use dirac_core::Quote;
use dirac_intent::proposal::ProposalContext;
use dirac_rv::instrument::{InstrumentKind, InstrumentSpec};

use crate::PaperError;

pub(crate) fn valid_token(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 128
        && value
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'_' | b'.' | b':'))
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum FeedState {
    Replaying,
    Recovering,
    Stale,
    Disconnected,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct RecordedQuote {
    pub quote: Quote,
    pub received_at_ns: u64,
    pub state: FeedState,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RunScope {
    pub run_id: String,
    pub account_id: String,
}

impl RunScope {
    pub(crate) fn validate(&self) -> Result<(), PaperError> {
        if !valid_token(&self.run_id) || !valid_token(&self.account_id) {
            return Err(PaperError::InvalidRun);
        }

        Ok(())
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SourceMetadata {
    pub dataset_id: String,
    pub dataset_sha256: String,
    pub source_venue: String,
    pub stream_id: String,
    pub generation: String,
    pub instrument_spec_version: u64,
    pub instrument: InstrumentSpec,
}

impl SourceMetadata {
    pub(crate) fn validate(&self) -> Result<(), PaperError> {
        if ![
            self.dataset_id.as_str(),
            self.source_venue.as_str(),
            self.stream_id.as_str(),
            self.generation.as_str(),
        ]
        .iter()
        .all(|value| valid_token(value))
        {
            return Err(PaperError::InvalidSource);
        }

        let valid_digest = self.dataset_sha256.len() == 64
            && self
                .dataset_sha256
                .bytes()
                .all(|byte| byte.is_ascii_digit() || matches!(byte, b'a'..=b'f'));

        self.instrument
            .validate()
            .map_err(|_| PaperError::InvalidSource)?;

        if !valid_digest
            || self.instrument_spec_version == 0
            || self.instrument.kind != InstrumentKind::Spot
            || self.instrument.id != "CRYPTO:SPOT:BTC:USD"
            || self.instrument.base_asset != "BTC"
            || self.instrument.quote_asset != "USD"
        {
            return Err(PaperError::InvalidSource);
        }

        Ok(())
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct StrategyConfig {
    pub quantity_lots: u64,
    pub bid_offset_ticks: i64,
    pub max_spread_ticks: i64,
    pub max_receive_delay_ns: u64,
    pub proposal_ttl_ns: u64,
}

impl Default for StrategyConfig {
    fn default() -> Self {
        Self {
            quantity_lots: 10_000,
            bid_offset_ticks: 0,
            max_spread_ticks: 2,
            max_receive_delay_ns: 1_000_000_000,
            proposal_ttl_ns: 5_000_000_000,
        }
    }
}

impl StrategyConfig {
    pub(crate) fn validate(self) -> Result<(), PaperError> {
        if self.quantity_lots == 0
            || self.bid_offset_ticks < 0
            || self.max_spread_ticks < 0
            || self.proposal_ttl_ns == 0
        {
            return Err(PaperError::InvalidConfiguration);
        }

        Ok(())
    }
}

/// A controlled paper buy proposal.
///
/// Environment, destination, side, and instruction style are fixed by
/// this version of the generator. It cannot produce a live proposal.
///
/// Fields are private outside the crate. Consumers inspect them through
/// accessors and must obtain independent approval before execution.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PaperProposal {
    pub(crate) context: ProposalContext,
    pub(crate) run: RunScope,
    pub(crate) source: SourceMetadata,
    pub(crate) config: StrategyConfig,
    pub(crate) input: RecordedQuote,
    pub(crate) limit_price_ticks: i64,
}

impl PaperProposal {
    pub fn context(&self) -> &ProposalContext {
        &self.context
    }

    pub fn run(&self) -> &RunScope {
        &self.run
    }

    pub fn source(&self) -> &SourceMetadata {
        &self.source
    }

    pub fn config(&self) -> StrategyConfig {
        self.config
    }

    pub fn input(&self) -> RecordedQuote {
        self.input
    }

    pub fn quantity_lots(&self) -> u64 {
        self.config.quantity_lots
    }

    pub fn limit_price_ticks(&self) -> i64 {
        self.limit_price_ticks
    }

    pub fn environment(&self) -> &'static str {
        "paper"
    }

    pub fn execution_venue(&self) -> &'static str {
        "planck"
    }

    pub fn side(&self) -> &'static str {
        "buy"
    }

    pub fn instruction(&self) -> &'static str {
        "post-only-gtc"
    }

    pub fn purpose(&self) -> &'static str {
        "controlled-scenario"
    }
}

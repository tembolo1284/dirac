//! Replay admission uses recorded time, never the process clock.

use std::error::Error;
use std::fmt;

use crate::day::DayProposal;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum FreshnessError {
    ClockBeforeInput,
    Expired,
    StaleInput,
    RecordedInputNotLive,
}

impl fmt::Display for FreshnessError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "paper freshness error: {self:?}")
    }
}

impl Error for FreshnessError {}

/// Check recorded time and both source/receipt age.
///
/// Passing this check is not a risk approval.
pub fn check_replay(
    proposal: &DayProposal,
    replay_now_ns: u64,
    max_input_age_ns: u64,
) -> Result<(), FreshnessError> {
    let input = proposal.input();

    if replay_now_ns < input.received_at_ns {
        return Err(FreshnessError::ClockBeforeInput);
    }

    if replay_now_ns >= proposal.context().valid_until_ns {
        return Err(FreshnessError::Expired);
    }

    let source_age = replay_now_ns
        .checked_sub(input.quote.timestamp_ns())
        .ok_or(FreshnessError::ClockBeforeInput)?;

    let receipt_age = replay_now_ns - input.received_at_ns;

    if source_age > max_input_age_ns || receipt_age > max_input_age_ns {
        return Err(FreshnessError::StaleInput);
    }

    Ok(())
}

/// A recorded artifact cannot become live input by changing the clock.
pub fn require_live_source(_proposal: &DayProposal) -> Result<(), FreshnessError> {
    Err(FreshnessError::RecordedInputNotLive)
}

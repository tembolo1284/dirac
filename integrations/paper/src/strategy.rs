use dirac_intent::proposal::ProposalContext;
use sha2::{Digest, Sha256};

use crate::model::{
    FeedState, PaperProposal, RecordedQuote, RunScope, SourceMetadata, StrategyConfig,
};
use crate::replay::RecordedDataset;
use crate::{MODEL_VERSION, PaperError};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SkipReason {
    FeedUnavailable,
    DelayedInput,
    WideSpread,
    InvalidLimitPrice,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Decision {
    Proposed(Box<PaperProposal>),
    Skipped(SkipReason),
}

fn put_text(hash: &mut Sha256, value: &str) {
    hash.update((value.len() as u64).to_be_bytes());
    hash.update(value.as_bytes());
}

fn proposal_id(
    source: &SourceMetadata,
    run: &RunScope,
    config: StrategyConfig,
    input: RecordedQuote,
    limit_price_ticks: i64,
    valid_until_ns: u64,
) -> String {
    let mut hash = Sha256::new();

    for text in [
        "dirac-paper-proposal-v1",
        MODEL_VERSION,
        "paper",
        "planck",
        "controlled-scenario",
        "recorded-replay",
        "buy",
        "post-only-gtc",
        run.run_id.as_str(),
        run.account_id.as_str(),
        source.dataset_id.as_str(),
        source.dataset_sha256.as_str(),
        source.source_venue.as_str(),
        source.stream_id.as_str(),
        source.generation.as_str(),
        source.instrument.id.as_str(),
        source.instrument.base_asset.as_str(),
        source.instrument.quote_asset.as_str(),
        "spot",
        "replaying",
    ] {
        put_text(&mut hash, text);
    }

    for value in [
        source.instrument_spec_version,
        source.instrument.base_atoms_per_unit,
        source.instrument.quote_atoms_per_unit,
        source.instrument.base_atoms_per_lot,
        source.instrument.price_tick_quote_atoms,
        config.quantity_lots,
        config.max_receive_delay_ns,
        config.proposal_ttl_ns,
        input.quote.sequence(),
        input.quote.timestamp_ns(),
        input.received_at_ns,
        input.quote.bid_lots(),
        input.quote.ask_lots(),
        valid_until_ns,
    ] {
        hash.update(value.to_be_bytes());
    }

    for value in [
        config.bid_offset_ticks,
        config.max_spread_ticks,
        input.quote.bid_ticks(),
        input.quote.ask_ticks(),
        limit_price_ticks,
    ] {
        hash.update(value.to_be_bytes());
    }

    format!("{:x}", hash.finalize())
}

/// Generate a controlled paper proposal from one verified record.
///
/// There is no process clock, randomness, network access, or mutable
/// portfolio state. Repeating the same call reproduces the same result.
///
/// This creates candidates, not order admission. Another component
/// must prevent repeated economic exposure and enforce risk approval.
pub fn propose_at(
    dataset: &RecordedDataset,
    record_index: usize,
    run: &RunScope,
    config: StrategyConfig,
) -> Result<Decision, PaperError> {
    run.validate()?;
    config.validate()?;

    let input = *dataset
        .records()
        .get(record_index)
        .ok_or(PaperError::UnknownRecord)?;

    if input.state != FeedState::Replaying {
        return Ok(Decision::Skipped(SkipReason::FeedUnavailable));
    }

    let delay_ns = input
        .received_at_ns
        .checked_sub(input.quote.timestamp_ns())
        .ok_or(PaperError::InvalidInput)?;

    if delay_ns > config.max_receive_delay_ns {
        return Ok(Decision::Skipped(SkipReason::DelayedInput));
    }

    if input.quote.spread_ticks() > config.max_spread_ticks {
        return Ok(Decision::Skipped(SkipReason::WideSpread));
    }

    let limit_price_ticks = input
        .quote
        .bid_ticks()
        .checked_sub(config.bid_offset_ticks)
        .ok_or(PaperError::ArithmeticOverflow)?;

    if limit_price_ticks <= 0 {
        return Ok(Decision::Skipped(SkipReason::InvalidLimitPrice));
    }

    let valid_until_ns = input
        .received_at_ns
        .checked_add(config.proposal_ttl_ns)
        .ok_or(PaperError::ArithmeticOverflow)?;

    let id = proposal_id(
        dataset.source(),
        run,
        config,
        input,
        limit_price_ticks,
        valid_until_ns,
    );

    Ok(Decision::Proposed(Box::new(PaperProposal {
        context: ProposalContext {
            proposal_id: id,
            strategy_id: MODEL_VERSION.into(),
            account_scope: run.account_id.clone(),
            created_at_ns: input.received_at_ns,
            valid_until_ns,
        },
        run: run.clone(),
        source: dataset.source().clone(),
        config,
        input,
        limit_price_ticks,
    })))
}

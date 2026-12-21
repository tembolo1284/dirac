use std::str::FromStr;

use dirac_core::Quote;
use sha2::{Digest, Sha256};

use crate::PaperError;
use crate::model::{FeedState, RecordedQuote, SourceMetadata};

const HEADER: &str =
    "sequence,source_timestamp_ns,received_at_ns,bid_ticks,ask_ticks,bid_lots,ask_lots,state";

const MAX_INPUT_BYTES: usize = 1024 * 1024;
const MAX_RECORDS: usize = 10_000;

pub fn dataset_sha256(text: &str) -> String {
    format!("{:x}", Sha256::digest(text.as_bytes()))
}

fn field<T: FromStr>(value: &str) -> Result<T, PaperError> {
    value.trim().parse().map_err(|_| PaperError::InvalidCsv)
}

fn parse_record(line: &str) -> Result<RecordedQuote, PaperError> {
    let fields: Vec<&str> = line.split(',').collect();

    if fields.len() != 8 {
        return Err(PaperError::InvalidCsv);
    }

    let state = match fields[7] {
        "replaying" => FeedState::Replaying,
        "recovering" => FeedState::Recovering,
        "stale" => FeedState::Stale,
        "disconnected" => FeedState::Disconnected,
        _ => return Err(PaperError::InvalidCsv),
    };

    let quote = Quote::new(
        field(fields[0])?,
        field(fields[1])?,
        field(fields[3])?,
        field(fields[4])?,
        field(fields[5])?,
        field(fields[6])?,
    )
    .map_err(|_| PaperError::InvalidInput)?;

    let received_at_ns = field(fields[2])?;

    if received_at_ns < quote.timestamp_ns() {
        return Err(PaperError::InvalidInput);
    }

    Ok(RecordedQuote {
        quote,
        received_at_ns,
        state,
    })
}

/// One pinned dataset and one declared stream generation.
///
/// Generation changes require a new dataset descriptor and replay
/// instance. This parser does not infer generation changes from resets.
#[derive(Debug, Clone)]
pub struct RecordedDataset {
    source: SourceMetadata,
    records: Vec<RecordedQuote>,
}

impl RecordedDataset {
    pub fn load(source: SourceMetadata, text: &str) -> Result<Self, PaperError> {
        source.validate()?;

        if text.len() > MAX_INPUT_BYTES {
            return Err(PaperError::InvalidInput);
        }

        if dataset_sha256(text) != source.dataset_sha256 {
            return Err(PaperError::ChecksumMismatch);
        }

        let mut lines = text.lines();

        if lines.next() != Some(HEADER) {
            return Err(PaperError::InvalidCsv);
        }

        let mut records: Vec<RecordedQuote> = Vec::new();

        for line in lines {
            if records.len() >= MAX_RECORDS {
                return Err(PaperError::InvalidInput);
            }

            let record = parse_record(line)?;

            if let Some(previous) = records.last() {
                if record.quote.sequence() <= previous.quote.sequence()
                    || record.quote.timestamp_ns() < previous.quote.timestamp_ns()
                    || record.received_at_ns < previous.received_at_ns
                {
                    return Err(PaperError::InvalidOrdering);
                }
            }

            records.push(record);
        }

        if records.is_empty() {
            return Err(PaperError::InvalidInput);
        }

        Ok(Self { source, records })
    }

    pub fn source(&self) -> &SourceMetadata {
        &self.source
    }

    pub fn records(&self) -> &[RecordedQuote] {
        &self.records
    }
}

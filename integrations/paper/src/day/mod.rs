//! Explicit DAY-limit generation.
//!
//! V1 remains a separate reproduction basis, never a transport fallback.

mod proposal;

pub use proposal::DayProposal;

use std::error::Error;
use std::fmt;

use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

use crate::handoff::MAX_DOCUMENT_BYTES;
use crate::{
    Decision, HandoffError, PaperHandoff, RecordedDataset, RunScope, SkipReason, StrategyConfig,
    propose_at,
};

pub const SCHEMA: &str = "dirac-paper-day-handoff-v2";
pub const MODEL: &str = "controlled-spot-buy-day-v2";
pub const INSTRUCTION: &str = "limit-day";

#[derive(Debug)]
pub enum DayError {
    InvalidDocument,
    InconsistentIdentity,
    WrongScope,
    Basis(HandoffError),
}

impl fmt::Display for DayError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "paper DAY handoff error: {self:?}")
    }
}

impl Error for DayError {}

impl From<HandoffError> for DayError {
    fn from(error: HandoffError) -> Self {
        Self::Basis(error)
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum DayDecision {
    Proposed(Box<DayHandoff>),
    Skipped(SkipReason),
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DayHandoff {
    schema: String,
    model_version: String,
    environment: String,
    venue: String,
    purpose: String,
    input_mode: String,
    side: String,
    instruction: String,
    post_only: bool,
    proposal_id: String,
    recorded_basis: PaperHandoff,
}

fn identity(basis_id: &str) -> String {
    let mut hash = Sha256::new();

    for field in [
        SCHEMA,
        basis_id,
        MODEL,
        "paper",
        "planck",
        "controlled-scenario",
        "recorded-replay",
        "buy",
        INSTRUCTION,
        "false",
    ] {
        hash.update(field.as_bytes());
        hash.update(b"\n");
    }

    format!("{:x}", hash.finalize())
}

impl DayHandoff {
    /// Explicitly choose DAY semantics.
    ///
    /// This does not import or reinterpret an execution request.
    /// The nested v1 document is a price/provenance reproduction recipe.
    pub fn propose(
        dataset: &RecordedDataset,
        index: usize,
        run: &RunScope,
        config: StrategyConfig,
        csv: &str,
    ) -> Result<DayDecision, DayError> {
        let basis = match propose_at(dataset, index, run, config).map_err(HandoffError::from)? {
            Decision::Proposed(value) => *value,
            Decision::Skipped(reason) => {
                return Ok(DayDecision::Skipped(reason));
            }
        };

        let document = Self {
            schema: SCHEMA.into(),
            model_version: MODEL.into(),
            environment: "paper".into(),
            venue: "planck".into(),
            purpose: "controlled-scenario".into(),
            input_mode: "recorded-replay".into(),
            side: "buy".into(),
            instruction: INSTRUCTION.into(),
            post_only: false,
            proposal_id: identity(&basis.context().proposal_id),
            recorded_basis: PaperHandoff::from_proposal(&basis, csv)?,
        };

        document.reproduce()?;

        Ok(DayDecision::Proposed(Box::new(document)))
    }

    pub fn reproduce(&self) -> Result<DayProposal, DayError> {
        if self.schema != SCHEMA
            || self.model_version != MODEL
            || self.environment != "paper"
            || self.venue != "planck"
            || self.purpose != "controlled-scenario"
            || self.input_mode != "recorded-replay"
            || self.side != "buy"
            || self.instruction != INSTRUCTION
            || self.post_only
        {
            return Err(DayError::InvalidDocument);
        }

        let basis = self.recorded_basis.reproduce()?;

        if self.proposal_id != identity(&basis.context().proposal_id) {
            return Err(DayError::InconsistentIdentity);
        }

        Ok(DayProposal::new(basis, self.proposal_id.clone()))
    }

    pub fn reproduce_for(&self, run: &str, account: &str) -> Result<DayProposal, DayError> {
        let proposal = self.reproduce()?;

        if proposal.run().run_id != run || proposal.run().account_id != account {
            return Err(DayError::WrongScope);
        }

        Ok(proposal)
    }

    pub fn from_json(text: &str) -> Result<Self, DayError> {
        if text.len() > MAX_DOCUMENT_BYTES {
            return Err(DayError::InvalidDocument);
        }

        let document: Self = serde_json::from_str(text).map_err(|_| DayError::InvalidDocument)?;

        document.reproduce()?;

        Ok(document)
    }

    pub fn to_json(&self) -> Result<String, DayError> {
        self.reproduce()?;

        let text =
            serde_json::to_string_pretty(self).map_err(|_| DayError::InvalidDocument)? + "\n";

        if text.len() > MAX_DOCUMENT_BYTES {
            return Err(DayError::InvalidDocument);
        }

        Ok(text)
    }
}

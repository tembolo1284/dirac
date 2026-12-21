//! Versioned local artifacts for reproducible paper proposals.
//!
//! This is an offline handoff format, not an execution authorization
//! or a replacement for future cross-service contracts.

use std::error::Error;
use std::fmt;
use std::str::FromStr;

use dirac_rv::instrument::{InstrumentKind, InstrumentSpec};
use serde::{Deserialize, Serialize};

use crate::{
    Decision, MODEL_VERSION, PaperError, PaperProposal, RecordedDataset, RunScope, SourceMetadata,
    StrategyConfig, propose_at,
};

const SCHEMA: &str = "dirac-paper-handoff-v1";

pub const MAX_DOCUMENT_BYTES: usize = 3 * 1024 * 1024;

#[derive(Debug)]
pub enum HandoffError {
    InvalidDocument,
    InvalidNumber,
    InconsistentProposal,
    WrongScope,
    Paper(PaperError),
}

impl fmt::Display for HandoffError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::InvalidDocument => f.write_str("invalid paper handoff document"),
            Self::InvalidNumber => f.write_str("invalid canonical decimal integer"),
            Self::InconsistentProposal => f.write_str("handoff does not reproduce its proposal"),
            Self::WrongScope => f.write_str("handoff run or account scope does not match"),
            Self::Paper(error) => write!(f, "{error}"),
        }
    }
}

impl Error for HandoffError {
    fn source(&self) -> Option<&(dyn Error + 'static)> {
        match self {
            Self::Paper(error) => Some(error),
            _ => None,
        }
    }
}

impl From<PaperError> for HandoffError {
    fn from(error: PaperError) -> Self {
        Self::Paper(error)
    }
}

fn number<T>(text: &str) -> Result<T, HandoffError>
where
    T: FromStr + ToString,
{
    let value = text.parse::<T>().map_err(|_| HandoffError::InvalidNumber)?;

    if value.to_string() != text {
        return Err(HandoffError::InvalidNumber);
    }

    Ok(value)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct InstrumentDocument {
    id: String,
    base_asset: String,
    quote_asset: String,
    kind: String,
    base_atoms_per_unit: String,
    quote_atoms_per_unit: String,
    base_atoms_per_lot: String,
    price_tick_quote_atoms: String,
}

impl InstrumentDocument {
    fn from_domain(value: &InstrumentSpec) -> Self {
        Self {
            id: value.id.clone(),
            base_asset: value.base_asset.clone(),
            quote_asset: value.quote_asset.clone(),
            kind: "spot".into(),
            base_atoms_per_unit: value.base_atoms_per_unit.to_string(),
            quote_atoms_per_unit: value.quote_atoms_per_unit.to_string(),
            base_atoms_per_lot: value.base_atoms_per_lot.to_string(),
            price_tick_quote_atoms: value.price_tick_quote_atoms.to_string(),
        }
    }

    fn to_domain(&self) -> Result<InstrumentSpec, HandoffError> {
        if self.kind != "spot" {
            return Err(HandoffError::InvalidDocument);
        }

        Ok(InstrumentSpec {
            id: self.id.clone(),
            base_asset: self.base_asset.clone(),
            quote_asset: self.quote_asset.clone(),
            kind: InstrumentKind::Spot,
            base_atoms_per_unit: number(&self.base_atoms_per_unit)?,
            quote_atoms_per_unit: number(&self.quote_atoms_per_unit)?,
            base_atoms_per_lot: number(&self.base_atoms_per_lot)?,
            price_tick_quote_atoms: number(&self.price_tick_quote_atoms)?,
        })
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct SourceDocument {
    dataset_id: String,
    dataset_sha256: String,
    source_venue: String,
    stream_id: String,
    generation: String,
    instrument_spec_version: String,
    instrument: InstrumentDocument,
}

impl SourceDocument {
    fn from_domain(value: &SourceMetadata) -> Self {
        Self {
            dataset_id: value.dataset_id.clone(),
            dataset_sha256: value.dataset_sha256.clone(),
            source_venue: value.source_venue.clone(),
            stream_id: value.stream_id.clone(),
            generation: value.generation.clone(),
            instrument_spec_version: value.instrument_spec_version.to_string(),
            instrument: InstrumentDocument::from_domain(&value.instrument),
        }
    }

    fn to_domain(&self) -> Result<SourceMetadata, HandoffError> {
        Ok(SourceMetadata {
            dataset_id: self.dataset_id.clone(),
            dataset_sha256: self.dataset_sha256.clone(),
            source_venue: self.source_venue.clone(),
            stream_id: self.stream_id.clone(),
            generation: self.generation.clone(),
            instrument_spec_version: number(&self.instrument_spec_version)?,
            instrument: self.instrument.to_domain()?,
        })
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct ConfigurationDocument {
    quantity_lots: String,
    bid_offset_ticks: String,
    max_spread_ticks: String,
    max_receive_delay_ns: String,
    proposal_ttl_ns: String,
}

impl ConfigurationDocument {
    fn from_domain(value: StrategyConfig) -> Self {
        Self {
            quantity_lots: value.quantity_lots.to_string(),
            bid_offset_ticks: value.bid_offset_ticks.to_string(),
            max_spread_ticks: value.max_spread_ticks.to_string(),
            max_receive_delay_ns: value.max_receive_delay_ns.to_string(),
            proposal_ttl_ns: value.proposal_ttl_ns.to_string(),
        }
    }

    fn to_domain(&self) -> Result<StrategyConfig, HandoffError> {
        Ok(StrategyConfig {
            quantity_lots: number(&self.quantity_lots)?,
            bid_offset_ticks: number(&self.bid_offset_ticks)?,
            max_spread_ticks: number(&self.max_spread_ticks)?,
            max_receive_delay_ns: number(&self.max_receive_delay_ns)?,
            proposal_ttl_ns: number(&self.proposal_ttl_ns)?,
        })
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct ScopeDocument {
    run_id: String,
    account_id: String,
}

/// Complete offline reproduction artifact.
///
/// The recorded input is embedded so validation does not depend on
/// another file remaining available or unchanged.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PaperHandoff {
    schema: String,
    environment: String,
    venue: String,
    purpose: String,
    instruction: String,
    side: String,
    input_mode: String,
    model_version: String,
    scope: ScopeDocument,
    source: SourceDocument,
    configuration: ConfigurationDocument,
    selected_sequence: String,
    proposal_id: String,
    quantity_lots: String,
    limit_price_ticks: String,
    created_at_ns: String,
    valid_until_ns: String,
    recorded_csv: String,
}

impl PaperHandoff {
    pub fn from_proposal(
        proposal: &PaperProposal,
        recorded_csv: &str,
    ) -> Result<Self, HandoffError> {
        let document = Self {
            schema: SCHEMA.into(),
            environment: proposal.environment().into(),
            venue: proposal.execution_venue().into(),
            purpose: proposal.purpose().into(),
            instruction: proposal.instruction().into(),
            side: proposal.side().into(),
            input_mode: "recorded-replay".into(),
            model_version: MODEL_VERSION.into(),
            scope: ScopeDocument {
                run_id: proposal.run().run_id.clone(),
                account_id: proposal.run().account_id.clone(),
            },
            source: SourceDocument::from_domain(proposal.source()),
            configuration: ConfigurationDocument::from_domain(proposal.config()),
            selected_sequence: proposal.input().quote.sequence().to_string(),
            proposal_id: proposal.context().proposal_id.clone(),
            quantity_lots: proposal.quantity_lots().to_string(),
            limit_price_ticks: proposal.limit_price_ticks().to_string(),
            created_at_ns: proposal.context().created_at_ns.to_string(),
            valid_until_ns: proposal.context().valid_until_ns.to_string(),
            recorded_csv: recorded_csv.into(),
        };

        let reproduced = document.reproduce()?;

        if &reproduced != proposal {
            return Err(HandoffError::InconsistentProposal);
        }

        Ok(document)
    }

    pub fn from_json(text: &str) -> Result<Self, HandoffError> {
        if text.len() > MAX_DOCUMENT_BYTES {
            return Err(HandoffError::InvalidDocument);
        }

        let document: Self =
            serde_json::from_str(text).map_err(|_| HandoffError::InvalidDocument)?;

        document.reproduce()?;

        Ok(document)
    }

    pub fn to_json(&self) -> Result<String, HandoffError> {
        self.reproduce()?;

        let text =
            serde_json::to_string_pretty(self).map_err(|_| HandoffError::InvalidDocument)? + "\n";

        if text.len() > MAX_DOCUMENT_BYTES {
            return Err(HandoffError::InvalidDocument);
        }

        Ok(text)
    }

    pub fn reproduce(&self) -> Result<PaperProposal, HandoffError> {
        if self.schema != SCHEMA
            || self.environment != "paper"
            || self.venue != "planck"
            || self.purpose != "controlled-scenario"
            || self.instruction != "post-only-gtc"
            || self.side != "buy"
            || self.input_mode != "recorded-replay"
            || self.model_version != MODEL_VERSION
        {
            return Err(HandoffError::InvalidDocument);
        }

        let dataset = RecordedDataset::load(self.source.to_domain()?, &self.recorded_csv)?;

        let sequence: u64 = number(&self.selected_sequence)?;

        let index = dataset
            .records()
            .iter()
            .position(|record| record.quote.sequence() == sequence)
            .ok_or(HandoffError::InconsistentProposal)?;

        let run = RunScope {
            run_id: self.scope.run_id.clone(),
            account_id: self.scope.account_id.clone(),
        };

        let proposal = match propose_at(&dataset, index, &run, self.configuration.to_domain()?)? {
            Decision::Proposed(proposal) => *proposal,
            Decision::Skipped(_) => {
                return Err(HandoffError::InconsistentProposal);
            }
        };

        if self.proposal_id != proposal.context().proposal_id
            || number::<u64>(&self.quantity_lots)? != proposal.quantity_lots()
            || number::<i64>(&self.limit_price_ticks)? != proposal.limit_price_ticks()
            || number::<u64>(&self.created_at_ns)? != proposal.context().created_at_ns
            || number::<u64>(&self.valid_until_ns)? != proposal.context().valid_until_ns
        {
            return Err(HandoffError::InconsistentProposal);
        }

        Ok(proposal)
    }

    pub fn reproduce_for(
        &self,
        expected_run: &str,
        expected_account: &str,
    ) -> Result<PaperProposal, HandoffError> {
        if self.scope.run_id != expected_run || self.scope.account_id != expected_account {
            return Err(HandoffError::WrongScope);
        }

        self.reproduce()
    }
}

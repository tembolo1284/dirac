//! Paper-only request binding.
//!
//! No approval, allocation or transport.

#![forbid(unsafe_code)]

pub mod binding;
pub mod intent;

use std::error::Error;
use std::fmt;

pub use binding::{ExecutionIds, Mapping, ReplayClock, bind, bind_json};
pub use intent::PlanckPaperIntent;

#[derive(Debug)]
pub enum IntakeError {
    InvalidArtifact(String),
    WrongScope,
    WrongRun,
    InstrumentMismatch,
    UnitMismatch,
    SpecVersionMismatch,
    WireRange,
    Freshness(dirac_paper_proposal::freshness::FreshnessError),
    Dependency(String),
}

impl fmt::Display for IntakeError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "Planck paper intake error: {self:?}")
    }
}

impl Error for IntakeError {}

pub(crate) fn dependency(error: impl fmt::Display) -> IntakeError {
    IntakeError::Dependency(error.to_string())
}

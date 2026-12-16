//! Identified basis proposals and a bounded offline review registry.
//!
//! This crate does not issue risk approvals or submit orders.

pub mod proposal;
pub mod registry;
pub mod validation;

use std::error::Error;
use std::fmt;

use dirac_rv::RvError;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum IntentError {
    InvalidContext,
    Basis(RvError),
    NotCandidate,
    InconsistentProposal,
    WrongAccount,
    FutureCreationTime,
    Expired,
    TooOld,
    InvalidCapacity,
    CapacityReached,
    IdentifierConflict,
    UnknownProposal,
    InvalidTransition,
}

impl fmt::Display for IntentError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Basis(error) => write!(f, "basis validation failed: {error}"),
            other => {
                let message = match other {
                    Self::InvalidContext => "invalid proposal context",
                    Self::NotCandidate => "basis analysis does not meet the candidate threshold",
                    Self::InconsistentProposal => {
                        "proposal differs from its recorded analysis inputs"
                    }
                    Self::WrongAccount => "proposal account scope does not match",
                    Self::FutureCreationTime => "proposal creation time exceeds review time",
                    Self::Expired => "proposal validity window has ended",
                    Self::TooOld => "proposal exceeds the permitted review age",
                    Self::InvalidCapacity => "registry capacity must be positive",
                    Self::CapacityReached => "review registry is full",
                    Self::IdentifierConflict => "proposal identifier already has different content",
                    Self::UnknownProposal => "proposal is not registered",
                    Self::InvalidTransition => "invalid review registry state transition",
                    Self::Basis(_) => unreachable!(),
                };

                f.write_str(message)
            }
        }
    }
}

impl Error for IntentError {
    fn source(&self) -> Option<&(dyn Error + 'static)> {
        match self {
            Self::Basis(error) => Some(error),
            _ => None,
        }
    }
}

impl From<RvError> for IntentError {
    fn from(error: RvError) -> Self {
        Self::Basis(error)
    }
}

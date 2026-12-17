//! Identified basis proposals and a bounded offline review registry.
//!
//! This crate does not issue risk approvals or submit orders.

pub mod costed;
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
            Self::Basis(error) => {
                write!(f, "basis validation failed: {error}")
            }
            Self::InvalidContext => f.write_str("invalid proposal context"),
            Self::NotCandidate => {
                f.write_str("basis analysis does not meet the candidate threshold")
            }
            Self::InconsistentProposal => {
                f.write_str("proposal differs from its recorded analysis inputs")
            }
            Self::WrongAccount => f.write_str("proposal account scope does not match"),
            Self::FutureCreationTime => f.write_str("proposal creation time exceeds review time"),
            Self::Expired => f.write_str("proposal validity window has ended"),
            Self::TooOld => f.write_str("proposal exceeds the permitted review age"),
            Self::InvalidCapacity => f.write_str("registry capacity must be positive"),
            Self::CapacityReached => f.write_str("review registry is full"),
            Self::IdentifierConflict => {
                f.write_str("proposal identifier already has different content")
            }
            Self::UnknownProposal => f.write_str("proposal is not registered"),
            Self::InvalidTransition => f.write_str("invalid review registry state transition"),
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

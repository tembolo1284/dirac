//! Bounded in-memory duplicate protection for offline review.
//!
//! Entries are retained for the lifetime of the registry.
//! Restart persistence and execution idempotency are not provided.

use std::collections::HashMap;

use crate::IntentError;
use crate::proposal::BasisProposal;
use crate::validation::ReviewPolicy;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ReviewState {
    Registered,
    Reserved,
    InReview,
    Closed,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Registration {
    Inserted,
    AlreadyPresent,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RegistryEntry {
    pub proposal: BasisProposal,
    pub state: ReviewState,
}

pub struct ReviewRegistry {
    capacity: usize,
    entries: HashMap<String, RegistryEntry>,
}

impl ReviewRegistry {
    pub fn new(capacity: usize) -> Result<Self, IntentError> {
        if capacity == 0 {
            return Err(IntentError::InvalidCapacity);
        }

        Ok(Self {
            capacity,
            entries: HashMap::new(),
        })
    }

    pub fn len(&self) -> usize {
        self.entries.len()
    }

    pub fn is_empty(&self) -> bool {
        self.entries.is_empty()
    }

    pub fn get(&self, proposal_id: &str) -> Option<&RegistryEntry> {
        self.entries.get(proposal_id)
    }

    pub fn register(&mut self, proposal: BasisProposal) -> Result<Registration, IntentError> {
        proposal.validate_integrity()?;

        let id = &proposal.context.proposal_id;

        if let Some(existing) = self.entries.get(id) {
            return if existing.proposal == proposal {
                Ok(Registration::AlreadyPresent)
            } else {
                Err(IntentError::IdentifierConflict)
            };
        }

        if self.entries.len() >= self.capacity {
            return Err(IntentError::CapacityReached);
        }

        self.entries.insert(
            id.clone(),
            RegistryEntry {
                proposal,
                state: ReviewState::Registered,
            },
        );

        Ok(Registration::Inserted)
    }

    pub fn reserve(
        &mut self,
        proposal_id: &str,
        policy: ReviewPolicy<'_>,
    ) -> Result<(), IntentError> {
        let entry = self
            .entries
            .get_mut(proposal_id)
            .ok_or(IntentError::UnknownProposal)?;

        if entry.state != ReviewState::Registered {
            return Err(IntentError::InvalidTransition);
        }

        entry.proposal.validate_for_review(policy)?;
        entry.state = ReviewState::Reserved;

        Ok(())
    }

    /// Release work before a reviewer has started processing it.
    pub fn release(&mut self, proposal_id: &str) -> Result<(), IntentError> {
        let entry = self
            .entries
            .get_mut(proposal_id)
            .ok_or(IntentError::UnknownProposal)?;

        if entry.state != ReviewState::Reserved {
            return Err(IntentError::InvalidTransition);
        }

        entry.state = ReviewState::Registered;
        Ok(())
    }

    /// Revalidate immediately before local review processing begins.
    pub fn begin_review(
        &mut self,
        proposal_id: &str,
        policy: ReviewPolicy<'_>,
    ) -> Result<(), IntentError> {
        let entry = self
            .entries
            .get_mut(proposal_id)
            .ok_or(IntentError::UnknownProposal)?;

        if entry.state != ReviewState::Reserved {
            return Err(IntentError::InvalidTransition);
        }

        entry.proposal.validate_for_review(policy)?;
        entry.state = ReviewState::InReview;

        Ok(())
    }

    /// Stop processing while retaining the identifier as a tombstone.
    ///
    /// Closing is idempotent and carries no approval meaning.
    pub fn close(&mut self, proposal_id: &str) -> Result<(), IntentError> {
        let entry = self
            .entries
            .get_mut(proposal_id)
            .ok_or(IntentError::UnknownProposal)?;

        entry.state = ReviewState::Closed;
        Ok(())
    }
}

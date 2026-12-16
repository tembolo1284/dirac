//! Proposal integrity and eligibility for offline risk-review routing.

use dirac_rv::basis::BasisAnalysis;
use dirac_rv::instrument::validate_basis_pair;

use crate::IntentError;
use crate::proposal::{BasisProposal, BasisSnapshot, ProposalContext};

#[derive(Debug, Clone, Copy)]
pub struct ReviewPolicy<'a> {
    pub account_scope: &'a str,
    pub now_ns: u64,
    pub max_proposal_age_ns: u64,
}

pub(crate) fn validate_context(
    context: &ProposalContext,
    snapshot: &BasisSnapshot,
) -> Result<(), IntentError> {
    let identifiers_valid = [
        context.proposal_id.as_str(),
        context.strategy_id.as_str(),
        context.account_scope.as_str(),
    ]
    .iter()
    .all(|value| !value.is_empty() && value.is_ascii() && !value.chars().any(char::is_whitespace));

    if !identifiers_valid
        || context.created_at_ns != snapshot.config.now_ns
        || context.valid_until_ns <= context.created_at_ns
    {
        return Err(IntentError::InvalidContext);
    }

    let expiry_ns = validate_basis_pair(&snapshot.spot, &snapshot.future)?;

    if context.valid_until_ns > expiry_ns {
        return Err(IntentError::InvalidContext);
    }

    Ok(())
}

impl BasisProposal {
    /// Recompute the original candidate from the recorded inputs.
    ///
    /// This checks internal consistency. It does not authenticate the
    /// producer or establish that market observations are genuine.
    pub fn validate_integrity(&self) -> Result<(), IntentError> {
        validate_context(&self.context, &self.snapshot)?;

        match self.snapshot.analyze_at(self.context.created_at_ns)? {
            BasisAnalysis::Candidate(recomputed) if recomputed == self.candidate => Ok(()),
            _ => Err(IntentError::InconsistentProposal),
        }
    }

    /// Check whether this proposal may enter offline risk review.
    ///
    /// This is not a risk approval or permission to submit orders.
    /// Current inventory, working orders, margin, and refreshed market
    /// data remain responsibilities of later integration components.
    pub fn validate_for_review(&self, policy: ReviewPolicy<'_>) -> Result<(), IntentError> {
        self.validate_integrity()?;

        if self.context.account_scope != policy.account_scope {
            return Err(IntentError::WrongAccount);
        }

        let age_ns = policy
            .now_ns
            .checked_sub(self.context.created_at_ns)
            .ok_or(IntentError::FutureCreationTime)?;

        if policy.now_ns >= self.context.valid_until_ns {
            return Err(IntentError::Expired);
        }

        if age_ns > policy.max_proposal_age_ns {
            return Err(IntentError::TooOld);
        }

        match self.snapshot.analyze_at(policy.now_ns)? {
            BasisAnalysis::Candidate(_) => Ok(()),
            BasisAnalysis::BelowThreshold(_) => Err(IntentError::NotCandidate),
        }
    }
}

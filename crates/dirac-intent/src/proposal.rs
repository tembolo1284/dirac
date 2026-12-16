//! Proposal identity and reproducible basis-analysis inputs.

use dirac_rv::basis::{
    BasisAnalysis, BasisConfig, CarryCosts, SpreadProposal, analyze_cash_and_carry,
};
use dirac_rv::instrument::InstrumentSpec;
use dirac_rv::market::MarketQuote;

use crate::IntentError;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ProposalContext {
    /// Assigned by the producer and retained across retries.
    pub proposal_id: String,
    pub strategy_id: String,
    /// Explicit routing scope, not an authorization credential.
    pub account_scope: String,
    pub created_at_ns: u64,
    /// Exclusive upper bound: review time must be less than this.
    pub valid_until_ns: u64,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BasisSnapshot {
    pub spot: InstrumentSpec,
    pub future: InstrumentSpec,
    pub spot_market: MarketQuote,
    pub futures_market: MarketQuote,
    pub config: BasisConfig,
    pub costs: CarryCosts,
}

impl BasisSnapshot {
    pub(crate) fn analyze_at(&self, now_ns: u64) -> Result<BasisAnalysis, IntentError> {
        let config = BasisConfig {
            now_ns,
            ..self.config
        };

        Ok(analyze_cash_and_carry(
            &self.spot,
            &self.future,
            &self.spot_market,
            &self.futures_market,
            config,
            self.costs,
        )?)
    }
}

/// Reproducible economic proposal for later independent review.
///
/// Public fields support inspection and future serialization.
/// Consumers must validate the proposal before using it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BasisProposal {
    pub context: ProposalContext,
    pub snapshot: BasisSnapshot,
    pub candidate: SpreadProposal,
}

/// Build a proposal only when the recorded analysis meets its threshold.
pub fn build_basis_proposal(
    context: ProposalContext,
    snapshot: BasisSnapshot,
) -> Result<BasisProposal, IntentError> {
    crate::validation::validate_context(&context, &snapshot)?;

    let candidate = match snapshot.analyze_at(context.created_at_ns)? {
        BasisAnalysis::Candidate(candidate) => candidate,
        BasisAnalysis::BelowThreshold(_) => {
            return Err(IntentError::NotCandidate);
        }
    };

    Ok(BasisProposal {
        context,
        snapshot,
        candidate,
    })
}

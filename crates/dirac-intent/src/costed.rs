//! Basis proposals bound to reproducible carry-cost assumptions.

use dirac_rv::basis::{BasisAnalysis, BasisConfig, CarryCosts, analyze_cash_and_carry};
use dirac_rv::carry::{CostEstimate, CostInputs, estimate_costs};
use dirac_rv::instrument::InstrumentSpec;
use dirac_rv::market::MarketQuote;

use crate::IntentError;
use crate::proposal::{BasisProposal, BasisSnapshot, ProposalContext, build_basis_proposal};
use crate::validation::ReviewPolicy;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct CostAssumptions {
    pub financed_spot_quote_atoms: u128,
    pub collateral_quote_atoms: u128,
    pub spot_entry_fee_bps: u32,
    pub futures_entry_fee_bps: u32,
    pub annual_financing_bps: u64,
    pub annual_spot_cash_hurdle_bps: u64,
    pub annual_collateral_hurdle_bps: u64,
    pub exit_reserve_quote_atoms: u128,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CostedBasisInputs {
    pub spot: InstrumentSpec,
    pub future: InstrumentSpec,
    pub spot_market: MarketQuote,
    pub futures_market: MarketQuote,
    pub config: BasisConfig,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CostedBasisProposal {
    pub proposal: BasisProposal,
    pub assumptions: CostAssumptions,
    pub estimate: CostEstimate,
}

fn estimate_from_snapshot(
    snapshot: &BasisSnapshot,
    assumptions: CostAssumptions,
) -> Result<CostEstimate, IntentError> {
    // Obtain matched sizing and notionals without imposing costs first.
    let analysis = analyze_cash_and_carry(
        &snapshot.spot,
        &snapshot.future,
        &snapshot.spot_market,
        &snapshot.futures_market,
        snapshot.config,
        CarryCosts::default(),
    )?;

    let metrics = match analysis {
        BasisAnalysis::Candidate(candidate) => candidate.metrics,
        BasisAnalysis::BelowThreshold(metrics) => metrics,
    };

    Ok(estimate_costs(CostInputs {
        spot_entry_notional: metrics.spot_purchase_quote_atoms,
        futures_entry_notional: metrics.futures_sale_notional_quote_atoms,
        financed_spot_quote_atoms: assumptions.financed_spot_quote_atoms,
        collateral_quote_atoms: assumptions.collateral_quote_atoms,
        holding_period_ns: metrics.remaining_ns,
        spot_entry_fee_bps: assumptions.spot_entry_fee_bps,
        futures_entry_fee_bps: assumptions.futures_entry_fee_bps,
        annual_financing_bps: assumptions.annual_financing_bps,
        annual_spot_cash_hurdle_bps: assumptions.annual_spot_cash_hurdle_bps,
        annual_collateral_hurdle_bps: assumptions.annual_collateral_hurdle_bps,
        exit_reserve_quote_atoms: assumptions.exit_reserve_quote_atoms,
    })?)
}

pub fn build_costed_basis_proposal(
    context: ProposalContext,
    inputs: CostedBasisInputs,
    assumptions: CostAssumptions,
) -> Result<CostedBasisProposal, IntentError> {
    let mut snapshot = BasisSnapshot {
        spot: inputs.spot,
        future: inputs.future,
        spot_market: inputs.spot_market,
        futures_market: inputs.futures_market,
        config: inputs.config,
        costs: CarryCosts::default(),
    };

    let estimate = estimate_from_snapshot(&snapshot, assumptions)?;
    snapshot.costs = estimate.carry_costs;

    let proposal = build_basis_proposal(context, snapshot)?;

    Ok(CostedBasisProposal {
        proposal,
        assumptions,
        estimate,
    })
}

impl CostedBasisProposal {
    /// Reproduce both the costs and the resulting spread proposal.
    ///
    /// This establishes internal consistency, not source authenticity.
    pub fn validate_integrity(&self) -> Result<(), IntentError> {
        self.proposal.validate_integrity()?;

        let recomputed = estimate_from_snapshot(&self.proposal.snapshot, self.assumptions)?;

        if recomputed != self.estimate || recomputed.carry_costs != self.proposal.snapshot.costs {
            return Err(IntentError::InconsistentProposal);
        }

        Ok(())
    }

    pub fn validate_for_review(&self, policy: ReviewPolicy<'_>) -> Result<(), IntentError> {
        self.validate_integrity()?;
        self.proposal.validate_for_review(policy)
    }
}

#[path = "../examples/support/mod.rs"]
mod support;

use dirac_intent::IntentError;
use dirac_intent::costed::build_costed_basis_proposal;
use dirac_intent::validation::ReviewPolicy;
use dirac_rv::RvError;

#[test]
fn derives_costs_from_matched_notionals_and_expiry() {
    let (context, inputs, assumptions) = support::scenario();

    let costed = build_costed_basis_proposal(context, inputs, assumptions).unwrap();

    costed.validate_integrity().unwrap();

    let metrics = &costed.proposal.candidate.metrics;

    assert_eq!(metrics.spot_lots, 10);
    assert_eq!(metrics.futures_contracts, 1);
    assert_eq!(metrics.spot_purchase_quote_atoms, 100_000);
    assert_eq!(metrics.futures_sale_notional_quote_atoms, 102_000);
    assert_eq!(metrics.gross_spread_quote_atoms, 2_000);
    assert_eq!(costed.estimate.borrowed_spot_interest, 987);
    assert_eq!(costed.estimate.spot_cash_opportunity_cost, 198);
    assert_eq!(costed.estimate.carry_costs.total().unwrap(), 1_610);
    assert_eq!(metrics.estimated_net_quote_atoms, 390);
}

#[test]
fn changed_rate_assumptions_are_detected() {
    let (context, inputs, assumptions) = support::scenario();

    let mut costed = build_costed_basis_proposal(context, inputs, assumptions).unwrap();

    costed.assumptions.annual_financing_bps += 100;

    assert_eq!(
        costed.validate_integrity(),
        Err(IntentError::InconsistentProposal)
    );
}

#[test]
fn changed_estimate_is_detected() {
    let (context, inputs, assumptions) = support::scenario();

    let mut costed = build_costed_basis_proposal(context, inputs, assumptions).unwrap();

    costed.estimate.borrowed_spot_interest += 1;

    assert_eq!(
        costed.validate_integrity(),
        Err(IntentError::InconsistentProposal)
    );
}

#[test]
fn financing_cannot_exceed_the_spot_purchase() {
    let (context, inputs, mut assumptions) = support::scenario();

    assumptions.financed_spot_quote_atoms = 100_001;

    assert_eq!(
        build_costed_basis_proposal(context, inputs, assumptions),
        Err(IntentError::Basis(RvError::InvalidConfiguration))
    );
}

#[test]
fn expensive_financing_can_remove_the_candidate() {
    let (context, inputs, mut assumptions) = support::scenario();

    assumptions.annual_financing_bps = 5_000;

    assert_eq!(
        build_costed_basis_proposal(context, inputs, assumptions),
        Err(IntentError::NotCandidate)
    );
}

#[test]
fn derived_holding_period_changes_costs() {
    let (context, mut inputs, assumptions) = support::scenario();

    inputs.future.kind = dirac_rv::instrument::InstrumentKind::LinearDatedFuture {
        expiry_ns: support::NOW_NS + 30 * 86_400 * 1_000_000_000,
    };

    let costed = build_costed_basis_proposal(context, inputs, assumptions).unwrap();

    assert_eq!(costed.estimate.borrowed_spot_interest, 329);
    assert_eq!(costed.estimate.spot_cash_opportunity_cost, 66);
    assert_eq!(costed.estimate.carry_costs.collateral_opportunity_cost, 25);
    assert_eq!(costed.estimate.carry_costs.total().unwrap(), 771);
}

#[test]
fn review_checks_the_bound_proposal() {
    let (context, inputs, assumptions) = support::scenario();

    let costed = build_costed_basis_proposal(context, inputs, assumptions).unwrap();

    costed
        .validate_for_review(ReviewPolicy {
            account_scope: support::ACCOUNT,
            now_ns: support::NOW_NS + 100,
            max_proposal_age_ns: 1_000,
        })
        .unwrap();

    assert_eq!(
        costed.validate_for_review(ReviewPolicy {
            account_scope: support::ACCOUNT,
            now_ns: costed.proposal.context.valid_until_ns,
            max_proposal_age_ns: u64::MAX,
        }),
        Err(IntentError::Expired)
    );
}

#[test]
fn wrong_account_is_rejected() {
    let (context, inputs, assumptions) = support::scenario();

    let costed = build_costed_basis_proposal(context, inputs, assumptions).unwrap();

    assert_eq!(
        costed.validate_for_review(ReviewPolicy {
            account_scope: "wrong-account",
            now_ns: support::NOW_NS,
            max_proposal_age_ns: 1_000,
        }),
        Err(IntentError::WrongAccount)
    );
}

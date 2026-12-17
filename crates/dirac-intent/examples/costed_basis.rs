mod support;

use std::error::Error;

use dirac_intent::costed::build_costed_basis_proposal;
use dirac_intent::registry::ReviewRegistry;
use dirac_intent::validation::ReviewPolicy;

fn main() -> Result<(), Box<dyn Error>> {
    let (context, inputs, assumptions) = support::scenario();

    let costed = build_costed_basis_proposal(context, inputs, assumptions)?;

    let policy = ReviewPolicy {
        account_scope: support::ACCOUNT,
        now_ns: support::NOW_NS + 100,
        max_proposal_age_ns: 100_000_000,
    };

    costed.validate_for_review(policy)?;

    let metrics = &costed.proposal.candidate.metrics;

    println!("proposal: {}", costed.proposal.context.proposal_id);
    println!(
        "matched lots: spot={} future={}",
        metrics.spot_lots, metrics.futures_contracts
    );
    println!(
        "gross spread: {} quote atoms",
        metrics.gross_spread_quote_atoms
    );
    println!(
        "borrowed interest: {} quote atoms",
        costed.estimate.borrowed_spot_interest
    );
    println!(
        "spot capital hurdle: {} quote atoms",
        costed.estimate.spot_cash_opportunity_cost
    );
    println!(
        "total estimated cost: {} quote atoms",
        costed.estimate.carry_costs.total()?
    );
    println!(
        "estimated economic surplus: {} quote atoms",
        metrics.estimated_net_quote_atoms
    );

    // Keep `costed` available as the full provenance record.
    // The existing registry retains only the inner basis proposal.
    let proposal_id = costed.proposal.context.proposal_id.clone();
    let mut registry = ReviewRegistry::new(16)?;

    registry.register(costed.proposal.clone())?;

    costed.validate_for_review(policy)?;
    registry.reserve(&proposal_id, policy)?;

    costed.validate_for_review(policy)?;
    registry.begin_review(&proposal_id, policy)?;

    println!("cost assumptions and candidate reproduced successfully");
    println!("offline review started; no approval or order was issued");

    Ok(())
}

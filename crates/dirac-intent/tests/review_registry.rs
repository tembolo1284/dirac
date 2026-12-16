use dirac_core::Quote;
use dirac_intent::IntentError;
use dirac_intent::proposal::{BasisProposal, BasisSnapshot, ProposalContext, build_basis_proposal};
use dirac_intent::registry::{Registration, ReviewRegistry, ReviewState};
use dirac_intent::validation::ReviewPolicy;
use dirac_rv::RvError;
use dirac_rv::basis::{BasisConfig, CarryCosts, YEAR_NS};
use dirac_rv::instrument::{InstrumentKind, InstrumentSpec};
use dirac_rv::market::MarketQuote;

const NOW: u64 = 1_000_000;
const ACCOUNT: &str = "offline-test-account";

fn proposal(id: &str) -> BasisProposal {
    let spot = InstrumentSpec {
        id: "TEST-SPOT".into(),
        base_asset: "BTC".into(),
        quote_asset: "USD".into(),
        base_atoms_per_unit: 100,
        quote_atoms_per_unit: 100,
        base_atoms_per_lot: 1,
        price_tick_quote_atoms: 1,
        kind: InstrumentKind::Spot,
    };

    let future = InstrumentSpec {
        id: "TEST-FUTURE".into(),
        base_atoms_per_lot: 10,
        kind: InstrumentKind::LinearDatedFuture {
            expiry_ns: NOW + YEAR_NS,
        },
        ..spot.clone()
    };

    let snapshot = BasisSnapshot {
        spot_market: MarketQuote {
            instrument_id: spot.id.clone(),
            quote: Quote::new(1, NOW, 9_999, 10_000, 100, 100).unwrap(),
            synchronized: true,
        },
        futures_market: MarketQuote {
            instrument_id: future.id.clone(),
            quote: Quote::new(1, NOW, 10_200, 10_201, 10, 10).unwrap(),
            synchronized: true,
        },
        spot,
        future,
        config: BasisConfig {
            futures_contracts: 1,
            now_ns: NOW,
            max_quote_age_ns: 10_000,
            max_quote_skew_ns: 1_000,
            min_remaining_ns: 1_000,
            min_net_profit_quote_atoms: 1,
        },
        costs: CarryCosts {
            financing: 10,
            ..CarryCosts::default()
        },
    };

    build_basis_proposal(
        ProposalContext {
            proposal_id: id.into(),
            strategy_id: "basis-v1".into(),
            account_scope: ACCOUNT.into(),
            created_at_ns: NOW,
            valid_until_ns: NOW + 5_000,
        },
        snapshot,
    )
    .unwrap()
}

fn policy(now_ns: u64) -> ReviewPolicy<'static> {
    ReviewPolicy {
        account_scope: ACCOUNT,
        now_ns,
        max_proposal_age_ns: 10_000,
    }
}

#[test]
fn candidate_is_reproducible() {
    let proposal = proposal("p1");

    proposal.validate_integrity().unwrap();

    assert_eq!(proposal.candidate.metrics.spot_lots, 10);
    assert_eq!(proposal.candidate.metrics.futures_contracts, 1);
    assert_eq!(proposal.candidate.metrics.estimated_net_quote_atoms, 10);
}

#[test]
fn changed_candidate_fails_integrity() {
    let mut proposal = proposal("p1");
    proposal.candidate.legs[0].lots += 1;

    assert_eq!(
        proposal.validate_integrity(),
        Err(IntentError::InconsistentProposal)
    );
}

#[test]
fn changed_costs_fail_integrity() {
    let mut proposal = proposal("p1");
    proposal.snapshot.costs.financing += 1;

    assert_eq!(
        proposal.validate_integrity(),
        Err(IntentError::InconsistentProposal)
    );
}

#[test]
fn review_checks_account_time_and_age() {
    let proposal = proposal("p1");

    assert_eq!(
        proposal.validate_for_review(ReviewPolicy {
            account_scope: "other-account",
            ..policy(NOW)
        }),
        Err(IntentError::WrongAccount)
    );

    assert_eq!(
        proposal.validate_for_review(policy(NOW - 1)),
        Err(IntentError::FutureCreationTime)
    );

    assert_eq!(
        proposal.validate_for_review(policy(NOW + 5_000)),
        Err(IntentError::Expired)
    );

    assert_eq!(
        proposal.validate_for_review(ReviewPolicy {
            max_proposal_age_ns: 10,
            ..policy(NOW + 11)
        }),
        Err(IntentError::TooOld)
    );
}

#[test]
fn recorded_quotes_can_expire_before_proposal_deadline() {
    let mut proposal = proposal("p1");

    // This configuration change does not alter the original candidate.
    proposal.snapshot.config.max_quote_age_ns = 100;
    proposal.validate_integrity().unwrap();

    assert_eq!(
        proposal.validate_for_review(policy(NOW + 101)),
        Err(IntentError::Basis(RvError::StaleQuote))
    );
}

#[test]
fn invalid_context_is_rejected() {
    let existing = proposal("p1");
    let mut context = existing.context;
    context.created_at_ns += 1;

    assert_eq!(
        build_basis_proposal(context, existing.snapshot),
        Err(IntentError::InvalidContext)
    );
}

#[test]
fn noncandidate_does_not_become_a_proposal() {
    let existing = proposal("p1");
    let mut snapshot = existing.snapshot;
    snapshot.costs.financing = 100;

    assert_eq!(
        build_basis_proposal(existing.context, snapshot),
        Err(IntentError::NotCandidate)
    );
}

#[test]
fn identical_registration_is_idempotent() {
    let mut registry = ReviewRegistry::new(2).unwrap();
    let proposal = proposal("p1");

    assert_eq!(
        registry.register(proposal.clone()),
        Ok(Registration::Inserted)
    );
    assert_eq!(
        registry.register(proposal),
        Ok(Registration::AlreadyPresent)
    );
    assert_eq!(registry.len(), 1);
}

#[test]
fn same_identifier_with_different_content_is_rejected() {
    let mut registry = ReviewRegistry::new(2).unwrap();
    let original = proposal("p1");
    let mut different = original.clone();
    different.context.strategy_id = "different-strategy".into();

    registry.register(original).unwrap();

    assert_eq!(
        registry.register(different),
        Err(IntentError::IdentifierConflict)
    );
}

#[test]
fn reservation_is_exclusive_and_can_be_released() {
    let mut registry = ReviewRegistry::new(2).unwrap();
    registry.register(proposal("p1")).unwrap();

    registry.reserve("p1", policy(NOW)).unwrap();

    assert_eq!(
        registry.reserve("p1", policy(NOW)),
        Err(IntentError::InvalidTransition)
    );

    registry.release("p1").unwrap();
    registry.reserve("p1", policy(NOW)).unwrap();
}

#[test]
fn failed_revalidation_does_not_advance_state() {
    let mut registry = ReviewRegistry::new(2).unwrap();
    registry.register(proposal("p1")).unwrap();

    registry.reserve("p1", policy(NOW)).unwrap();

    assert_eq!(
        registry.begin_review("p1", policy(NOW + 5_000)),
        Err(IntentError::Expired)
    );

    assert_eq!(registry.get("p1").unwrap().state, ReviewState::Reserved);
}

#[test]
fn review_cannot_be_released_or_restarted() {
    let mut registry = ReviewRegistry::new(2).unwrap();
    registry.register(proposal("p1")).unwrap();

    registry.reserve("p1", policy(NOW)).unwrap();
    registry.begin_review("p1", policy(NOW)).unwrap();

    assert_eq!(registry.release("p1"), Err(IntentError::InvalidTransition));

    registry.close("p1").unwrap();
    registry.close("p1").unwrap();

    assert_eq!(
        registry.reserve("p1", policy(NOW)),
        Err(IntentError::InvalidTransition)
    );
}

#[test]
fn closed_entries_retain_duplicate_protection_and_capacity() {
    let mut registry = ReviewRegistry::new(1).unwrap();
    let original = proposal("p1");

    registry.register(original.clone()).unwrap();
    registry.close("p1").unwrap();

    assert_eq!(
        registry.register(original),
        Ok(Registration::AlreadyPresent)
    );
    assert_eq!(
        registry.register(proposal("p2")),
        Err(IntentError::CapacityReached)
    );
}

#[test]
fn unknown_proposals_and_zero_capacity_are_rejected() {
    assert!(matches!(
        ReviewRegistry::new(0),
        Err(IntentError::InvalidCapacity)
    ));

    let mut registry = ReviewRegistry::new(1).unwrap();

    assert!(registry.is_empty());
    assert_eq!(
        registry.reserve("missing", policy(NOW)),
        Err(IntentError::UnknownProposal)
    );
}

#[path = "../fixtures/day.rs"]
mod fixtures;

use dirac_paper_proposal::freshness::{FreshnessError, check_replay, require_live_source};

#[test]
fn historical_reproduction_uses_recorded_time() {
    let proposal = fixtures::fixture(2).reproduce().unwrap();

    assert_eq!(
        check_replay(&proposal, proposal.context().created_at_ns, 1_000_000_000),
        Ok(())
    );

    assert!(fixtures::fixture(2).reproduce().is_ok());
}

#[test]
fn source_age_can_be_stale_even_when_receipt_age_is_zero() {
    let proposal = fixtures::fixture(2).reproduce().unwrap();

    assert_eq!(
        check_replay(&proposal, proposal.context().created_at_ns, 999_999),
        Err(FreshnessError::StaleInput)
    );
}

#[test]
fn replay_rejects_old_input_clock_rollback_and_exclusive_expiry() {
    let proposal = fixtures::fixture(2).reproduce().unwrap();
    let created = proposal.context().created_at_ns;

    assert_eq!(
        check_replay(&proposal, created - 1, u64::MAX),
        Err(FreshnessError::ClockBeforeInput)
    );

    assert_eq!(
        check_replay(&proposal, created + 2_000_000_000, 1_000_000_000),
        Err(FreshnessError::StaleInput)
    );

    let expiry = proposal.context().valid_until_ns;

    assert_eq!(check_replay(&proposal, expiry - 1, u64::MAX), Ok(()));

    assert_eq!(
        check_replay(&proposal, expiry, u64::MAX),
        Err(FreshnessError::Expired)
    );
}

#[test]
fn changing_clock_never_turns_recorded_input_into_live_input() {
    let proposal = fixtures::fixture(2).reproduce().unwrap();

    assert_eq!(
        require_live_source(&proposal),
        Err(FreshnessError::RecordedInputNotLive)
    );
}

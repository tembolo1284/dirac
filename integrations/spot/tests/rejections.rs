#[path = "../fixtures/mod.rs"]
mod fixtures;

use fixtures::{NOW, NOW_NS, PORTFOLIO, SECOND_NS, TempJournal, clock, fixture, make_bound};

use dirac_spot_bridge::{BridgeError, ReviewClock, SpotSide};

use pauli_core::ClientOrderId;
use riskrt_crypto::Asset;
use riskrt_pauli::durable::DurableReviewer;

#[test]
fn kill_switch_blocks_reservation() {
    let temporary = TempJournal::default();
    let mut fixture = fixture();
    fixture.policy.enabled = false;

    let mut reviewer = DurableReviewer::create(temporary.path(), PORTFOLIO, 16).unwrap();

    let sequence = reviewer.last_sequence();

    let result = fixture.bound.reserve(
        &mut reviewer,
        &fixture.policy,
        &fixture.snapshot,
        ClientOrderId::new("approval-kill-switch").unwrap(),
        clock(),
    );

    assert!(matches!(result, Err(BridgeError::Risk(_))));
    assert_eq!(reviewer.last_sequence(), sequence);
}

#[test]
fn wrong_snapshot_portfolio_is_rejected() {
    let temporary = TempJournal::default();
    let mut fixture = fixture();

    fixture.snapshot.portfolio_id = "22222222-2222-2222-2222-222222222222".into();

    let mut reviewer = DurableReviewer::create(temporary.path(), PORTFOLIO, 16).unwrap();

    let sequence = reviewer.last_sequence();

    assert!(
        fixture
            .bound
            .reserve(
                &mut reviewer,
                &fixture.policy,
                &fixture.snapshot,
                ClientOrderId::new("approval-wrong-account").unwrap(),
                clock(),
            )
            .is_err()
    );

    assert_eq!(reviewer.last_sequence(), sequence);
}

#[test]
fn stale_snapshot_blocks_review_with_fresh_proposal() {
    let temporary = TempJournal::default();
    let mut fixture = fixture();

    fixture.snapshot.observed_at = NOW - 20;

    let mut reviewer = DurableReviewer::create(temporary.path(), PORTFOLIO, 16).unwrap();

    let sequence = reviewer.last_sequence();

    assert!(
        fixture
            .bound
            .reserve(
                &mut reviewer,
                &fixture.policy,
                &fixture.snapshot,
                ClientOrderId::new("approval-stale").unwrap(),
                clock(),
            )
            .is_err()
    );

    assert_eq!(reviewer.last_sequence(), sequence);
}

#[test]
fn risk_unit_mismatch_is_rejected() {
    let temporary = TempJournal::default();
    let mut fixture = fixture();

    // Make the risk policy and snapshot agree with each other,
    // but disagree with the immutable Pauli intent.
    fixture
        .policy
        .products
        .get_mut(&Asset::Btc)
        .unwrap()
        .units
        .quantity_scale = 7;

    fixture
        .snapshot
        .assets
        .get_mut(&Asset::Btc)
        .unwrap()
        .units
        .quantity_scale = 7;

    let mut reviewer = DurableReviewer::create(temporary.path(), PORTFOLIO, 16).unwrap();

    let sequence = reviewer.last_sequence();

    assert!(
        fixture
            .bound
            .reserve(
                &mut reviewer,
                &fixture.policy,
                &fixture.snapshot,
                ClientOrderId::new("approval-units").unwrap(),
                clock(),
            )
            .is_err()
    );

    assert_eq!(reviewer.last_sequence(), sequence);
}

#[test]
fn changed_order_cannot_consume_the_original_reservation() {
    let temporary = TempJournal::default();
    let fixture = fixture();
    let approval_id = ClientOrderId::new("approval-original").unwrap();

    let mut reviewer = DurableReviewer::create(temporary.path(), PORTFOLIO, 16).unwrap();

    fixture
        .bound
        .reserve(
            &mut reviewer,
            &fixture.policy,
            &fixture.snapshot,
            approval_id.clone(),
            clock(),
        )
        .unwrap();

    // Same proposal, leg, and client order identifiers, but a different
    // quantity. The resulting immutable intent has another fingerprint.
    let changed = make_bound(SpotSide::Buy, 9_999, 9_000_000, "dirac-demo-order-1");

    assert_ne!(
        fixture.bound.intent().fingerprint(),
        changed.intent().fingerprint()
    );

    let sequence = reviewer.last_sequence();

    assert!(
        reviewer
            .prepare_and_consume(
                &approval_id,
                changed.intent(),
                &fixture.policy,
                &fixture.snapshot,
                &fixture.limits,
                NOW,
            )
            .is_err()
    );

    assert_eq!(reviewer.last_sequence(), sequence);

    // Rejection did not consume the legitimate reservation.
    let prepared = reviewer
        .prepare_and_consume(
            &approval_id,
            fixture.bound.intent(),
            &fixture.policy,
            &fixture.snapshot,
            &fixture.limits,
            NOW,
        )
        .unwrap();

    assert_eq!(prepared.prepared.notional_quote_atoms(), 900);
}

#[test]
fn sell_requires_existing_available_inventory() {
    let temporary = TempJournal::default();
    let fixture = fixture();

    let sell = make_bound(SpotSide::Sell, 10_000, 9_000_000, "dirac-demo-sell-1");

    let mut reviewer = DurableReviewer::create(temporary.path(), PORTFOLIO, 16).unwrap();

    let sequence = reviewer.last_sequence();

    assert!(
        sell.reserve(
            &mut reviewer,
            &fixture.policy,
            &fixture.snapshot,
            ClientOrderId::new("approval-sell").unwrap(),
            clock(),
        )
        .is_err()
    );

    assert_eq!(reviewer.last_sequence(), sequence);
}

#[test]
fn invalid_ttl_is_rejected_before_journal_commit() {
    let temporary = TempJournal::default();
    let fixture = fixture();

    let mut reviewer = DurableReviewer::create(temporary.path(), PORTFOLIO, 16).unwrap();

    let sequence = reviewer.last_sequence();

    let result = fixture.bound.reserve(
        &mut reviewer,
        &fixture.policy,
        &fixture.snapshot,
        ClientOrderId::new("approval-zero-ttl").unwrap(),
        ReviewClock {
            approval_ttl_seconds: 0,
            ..clock()
        },
    );

    assert!(matches!(result, Err(BridgeError::InvalidApprovalLifetime)));

    assert_eq!(reviewer.last_sequence(), sequence);
}

#[test]
fn expired_proposal_is_rejected_before_journal_commit() {
    let temporary = TempJournal::default();
    let fixture = fixture();

    let mut reviewer = DurableReviewer::create(temporary.path(), PORTFOLIO, 16).unwrap();

    let sequence = reviewer.last_sequence();

    let result = fixture.bound.reserve(
        &mut reviewer,
        &fixture.policy,
        &fixture.snapshot,
        ClientOrderId::new("approval-expired").unwrap(),
        ReviewClock {
            now_ns: NOW_NS + 60 * SECOND_NS,
            max_proposal_age_ns: u64::MAX,
            ..clock()
        },
    );

    assert!(matches!(result, Err(BridgeError::Expired)));
    assert_eq!(reviewer.last_sequence(), sequence);
}

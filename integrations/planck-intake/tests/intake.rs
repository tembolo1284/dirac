#[path = "../fixtures/mod.rs"]
mod fixtures;

use std::num::{NonZeroU16, NonZeroU64};

use dirac_paper_proposal::day::{DayDecision, DayHandoff};
use dirac_paper_proposal::{RecordedDataset, StrategyConfig};
use dirac_planck_intake::{IntakeError, bind, bind_json};

use pauli_core::instrument::{DecimalIncrement, InstrumentSpec};
use pauli_core::venue::{ExecutionEnvironment, ExecutionScope, VenueId};
use pauli_core::{ClientOrderId, OrderKind, Side, TimeInForce};

#[test]
fn binds_native_day_order_and_exact_units() {
    let intent = bind(
        &fixtures::artifact(2),
        &fixtures::mapping(),
        fixtures::ids(),
        fixtures::clock(),
    )
    .unwrap();

    assert_eq!(intent.order().side(), Side::Buy);
    assert_eq!(intent.order().time_in_force(), TimeInForce::Day);
    assert_eq!(intent.order().quantity().lots(), 10_000);

    assert!(matches!(
        intent.order().kind(),
        OrderKind::Limit { price }
            if price.ticks() == 9_000_000
    ));

    assert!(!intent.post_only());
    assert_eq!(intent.scope().venue(), VenueId::Planck);

    assert_eq!(
        intent
            .instrument()
            .format_quantity(intent.order().quantity()),
        "0.00010000"
    );
}

#[test]
fn repeated_binding_is_stable_even_at_another_valid_replay_instant() {
    let artifact = fixtures::artifact(2);

    let first = bind(
        &artifact,
        &fixtures::mapping(),
        fixtures::ids(),
        fixtures::clock(),
    )
    .unwrap();

    let mut clock = fixtures::clock();
    clock.now_ns += 100_000_000;

    let second = bind(&artifact, &fixtures::mapping(), fixtures::ids(), clock).unwrap();

    assert_eq!(first.fingerprint(), second.fingerprint());
    assert_eq!(first.to_json().unwrap(), second.to_json().unwrap());
}

#[test]
fn bare_v1_is_rejected() {
    let value: serde_json::Value =
        serde_json::from_str(&fixtures::artifact(2).to_json().unwrap()).unwrap();

    assert!(
        bind_json(
            &value["recorded_basis"].to_string(),
            &fixtures::mapping(),
            fixtures::ids(),
            fixtures::clock(),
        )
        .is_err()
    );
}

#[test]
fn stale_expired_and_rollback_clocks_are_rejected() {
    for delta in [-1_i64, 2_000_000_000, 5_000_000_000] {
        let mut clock = fixtures::clock();

        clock.now_ns = clock.now_ns.checked_add_signed(delta).unwrap();

        assert!(matches!(
            bind(
                &fixtures::artifact(2),
                &fixtures::mapping(),
                fixtures::ids(),
                clock,
            ),
            Err(IntakeError::Freshness(_))
        ));
    }
}

#[test]
fn wrong_run_account_or_environment_is_rejected() {
    let mut mapping = fixtures::mapping();
    mapping.expected_run = "other-run".into();

    assert!(matches!(
        bind(
            &fixtures::artifact(2),
            &mapping,
            fixtures::ids(),
            fixtures::clock(),
        ),
        Err(IntakeError::WrongRun)
    ));

    for (venue, environment, account) in [
        (
            VenueId::Planck,
            ExecutionEnvironment::Paper,
            "other-account",
        ),
        (
            VenueId::Planck,
            ExecutionEnvironment::OfflineSimulation,
            "paper-account-001",
        ),
        (
            VenueId::CoinbaseSpot,
            ExecutionEnvironment::Live,
            "paper-account-001",
        ),
    ] {
        let mut mapping = fixtures::mapping();

        mapping.scope =
            ExecutionScope::new(venue, environment, "test-instance", account, "portfolio").unwrap();

        assert!(matches!(
            bind(
                &fixtures::artifact(2),
                &mapping,
                fixtures::ids(),
                fixtures::clock(),
            ),
            Err(IntakeError::WrongScope)
        ));
    }
}

#[test]
fn independent_unit_and_version_mismatches_are_rejected() {
    for quantity_scale in [7, 9] {
        let mut mapping = fixtures::mapping();
        let old = &mapping.instrument;

        mapping.instrument = InstrumentSpec::new(
            old.id().clone(),
            old.destination_symbol(),
            DecimalIncrement::new(NonZeroU64::new(1).unwrap(), quantity_scale).unwrap(),
            old.price_increment(),
            old.minimum_quantity(),
        )
        .unwrap();

        assert!(matches!(
            bind(
                &fixtures::artifact(2),
                &mapping,
                fixtures::ids(),
                fixtures::clock(),
            ),
            Err(IntakeError::UnitMismatch)
        ));
    }

    let mut mapping = fixtures::mapping();
    mapping.spec_version = NonZeroU64::new(2).unwrap();

    assert!(matches!(
        bind(
            &fixtures::artifact(2),
            &mapping,
            fixtures::ids(),
            fixtures::clock(),
        ),
        Err(IntakeError::SpecVersionMismatch)
    ));
}

#[test]
fn execution_identity_changes_change_fingerprint() {
    let artifact = fixtures::artifact(2);

    let original = bind(
        &artifact,
        &fixtures::mapping(),
        fixtures::ids(),
        fixtures::clock(),
    )
    .unwrap();

    let mut ids = fixtures::ids();
    ids.client_order_id = ClientOrderId::new("other-client").unwrap();

    let changed = bind(&artifact, &fixtures::mapping(), ids, fixtures::clock()).unwrap();

    assert_ne!(original.fingerprint(), changed.fingerprint());

    let mut mapping = fixtures::mapping();
    mapping.symbol_id = NonZeroU16::new(2).unwrap();

    let changed = bind(&artifact, &mapping, fixtures::ids(), fixtures::clock()).unwrap();

    assert_ne!(original.fingerprint(), changed.fingerprint());

    mapping = fixtures::mapping();

    mapping.scope = ExecutionScope::new(
        VenueId::Planck,
        ExecutionEnvironment::Paper,
        "other-instance",
        "paper-account-001",
        "other-portfolio",
    )
    .unwrap();

    let changed = bind(&artifact, &mapping, fixtures::ids(), fixtures::clock()).unwrap();

    assert_ne!(original.fingerprint(), changed.fingerprint());
}

#[test]
fn sequence_seven_is_a_separate_request() {
    let original = bind(
        &fixtures::artifact(2),
        &fixtures::mapping(),
        fixtures::ids(),
        fixtures::clock(),
    )
    .unwrap();

    let mut clock = fixtures::clock();
    clock.now_ns += 7_000_000_000;

    let mut ids = fixtures::ids();
    ids.client_order_id = ClientOrderId::new("dirac-paper-order-002").unwrap();

    let followup = bind(&fixtures::artifact(7), &fixtures::mapping(), ids, clock).unwrap();

    assert_ne!(
        original.proposal().context().proposal_id,
        followup.proposal().context().proposal_id
    );
    assert_ne!(original.fingerprint(), followup.fingerprint());
}

#[test]
fn planck_wire_quantity_range_is_enforced() {
    let original = fixtures::artifact(2).reproduce().unwrap();

    let csv = include_str!("../../../fixtures/paper-quotes.csv");

    let data = RecordedDataset::load(original.source().clone(), csv).unwrap();

    let config = StrategyConfig {
        quantity_lots: u64::from(u32::MAX) + 1,
        ..original.config()
    };

    let artifact = match DayHandoff::propose(&data, 1, original.run(), config, csv).unwrap() {
        DayDecision::Proposed(value) => *value,
        DayDecision::Skipped(reason) => {
            panic!("unexpected skip: {reason:?}");
        }
    };

    assert!(matches!(
        bind(
            &artifact,
            &fixtures::mapping(),
            fixtures::ids(),
            fixtures::clock(),
        ),
        Err(IntakeError::WireRange)
    ));
}

#[test]
fn exported_record_is_evidence_and_later_replay_is_rechecked() {
    let intent = bind(
        &fixtures::artifact(2),
        &fixtures::mapping(),
        fixtures::ids(),
        fixtures::clock(),
    )
    .unwrap();

    let value: serde_json::Value = serde_json::from_str(&intent.to_json().unwrap()).unwrap();

    assert_eq!(value["execution_authorized"], false);
    assert_eq!(value["risk_approval"], false);
    assert_eq!(value["record"]["post_only"], "false");

    let mut clock = fixtures::clock();
    clock.now_ns += 2_000_000_000;

    assert!(intent.check_replay_at(clock).is_err());
}

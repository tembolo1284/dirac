#[path = "../fixtures/day.rs"]
mod fixtures;

use dirac_paper_proposal::PaperHandoff;
use dirac_paper_proposal::day::DayHandoff;
use serde_json::{Value, json};

fn document() -> Value {
    serde_json::from_str(&fixtures::fixture(2).to_json().unwrap()).unwrap()
}

#[test]
fn day_roundtrip_preserves_v1_basis_but_has_distinct_identity() {
    let day = fixtures::fixture(2);

    assert_eq!(day, DayHandoff::from_json(&day.to_json().unwrap()).unwrap());

    let value = document();

    let legacy = PaperHandoff::from_json(&value["recorded_basis"].to_string()).unwrap();

    let old = legacy.reproduce().unwrap();
    let proposal = day.reproduce().unwrap();

    assert_eq!(old.instruction(), "post-only-gtc");
    assert_eq!(proposal.instruction(), "limit-day");
    assert!(!proposal.post_only());

    assert_ne!(old.context().proposal_id, proposal.context().proposal_id);

    assert_eq!(proposal.quantity_lots(), 10_000);
    assert_eq!(proposal.limit_price_ticks(), 9_000_000);
    assert_eq!(proposal.context().strategy_id, "controlled-spot-buy-day-v2");
}

#[test]
fn v1_cannot_be_imported_as_day_and_day_is_not_v1() {
    let value = document();

    assert!(DayHandoff::from_json(&value["recorded_basis"].to_string()).is_err());

    assert!(PaperHandoff::from_json(&fixtures::fixture(2).to_json().unwrap()).is_err());
}

#[test]
fn instruction_scope_and_unknown_field_changes_are_rejected() {
    for (field, replacement) in [
        ("instruction", json!("post-only-gtc")),
        ("post_only", json!(true)),
        ("environment", json!("live")),
        ("venue", json!("coinbase-spot")),
        ("side", json!("sell")),
        ("model_version", json!("other")),
        ("unexpected", json!(false)),
    ] {
        let mut value = document();
        value[field] = replacement;

        assert!(DayHandoff::from_json(&value.to_string()).is_err());
    }
}

#[test]
fn provenance_units_quantity_expiry_and_identity_are_bound() {
    for pointer in [
        "/proposal_id",
        "/recorded_basis/proposal_id",
        "/recorded_basis/selected_sequence",
        "/recorded_basis/quantity_lots",
        "/recorded_basis/valid_until_ns",
        "/recorded_basis/source/dataset_sha256",
        "/recorded_basis/source/instrument/base_atoms_per_lot",
    ] {
        let mut value = document();

        *value.pointer_mut(pointer).unwrap() = json!("99");

        assert!(DayHandoff::from_json(&value.to_string()).is_err());
    }
}

#[test]
fn scope_is_checked_and_followup_is_a_new_proposal() {
    let first = fixtures::fixture(2);

    assert!(first.reproduce_for("wrong", "paper-account-001").is_err());

    assert!(first.reproduce_for("paper-run-001", "wrong").is_err());

    let second = fixtures::fixture(7);

    assert_ne!(
        first.reproduce().unwrap().context().proposal_id,
        second.reproduce().unwrap().context().proposal_id
    );
}

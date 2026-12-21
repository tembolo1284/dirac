#[path = "../fixtures/mod.rs"]
mod fixtures;

use dirac_paper_proposal::{HandoffError, PaperHandoff};

fn document() -> serde_json::Value {
    let (_, artifact) = fixtures::fixture();

    serde_json::from_str(&artifact.to_json().unwrap()).unwrap()
}

fn decode(value: &serde_json::Value) -> Result<PaperHandoff, HandoffError> {
    PaperHandoff::from_json(&serde_json::to_string(value).unwrap())
}

#[test]
fn roundtrip_reproduces_the_entire_original_proposal() {
    let (proposal, artifact) = fixtures::fixture();

    let text = artifact.to_json().unwrap();
    let recovered = PaperHandoff::from_json(&text).unwrap();

    assert_eq!(
        recovered
            .reproduce_for(fixtures::RUN_ID, fixtures::ACCOUNT_ID)
            .unwrap(),
        proposal
    );
}

#[test]
fn serialization_is_deterministic() {
    let (_, first) = fixtures::fixture();
    let (_, second) = fixtures::fixture();

    assert_eq!(first.to_json().unwrap(), second.to_json().unwrap());
}

#[test]
fn unknown_fields_are_rejected() {
    let mut value = document();
    value["unexpected"] = serde_json::json!(true);

    assert!(decode(&value).is_err());

    let mut value = document();
    value["source"]["instrument"]["unexpected"] = serde_json::json!("ignored?");

    assert!(decode(&value).is_err());
}

#[test]
fn live_or_wrong_destination_labels_are_rejected() {
    for (field, replacement) in [
        ("environment", "live"),
        ("venue", "coinbase-spot"),
        ("purpose", "live-trading"),
        ("input_mode", "live"),
    ] {
        let mut value = document();
        value[field] = serde_json::json!(replacement);

        assert!(decode(&value).is_err());
    }
}

#[test]
fn unsupported_schema_is_rejected() {
    let mut value = document();
    value["schema"] = serde_json::json!("dirac-paper-handoff-v99");

    assert!(decode(&value).is_err());
}

#[test]
fn json_numbers_cannot_replace_exact_integer_strings() {
    let mut value = document();
    value["created_at_ns"] = serde_json::json!(123);

    assert!(decode(&value).is_err());
}

#[test]
fn noncanonical_integer_strings_are_rejected() {
    let mut value = document();
    value["quantity_lots"] = serde_json::json!("010000");

    assert!(matches!(decode(&value), Err(HandoffError::InvalidNumber)));
}

#[test]
fn changed_configuration_or_output_is_detected() {
    let mut value = document();
    value["configuration"]["quantity_lots"] = serde_json::json!("9999");

    assert!(decode(&value).is_err());

    let mut value = document();
    value["limit_price_ticks"] = serde_json::json!("8999999");

    assert!(decode(&value).is_err());
}

#[test]
fn changed_selected_record_is_detected() {
    let mut value = document();
    value["selected_sequence"] = serde_json::json!("7");

    assert!(decode(&value).is_err());
}

#[test]
fn changed_recorded_input_is_detected() {
    let mut value = document();

    let changed = value["recorded_csv"]
        .as_str()
        .unwrap()
        .replace("recovering", "replaying");

    value["recorded_csv"] = serde_json::json!(changed);

    assert!(decode(&value).is_err());
}

#[test]
fn expected_scope_is_independently_enforced() {
    let (_, artifact) = fixtures::fixture();

    assert!(matches!(
        artifact.reproduce_for("another-run", fixtures::ACCOUNT_ID),
        Err(HandoffError::WrongScope)
    ));

    assert!(matches!(
        artifact.reproduce_for(fixtures::RUN_ID, "another-account"),
        Err(HandoffError::WrongScope)
    ));
}

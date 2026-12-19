//! Dirac -> riskrt -> Pauli offline demonstration.
//!
//! Uses synthetic market and account data.
//! No environment files, API keys, or venue requests are used.

#[path = "../fixtures/mod.rs"]
mod fixtures;

use std::error::Error;
use std::io;

use fixtures::{NOW, PORTFOLIO, TempJournal, clock, fixture};

use pauli_core::ClientOrderId;
use riskrt_crypto::approval::ApprovalState;
use riskrt_pauli::durable::DurableReviewer;

fn require(condition: bool, message: &str) -> Result<(), io::Error> {
    if condition {
        Ok(())
    } else {
        Err(io::Error::other(message))
    }
}

fn main() -> Result<(), Box<dyn Error>> {
    let temporary = TempJournal::default();
    let path = temporary.path();
    let fixture = fixture();
    let approval_id = ClientOrderId::new("dirac-demo-approval-1")?;

    println!("Dirac -> riskrt -> Pauli");
    println!("Standalone spot, durable offline demonstration");
    println!("Journal: {}", path.display());

    let mut reviewer = DurableReviewer::create(&path, PORTFOLIO, 16)?;

    let reservation = fixture.bound.reserve(
        &mut reviewer,
        &fixture.policy,
        &fixture.snapshot,
        approval_id.clone(),
        clock(),
    )?;

    require(
        reservation.record.state() == ApprovalState::Reserved,
        "reservation did not enter Reserved state",
    )?;

    println!(
        "Durable reservation: PASSED (sequence {})",
        reservation.sequence
    );

    drop(reviewer);

    let mut reviewer = DurableReviewer::recover(&path, PORTFOLIO)?;

    require(
        reviewer
            .registry()
            .get(approval_id.as_str())
            .is_some_and(|record| record.state() == ApprovalState::Reserved),
        "reserved approval was not recovered",
    )?;

    println!("Reserved approval recovery: PASSED");

    let prepared = reviewer.prepare_and_consume(
        &approval_id,
        fixture.bound.intent(),
        &fixture.policy,
        &fixture.snapshot,
        &fixture.limits,
        NOW,
    )?;

    require(
        prepared.prepared.notional_quote_atoms() == 900,
        "prepared notional differs from the expected USD 9.00",
    )?;

    println!(
        "Durable consumption: PASSED (sequence {})",
        prepared.sequence
    );
    println!("Prepared limit notional: USD 9.00");

    drop(reviewer);

    let mut reviewer = DurableReviewer::recover(&path, PORTFOLIO)?;

    require(
        reviewer
            .registry()
            .get(approval_id.as_str())
            .is_some_and(|record| matches!(record.state(), ApprovalState::Consumed { .. })),
        "consumed approval was not recovered",
    )?;

    println!("Consumed approval recovery: PASSED");

    let sequence_before = reviewer.last_sequence();

    let duplicate = reviewer.prepare_and_consume(
        &approval_id,
        fixture.bound.intent(),
        &fixture.policy,
        &fixture.snapshot,
        &fixture.limits,
        NOW,
    );

    require(
        duplicate.is_err(),
        "duplicate approval consumption was accepted",
    )?;

    require(
        reviewer.last_sequence() == sequence_before,
        "rejected duplicate changed the committed sequence",
    )?;

    println!("Duplicate consumption blocked: PASSED");
    println!("No venue request was made.");
    println!("Temporary demonstration journal will be removed.");

    Ok(())
}

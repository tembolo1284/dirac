//! Reuse the existing pinned source, units and run scope.

#[path = "mod.rs"]
mod baseline;

use dirac_paper_proposal::RecordedDataset;
use dirac_paper_proposal::day::{DayDecision, DayHandoff};

pub fn fixture(sequence: u64) -> DayHandoff {
    let (basis, _) = baseline::fixture();

    let dataset = RecordedDataset::load(basis.source().clone(), baseline::RAW_QUOTES).unwrap();

    let index = dataset
        .records()
        .iter()
        .position(|row| row.quote.sequence() == sequence)
        .unwrap();

    match DayHandoff::propose(
        &dataset,
        index,
        basis.run(),
        basis.config(),
        baseline::RAW_QUOTES,
    )
    .unwrap()
    {
        DayDecision::Proposed(document) => *document,
        DayDecision::Skipped(reason) => {
            panic!("fixture skipped: {reason:?}");
        }
    }
}

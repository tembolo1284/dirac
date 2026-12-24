//! Synthetic configuration.
//!
//! This is not discovered venue or portfolio evidence.

#[path = "../../paper/fixtures/day.rs"]
mod day;

use std::num::{NonZeroU16, NonZeroU64};

use dirac_paper_proposal::day::DayHandoff;
use dirac_planck_intake::{ExecutionIds, Mapping, ReplayClock};

use pauli_core::instrument::{DecimalIncrement, InstrumentSpec};
use pauli_core::venue::{ExecutionEnvironment, ExecutionScope, VenueId};
use pauli_core::{ClientOrderId, InstrumentId, Quantity};

pub fn artifact(sequence: u64) -> DayHandoff {
    day::fixture(sequence)
}

pub fn mapping() -> Mapping {
    let one = NonZeroU64::new(1).unwrap();

    Mapping {
        expected_run: "paper-run-001".into(),

        scope: ExecutionScope::new(
            VenueId::Planck,
            ExecutionEnvironment::Paper,
            "planck-loopback-001",
            "paper-account-001",
            "paper-portfolio-001",
        )
        .unwrap(),

        instrument: InstrumentSpec::new(
            InstrumentId::new("CRYPTO:SPOT:BTC:USD").unwrap(),
            "BTC-USD",
            DecimalIncrement::new(one, 8).unwrap(),
            DecimalIncrement::new(one, 2).unwrap(),
            Quantity::new(1).unwrap(),
        )
        .unwrap(),

        spec_version: one,
        symbol_id: NonZeroU16::new(1).unwrap(),
    }
}

pub fn ids() -> ExecutionIds {
    ExecutionIds {
        leg_id: ClientOrderId::new("spot-leg").unwrap(),
        client_order_id: ClientOrderId::new("dirac-paper-order-001").unwrap(),
    }
}

pub fn clock() -> ReplayClock {
    ReplayClock {
        now_ns: 1_704_067_201_001_000_000,
        max_input_age_ns: 1_000_000_000,
    }
}

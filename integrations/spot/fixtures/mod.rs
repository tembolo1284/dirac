//! Synthetic inputs for offline integration demonstrations.

use std::collections::BTreeMap;
use std::fs;
use std::num::NonZeroU64;
use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};

use dirac_intent::proposal::ProposalContext;
use dirac_rv::instrument::{InstrumentKind, InstrumentSpec as DiracInstrument};
use dirac_spot_bridge::{
    BoundSpotIntent, ExecutionIds, ReviewClock, SpotInstruction, SpotSide, StandaloneSpotProposal,
    bind_spot_intent,
};

use pauli_core::instrument::{DecimalIncrement, InstrumentSpec as PauliInstrument};
use pauli_core::{InstrumentId, Quantity};
use pauli_intent::preparation::ExecutionLimits;

use riskrt_crypto::{Asset, AssetState, Policy, ProductLimits, Snapshot, Units};

pub const NOW: u64 = 1_000;
pub const SECOND_NS: u64 = 1_000_000_000;
pub const NOW_NS: u64 = NOW * SECOND_NS;
pub const PORTFOLIO: &str = "11111111-1111-1111-1111-111111111111";

const UNITS: Units = Units {
    quantity_atoms: 1,
    quantity_scale: 8,
    price_atoms: 1,
    price_scale: 2,
};

static NEXT_DIRECTORY: AtomicU64 = AtomicU64::new(0);

pub struct TempJournal {
    directory: PathBuf,
}

impl Default for TempJournal {
    fn default() -> Self {
        loop {
            let number = NEXT_DIRECTORY.fetch_add(1, Ordering::Relaxed);

            let directory = std::env::temp_dir()
                .join(format!("dirac-spot-demo-{}-{number}", std::process::id()));

            match fs::create_dir(&directory) {
                Ok(()) => return Self { directory },
                Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => {
                    continue;
                }
                Err(error) => {
                    panic!("cannot create temporary directory: {error}");
                }
            }
        }
    }
}

impl TempJournal {
    pub fn path(&self) -> PathBuf {
        self.directory.join("approval.riskj")
    }
}

impl Drop for TempJournal {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.directory);
    }
}

pub fn clock() -> ReviewClock {
    ReviewClock {
        now_ns: NOW_NS,
        max_proposal_age_ns: 5 * SECOND_NS,
        approval_ttl_seconds: 30,
    }
}

pub fn make_bound(
    side: SpotSide,
    lots: u64,
    price_ticks: i64,
    client_order_id: &str,
) -> BoundSpotIntent {
    let source = DiracInstrument {
        id: "CRYPTO:SPOT:BTC:USD".into(),
        base_asset: "BTC".into(),
        quote_asset: "USD".into(),
        base_atoms_per_unit: 100_000_000,
        quote_atoms_per_unit: 100,
        base_atoms_per_lot: 1,
        price_tick_quote_atoms: 1,
        kind: InstrumentKind::Spot,
    };

    let proposal = StandaloneSpotProposal::new(
        ProposalContext {
            proposal_id: "dirac-standalone-demo".into(),
            strategy_id: "offline-contract-test".into(),
            account_scope: PORTFOLIO.into(),
            created_at_ns: NOW_NS,
            valid_until_ns: NOW_NS + 60 * SECOND_NS,
        },
        source,
        SpotInstruction {
            side,
            quantity_lots: lots,
            limit_ticks: price_ticks,
        },
    )
    .unwrap();

    let destination = PauliInstrument::new(
        InstrumentId::new("CRYPTO:SPOT:BTC:USD").unwrap(),
        "BTC-USD",
        DecimalIncrement::new(NonZeroU64::new(1).unwrap(), 8).unwrap(),
        DecimalIncrement::new(NonZeroU64::new(1).unwrap(), 2).unwrap(),
        Quantity::new(1).unwrap(),
    )
    .unwrap();

    bind_spot_intent(
        proposal,
        destination,
        ExecutionIds {
            leg_id: "standalone-spot".into(),
            client_order_id: client_order_id.into(),
        },
    )
    .unwrap()
}

pub struct Fixture {
    pub bound: BoundSpotIntent,
    pub policy: Policy,
    pub snapshot: Snapshot,
    pub limits: ExecutionLimits,
}

pub fn fixture() -> Fixture {
    Fixture {
        bound: make_bound(SpotSide::Buy, 10_000, 9_000_000, "dirac-demo-order-1"),
        policy: Policy {
            enabled: true,
            version: 1,
            portfolio_id: PORTFOLIO.into(),
            max_age_seconds: 10,
            max_price_deviation_bps: 100,
            fee_buffer_bps: 100,
            max_gross_position_cents: 1_000,
            products: BTreeMap::from([(
                Asset::Btc,
                ProductLimits {
                    units: UNITS,
                    max_order_lots: 10_000,
                    max_order_cents: 900,
                    max_position_cents: 1_000,
                },
            )]),
        },
        snapshot: Snapshot {
            version: 1,
            portfolio_id: PORTFOLIO.into(),
            observed_at: NOW,
            complete_and_idle: true,
            available_usd_cents: 1_000,
            assets: BTreeMap::from([(
                Asset::Btc,
                AssetState {
                    units: UNITS,
                    position_lots: 0,
                    available_lots: 0,
                    mark_ticks: 9_000_000,
                    mark_observed_at: NOW,
                },
            )]),
        },
        limits: ExecutionLimits::new(
            NonZeroU64::new(10_000).unwrap(),
            NonZeroU64::new(900).unwrap(),
            2,
        )
        .unwrap(),
    }
}

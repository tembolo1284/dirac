use std::collections::BTreeMap;
use std::fs;
use std::num::NonZeroU64;
use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};

use dirac_intent::proposal::ProposalContext;
use dirac_rv::instrument::{InstrumentKind, InstrumentSpec as DiracInstrument};
use dirac_spot_bridge::{
    BoundSpotIntent, BridgeError, ExecutionIds, ReviewClock, SpotInstruction, SpotSide,
    StandaloneSpotProposal, bind_spot_intent,
};

use pauli_core::instrument::{DecimalIncrement, InstrumentSpec as PauliInstrument};
use pauli_core::{ClientOrderId, InstrumentId, Quantity, Side};
use pauli_intent::preparation::ExecutionLimits;

use riskrt_crypto::{Asset, AssetState, Policy, ProductLimits, Snapshot, Units};
use riskrt_pauli::durable::DurableReviewer;

const SECOND_NS: u64 = 1_000_000_000;
const NOW: u64 = 1_000;
const NOW_NS: u64 = NOW * SECOND_NS;
const PORTFOLIO: &str = "11111111-1111-1111-1111-111111111111";

const UNITS: Units = Units {
    quantity_atoms: 1,
    quantity_scale: 8,
    price_atoms: 1,
    price_scale: 2,
};

static NEXT_DIRECTORY: AtomicU64 = AtomicU64::new(0);

struct TempJournal {
    directory: PathBuf,
}

impl TempJournal {
    fn new() -> Self {
        loop {
            let number = NEXT_DIRECTORY.fetch_add(1, Ordering::Relaxed);

            let directory = std::env::temp_dir()
                .join(format!("dirac-spot-bridge-{}-{number}", std::process::id()));

            match fs::create_dir(&directory) {
                Ok(()) => return Self { directory },
                Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => {
                    continue;
                }
                Err(error) => panic!("cannot create test directory: {error}"),
            }
        }
    }

    fn path(&self) -> PathBuf {
        self.directory.join("approval.riskj")
    }
}

impl Drop for TempJournal {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.directory);
    }
}

fn source() -> DiracInstrument {
    DiracInstrument {
        id: "CRYPTO:SPOT:BTC:USD".into(),
        base_asset: "BTC".into(),
        quote_asset: "USD".into(),
        base_atoms_per_unit: 100_000_000,
        quote_atoms_per_unit: 100,
        base_atoms_per_lot: 1,
        price_tick_quote_atoms: 1,
        kind: InstrumentKind::Spot,
    }
}

fn context() -> ProposalContext {
    ProposalContext {
        proposal_id: "dirac-spot-0001".into(),
        strategy_id: "offline-spot-contract-test".into(),
        account_scope: PORTFOLIO.into(),
        created_at_ns: NOW_NS,
        valid_until_ns: NOW_NS + 60 * SECOND_NS,
    }
}

fn instruction() -> SpotInstruction {
    SpotInstruction {
        side: SpotSide::Buy,
        quantity_lots: 10_000,
        limit_ticks: 9_000_000,
    }
}

fn destination(quantity_atoms: u64) -> PauliInstrument {
    PauliInstrument::new(
        InstrumentId::new("CRYPTO:SPOT:BTC:USD").unwrap(),
        "BTC-USD",
        DecimalIncrement::new(NonZeroU64::new(quantity_atoms).unwrap(), 8).unwrap(),
        DecimalIncrement::new(NonZeroU64::new(1).unwrap(), 2).unwrap(),
        Quantity::new(1).unwrap(),
    )
    .unwrap()
}

fn ids() -> ExecutionIds {
    ExecutionIds {
        leg_id: "standalone-spot".into(),
        client_order_id: "dirac-order-0001".into(),
    }
}

fn bound() -> BoundSpotIntent {
    let proposal = StandaloneSpotProposal::new(context(), source(), instruction()).unwrap();

    bind_spot_intent(proposal, destination(1), ids()).unwrap()
}

fn clock() -> ReviewClock {
    ReviewClock {
        now_ns: NOW_NS,
        max_proposal_age_ns: 5 * SECOND_NS,
        approval_ttl_seconds: 30,
    }
}

fn risk_fixture() -> (Policy, Snapshot) {
    let policy = Policy {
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
    };

    let snapshot = Snapshot {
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
    };

    (policy, snapshot)
}

#[test]
fn preserves_order_identity_quantity_and_price() {
    let bound = bound();
    let intent = bound.intent();

    assert_eq!(intent.identity().proposal_id().as_str(), "dirac-spot-0001");
    assert_eq!(intent.identity().leg_id().as_str(), "standalone-spot");
    assert_eq!(intent.identity().portfolio_id(), PORTFOLIO);
    assert_eq!(intent.order().side(), Side::Buy);
    assert_eq!(intent.order().quantity().lots(), 10_000);
    assert!(intent.post_only());

    let normalized = riskrt_pauli::normalize_intent(intent).unwrap();

    assert_eq!(normalized.lots, 10_000);
    assert_eq!(normalized.limit_ticks, 9_000_000);
    assert_eq!(normalized.units, UNITS);
}

#[test]
fn rejects_economically_different_lot_sizes() {
    let proposal = StandaloneSpotProposal::new(context(), source(), instruction()).unwrap();

    assert!(matches!(
        bind_spot_intent(proposal, destination(10), ids()),
        Err(BridgeError::UnitMismatch)
    ));
}

#[test]
fn does_not_accept_futures_as_standalone_spot() {
    let mut instrument = source();

    instrument.kind = InstrumentKind::LinearDatedFuture {
        expiry_ns: NOW_NS + 86_400 * SECOND_NS,
    };

    assert!(matches!(
        StandaloneSpotProposal::new(context(), instrument, instruction(),),
        Err(BridgeError::UnsupportedProduct)
    ));
}

#[test]
fn rejects_zero_quantity_and_nonpositive_price() {
    for invalid in [
        SpotInstruction {
            quantity_lots: 0,
            ..instruction()
        },
        SpotInstruction {
            limit_ticks: 0,
            ..instruction()
        },
        SpotInstruction {
            limit_ticks: -1,
            ..instruction()
        },
    ] {
        assert!(matches!(
            StandaloneSpotProposal::new(context(), source(), invalid,),
            Err(BridgeError::InvalidProposal)
        ));
    }
}

#[test]
fn preserves_expiry_conservatively_across_time_units() {
    let bound = bound();

    assert_eq!(
        bound
            .validate_at(ReviewClock {
                now_ns: NOW_NS + 1,
                ..clock()
            })
            .unwrap(),
        NOW + 1
    );

    assert!(matches!(
        bound.validate_at(ReviewClock {
            now_ns: NOW_NS - 1,
            ..clock()
        }),
        Err(BridgeError::FutureCreationTime)
    ));

    assert!(matches!(
        bound.validate_at(ReviewClock {
            now_ns: NOW_NS + 60 * SECOND_NS,
            max_proposal_age_ns: u64::MAX,
            ..clock()
        }),
        Err(BridgeError::Expired)
    ));
}

#[test]
fn rejects_subsecond_window_without_safe_second_representation() {
    let mut context = context();
    context.valid_until_ns = NOW_NS + SECOND_NS / 2;

    let proposal = StandaloneSpotProposal::new(context, source(), instruction()).unwrap();

    let bound = bind_spot_intent(proposal, destination(1), ids()).unwrap();

    assert!(matches!(
        bound.validate_at(clock()),
        Err(BridgeError::UnrepresentableReviewWindow)
    ));
}

#[test]
fn rejects_old_proposals() {
    assert!(matches!(
        bound().validate_at(ReviewClock {
            now_ns: NOW_NS + 6 * SECOND_NS,
            ..clock()
        }),
        Err(BridgeError::TooOld)
    ));
}

#[test]
fn insufficient_cash_does_not_commit_a_reservation() {
    let temporary = TempJournal::new();

    let mut reviewer = DurableReviewer::create(temporary.path(), PORTFOLIO, 16).unwrap();

    let (policy, mut snapshot) = risk_fixture();
    snapshot.available_usd_cents = 908;

    let sequence = reviewer.last_sequence();

    assert!(
        bound()
            .reserve(
                &mut reviewer,
                &policy,
                &snapshot,
                ClientOrderId::new("approval-1").unwrap(),
                clock(),
            )
            .is_err()
    );

    assert_eq!(reviewer.last_sequence(), sequence);
}

#[test]
fn rounding_time_does_not_accept_future_evidence() {
    let temporary = TempJournal::new();

    let mut reviewer = DurableReviewer::create(temporary.path(), PORTFOLIO, 16).unwrap();

    let (policy, mut snapshot) = risk_fixture();
    snapshot.observed_at = NOW + 1;

    let result = bound().reserve(
        &mut reviewer,
        &policy,
        &snapshot,
        ClientOrderId::new("approval-1").unwrap(),
        ReviewClock {
            now_ns: NOW_NS + 1,
            ..clock()
        },
    );

    assert!(matches!(result, Err(BridgeError::FutureEvidence)));
}

#[test]
fn reservation_and_single_use_consumption_survive_restart() {
    let temporary = TempJournal::new();
    let path = temporary.path();

    let bound = bound();
    let (policy, snapshot) = risk_fixture();
    let approval_id = ClientOrderId::new("approval-1").unwrap();

    let mut reviewer = DurableReviewer::create(&path, PORTFOLIO, 16).unwrap();

    bound
        .reserve(
            &mut reviewer,
            &policy,
            &snapshot,
            approval_id.clone(),
            clock(),
        )
        .unwrap();

    let reserved_sequence = reviewer.last_sequence();
    drop(reviewer);

    let mut reviewer = DurableReviewer::recover(&path, PORTFOLIO).unwrap();

    assert_eq!(reviewer.last_sequence(), reserved_sequence);

    let limits = ExecutionLimits::new(
        NonZeroU64::new(10_000).unwrap(),
        NonZeroU64::new(900).unwrap(),
        2,
    )
    .unwrap();

    let prepared = reviewer
        .prepare_and_consume(
            &approval_id,
            bound.intent(),
            &policy,
            &snapshot,
            &limits,
            NOW,
        )
        .unwrap();

    assert_eq!(prepared.prepared.notional_quote_atoms(), 900);

    let consumed_sequence = reviewer.last_sequence();
    drop(reviewer);

    let mut reviewer = DurableReviewer::recover(&path, PORTFOLIO).unwrap();

    assert_eq!(reviewer.last_sequence(), consumed_sequence);

    assert!(
        reviewer
            .prepare_and_consume(
                &approval_id,
                bound.intent(),
                &policy,
                &snapshot,
                &limits,
                NOW,
            )
            .is_err()
    );

    assert_eq!(reviewer.last_sequence(), consumed_sequence);
}

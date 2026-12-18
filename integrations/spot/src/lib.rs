//! Offline standalone spot integration.
//!
//! Converts a separately constructed Dirac spot proposal into Pauli's
//! immutable OrderIntent, then uses riskrt's durable reviewer.
//!
//! Supported instructions are post-only GTC limit orders.
//! This module performs no venue requests.
//!
//! The caller must establish that the proposal is truly standalone.
//! There is no conversion from a basis proposal or spread leg.
//!
//! Account identity, market observations, policies, and snapshots are
//! supplied by a trusted offline orchestrator. This module does not
//! authenticate those inputs.

#![forbid(unsafe_code)]

use std::error::Error;
use std::fmt;

use dirac_intent::proposal::ProposalContext;
use dirac_rv::instrument::{InstrumentKind, InstrumentSpec as DiracInstrument};

use pauli_core::instrument::InstrumentSpec as PauliInstrument;
use pauli_core::{
    ClientOrderId, NewOrder, OrderKind, PriceTicks, Quantity, Side as PauliSide, TimeInForce,
};
use pauli_intent::identity::ExecutionIdentity;
use pauli_intent::intent::OrderIntent;

use riskrt_crypto::approval::MAX_APPROVAL_LIFETIME_SECONDS;
use riskrt_crypto::{Policy, Snapshot};
use riskrt_pauli::durable::{DurableError, DurableReservation, DurableReviewer};
use riskrt_pauli::{ReviewContext, ReviewPurpose};

const NS_PER_SECOND: u64 = 1_000_000_000;

#[derive(Debug)]
pub enum BridgeError {
    InvalidProposal,
    UnsupportedProduct,
    InstrumentMismatch,
    UnitMismatch,
    FutureCreationTime,
    Expired,
    TooOld,
    InvalidApprovalLifetime,
    UnrepresentableReviewWindow,
    FutureEvidence,
    Dependency(String),
    Risk(DurableError),
}

impl fmt::Display for BridgeError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::InvalidProposal => f.write_str("invalid standalone spot proposal"),
            Self::UnsupportedProduct => {
                f.write_str("only standalone BTC/USD, ETH/USD and SOL/USD spot are supported")
            }
            Self::InstrumentMismatch => {
                f.write_str("Dirac and Pauli instrument identities disagree")
            }
            Self::UnitMismatch => f.write_str("Dirac and Pauli tick or lot economics disagree"),
            Self::FutureCreationTime => f.write_str("proposal creation time exceeds review time"),
            Self::Expired => f.write_str("proposal has expired"),
            Self::TooOld => f.write_str("proposal exceeds the permitted review age"),
            Self::InvalidApprovalLifetime => f.write_str("invalid approval lifetime"),
            Self::UnrepresentableReviewWindow => {
                f.write_str("no conservative whole-second review window remains")
            }
            Self::FutureEvidence => f.write_str("risk snapshot contains evidence from the future"),
            Self::Dependency(message) => f.write_str(message),
            Self::Risk(error) => write!(f, "durable risk review failed: {error}"),
        }
    }
}

impl Error for BridgeError {
    fn source(&self) -> Option<&(dyn Error + 'static)> {
        match self {
            Self::Risk(error) => Some(error),
            _ => None,
        }
    }
}

fn dependency(error: impl fmt::Display) -> BridgeError {
    BridgeError::Dependency(error.to_string())
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SpotSide {
    Buy,
    Sell,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct SpotInstruction {
    pub side: SpotSide,
    pub quantity_lots: u64,
    pub limit_ticks: i64,
}

/// An explicit standalone proposal, separate from basis proposals.
///
/// Prices and quantities use the attached Dirac instrument's units.
#[derive(Debug, Clone)]
pub struct StandaloneSpotProposal {
    context: ProposalContext,
    instrument: DiracInstrument,
    instruction: SpotInstruction,
}

impl StandaloneSpotProposal {
    pub fn new(
        context: ProposalContext,
        instrument: DiracInstrument,
        instruction: SpotInstruction,
    ) -> Result<Self, BridgeError> {
        instrument
            .validate()
            .map_err(|_| BridgeError::InvalidProposal)?;

        if instrument.kind != InstrumentKind::Spot
            || instrument.quote_asset != "USD"
            || !matches!(instrument.base_asset.as_str(), "BTC" | "ETH" | "SOL")
        {
            return Err(BridgeError::UnsupportedProduct);
        }

        if context.valid_until_ns <= context.created_at_ns
            || instruction.quantity_lots == 0
            || instruction.limit_ticks <= 0
        {
            return Err(BridgeError::InvalidProposal);
        }

        ClientOrderId::new(context.proposal_id.clone()).map_err(dependency)?;

        ClientOrderId::new(context.strategy_id.clone()).map_err(dependency)?;

        // Validate the portfolio's UUID syntax using Pauli's real type.
        ExecutionIdentity::new(&context.proposal_id, "spot-leg", &context.account_scope)
            .map_err(dependency)?;

        Ok(Self {
            context,
            instrument,
            instruction,
        })
    }

    pub fn context(&self) -> &ProposalContext {
        &self.context
    }

    pub fn instrument(&self) -> &DiracInstrument {
        &self.instrument
    }

    pub fn instruction(&self) -> SpotInstruction {
        self.instruction
    }
}

#[derive(Debug, Clone)]
pub struct ExecutionIds {
    pub leg_id: String,
    pub client_order_id: String,
}

#[derive(Debug, Clone, Copy)]
pub struct ReviewClock {
    pub now_ns: u64,
    pub max_proposal_age_ns: u64,
    pub approval_ttl_seconds: u64,
}

/// Exact proposal-to-intent binding.
///
/// This object holds no approval and authorizes no submission.
#[derive(Debug, Clone)]
pub struct BoundSpotIntent {
    proposal: StandaloneSpotProposal,
    intent: OrderIntent,
}

pub fn bind_spot_intent(
    proposal: StandaloneSpotProposal,
    destination: PauliInstrument,
    ids: ExecutionIds,
) -> Result<BoundSpotIntent, BridgeError> {
    let source = proposal.instrument();

    let expected_product = format!("{}-USD", source.base_asset);
    let expected_id = format!("CRYPTO:SPOT:{}:USD", source.base_asset);

    if source.id != expected_id
        || destination.id().as_str() != expected_id
        || destination.destination_symbol() != expected_product
    {
        return Err(BridgeError::InstrumentMismatch);
    }

    let quantity_increment = destination.quantity_increment();
    let price_increment = destination.price_increment();

    // Compare rational increments exactly.
    //
    // A u64 factor multiplied by 10^18 fits within u128.
    let quantity_left =
        u128::from(source.base_atoms_per_lot) * 10_u128.pow(quantity_increment.scale());

    let quantity_right =
        u128::from(quantity_increment.atoms()) * u128::from(source.base_atoms_per_unit);

    let price_left =
        u128::from(source.price_tick_quote_atoms) * 10_u128.pow(price_increment.scale());

    let price_right = u128::from(price_increment.atoms()) * u128::from(source.quote_atoms_per_unit);

    if quantity_left != quantity_right || price_left != price_right {
        return Err(BridgeError::UnitMismatch);
    }

    let identity = ExecutionIdentity::new(
        &proposal.context.proposal_id,
        &ids.leg_id,
        &proposal.context.account_scope,
    )
    .map_err(dependency)?;

    let side = match proposal.instruction.side {
        SpotSide::Buy => PauliSide::Buy,
        SpotSide::Sell => PauliSide::Sell,
    };

    let ticks = u64::try_from(proposal.instruction.limit_ticks).map_err(dependency)?;

    let order = NewOrder::new(
        ClientOrderId::new(ids.client_order_id).map_err(dependency)?,
        destination.id().clone(),
        side,
        Quantity::new(proposal.instruction.quantity_lots).map_err(dependency)?,
        OrderKind::Limit {
            price: PriceTicks::new(ticks).map_err(dependency)?,
        },
        TimeInForce::GoodTillCancelled,
    );

    let intent = OrderIntent::new(identity, order, destination, true).map_err(dependency)?;

    Ok(BoundSpotIntent { proposal, intent })
}

impl BoundSpotIntent {
    pub fn proposal(&self) -> &StandaloneSpotProposal {
        &self.proposal
    }

    pub fn intent(&self) -> &OrderIntent {
        &self.intent
    }

    /// Return a conservative whole-second risk evaluation time.
    ///
    /// Current time rounds upward and the exclusive validity deadline
    /// rounds downward. Conversion can shorten, never extend, the window.
    ///
    /// A fractional-second window may therefore be rejected.
    pub fn validate_at(&self, clock: ReviewClock) -> Result<u64, BridgeError> {
        let context = self.proposal.context();

        let age = clock
            .now_ns
            .checked_sub(context.created_at_ns)
            .ok_or(BridgeError::FutureCreationTime)?;

        if clock.now_ns >= context.valid_until_ns {
            return Err(BridgeError::Expired);
        }

        if age > clock.max_proposal_age_ns {
            return Err(BridgeError::TooOld);
        }

        if clock.approval_ttl_seconds == 0
            || clock.approval_ttl_seconds > MAX_APPROVAL_LIFETIME_SECONDS
        {
            return Err(BridgeError::InvalidApprovalLifetime);
        }

        let now_seconds =
            clock.now_ns / NS_PER_SECOND + u64::from(clock.now_ns % NS_PER_SECOND != 0);

        let expiry_seconds = context.valid_until_ns / NS_PER_SECOND;

        if now_seconds >= expiry_seconds {
            return Err(BridgeError::UnrepresentableReviewWindow);
        }

        Ok(now_seconds)
    }

    /// Independently assess the immutable intent and durably reserve
    /// resources through riskrt's existing offline coordinator.
    ///
    /// The returned reservation is not live submission authority.
    pub fn reserve(
        &self,
        reviewer: &mut DurableReviewer,
        policy: &Policy,
        snapshot: &Snapshot,
        approval_id: ClientOrderId,
        clock: ReviewClock,
    ) -> Result<DurableReservation, BridgeError> {
        let now_seconds = self.validate_at(clock)?;

        // Rounding evaluation time upward must not allow evidence that
        // is actually ahead of the original nanosecond clock.
        let evidence_is_future = |seconds: u64| {
            u128::from(seconds) * u128::from(NS_PER_SECOND) > u128::from(clock.now_ns)
        };

        if evidence_is_future(snapshot.observed_at)
            || snapshot
                .assets
                .values()
                .any(|asset| evidence_is_future(asset.mark_observed_at))
        {
            return Err(BridgeError::FutureEvidence);
        }

        let context = self.proposal.context();

        reviewer
            .reserve(
                policy,
                snapshot,
                ReviewContext {
                    purpose: ReviewPurpose::StandaloneSpot,
                    proposal_id: &context.proposal_id,
                    leg_id: self.intent.identity().leg_id().as_str(),
                    valid_until: context.valid_until_ns / NS_PER_SECOND,
                    approval_ttl_seconds: clock.approval_ttl_seconds,
                },
                &self.intent,
                approval_id,
                now_seconds,
            )
            .map_err(BridgeError::Risk)
    }
}

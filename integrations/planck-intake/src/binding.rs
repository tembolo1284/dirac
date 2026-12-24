use std::num::{NonZeroU16, NonZeroU64};

use dirac_paper_proposal::day::DayHandoff;
use dirac_paper_proposal::freshness::check_replay;

use pauli_core::instrument::InstrumentSpec;
use pauli_core::venue::{ExecutionEnvironment, ExecutionScope, VenueId};
use pauli_core::{ClientOrderId, NewOrder, OrderKind, PriceTicks, Quantity, Side, TimeInForce};

use crate::{IntakeError, PlanckPaperIntent, dependency};

/// Independently configured mapping.
///
/// This library does not authenticate the configuration.
#[derive(Debug, Clone)]
pub struct Mapping {
    pub expected_run: String,
    pub scope: ExecutionScope,
    pub instrument: InstrumentSpec,
    pub spec_version: NonZeroU64,
    pub symbol_id: NonZeroU16,
}

/// IDs come from the caller's durable allocation.
#[derive(Debug, Clone)]
pub struct ExecutionIds {
    pub leg_id: ClientOrderId,
    pub client_order_id: ClientOrderId,
}

#[derive(Debug, Clone, Copy)]
pub struct ReplayClock {
    pub now_ns: u64,
    pub max_input_age_ns: u64,
}

pub fn bind_json(
    text: &str,
    mapping: &Mapping,
    ids: ExecutionIds,
    clock: ReplayClock,
) -> Result<PlanckPaperIntent, IntakeError> {
    let artifact = DayHandoff::from_json(text)
        .map_err(|error| IntakeError::InvalidArtifact(error.to_string()))?;

    bind(&artifact, mapping, ids, clock)
}

pub fn bind(
    artifact: &DayHandoff,
    mapping: &Mapping,
    ids: ExecutionIds,
    clock: ReplayClock,
) -> Result<PlanckPaperIntent, IntakeError> {
    if mapping.scope.venue() != VenueId::Planck
        || mapping.scope.environment() != ExecutionEnvironment::Paper
    {
        return Err(IntakeError::WrongScope);
    }

    let proposal = artifact
        .reproduce()
        .map_err(|error| IntakeError::InvalidArtifact(error.to_string()))?;

    if proposal.run().run_id != mapping.expected_run {
        return Err(IntakeError::WrongRun);
    }

    if proposal.run().account_id != mapping.scope.account_id() {
        return Err(IntakeError::WrongScope);
    }

    check_replay(&proposal, clock.now_ns, clock.max_input_age_ns)
        .map_err(IntakeError::Freshness)?;

    let source = proposal.source();

    if source.instrument_spec_version != mapping.spec_version.get() {
        return Err(IntakeError::SpecVersionMismatch);
    }

    let instrument = &source.instrument;

    if instrument.id != mapping.instrument.id().as_str()
        || mapping.instrument.destination_symbol()
            != format!("{}-{}", instrument.base_asset, instrument.quote_asset)
    {
        return Err(IntakeError::InstrumentMismatch);
    }

    let quantity = mapping.instrument.quantity_increment();
    let price = mapping.instrument.price_increment();

    let quantity_left = u128::from(instrument.base_atoms_per_lot) * 10_u128.pow(quantity.scale());

    let quantity_right = u128::from(quantity.atoms()) * u128::from(instrument.base_atoms_per_unit);

    let price_left = u128::from(instrument.price_tick_quote_atoms) * 10_u128.pow(price.scale());

    let price_right = u128::from(price.atoms()) * u128::from(instrument.quote_atoms_per_unit);

    if quantity_left != quantity_right || price_left != price_right {
        return Err(IntakeError::UnitMismatch);
    }

    u32::try_from(proposal.quantity_lots()).map_err(|_| IntakeError::WireRange)?;

    let wire_price =
        i32::try_from(proposal.limit_price_ticks()).map_err(|_| IntakeError::WireRange)?;

    let ticks = u64::try_from(wire_price).map_err(|_| IntakeError::WireRange)?;

    let order = NewOrder::new(
        ids.client_order_id.clone(),
        mapping.instrument.id().clone(),
        Side::Buy,
        Quantity::new(proposal.quantity_lots()).map_err(dependency)?,
        OrderKind::Limit {
            price: PriceTicks::new(ticks).map_err(dependency)?,
        },
        TimeInForce::Day,
    );

    mapping
        .instrument
        .validate_order(&order)
        .map_err(dependency)?;

    let canonical_artifact = artifact
        .to_json()
        .map_err(|error| IntakeError::InvalidArtifact(error.to_string()))?;

    PlanckPaperIntent::new(proposal, mapping.clone(), ids, order, &canonical_artifact)
}

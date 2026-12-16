//! Explicit units for compatible spot and linear futures products.

use crate::RvError;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum InstrumentKind {
    Spot,
    LinearDatedFuture { expiry_ns: u64 },
}

/// Normalized instrument metadata.
///
/// Example:
///
/// - base_asset: BTC
/// - quote_asset: USD
/// - base_atoms_per_unit: 100_000_000
/// - base_atoms_per_lot: 1_000_000 means 0.01 BTC per lot
/// - price_tick_quote_atoms: 1 means one cent per BTC when the
///   shared USD quote atom is one cent
///
/// Both legs must use the same definitions of base and quote atoms.
/// A quote atom is an accounting unit, not necessarily a venue's
/// smallest permitted cash increment.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct InstrumentSpec {
    pub id: String,
    pub base_asset: String,
    pub quote_asset: String,
    pub base_atoms_per_unit: u64,
    pub quote_atoms_per_unit: u64,
    pub base_atoms_per_lot: u64,
    pub price_tick_quote_atoms: u64,
    pub kind: InstrumentKind,
}

impl InstrumentSpec {
    pub fn validate(&self) -> Result<(), RvError> {
        let identifiers_valid = [
            self.id.as_str(),
            self.base_asset.as_str(),
            self.quote_asset.as_str(),
        ]
        .iter()
        .all(|value| {
            !value.is_empty() && value.is_ascii() && !value.chars().any(char::is_whitespace)
        });

        if !identifiers_valid
            || self.base_asset == self.quote_asset
            || self.base_atoms_per_unit == 0
            || self.quote_atoms_per_unit == 0
            || self.base_atoms_per_lot == 0
            || self.price_tick_quote_atoms == 0
        {
            return Err(RvError::InvalidInstrument);
        }

        if let InstrumentKind::LinearDatedFuture { expiry_ns: 0 } = self.kind {
            return Err(RvError::InvalidInstrument);
        }

        Ok(())
    }
}

/// Validate the assumptions required by this basis implementation.
pub fn validate_basis_pair(spot: &InstrumentSpec, future: &InstrumentSpec) -> Result<u64, RvError> {
    spot.validate()?;
    future.validate()?;

    let expiry_ns = match (spot.kind, future.kind) {
        (InstrumentKind::Spot, InstrumentKind::LinearDatedFuture { expiry_ns }) => expiry_ns,
        _ => return Err(RvError::IncompatibleProducts),
    };

    if spot.id == future.id
        || spot.base_asset != future.base_asset
        || spot.quote_asset != future.quote_asset
        || spot.base_atoms_per_unit != future.base_atoms_per_unit
        || spot.quote_atoms_per_unit != future.quote_atoms_per_unit
    {
        return Err(RvError::IncompatibleProducts);
    }

    Ok(expiry_ns)
}

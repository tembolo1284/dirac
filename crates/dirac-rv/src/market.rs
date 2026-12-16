//! Market observations with explicit instrument and synchronization state.

use dirac_core::Quote;

use crate::RvError;
use crate::instrument::InstrumentSpec;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct MarketQuote {
    pub instrument_id: String,
    pub quote: Quote,
    pub synchronized: bool,
}

impl MarketQuote {
    pub fn validate_for(
        &self,
        instrument: &InstrumentSpec,
        now_ns: u64,
        max_age_ns: u64,
    ) -> Result<(), RvError> {
        if self.instrument_id != instrument.id {
            return Err(RvError::InstrumentMismatch);
        }

        if !self.synchronized {
            return Err(RvError::UnsynchronizedBook);
        }

        let age_ns = now_ns
            .checked_sub(self.quote.timestamp_ns())
            .ok_or(RvError::FutureTimestamp)?;

        if age_ns > max_age_ns {
            return Err(RvError::StaleQuote);
        }

        Ok(())
    }
}

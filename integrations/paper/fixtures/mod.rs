//! Shared synthetic proposal for artifact examples and tests.

use dirac_paper_proposal::{
    Decision, PaperHandoff, PaperProposal, RecordedDataset, RunScope, SourceMetadata,
    StrategyConfig, dataset_sha256, propose_at,
};
use dirac_rv::instrument::{InstrumentKind, InstrumentSpec};

pub const RUN_ID: &str = "paper-run-001";
pub const ACCOUNT_ID: &str = "paper-account-001";

pub const RAW_QUOTES: &str = include_str!("../../../fixtures/paper-quotes.csv");

pub fn fixture() -> (PaperProposal, PaperHandoff) {
    let source = SourceMetadata {
        dataset_id: "paper-quotes-v1".into(),
        dataset_sha256: dataset_sha256(RAW_QUOTES),
        source_venue: "synthetic-planck-fixture".into(),
        stream_id: "btc-usd-book".into(),
        generation: "fixture-generation-1".into(),
        instrument_spec_version: 1,
        instrument: InstrumentSpec {
            id: "CRYPTO:SPOT:BTC:USD".into(),
            base_asset: "BTC".into(),
            quote_asset: "USD".into(),
            base_atoms_per_unit: 100_000_000,
            quote_atoms_per_unit: 100,
            base_atoms_per_lot: 1,
            price_tick_quote_atoms: 1,
            kind: InstrumentKind::Spot,
        },
    };

    let dataset = RecordedDataset::load(source, RAW_QUOTES).unwrap();

    let run = RunScope {
        run_id: RUN_ID.into(),
        account_id: ACCOUNT_ID.into(),
    };

    let proposal = match propose_at(&dataset, 1, &run, StrategyConfig::default()).unwrap() {
        Decision::Proposed(proposal) => *proposal,
        Decision::Skipped(reason) => {
            panic!("fixture did not propose: {reason:?}");
        }
    };

    let artifact = PaperHandoff::from_proposal(&proposal, RAW_QUOTES).unwrap();

    (proposal, artifact)
}

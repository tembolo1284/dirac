use std::error::Error;

use dirac_paper_proposal::{
    Decision, RecordedDataset, RunScope, SourceMetadata, StrategyConfig, dataset_sha256, propose_at,
};
use dirac_rv::instrument::{InstrumentKind, InstrumentSpec};

const INPUT: &str = include_str!("../../../fixtures/paper-quotes.csv");

fn main() -> Result<(), Box<dyn Error>> {
    let source = SourceMetadata {
        dataset_id: "paper-quotes-v1".into(),
        dataset_sha256: dataset_sha256(INPUT),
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

    let dataset = RecordedDataset::load(source, INPUT)?;

    let run = RunScope {
        run_id: "paper-run-001".into(),
        account_id: "paper-account-001".into(),
    };

    let config = StrategyConfig::default();

    println!(
        "sequence,status,environment,venue,dataset_sha256,generation,proposal_id,quantity_lots,limit_price_ticks,created_at_ns,valid_until_ns"
    );

    for index in 0..dataset.records().len() {
        let input = dataset.records()[index];
        let source = dataset.source();

        match propose_at(&dataset, index, &run, config)? {
            Decision::Skipped(reason) => {
                println!(
                    "{},Skipped:{reason:?},paper,planck,{},{},,,,,",
                    input.quote.sequence(),
                    source.dataset_sha256,
                    source.generation,
                );
            }
            Decision::Proposed(proposal) => {
                println!(
                    "{},Proposed,{},{},{},{},{},{},{},{},{}",
                    input.quote.sequence(),
                    proposal.environment(),
                    proposal.execution_venue(),
                    source.dataset_sha256,
                    source.generation,
                    proposal.context().proposal_id,
                    proposal.quantity_lots(),
                    proposal.limit_price_ticks(),
                    proposal.context().created_at_ns,
                    proposal.context().valid_until_ns,
                );
            }
        }
    }

    Ok(())
}

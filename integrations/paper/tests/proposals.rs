use dirac_paper_proposal::{
    Decision, PaperError, RecordedDataset, RunScope, SkipReason, SourceMetadata, StrategyConfig,
    dataset_sha256, propose_at,
};
use dirac_rv::instrument::{InstrumentKind, InstrumentSpec};

const INPUT: &str = include_str!("../../../fixtures/paper-quotes.csv");

fn source(text: &str) -> SourceMetadata {
    SourceMetadata {
        dataset_id: "paper-quotes-v1".into(),
        dataset_sha256: dataset_sha256(text),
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
    }
}

fn run() -> RunScope {
    RunScope {
        run_id: "paper-run-001".into(),
        account_id: "paper-account-001".into(),
    }
}

fn proposed(
    dataset: &RecordedDataset,
    run: &RunScope,
    config: StrategyConfig,
) -> Box<dirac_paper_proposal::PaperProposal> {
    match propose_at(dataset, 1, run, config).unwrap() {
        Decision::Proposed(proposal) => proposal,
        Decision::Skipped(reason) => {
            panic!("expected proposal, got {reason:?}");
        }
    }
}

#[test]
fn repeated_input_reproduces_the_entire_proposal() {
    let dataset = RecordedDataset::load(source(INPUT), INPUT).unwrap();

    let first = proposed(&dataset, &run(), StrategyConfig::default());
    let second = proposed(&dataset, &run(), StrategyConfig::default());

    assert_eq!(first, second);
    assert_eq!(first.context().proposal_id.len(), 64);
    assert_eq!(first.environment(), "paper");
    assert_eq!(first.execution_venue(), "planck");
    assert_eq!(first.purpose(), "controlled-scenario");
    assert_eq!(first.side(), "buy");
    assert_eq!(first.instruction(), "post-only-gtc");
    assert_eq!(first.quantity_lots(), 10_000);
    assert_eq!(first.limit_price_ticks(), 9_000_000);
    assert_eq!(first.input().quote.sequence(), 2);
    assert_eq!(first.context().created_at_ns, first.input().received_at_ns);
}

#[test]
fn fixture_proposes_only_sequences_two_and_seven() {
    let dataset = RecordedDataset::load(source(INPUT), INPUT).unwrap();
    let mut sequences = Vec::new();

    for index in 0..dataset.records().len() {
        if let Decision::Proposed(proposal) =
            propose_at(&dataset, index, &run(), StrategyConfig::default()).unwrap()
        {
            sequences.push(proposal.input().quote.sequence());
        }
    }

    assert_eq!(sequences, vec![2, 7]);
}

#[test]
fn unavailable_delayed_and_wide_inputs_are_suppressed() {
    let dataset = RecordedDataset::load(source(INPUT), INPUT).unwrap();

    for (index, reason) in [
        (0, SkipReason::FeedUnavailable),
        (2, SkipReason::WideSpread),
        (3, SkipReason::FeedUnavailable),
        (4, SkipReason::FeedUnavailable),
        (5, SkipReason::DelayedInput),
    ] {
        assert_eq!(
            propose_at(&dataset, index, &run(), StrategyConfig::default()),
            Ok(Decision::Skipped(reason))
        );
    }
}

#[test]
fn changed_scope_or_configuration_changes_identity() {
    let dataset = RecordedDataset::load(source(INPUT), INPUT).unwrap();
    let config = StrategyConfig::default();

    let original = proposed(&dataset, &run(), config);

    let changed_run = RunScope {
        run_id: "different-run".into(),
        ..run()
    };

    let changed_account = RunScope {
        account_id: "different-account".into(),
        ..run()
    };

    let changed_config = StrategyConfig {
        quantity_lots: 9_999,
        ..config
    };

    for changed in [
        proposed(&dataset, &changed_run, config),
        proposed(&dataset, &changed_account, config),
        proposed(&dataset, &run(), changed_config),
    ] {
        assert_ne!(
            original.context().proposal_id,
            changed.context().proposal_id
        );
    }
}

#[test]
fn generation_and_specification_are_bound_to_identity() {
    let original = RecordedDataset::load(source(INPUT), INPUT).unwrap();

    let mut changed_generation = source(INPUT);
    changed_generation.generation = "fixture-generation-2".into();

    let mut changed_spec = source(INPUT);
    changed_spec.instrument_spec_version = 2;
    changed_spec.instrument.base_atoms_per_lot = 2;

    let first = proposed(&original, &run(), StrategyConfig::default());

    for metadata in [changed_generation, changed_spec] {
        let changed = RecordedDataset::load(metadata, INPUT).unwrap();

        let second = proposed(&changed, &run(), StrategyConfig::default());

        assert_ne!(first.context().proposal_id, second.context().proposal_id);
    }
}

#[test]
fn changed_bytes_require_a_matching_dataset_checksum() {
    let changed = INPUT.replace("recovering", "replaying");

    assert!(matches!(
        RecordedDataset::load(source(INPUT), &changed),
        Err(PaperError::ChecksumMismatch)
    ));
}

#[test]
fn duplicate_sequence_is_rejected_before_replay() {
    let mut lines: Vec<&str> = INPUT.lines().collect();
    lines.push(lines[1]);

    let changed = lines.join("\n") + "\n";

    assert!(matches!(
        RecordedDataset::load(source(&changed), &changed),
        Err(PaperError::InvalidOrdering)
    ));
}

#[test]
fn source_time_cannot_exceed_receive_time() {
    let changed = INPUT.replacen("1704067200001000000", "1704067199999999999", 1);

    assert!(matches!(
        RecordedDataset::load(source(&changed), &changed),
        Err(PaperError::InvalidInput)
    ));
}

#[test]
fn invalid_configuration_and_unknown_record_are_rejected() {
    let dataset = RecordedDataset::load(source(INPUT), INPUT).unwrap();

    assert_eq!(
        propose_at(
            &dataset,
            1,
            &run(),
            StrategyConfig {
                quantity_lots: 0,
                ..StrategyConfig::default()
            }
        ),
        Err(PaperError::InvalidConfiguration)
    );

    assert_eq!(
        propose_at(&dataset, usize::MAX, &run(), StrategyConfig::default()),
        Err(PaperError::UnknownRecord)
    );
}

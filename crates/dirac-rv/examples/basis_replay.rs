use std::env;
use std::error::Error;
use std::fmt::Display;
use std::fs::File;
use std::io::{self, BufRead, BufReader, BufWriter, Write};
use std::process::ExitCode;
use std::str::FromStr;

use dirac_core::Quote;
use dirac_rv::basis::{BasisAnalysis, BasisConfig, CarryCosts};
use dirac_rv::instrument::{InstrumentKind, InstrumentSpec};
use dirac_rv::market::MarketQuote;
use dirac_rv::replay::{BasisReplay, MarketEvent, ReplayOutcome};

const SECOND_NS: u64 = 1_000_000_000;
const DAY_NS: u64 = 86_400 * SECOND_NS;
const START_NS: u64 = 1_000 * SECOND_NS;

const INPUT_HEADER: &str = "event_ns,instrument_id,sequence,timestamp_ns,bid_ticks,ask_ticks,bid_lots,ask_lots,synchronized";

const OUTPUT_HEADER: &str = "event_ns,status,spot_lots,futures_contracts,gross_quote_atoms,cost_quote_atoms,net_quote_atoms";

fn invalid(message: impl Into<String>) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, message.into())
}

fn field<T>(text: &str, name: &str, line: usize) -> Result<T, io::Error>
where
    T: FromStr,
    T::Err: Display,
{
    text.trim()
        .parse()
        .map_err(|error| invalid(format!("line {line}: invalid {name}: {error}")))
}

fn parse_event(text: &str, line: usize) -> Result<MarketEvent, io::Error> {
    let fields: Vec<&str> = text.split(',').collect();

    if fields.len() != 9 {
        return Err(invalid(format!(
            "line {line}: expected exactly nine columns"
        )));
    }

    let synchronized = match fields[8].trim() {
        "0" => false,
        "1" => true,
        _ => {
            return Err(invalid(format!("line {line}: synchronized must be 0 or 1")));
        }
    };

    let quote = Quote::new(
        field(fields[2], "sequence", line)?,
        field(fields[3], "timestamp_ns", line)?,
        field(fields[4], "bid_ticks", line)?,
        field(fields[5], "ask_ticks", line)?,
        field(fields[6], "bid_lots", line)?,
        field(fields[7], "ask_lots", line)?,
    )
    .map_err(|error| invalid(format!("line {line}: {error}")))?;

    Ok(MarketEvent {
        evaluated_at_ns: field(fields[0], "event_ns", line)?,
        market: MarketQuote {
            instrument_id: fields[1].trim().to_owned(),
            quote,
            synchronized,
        },
    })
}

fn synthetic_replay() -> Result<BasisReplay, Box<dyn Error>> {
    let spot = InstrumentSpec {
        id: "SYNTH-BTC-USD-SPOT".into(),
        base_asset: "BTC".into(),
        quote_asset: "USD".into(),
        base_atoms_per_unit: 100_000_000,
        quote_atoms_per_unit: 100,
        base_atoms_per_lot: 100_000,
        price_tick_quote_atoms: 1,
        kind: InstrumentKind::Spot,
    };

    let future = InstrumentSpec {
        id: "SYNTH-BTC-USD-90D".into(),
        base_atoms_per_lot: 1_000_000,
        kind: InstrumentKind::LinearDatedFuture {
            expiry_ns: START_NS + 90 * DAY_NS,
        },
        ..spot.clone()
    };

    let config = BasisConfig {
        futures_contracts: 1,
        now_ns: START_NS,
        max_quote_age_ns: SECOND_NS,
        max_quote_skew_ns: SECOND_NS / 2,
        min_remaining_ns: DAY_NS,
        min_net_profit_quote_atoms: 100,
    };

    let costs = CarryCosts {
        spot_entry_fee: 100,
        futures_entry_fee: 100,
        financing: 500,
        collateral_opportunity_cost: 100,
        exit_and_settlement_reserve: 200,
    };

    Ok(BasisReplay::new(spot, future, config, costs)?)
}

fn write_outcome<W: Write>(
    writer: &mut W,
    event_ns: u64,
    outcome: ReplayOutcome,
) -> io::Result<()> {
    match outcome {
        ReplayOutcome::WaitingForPair => {
            writeln!(writer, "{event_ns},Waiting,,,,,")
        }
        ReplayOutcome::Rejected(error) => {
            writeln!(writer, "{event_ns},Rejected:{error:?},,,,,")
        }
        ReplayOutcome::Evaluated(analysis) => {
            let (status, metrics) = match *analysis {
                BasisAnalysis::Candidate(proposal) => ("Candidate", proposal.metrics),
                BasisAnalysis::BelowThreshold(metrics) => ("BelowThreshold", metrics),
            };

            writeln!(
                writer,
                "{event_ns},{status},{},{},{},{},{}",
                metrics.spot_lots,
                metrics.futures_contracts,
                metrics.gross_spread_quote_atoms,
                metrics.estimated_cost_quote_atoms,
                metrics.estimated_net_quote_atoms,
            )
        }
    }
}

fn replay<R: BufRead, W: Write>(reader: R, mut writer: W) -> Result<(), Box<dyn Error>> {
    let mut lines = reader.lines();

    let header = lines
        .next()
        .ok_or_else(|| invalid("missing CSV header"))??;

    if header != INPUT_HEADER {
        return Err(invalid(format!("expected CSV header: {INPUT_HEADER}")).into());
    }

    let mut engine = synthetic_replay()?;

    writeln!(writer, "{OUTPUT_HEADER}")?;

    for (index, line) in lines.enumerate() {
        let line_number = index + 2;
        let event = parse_event(&line?, line_number)?;
        let event_ns = event.evaluated_at_ns;

        let outcome = engine
            .on_event(event)
            .map_err(|error| invalid(format!("line {line_number}: {error}")))?;

        write_outcome(&mut writer, event_ns, outcome)?;
    }

    writer.flush()?;
    Ok(())
}

fn run() -> Result<(), Box<dyn Error>> {
    let mut args = env::args_os().skip(1);

    let path = args
        .next()
        .ok_or_else(|| invalid("usage: basis_replay <basis-events.csv>"))?;

    if args.next().is_some() {
        return Err(invalid("usage: basis_replay <basis-events.csv>").into());
    }

    let reader = BufReader::new(File::open(path)?);
    let stdout = io::stdout();

    replay(reader, BufWriter::new(stdout.lock()))
}

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("basis-replay: {error}");
            ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use dirac_rv::RvError;
    use dirac_rv::replay::ReplayError;
    use std::io::Cursor;

    const EVENTS: &str = include_str!("../../../fixtures/basis-events.csv");

    const EXPECTED: &str = include_str!("../../../fixtures/basis-expected.csv");

    fn event(time: u64, instrument: &str, sequence: u64, synchronized: bool) -> MarketEvent {
        MarketEvent {
            evaluated_at_ns: time,
            market: MarketQuote {
                instrument_id: instrument.into(),
                quote: Quote::new(sequence, time, 10_200_000, 10_200_100, 100, 100).unwrap(),
                synchronized,
            },
        }
    }

    #[test]
    fn shared_fixture_matches_expected_results() {
        let mut output = Vec::new();

        replay(Cursor::new(EVENTS), &mut output).unwrap();

        assert_eq!(String::from_utf8(output).unwrap(), EXPECTED);
    }

    #[test]
    fn invalid_sequence_does_not_advance_evaluation_time() {
        let mut engine = synthetic_replay().unwrap();

        engine
            .on_event(event(START_NS, "SYNTH-BTC-USD-SPOT", 1, true))
            .unwrap();

        assert_eq!(
            engine.on_event(event(START_NS + 100, "SYNTH-BTC-USD-SPOT", 1, true,)),
            Err(ReplayError::NonIncreasingSequence)
        );

        // This remains valid because the rejected event did not advance time.
        assert!(
            engine
                .on_event(event(START_NS + 50, "SYNTH-BTC-USD-SPOT", 2, true,))
                .is_ok()
        );
    }

    #[test]
    fn unhealthy_book_replaces_previous_healthy_book() {
        let mut engine = synthetic_replay().unwrap();

        engine
            .on_event(event(START_NS, "SYNTH-BTC-USD-SPOT", 1, true))
            .unwrap();

        engine
            .on_event(event(START_NS, "SYNTH-BTC-USD-90D", 1, true))
            .unwrap();

        let outcome = engine
            .on_event(event(START_NS + 100, "SYNTH-BTC-USD-SPOT", 2, false))
            .unwrap();

        assert_eq!(
            outcome,
            ReplayOutcome::Rejected(RvError::UnsynchronizedBook)
        );

        let outcome = engine
            .on_event(event(START_NS + 200, "SYNTH-BTC-USD-90D", 2, true))
            .unwrap();

        assert_eq!(
            outcome,
            ReplayOutcome::Rejected(RvError::UnsynchronizedBook)
        );
    }

    #[test]
    fn rejects_unknown_instruments_and_backward_time() {
        let mut engine = synthetic_replay().unwrap();

        assert_eq!(
            engine.on_event(event(START_NS, "UNKNOWN", 1, true)),
            Err(ReplayError::UnknownInstrument)
        );

        engine
            .on_event(event(START_NS, "SYNTH-BTC-USD-SPOT", 1, true))
            .unwrap();

        assert_eq!(
            engine.on_event(event(START_NS - 1, "SYNTH-BTC-USD-90D", 1, true,)),
            Err(ReplayError::BackwardEvaluationTime)
        );
    }

    #[test]
    fn rejects_backward_instrument_timestamp() {
        let mut engine = synthetic_replay().unwrap();

        engine
            .on_event(event(START_NS, "SYNTH-BTC-USD-SPOT", 1, true))
            .unwrap();

        let mut backward = event(START_NS + 1, "SYNTH-BTC-USD-SPOT", 2, true);

        backward.market.quote =
            Quote::new(2, START_NS - 1, 10_200_000, 10_200_100, 100, 100).unwrap();

        assert_eq!(
            engine.on_event(backward),
            Err(ReplayError::BackwardQuoteTimestamp)
        );
    }
}

//! Replay single-instrument quotes through the baseline strategy.

use std::env;
use std::error::Error;
use std::fmt::Display;
use std::fs::File;
use std::io::{self, BufRead, BufReader, BufWriter, Write};
use std::process::ExitCode;
use std::str::FromStr;

use dirac_core::{DecisionReason, Quote};
use dirac_strategy::{Momentum, MomentumConfig};

const INPUT_HEADER: &str = "sequence,timestamp_ns,bid_ticks,ask_ticks,bid_lots,ask_lots";

const OUTPUT_HEADER: &str = "sequence,timestamp_ns,target_lots,reason";

fn invalid_data(message: impl Into<String>) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, message.into())
}

fn parse_field<T>(value: &str, name: &str, line_number: usize) -> Result<T, io::Error>
where
    T: FromStr,
    T::Err: Display,
{
    value
        .trim()
        .parse::<T>()
        .map_err(|error| invalid_data(format!("line {line_number}: invalid {name}: {error}")))
}

fn parse_quote(line: &str, line_number: usize) -> Result<Quote, io::Error> {
    let mut fields = line.split(',');
    let mut values = [""; 6];

    for value in &mut values {
        *value = fields.next().ok_or_else(|| {
            invalid_data(format!("line {line_number}: expected exactly six columns"))
        })?;
    }

    if fields.next().is_some() {
        return Err(invalid_data(format!(
            "line {line_number}: expected exactly six columns"
        )));
    }

    Quote::new(
        parse_field(values[0], "sequence", line_number)?,
        parse_field(values[1], "timestamp_ns", line_number)?,
        parse_field(values[2], "bid_ticks", line_number)?,
        parse_field(values[3], "ask_ticks", line_number)?,
        parse_field(values[4], "bid_lots", line_number)?,
        parse_field(values[5], "ask_lots", line_number)?,
    )
    .map_err(|error| invalid_data(format!("line {line_number}: {error}")))
}

fn reason_label(reason: DecisionReason) -> &'static str {
    match reason {
        DecisionReason::Warmup => "Warmup",
        DecisionReason::RisingPrice => "RisingPrice",
        DecisionReason::FallingPrice => "FallingPrice",
        DecisionReason::BelowThreshold => "BelowThreshold",
        DecisionReason::WideSpread => "WideSpread",
    }
}

fn replay<R: BufRead, W: Write>(reader: R, mut writer: W) -> Result<u64, Box<dyn Error>> {
    let mut lines = reader.lines();

    let header = lines
        .next()
        .ok_or_else(|| invalid_data("missing CSV header"))??;

    if header != INPUT_HEADER {
        return Err(invalid_data(format!("expected CSV header: {INPUT_HEADER}")).into());
    }

    let mut strategy = Momentum::new(MomentumConfig::default())?;
    let mut count = 0_u64;

    writeln!(writer, "{OUTPUT_HEADER}")?;

    for (index, line) in lines.enumerate() {
        let line_number = index + 2;
        let line = line?;
        let quote = parse_quote(&line, line_number)?;

        let intent = strategy
            .on_quote(quote)
            .map_err(|error| invalid_data(format!("line {line_number}: {error}")))?;

        writeln!(
            writer,
            "{},{},{},{}",
            intent.sequence,
            intent.timestamp_ns,
            intent.target_lots,
            reason_label(intent.reason)
        )?;

        count += 1;
    }

    writer.flush()?;
    Ok(count)
}

fn run() -> Result<(), Box<dyn Error>> {
    let mut args = env::args_os().skip(1);

    let path = args.next().ok_or_else(|| {
        io::Error::new(
            io::ErrorKind::InvalidInput,
            "usage: dirac-replay <quotes.csv>",
        )
    })?;

    if args.next().is_some() {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "usage: dirac-replay <quotes.csv>",
        )
        .into());
    }

    if path == "--help" || path == "-h" {
        println!("Usage: dirac-replay <quotes.csv>");
        println!("Writes single-instrument position intentions as CSV.");
        return Ok(());
    }

    let reader = BufReader::new(File::open(path)?);
    let stdout = io::stdout();
    let writer = BufWriter::new(stdout.lock());

    let count = replay(reader, writer)?;
    eprintln!("replayed {count} quotes");

    Ok(())
}

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("dirac-replay: {error}");
            ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    const QUOTES: &str = include_str!("../../../fixtures/quotes.csv");
    const EXPECTED: &str = include_str!("../../../fixtures/expected.csv");

    #[test]
    fn fixture_matches_expected_decisions() {
        let mut output = Vec::new();
        let count = replay(Cursor::new(QUOTES), &mut output).unwrap();

        assert_eq!(count, 8);
        assert_eq!(String::from_utf8(output).unwrap(), EXPECTED);
    }

    #[test]
    fn rejects_duplicate_sequence_after_wide_spread() {
        let input = format!(
            "{INPUT_HEADER}\n\
             1,100,100,101,10,10\n\
             2,200,100,110,10,10\n\
             2,300,110,111,10,10\n"
        );

        let error = replay(Cursor::new(input), Vec::new()).unwrap_err();

        assert!(error.to_string().contains("line 4"));
        assert!(error.to_string().contains("sequence must increase"));
    }

    #[test]
    fn rejects_invalid_quote_and_extra_columns() {
        assert!(parse_quote("1,100,102,101,10,10", 2).is_err());
        assert!(parse_quote("1,100,100,101,10,10,extra", 2).is_err());
        assert!(parse_quote("1,100,100,101,10", 2).is_err());
    }

    #[test]
    fn rejects_wrong_header() {
        let error = replay(Cursor::new("wrong,header\n"), Vec::new()).unwrap_err();

        assert!(error.to_string().contains("expected CSV header"));
    }
}

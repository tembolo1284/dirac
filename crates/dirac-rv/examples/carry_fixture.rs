use std::env;
use std::error::Error;
use std::fs::File;
use std::io::{self, BufRead, BufReader, BufWriter, Write};
use std::process::ExitCode;

use dirac_rv::carry::{CostInputs, estimate_costs};

const INPUT_HEADER: &str = "case,spot_notional,futures_notional,financed_spot,collateral,horizon_ns,spot_fee_bps,futures_fee_bps,financing_bps,spot_cash_bps,collateral_bps,exit_reserve,expected_spot_fee,expected_futures_fee,expected_borrowed_interest,expected_spot_cash_cost,expected_collateral_cost,expected_total";

const OUTPUT_HEADER: &str = "case,spot_entry_fee,futures_entry_fee,borrowed_spot_interest,spot_cash_opportunity_cost,collateral_opportunity_cost,exit_and_settlement_reserve,total";

fn invalid(message: impl Into<String>) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, message.into())
}

fn evaluate_row(line: &str, line_number: usize) -> Result<String, Box<dyn Error>> {
    let fields: Vec<&str> = line.split(',').collect();

    if fields.len() != 18 {
        return Err(invalid(format!("line {line_number}: expected eighteen columns")).into());
    }

    let name = fields[0];

    if name.is_empty() {
        return Err(invalid("case name cannot be empty").into());
    }

    let values: Vec<u128> = fields[1..]
        .iter()
        .map(|field| field.trim().parse::<u128>())
        .collect::<Result<_, _>>()?;

    let estimate = estimate_costs(CostInputs {
        spot_entry_notional: values[0],
        futures_entry_notional: values[1],
        financed_spot_quote_atoms: values[2],
        collateral_quote_atoms: values[3],
        holding_period_ns: u64::try_from(values[4])?,
        spot_entry_fee_bps: u32::try_from(values[5])?,
        futures_entry_fee_bps: u32::try_from(values[6])?,
        annual_financing_bps: u64::try_from(values[7])?,
        annual_spot_cash_hurdle_bps: u64::try_from(values[8])?,
        annual_collateral_hurdle_bps: u64::try_from(values[9])?,
        exit_reserve_quote_atoms: values[10],
    })?;

    let actual = [
        estimate.carry_costs.spot_entry_fee,
        estimate.carry_costs.futures_entry_fee,
        estimate.borrowed_spot_interest,
        estimate.spot_cash_opportunity_cost,
        estimate.carry_costs.collateral_opportunity_cost,
        estimate.carry_costs.total()?,
    ];

    if actual.as_slice() != &values[11..17] {
        return Err(invalid(format!(
            "line {line_number}: case {name} differs from expected costs"
        ))
        .into());
    }

    Ok(format!(
        "{name},{},{},{},{},{},{},{}",
        actual[0],
        actual[1],
        actual[2],
        actual[3],
        actual[4],
        estimate.carry_costs.exit_and_settlement_reserve,
        actual[5],
    ))
}

fn replay<R: BufRead, W: Write>(reader: R, mut writer: W) -> Result<(), Box<dyn Error>> {
    let mut lines = reader.lines();

    let header = lines
        .next()
        .ok_or_else(|| invalid("missing CSV header"))??;

    if header != INPUT_HEADER {
        return Err(invalid("unexpected carry fixture header").into());
    }

    writeln!(writer, "{OUTPUT_HEADER}")?;

    for (index, line) in lines.enumerate() {
        let result = evaluate_row(&line?, index + 2)?;
        writeln!(writer, "{result}")?;
    }

    writer.flush()?;
    Ok(())
}

fn run() -> Result<(), Box<dyn Error>> {
    let mut args = env::args_os().skip(1);

    let path = args
        .next()
        .ok_or_else(|| invalid("usage: carry_fixture <carry-costs.csv>"))?;

    if args.next().is_some() {
        return Err(invalid("usage: carry_fixture <carry-costs.csv>").into());
    }

    let reader = BufReader::new(File::open(path)?);
    let stdout = io::stdout();

    replay(reader, BufWriter::new(stdout.lock()))
}

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("carry-fixture: {error}");
            ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    #[test]
    fn all_shared_cost_cases_match() {
        let fixture = include_str!("../../../fixtures/carry-costs.csv");

        let mut output = Vec::new();
        replay(Cursor::new(fixture), &mut output).unwrap();

        let text = String::from_utf8(output).unwrap();

        assert_eq!(text.lines().count(), 7);
        assert!(text.contains("cash_funded,100,51,0,987,148,200,1486"));
    }

    #[test]
    fn incorrect_expected_cost_is_detected() {
        let row = "annual,100000,102000,100000,20000,31536000000000000,10,5,500,400,300,200,100,51,5000,0,600,1";

        assert!(evaluate_row(row, 2).is_err());
    }
}

#[path = "../fixtures/day.rs"]
mod fixtures;

use std::error::Error;
use std::fs::{self, OpenOptions};
use std::io::{self, Read, Write};

use dirac_paper_proposal::day::DayHandoff;
use dirac_paper_proposal::freshness::check_replay;
use dirac_paper_proposal::handoff::MAX_DOCUMENT_BYTES;

fn invalid() -> io::Error {
    io::Error::new(
        io::ErrorKind::InvalidInput,
        "usage: day_handoff export PATH SEQUENCE | \
         inspect PATH RUN ACCOUNT REPLAY_NOW_NS MAX_AGE_NS",
    )
}

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<String> = std::env::args().skip(1).collect();

    match args.as_slice() {
        [command, path, sequence] if command == "export" => {
            let sequence: u64 = sequence.parse()?;

            if !matches!(sequence, 2 | 7) {
                return Err(invalid().into());
            }

            let text = fixtures::fixture(sequence).to_json()?;

            let mut file = OpenOptions::new().create_new(true).write(true).open(path)?;

            file.write_all(text.as_bytes())?;
            file.sync_all()?;

            println!("Exported explicit paper DAY artifact: {path}");
        }

        [command, path, run, account, now, max_age] if command == "inspect" => {
            let mut text = String::new();

            fs::File::open(path)?
                .take((MAX_DOCUMENT_BYTES + 1) as u64)
                .read_to_string(&mut text)?;

            let artifact = DayHandoff::from_json(&text)?;
            let proposal = artifact.reproduce_for(run, account)?;

            check_replay(&proposal, now.parse()?, max_age.parse()?)?;

            println!("Proposal: {}", proposal.context().proposal_id);
            println!(
                "Instruction: {}; post_only={}",
                proposal.instruction(),
                proposal.post_only()
            );
            println!("Sequence: {}", proposal.input().quote.sequence());
            println!("Replay admission: PASSED; not a risk approval.");
        }

        _ => return Err(invalid().into()),
    }

    println!("No approval, reservation, or order issued.");

    Ok(())
}

#[path = "../fixtures/mod.rs"]
mod fixtures;

use std::error::Error;
use std::fs::{File, OpenOptions};
use std::io::{self, Read, Write};

use dirac_paper_proposal::handoff::MAX_DOCUMENT_BYTES;
use dirac_planck_intake::bind_json;

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<String> = std::env::args().skip(1).collect();

    let [artifact_path, output_path] = args.as_slice() else {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "usage: bind_day ARTIFACT OUTPUT",
        )
        .into());
    };

    let expected = fixtures::artifact(2).reproduce()?;

    let mut text = String::new();

    File::open(artifact_path)?
        .take((MAX_DOCUMENT_BYTES + 1) as u64)
        .read_to_string(&mut text)?;

    let intent = bind_json(
        &text,
        &fixtures::mapping(),
        fixtures::ids(),
        fixtures::clock(),
    )?;

    if intent.proposal().context().proposal_id != expected.context().proposal_id {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "example requires the sequence-2 fixture",
        )
        .into());
    }

    let evidence = intent.to_json()?;

    let mut output = OpenOptions::new()
        .create_new(true)
        .write(true)
        .open(output_path)?;

    output.write_all(evidence.as_bytes())?;
    output.sync_all()?;

    println!("Proposal: {}", intent.proposal().context().proposal_id);
    println!("Paper request fingerprint: {}", intent.fingerprint());
    println!("Pauli core instruction: DAY limit; post_only=false");
    println!("Evidence: {output_path}");
    println!("No risk approval, claim, reservation or order issued.");

    Ok(())
}

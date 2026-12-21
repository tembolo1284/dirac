#[path = "../fixtures/mod.rs"]
mod fixtures;

use std::error::Error;
use std::io;
use std::path::Path;

use dirac_paper_proposal::store;

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<String> = std::env::args().skip(1).collect();

    match args.as_slice() {
        [command, path] if command == "export" => {
            let (proposal, artifact) = fixtures::fixture();

            let outcome = store::save_new(Path::new(path), &artifact)?;

            println!("Artifact: {path}");
            println!("Storage result: {outcome:?}");
            println!("Proposal: {}", proposal.context().proposal_id);
            println!("Environment: {}", proposal.environment());
            println!("Venue: {}", proposal.execution_venue());
            println!("No approval or order was issued.");
        }

        [command, path, run, account] if command == "inspect" => {
            let artifact = store::load(Path::new(path))?;
            let proposal = artifact.reproduce_for(run, account)?;

            println!("Reproduction: PASSED");
            println!("Proposal: {}", proposal.context().proposal_id);
            println!("Run: {}", proposal.run().run_id);
            println!("Account: {}", proposal.run().account_id);
            println!("Source sequence: {}", proposal.input().quote.sequence());
            println!("Quantity lots: {}", proposal.quantity_lots());
            println!("Limit price ticks: {}", proposal.limit_price_ticks());
            println!("Valid offline artifact; not a risk approval.");
        }

        _ => {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "usage: paper_handoff export PATH | inspect PATH RUN ACCOUNT",
            )
            .into());
        }
    }

    Ok(())
}

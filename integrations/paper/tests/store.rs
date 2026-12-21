#[path = "../fixtures/mod.rs"]
mod fixtures;

use std::fs::{self, File};
use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};

use dirac_paper_proposal::handoff::MAX_DOCUMENT_BYTES;
use dirac_paper_proposal::store::{SaveOutcome, StoreError, load, save_new};
use dirac_paper_proposal::{Decision, PaperHandoff, RecordedDataset, RunScope, propose_at};

static NEXT_DIRECTORY: AtomicU64 = AtomicU64::new(0);

struct TemporaryDirectory {
    path: PathBuf,
}

impl Default for TemporaryDirectory {
    fn default() -> Self {
        loop {
            let number = NEXT_DIRECTORY.fetch_add(1, Ordering::Relaxed);

            let path =
                std::env::temp_dir().join(format!("dirac-handoff-{}-{number}", std::process::id()));

            match fs::create_dir(&path) {
                Ok(()) => return Self { path },
                Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => {
                    continue;
                }
                Err(error) => panic!("cannot create directory: {error}"),
            }
        }
    }
}

impl Drop for TemporaryDirectory {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.path);
    }
}

#[test]
fn write_load_and_identical_retry_are_idempotent() {
    let directory = TemporaryDirectory::default();
    let path = directory.path.join("proposal.json");
    let (proposal, artifact) = fixtures::fixture();

    assert_eq!(save_new(&path, &artifact).unwrap(), SaveOutcome::Created);

    let bytes_before = fs::read(&path).unwrap();

    assert_eq!(
        save_new(&path, &artifact).unwrap(),
        SaveOutcome::AlreadyPresent
    );

    assert_eq!(fs::read(&path).unwrap(), bytes_before);

    let recovered = load(&path).unwrap();
    assert_eq!(recovered.reproduce().unwrap(), proposal);
}

#[test]
fn different_valid_content_cannot_overwrite_an_artifact() {
    let directory = TemporaryDirectory::default();
    let path = directory.path.join("proposal.json");
    let (original, artifact) = fixtures::fixture();

    save_new(&path, &artifact).unwrap();

    let dataset = RecordedDataset::load(original.source().clone(), fixtures::RAW_QUOTES).unwrap();

    let run = RunScope {
        run_id: "another-paper-run".into(),
        account_id: fixtures::ACCOUNT_ID.into(),
    };

    let changed = match propose_at(&dataset, 1, &run, original.config()).unwrap() {
        Decision::Proposed(proposal) => *proposal,
        Decision::Skipped(reason) => panic!("{reason:?}"),
    };

    let changed_artifact = PaperHandoff::from_proposal(&changed, fixtures::RAW_QUOTES).unwrap();

    assert!(matches!(
        save_new(&path, &changed_artifact),
        Err(StoreError::Conflict)
    ));

    assert_eq!(load(&path).unwrap().reproduce().unwrap(), original);
}

#[test]
fn damaged_existing_file_is_not_overwritten() {
    let directory = TemporaryDirectory::default();
    let path = directory.path.join("proposal.json");
    let (_, artifact) = fixtures::fixture();

    fs::write(&path, b"{unfinished").unwrap();

    assert!(save_new(&path, &artifact).is_err());

    assert_eq!(fs::read(&path).unwrap(), b"{unfinished");
}

#[test]
fn oversized_file_is_rejected() {
    let directory = TemporaryDirectory::default();
    let path = directory.path.join("oversized.json");

    File::create(&path)
        .unwrap()
        .set_len((MAX_DOCUMENT_BYTES + 1) as u64)
        .unwrap();

    assert!(load(&path).is_err());
}

#[cfg(unix)]
#[test]
fn symbolic_link_is_not_accepted_as_an_existing_artifact() {
    use std::os::unix::fs::symlink;

    let directory = TemporaryDirectory::default();
    let original = directory.path.join("original.json");
    let alias = directory.path.join("alias.json");
    let (_, artifact) = fixtures::fixture();

    save_new(&original, &artifact).unwrap();
    symlink(&original, &alias).unwrap();

    assert!(load(&alias).is_err());
    assert!(save_new(&alias, &artifact).is_err());
}

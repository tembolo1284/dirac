//! Write-once storage for offline paper artifacts.
//!
//! This is not an order journal, submission claim, or approval registry.

use std::error::Error;
use std::fmt;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Write};
use std::path::Path;

use crate::handoff::{HandoffError, MAX_DOCUMENT_BYTES, PaperHandoff};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SaveOutcome {
    Created,
    AlreadyPresent,
}

#[derive(Debug)]
pub enum StoreError {
    Io(io::Error),
    InvalidArtifact(HandoffError),
    Conflict,
    UncertainWrite(io::Error),
}

impl fmt::Display for StoreError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Io(error) => write!(f, "artifact I/O failed: {error}"),
            Self::InvalidArtifact(error) => write!(f, "{error}"),
            Self::Conflict => f.write_str("artifact path already contains different content"),
            Self::UncertainWrite(error) => {
                write!(
                    f,
                    "artifact write may be incomplete; inspect before retrying: {error}"
                )
            }
        }
    }
}

impl Error for StoreError {
    fn source(&self) -> Option<&(dyn Error + 'static)> {
        match self {
            Self::Io(error) | Self::UncertainWrite(error) => Some(error),
            Self::InvalidArtifact(error) => Some(error),
            Self::Conflict => None,
        }
    }
}

impl From<io::Error> for StoreError {
    fn from(error: io::Error) -> Self {
        Self::Io(error)
    }
}

impl From<HandoffError> for StoreError {
    fn from(error: HandoffError) -> Self {
        Self::InvalidArtifact(error)
    }
}

pub fn load(path: impl AsRef<Path>) -> Result<PaperHandoff, StoreError> {
    let path = path.as_ref();
    let metadata = fs::symlink_metadata(path)?;

    if !metadata.file_type().is_file() || metadata.len() > MAX_DOCUMENT_BYTES as u64 {
        return Err(HandoffError::InvalidDocument.into());
    }

    let file = File::open(path)?;
    let mut bytes = Vec::new();

    file.take((MAX_DOCUMENT_BYTES + 1) as u64)
        .read_to_end(&mut bytes)?;

    if bytes.len() > MAX_DOCUMENT_BYTES {
        return Err(HandoffError::InvalidDocument.into());
    }

    let text = String::from_utf8(bytes).map_err(|_| HandoffError::InvalidDocument)?;

    Ok(PaperHandoff::from_json(&text)?)
}

pub fn save_new(
    path: impl AsRef<Path>,
    document: &PaperHandoff,
) -> Result<SaveOutcome, StoreError> {
    let path = path.as_ref();
    let text = document.to_json()?;

    let mut file = match OpenOptions::new().write(true).create_new(true).open(path) {
        Ok(file) => file,
        Err(error) if error.kind() == io::ErrorKind::AlreadyExists => {
            return if load(path)? == *document {
                Ok(SaveOutcome::AlreadyPresent)
            } else {
                Err(StoreError::Conflict)
            };
        }
        Err(error) => return Err(StoreError::Io(error)),
    };

    file.write_all(text.as_bytes())
        .map_err(StoreError::UncertainWrite)?;

    file.sync_all().map_err(StoreError::UncertainWrite)?;

    let parent = path
        .parent()
        .filter(|parent| !parent.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));

    File::open(parent)
        .and_then(|directory| directory.sync_all())
        .map_err(StoreError::UncertainWrite)?;

    Ok(SaveOutcome::Created)
}

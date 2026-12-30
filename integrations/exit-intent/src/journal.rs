//! Single-owner synthetic paper evidence. Rebuild on each operation.

use crate::{Profile, Review, Scope};
use dirac_strategy::exit::{Event, Group, Input, Report, SpotPlan};
use sha2::{Digest, Sha256};
use std::{
    fs::{self, File},
    io::{Error, ErrorKind, Read, Result, Write},
    path::Path,
};

const LIMIT: usize = 256;
const MAX: u64 = 16384;

pub struct Journal<'a> {
    pub dir: &'a Path,
    pub scope: Scope<'a>,
    pub plan: SpotPlan,
    pub profile: Profile,
}

pub struct Snapshot {
    pub status: &'static str,
    pub tip: String,
    pub document: String,
}

fn bad(msg: &'static str) -> Error {
    Error::new(ErrorKind::InvalidData, msg)
}

fn number(s: &str) -> Result<u64> {
    let n = s.parse::<u64>().map_err(|_| bad("integer"))?;

    if n.to_string() != s {
        return Err(bad("noncanonical integer"));
    }

    Ok(n)
}

// Absolute times match the normalized 10A replay input.
fn parse(cmd: &str) -> Result<Event> {
    if cmd.len() > 256 {
        return Err(bad("command length"));
    }

    let mut words = cmd.split(' ');

    let id = number(words.next().unwrap_or_default())?;
    let now = number(words.next().unwrap_or_default())?;
    let op = words.next().ok_or_else(|| bad("missing opcode"))?;

    let args = words.map(number).collect::<Result<Vec<_>>>()?;

    let input = match (op, args.as_slice()) {
        ("buy", &[n]) => Input::Buy(n),
        ("cancel_entry", []) => Input::CancelEntry,
        ("entry_done", &[n]) => Input::EntryDone(n),
        ("clock", []) => Input::Clock,

        ("bid", &[sequence, observed_ms, ticks, s]) if s <= 1 => Input::Bid {
            sequence,
            observed_ms,
            ticks,
            synchronized: s == 1,
        },

        ("linked" | "stop" | "profit" | "reduce", &[generation, lots]) => {
            let group = match op {
                "linked" => Group::Linked,
                "stop" => Group::Stop,
                "profit" => Group::Profit,
                _ => Group::Reduce,
            };

            Input::Reserve {
                generation,
                group,
                lots,
            }
        }

        (_, [g, tail @ ..]) => {
            let report = match (op, tail) {
                ("ack", &[n]) => Report::Ack(n),
                ("reconfirm", &[n]) => Report::Reconfirm(n),
                ("take", &[n]) => Report::Take(n),
                ("stopped", &[n]) => Report::Stopped(n),
                ("reduced", &[n]) => Report::Reduced(n),
                ("lost", []) => Report::Lost,
                ("clear", []) => Report::Clear,
                ("cancel", []) => Report::Cancel,
                _ => return Err(bad("report")),
            };

            Input::Update(*g, report)
        }

        _ => return Err(bad("event")),
    };

    Ok(Event { id, now, input })
}

fn record(i: usize, prev: &str, cmd: &str, doc: &str) -> String {
    format!("dirac-exit-log-v1 {i} {prev}\n{cmd}\n{doc}\n")
}

fn hash(text: &str) -> String {
    format!("{:x}", Sha256::digest(text.as_bytes()))
}

impl Journal<'_> {
    fn review(&self) -> Result<Review> {
        Review::new(self.scope, self.plan, self.profile).map_err(bad)
    }

    fn write(
        &self,
        i: usize,
        prev: &str,
        cmd: &str,
        doc: String,
        status: &'static str,
    ) -> Result<Snapshot> {
        let bytes = record(i, prev, cmd, &doc);

        if i >= LIMIT || bytes.len() as u64 > MAX {
            return Err(bad("journal capacity"));
        }

        let mut file = File::create_new(self.dir.join(format!("{i:04}.rec")))?;

        file.write_all(bytes.as_bytes())?;
        file.sync_all()?;

        File::open(self.dir)?.sync_all()?;

        Ok(Snapshot {
            status,
            tip: hash(&bytes),
            document: doc,
        })
    }

    pub fn create(&self) -> Result<Snapshot> {
        let doc = self.review()?.document();

        let root = self.dir.parent().ok_or_else(|| bad("journal path"))?;

        let parent = File::open(if root.as_os_str().is_empty() {
            Path::new(".")
        } else {
            root
        })?;

        fs::create_dir(self.dir)?;
        parent.sync_all()?;

        self.write(0, "-", "plan", doc, "created")
    }

    /// Supply the independently retained last tip.
    /// None means recovery only.
    pub fn step(&self, pin: &str, submit: Option<&str>) -> Result<Snapshot> {
        if !self.dir.symlink_metadata()?.is_dir() {
            return Err(bad("journal directory"));
        }

        let mut count = 0;

        for (index, f) in fs::read_dir(self.dir)?.enumerate() {
            count = index + 1;

            if count > LIMIT || !f?.file_type()?.is_file() {
                return Err(bad("journal entries"));
            }
        }

        if count == 0 {
            return Err(bad("empty journal"));
        }

        let mut review = self.review()?;
        let mut tip = String::from("-");
        let mut retry = false;

        for i in 0..count {
            let file = File::open(self.dir.join(format!("{i:04}.rec")))?;

            let mut bytes = String::new();

            (&file).take(MAX + 1).read_to_string(&mut bytes)?;

            if bytes.len() as u64 > MAX {
                return Err(bad("record length"));
            }

            let cmd = bytes.lines().nth(1).ok_or_else(|| bad("short record"))?;

            if i == 0 {
                if cmd != "plan" {
                    return Err(bad("missing plan"));
                }
            } else {
                if review.apply(parse(cmd)?).map_err(bad)? == "duplicate" {
                    return Err(bad("duplicate record"));
                }

                retry = i + 1 == count && tip == pin && submit == Some(cmd);
            }

            if bytes != record(i, &tip, cmd, &review.document()) {
                return Err(bad("record mismatch"));
            }

            tip = hash(&bytes);

            if retry {
                file.sync_all()?;
                File::open(self.dir)?.sync_all()?;
            }
        }

        if pin != tip && !retry {
            return Err(bad("checkpoint mismatch"));
        }

        let mut status = "recovered";

        if let Some(cmd) = submit {
            status = review.apply(parse(cmd)?).map_err(bad)?;

            if status != "duplicate" {
                return self.write(count, &tip, cmd, review.document(), status);
            }
        }

        Ok(Snapshot {
            status,
            tip,
            document: review.document(),
        })
    }
}

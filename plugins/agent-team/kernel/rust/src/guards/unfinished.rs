//! The records other sessions left, and which of them are unfinished: a turn
//! that was cut off, or one with no end recorded (docs/adr/0013).

use super::handoff::{locate, now, typed};
use super::handoff_agy::HARNESS;
use super::taken::{self, Taken};
use crate::state::foreign_path;
use serde_json::Value;
use std::io::{Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};
use std::time::UNIX_EPOCH;

/// Older records are history, not work in progress.
const WINDOW: u64 = 7 * 86_400;
/// Enough of a transcript to hold its last few records.
const TAIL: u64 = 8 * 1024;
const INTERRUPTED: &str = "[Request interrupted by user";

pub(super) struct Record {
    pub id: String,
    pub updated: u64,
    pub body: Value,
    pub path: PathBuf,
    pub taken: Option<Taken>,
}

#[derive(Clone, Copy, PartialEq)]
pub(super) enum Status {
    /// Ended, taken over, or stopped by the person.
    Ordinary,
    CutOff,
    /// No end recorded: still running, or its harness died.
    Unended,
}

impl Record {
    /// None when the file cannot be read or parsed.
    pub fn load(path: PathBuf) -> Option<Self> {
        if path.extension()? != "json" {
            return None;
        }
        let id = path.file_stem()?.to_str()?.to_string();
        let body: Value = serde_json::from_slice(&std::fs::read(&path).ok()?).ok()?;
        let updated = body["updated"].as_u64()?;
        let taken = taken::read(path.parent()?, &id);
        Some(Record {
            id,
            updated,
            body,
            path,
            taken,
        })
    }

    pub fn field(&self, name: &str) -> &str {
        self.body[name].as_str().unwrap_or("")
    }

    /// A field of the turn that has not ended.
    pub fn open(&self, name: &str) -> &str {
        self.body["open"][name].as_str().unwrap_or("")
    }

    pub fn status(&self) -> Status {
        if self.taken.is_some() || !self.body["open"].is_object() {
            Status::Ordinary
        } else if !self.open("why").is_empty() {
            Status::CutOff
        } else if self.interrupted() {
            Status::Ordinary
        } else {
            Status::Unended
        }
    }

    pub fn folder(&self) -> String {
        here(self.field("cwd"))
    }

    pub fn transcript(&self) -> String {
        here(self.field("transcript"))
    }

    pub fn last_activity(&self) -> u64 {
        let written = std::fs::metadata(self.transcript())
            .and_then(|m| m.modified())
            .ok()
            .and_then(|at| at.duration_since(UNIX_EPOCH).ok())
            .map_or(0, |d| d.as_secs());
        let begun = self.body["open"]["at"].as_u64().unwrap_or(0);
        written.max(begun).max(self.updated)
    }

    /// The person stopped the turn: Claude then runs no hook, and only its
    /// transcript says so.
    fn interrupted(&self) -> bool {
        self.body["harness"] != HARNESS && ends_interrupted(Path::new(&self.transcript()))
    }
}

/// A path as this system spells it, for one written by the other side.
fn here(path: &str) -> String {
    foreign_path(path, cfg!(windows)).unwrap_or_else(|| path.to_string())
}

fn tail(path: &Path) -> Option<Vec<u8>> {
    let mut file = std::fs::File::open(path).ok()?;
    let len = file.metadata().ok()?.len();
    file.seek(SeekFrom::Start(len.saturating_sub(TAIL))).ok()?;
    let mut bytes = Vec::new();
    file.take(TAIL).read_to_end(&mut bytes).ok()?;
    Some(bytes)
}

/// Parsed, not searched: tool output may quote the marker.
fn ends_interrupted(transcript: &Path) -> bool {
    let bytes = tail(transcript).unwrap_or_default();
    let last = bytes
        .split(|b| *b == b'\n')
        .rev()
        .filter_map(|line| serde_json::from_slice::<Value>(line).ok())
        .find(spoken);
    last.is_some_and(|r| r["type"] == "user" && marked(&r["message"]["content"]))
}

/// A record of the conversation itself. The harness writes more after the
/// marker, such as when the person then quits.
fn spoken(r: &Value) -> bool {
    let turn = r["type"] == "user" || r["type"] == "assistant";
    let aside = r["isSidechain"] == true || r["isMeta"] == true;
    turn && !aside && !(r["type"] == "user" && injected(&r["message"]["content"]))
}

/// All of it written by the harness. The marker is too, but it is what we seek.
fn injected(content: &Value) -> bool {
    let by_harness = |text: &str| !typed(&text);
    !marked(content)
        && match content {
            Value::String(text) => by_harness(text),
            Value::Array(blocks) => {
                !blocks.is_empty()
                    && blocks
                        .iter()
                        .all(|b| b["text"].as_str().is_some_and(by_harness))
            }
            _ => false,
        }
}

fn marked(content: &Value) -> bool {
    let marker = |text: &str| text.starts_with(INTERRUPTED);
    match content {
        Value::String(text) => marker(text),
        Value::Array(blocks) => blocks.iter().filter_map(|b| b["text"].as_str()).any(marker),
        _ => false,
    }
}

/// The other sessions' records of the last week, newest first.
pub(super) fn recent(own: &str) -> Vec<Record> {
    let Some((dir, _)) = locate() else {
        return Vec::new();
    };
    let since = now().saturating_sub(WINDOW);
    let files = std::fs::read_dir(dir).into_iter().flatten().flatten();
    let mut records: Vec<_> = files
        .filter_map(|file| Record::load(file.path()))
        .filter(|r| r.id != own && r.updated >= since)
        .collect();
    records.sort_by_key(|r| std::cmp::Reverse(r.updated));
    records
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_path_from_the_other_side_is_spelled_for_this_one() {
        let (theirs, ours) = if cfg!(windows) {
            ("/mnt/d/a/t.jsonl", "D:\\a\\t.jsonl")
        } else {
            ("D:\\a\\t.jsonl", "/mnt/d/a/t.jsonl")
        };
        assert_eq!(here(theirs), ours);
        assert_eq!(here(ours), ours);
    }
}

//! What a session hears, once, when another took over the work it left
//! unfinished (docs/adr/0013).

use super::handoff::{file_name, locate};
use super::handoff_notes::age;
use super::taken::{self, Taken};
use crate::payload::Payload;
use crate::state::State;
use serde_json::Value;
use std::fs::File;
use std::path::Path;
use std::time::Duration;

/// A claim this old was left by a hook killed before it could remove it.
const STALE: Duration = Duration::from_secs(60);

/// Runs on every tool call, so one file check settles that there is no news.
pub fn check(p: &Payload) -> Option<String> {
    if p.agent_id().is_some() {
        return None;
    }
    let (dir, _) = locate()?;
    let session = p.session();
    let taken_file = taken::path(&dir, session).filter(|f| f.exists())?;
    // Two hooks at once: whoever creates the claim tells.
    let claim = dir.join(file_name(session, "told")?);
    if !claimed(&claim) {
        return None;
    }
    let note = tell(&dir, session, &taken_file);
    let _ = std::fs::remove_file(claim);
    note
}

/// Two that find one claim stale may both get past this. Only one of them can
/// remove `.taken`, so still only one tells.
fn claimed(claim: &Path) -> bool {
    let create = || File::create_new(claim).is_ok();
    let stale = || {
        let made = claim.metadata().and_then(|m| m.modified());
        made.is_ok_and(|at| at.elapsed().is_ok_and(|age| age > STALE))
    };
    create() || (stale() && std::fs::remove_file(claim).is_ok() && create())
}

fn tell(dir: &Path, session: &str, taken_file: &Path) -> Option<String> {
    // Without a time it is still being written: left for the next call.
    let taken = taken::read(dir, session).filter(|t| t.at > 0)?;
    // The mark stays until the turn is closed, or another session could take
    // the work again.
    if !close(dir, session) {
        return None;
    }
    std::fs::remove_file(taken_file).ok()?;
    Some(message(dir, &taken))
}

/// So that work somebody has taken does not show as unfinished again. False
/// when the turn is still open on disk.
fn close(dir: &Path, session: &str) -> bool {
    let Some(name) = file_name(session, "json") else {
        return true;
    };
    let Some(records) = State::at(dir.to_path_buf()) else {
        return false;
    };
    // Nothing to close in a record that is gone or cannot be parsed.
    let record = records.read(&name);
    let Some(mut record) = record.and_then(|r| serde_json::from_str::<Value>(&r).ok()) else {
        return true;
    };
    let open = record.as_object_mut().and_then(|r| r.remove("open"));
    open.is_none() || records.write(&name, &record.to_string())
}

fn message(dir: &Path, taken: &Taken) -> String {
    let age = age(taken.at);
    let who = [&taken.harness, &taken.env, &age]
        .into_iter()
        .filter(|part| !part.is_empty())
        .map(String::as_str)
        .collect::<Vec<_>>()
        .join(", ");
    // The taker's record, when it is known and has one.
    let record = Some(&taken.by)
        .filter(|by| !by.is_empty())
        .and_then(|by| file_name(by, "json"))
        .map(|name| dir.join(name))
        .filter(|path| path.exists())
        .map(|path| format!(", its record {}", path.display()))
        .unwrap_or_default();
    format!(
        "While you were stopped, another session took over your unfinished request ({who}). \
         See what it did (git log, git status{record}) before doing any more of it."
    )
}

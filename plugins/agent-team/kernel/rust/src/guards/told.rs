//! What a session hears, once, when another took over the work it left
//! unfinished (docs/adr/0013).

use super::handoff::{file_name, locate};
use super::handoff_notes::age;
use super::taken::{self, Taken};
use crate::payload::Payload;
use crate::state::State;
use serde_json::Value;
use std::path::Path;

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
    std::fs::File::create_new(&claim).ok()?;
    let note = tell(&dir, session, &taken_file);
    let _ = std::fs::remove_file(claim);
    note
}

fn tell(dir: &Path, session: &str, taken_file: &Path) -> Option<String> {
    // Without a time it is still being written: left for the next call.
    let taken = taken::read(dir, session).filter(|t| t.at > 0)?;
    std::fs::remove_file(taken_file).ok()?;
    close(dir, session);
    Some(message(dir, &taken))
}

/// So that work somebody has taken does not show as unfinished again.
fn close(dir: &Path, session: &str) -> Option<()> {
    let name = file_name(session, "json")?;
    let records = State::at(dir.to_path_buf())?;
    let mut record: Value = serde_json::from_str(&records.read(&name)?).ok()?;
    record.as_object_mut()?.remove("open")?;
    records.write(&name, &record.to_string()).then_some(())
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

//! The turn that has begun and not ended, kept as `open` in the session's
//! record, so that a session cut off by a limit, or whose harness died, leaves
//! its work to be taken over (docs/adr/0013). Its end saves the record without.

use super::handoff::{clip, now, read_turn, request_of, Log, Said, Turn};
use crate::payload::Payload;
use serde_json::{json, Value};
use std::path::Path;

const REQUEST_CHARS: usize = 4000;
const SAID_CHARS: usize = 300;
const PROGRESS_CHARS: usize = 1500;

/// A headless run is nobody's work to take over.
fn headless() -> bool {
    std::env::var("CLAUDE_CODE_ENTRYPOINT").is_ok_and(|e| e.starts_with("sdk"))
}

/// Claude's UserPromptSubmit. The transcript is left for the end of the turn
/// to read, so the request is not counted twice.
pub fn on_prompt(p: &Payload) {
    if p.agent_id().is_none() && !headless() {
        begin(p, p.prompt(), p.transcript(), None);
    }
}

/// Either harness's turn start: `typed` is its prompt, without any wrapping.
pub(super) fn begin(
    p: &Payload,
    typed: &str,
    transcript: Option<&Path>,
    harness: Option<&str>,
) -> Option<()> {
    let log = Log::open(p)?;
    let said = log.said();
    // An injected prompt asks nothing new.
    let request = request_of(typed).or_else(|| known(&log.old, &said))?;
    let open = json!({"request": clip(&request, REQUEST_CHARS), "at": now()});
    let reply = log.old["reply"].as_str().unwrap_or("").to_string();
    log.save(p, said, &reply, transcript, harness, Some(open))
}

/// The request already on record: the open turn's, else the last one.
fn known(old: &Value, said: &Said) -> Option<String> {
    let open = old["open"]["request"].as_str();
    open.or_else(|| said.latest()).map(str::to_string)
}

/// Claude's StopFailure, which runs instead of Stop.
pub fn on_failure(p: &Payload) {
    if p.agent_id().is_none() && !headless() {
        cut_off(p);
    }
}

fn cut_off(p: &Payload) -> Option<()> {
    let log = Log::open(p)?;
    let mut said = log.said();
    let turn = match p.transcript() {
        Some(transcript) => read_turn(transcript, &mut said, true)?,
        None => Turn::default(),
    };
    // What started the turn, not something typed while it ran.
    let started = log.old["open"]["request"].as_str().map(str::to_string);
    let request = started
        .or(turn.request)
        .or_else(|| said.latest().map(str::to_string))?;
    let mut open = json!({
        "request": clip(&request, REQUEST_CHARS),
        "at": log.old["open"]["at"].as_u64().unwrap_or_else(now),
        "why": Some(p.error()).filter(|e| !e.is_empty()).unwrap_or("unknown"),
        // The harness's error text, not a reply of the model's.
        "said": clip(p.last_reply(), SAID_CHARS),
    });
    if !turn.progress.is_empty() {
        open["progress"] = json!(clip(&turn.progress, PROGRESS_CHARS));
    }
    let reply = log.old["reply"].as_str().unwrap_or("").to_string();
    log.save(p, said, &reply, p.transcript(), None, Some(open))
}

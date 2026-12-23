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
const KEPT_BEFORE: usize = 3;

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
    let mut open = json!({"request": clip(&request, REQUEST_CHARS), "at": now()});
    let before = carried(&log.old["open"]);
    if !before.is_empty() {
        open["before"] = json!(before);
    }
    let reply = log.old["reply"].as_str().unwrap_or("").to_string();
    log.save(p, said, &reply, transcript, harness, Some(open))
}

/// What the turn replacing `open` must still remember as unfinished.
fn carried(open: &Value) -> Vec<Value> {
    let mut before = earlier(open);
    if open["why"].is_string() {
        cut_before(&mut before, open);
    }
    before
}

/// What a session that takes over `taken` has cut off before its own turn. The
/// taken work goes first, so that the cap never drops the original request.
pub(super) fn handed_on(taken: &Value, taker: &Value) -> Vec<Value> {
    let mut before = earlier(taken);
    cut_before(&mut before, taken);
    for entry in earlier(taker) {
        cut_before(&mut before, &entry);
    }
    before
}

/// The work already cut off before `open`'s turn, oldest first.
fn earlier(open: &Value) -> Vec<Value> {
    open["before"].as_array().cloned().unwrap_or_default()
}

/// Adds the request and progress of a cut-off turn. The first stays, since
/// later ones tend to say only "continue".
fn cut_before(before: &mut Vec<Value>, turn: &Value) {
    let Some(request) = turn["request"].as_str() else {
        return;
    };
    let mut entry = json!({"request": clip(request, REQUEST_CHARS)});
    if let Some(progress) = turn["progress"].as_str() {
        entry["progress"] = json!(clip(progress, PROGRESS_CHARS));
    }
    match before.last_mut() {
        Some(last) if last["request"] == entry["request"] => {
            if entry["progress"].is_string() {
                *last = entry;
            }
        }
        _ => before.push(entry),
    }
    if before.len() > KEPT_BEFORE {
        before.remove(1);
    }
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
    let why = Some(p.error()).filter(|e| !e.is_empty());
    let why = why.unwrap_or("unknown");
    // `last_reply` is the harness's error text here, not a reply of the model's.
    let open = stopped(&log.old, &request, why, p.last_reply(), &turn.progress);
    let reply = log.old["reply"].as_str().unwrap_or("").to_string();
    log.save(p, said, &reply, p.transcript(), None, Some(open))
}

/// The `open` of a turn that was cut off, in either harness.
pub(super) fn stopped(
    old: &Value,
    request: &str,
    why: &str,
    harness_said: &str,
    progress: &str,
) -> Value {
    let mut open = json!({
        "request": clip(request, REQUEST_CHARS),
        "at": old["open"]["at"].as_u64().unwrap_or_else(now),
        "why": why,
    });
    let before = earlier(&old["open"]);
    if !before.is_empty() {
        open["before"] = json!(before);
    }
    if !harness_said.is_empty() {
        open["said"] = json!(clip(harness_said, SAID_CHARS));
    }
    // A turn stopped twice may have said nothing in between.
    let progress = Some(progress)
        .filter(|p| !p.is_empty())
        .or_else(|| old["open"]["progress"].as_str());
    if let Some(progress) = progress {
        open["progress"] = json!(clip(progress, PROGRESS_CHARS));
    }
    open
}

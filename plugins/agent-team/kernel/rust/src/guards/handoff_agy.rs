//! Antigravity's turns: the same record as Claude's, read from its transcript.
//! Nothing here is part of the answer.

use super::handoff::{Log, Said};
use super::open_turn;
use crate::payload::Payload;
use crate::transcript::records_from;
use serde_json::Value;
use std::path::Path;

/// The `harness` field of the records written here.
pub(super) const HARNESS: &str = "antigravity";

/// The first model call of a root conversation's turn.
pub fn on_turn(p: &Payload, raw: &Value) {
    if p.agent_id().is_none() && crate::Switches::read().handoffs {
        // The metadata wrapping is not there on every version.
        let typed = request(p.prompt()).unwrap_or(p.prompt());
        open_turn::begin(p, typed, transcript_of(raw), Some(HARNESS));
    }
}

fn transcript_of(raw: &Value) -> Option<&Path> {
    let path = raw["transcriptPath"].as_str().filter(|t| !t.is_empty());
    path.map(Path::new)
}

/// `p` is the call under Claude's names, `raw` the payload as it arrived. Only
/// a root conversation with nothing left running has finished a turn; a cut-off
/// or cancelled one is over whatever is running.
pub fn on_stop(p: &Payload, raw: &Value) {
    if p.agent_id().is_some() || !crate::Switches::read().handoffs {
        return;
    }
    // Such as ERROR or MAX_INVOCATIONS, perhaps behind a prefix.
    let reason = raw["terminationReason"].as_str().unwrap_or("");
    if reason.contains("ERROR") || reason.contains("MAX_") {
        cut_off(
            p,
            transcript_of(raw),
            reason,
            raw["error"].as_str().unwrap_or(""),
        );
    } else if raw["fullyIdle"] == true || reason.contains("USER_CANCELED") {
        record(p, transcript_of(raw));
    }
}

fn record(p: &Payload, transcript: Option<&Path>) -> Option<()> {
    let log = Log::open(p)?;
    let mut said = log.said();
    let read = read_new(transcript, &mut said);
    let mut reply = read.reply;
    // The old reply does not answer a new request.
    if reply.is_empty() && read.request.is_none() {
        reply = old_reply(&log);
    }
    log.save(p, said, &reply, transcript, Some(HARNESS), None)
}

fn cut_off(p: &Payload, transcript: Option<&Path>, why: &str, error: &str) -> Option<()> {
    let log = Log::open(p)?;
    let mut said = log.said();
    let read = read_new(transcript, &mut said);
    // What started the turn, not something typed while it ran.
    let started = log.old["open"]["request"].as_str().map(str::to_string);
    let request = started
        .or(read.request)
        .or_else(|| said.latest().map(str::to_string))?;
    let open = open_turn::stopped(&log.old, &request, why, error, &read.reply);
    let reply = old_reply(&log);
    log.save(p, said, &reply, transcript, Some(HARNESS), Some(open))
}

fn old_reply(log: &Log) -> String {
    log.old["reply"].as_str().unwrap_or("").to_string()
}

/// What the part of the transcript not yet read holds.
#[derive(Default)]
struct New {
    /// The last thing typed.
    request: Option<String>,
    /// The last thing the model said after it.
    reply: String,
}

/// Adds what was typed since the last read to `said`.
fn read_new(transcript: Option<&Path>, said: &mut Said) -> New {
    let mut new = New::default();
    let Some(transcript) = transcript else {
        return new;
    };
    said.rewind_if_replaced(transcript);
    // Tool results are the bulk of the file and are neither.
    let wanted = |l: &str| l.contains("\"USER_INPUT\"") || l.contains("\"PLANNER_RESPONSE\"");
    let read = records_from(transcript, said.offset, wanted, |r| {
        let content = r["content"].as_str().unwrap_or("");
        match r["type"].as_str() {
            Some("USER_INPUT") => {
                if let Some(request) = request(content) {
                    said.ask(request);
                    // What came before answered an earlier request.
                    new.reply.clear();
                    new.request = Some(request.to_string());
                }
            }
            Some("PLANNER_RESPONSE") if !content.trim().is_empty() => {
                content.clone_into(&mut new.reply);
            }
            _ => {}
        }
    });
    said.offset = read.unwrap_or(said.offset);
    new
}

/// What the person typed, without the metadata blocks around it.
fn request(content: &str) -> Option<&str> {
    let (_, rest) = content.split_once("<USER_REQUEST>")?;
    // The last closing tag: the request may quote one.
    let (typed, _) = rest.rsplit_once("</USER_REQUEST>")?;
    Some(typed.trim()).filter(|t| !t.is_empty())
}

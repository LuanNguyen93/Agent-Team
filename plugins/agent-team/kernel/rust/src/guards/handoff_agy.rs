//! Antigravity's turns: the same record as Claude's, read from its transcript.
//! Nothing here is part of the answer.

use super::handoff::Log;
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
/// a root conversation with nothing left running has finished a turn.
pub fn on_stop(p: &Payload, raw: &Value) {
    if p.agent_id().is_none() && raw["fullyIdle"] == true && crate::Switches::read().handoffs {
        record(p, transcript_of(raw));
    }
}

fn record(p: &Payload, transcript: Option<&Path>) -> Option<()> {
    let log = Log::open(p)?;
    let mut said = log.said();
    let mut reply = String::new();
    let mut asked = false;
    if let Some(transcript) = transcript {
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
                        reply.clear();
                        asked = true;
                    }
                }
                Some("PLANNER_RESPONSE") if !content.trim().is_empty() => {
                    content.clone_into(&mut reply);
                }
                _ => {}
            }
        });
        said.offset = read.unwrap_or(said.offset);
    }
    // The old reply does not answer a new request.
    if reply.is_empty() && !asked {
        reply = log.old["reply"].as_str().unwrap_or("").to_string();
    }
    log.save(p, said, &reply, transcript, Some(HARNESS), None)
}

/// What the person typed, without the metadata blocks around it.
fn request(content: &str) -> Option<&str> {
    let (_, rest) = content.split_once("<USER_REQUEST>")?;
    // The last closing tag: the request may quote one.
    let (typed, _) = rest.rsplit_once("</USER_REQUEST>")?;
    Some(typed.trim()).filter(|t| !t.is_empty())
}

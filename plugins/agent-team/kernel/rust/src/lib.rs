//! Every per-tool-call guard of the agent-team plugin, in one process.
//!
//! These used to be separate bash scripts, each spawning node one to three
//! times. A single Bash call cost six node processes, and on a busy machine
//! process creation is what stalled past the hook timeout (docs/adr/0009).
//!
//! Guards fail open: a payload, transcript or state directory that cannot be
//! read never blocks a turn.

pub mod guards;
pub mod payload;
pub mod state;
pub mod transcript;

use guards::{attribution, budget, delegation, file_length, heavy_load, subagent, tier};
use payload::Payload;
use state::State;

pub enum Answer {
    Silent,
    Say(String),
    Block(String),
}

pub fn handle(event: &str, p: &Payload) -> Answer {
    let state = State::locate();
    let state = state.as_ref();
    let context_guards = !env_flag("AGENT_TEAM_SKIP_CONTEXT_GUARD");
    match event {
        "PreToolUse" => pre_tool(p, state, context_guards),
        "PostToolUse" => {
            let mut notes = Vec::new();
            if context_guards {
                notes.extend(budget::check(p, state, false));
            }
            notes.extend(file_length::check(p, state));
            envelope(event, &notes)
        }
        "UserPromptSubmit" if context_guards => match budget::check(p, state, true) {
            // Plain stdout is the documented delivery for this event only.
            Some(note) => Answer::Say(note + "\n"),
            None => Answer::Silent,
        },
        _ => Answer::Silent,
    }
}

fn pre_tool(p: &Payload, state: Option<&State>, context_guards: bool) -> Answer {
    let mut blocks: Vec<String> = attribution::check(p).into_iter().collect();
    let mut nudge = None;
    if context_guards {
        blocks.extend(heavy_load::check(p, state));
        blocks.extend(tier::check(p, state));
        nudge = delegation::count(p, state);
    }
    if !blocks.is_empty() {
        // The call is not going ahead, so nothing one-shot below may be spent:
        // Claude would never see it.
        return Answer::Block(blocks.join("\n\n") + "\n");
    }
    let mut notes = Vec::new();
    if context_guards {
        notes.extend(nudge.and_then(|n| n.fire()));
        notes.extend(subagent::check(p, state));
    }
    envelope("PreToolUse", &notes)
}

/// The non-blocking channel: plain stdout is not delivered on these events
/// (docs/HARNESS-NOTES.md sections 14 and 16).
fn envelope(event: &str, notes: &[String]) -> Answer {
    if notes.is_empty() {
        return Answer::Silent;
    }
    Answer::Say(
        serde_json::json!({"hookSpecificOutput": {
            "hookEventName": event, "additionalContext": notes.join("\n\n")}})
        .to_string(),
    )
}

pub(crate) fn env_flag(name: &str) -> bool {
    std::env::var(name).is_ok_and(|v| v == "1")
}

pub(crate) fn env_number(name: &str, default: u64) -> u64 {
    std::env::var(name)
        .ok()
        .and_then(|v| v.parse().ok())
        .unwrap_or(default)
}

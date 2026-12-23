//! Every per-tool-call guard of the agent-team plugin, in one process.
//!
//! These used to be separate bash scripts, each spawning node one to three
//! times. A single Bash call cost six node processes, and on a busy machine
//! process creation is what stalled past the hook timeout (docs/adr/0009).
//!
//! Guards fail open: a payload, transcript or state directory that cannot be
//! read never blocks a turn.

pub mod agy;
pub mod brain;
pub mod guards;
pub mod payload;
pub mod state;
pub mod transcript;

use guards::{
    attribution, budget, capture, delegation, file_length, handoff, handoff_notes, heavy_load,
    prune, recall, stale, subagent, tier, touched,
};
use payload::Payload;
use state::State;
use std::path::PathBuf;

pub enum Answer {
    Silent,
    Say(String),
    Block(String),
}

pub fn handle(event: &str, p: &Payload) -> Answer {
    let state = State::locate();
    let state = state.as_ref();
    let context_guards = !env_flag("AGENT_TEAM_SKIP_CONTEXT_GUARD");
    let brain = !env_flag("AGENT_TEAM_SKIP_BRAIN");
    let handoffs = !env_flag("AGENT_TEAM_SKIP_HANDOFF");
    match event {
        "PreToolUse" => pre_tool(p, state, context_guards, brain),
        "PostToolUse" => {
            let mut notes = Vec::new();
            if context_guards {
                notes.extend(budget::check(p, state));
            }
            notes.extend(file_length::check(p, state));
            if brain {
                notes.extend(capture::passed(p, state));
            }
            envelope(event, &notes)
        }
        "PostToolUseFailure" if brain => {
            capture::failed(p, state);
            let notes: Vec<_> = recall::on_failure(p, state).into_iter().collect();
            envelope(event, &notes)
        }
        "UserPromptSubmit" => {
            let mut notes = Vec::new();
            if context_guards {
                notes.extend(budget::check(p, state));
            }
            if brain {
                notes.extend(recall::on_prompt(p, state));
            }
            if handoffs {
                notes.extend(handoff_notes::on_prompt(p, state));
            }
            plain(&notes)
        }
        "SessionStart" => {
            let mut notes = Vec::new();
            if handoffs {
                notes.extend(handoff_notes::on_start(p, state));
            }
            notes.extend(stale::on_start());
            plain(&notes)
        }
        // Never says or blocks anything: it only leaves a record.
        "Stop" if handoffs => {
            handoff::on_stop(p);
            Answer::Silent
        }
        _ => Answer::Silent,
    }
}

fn pre_tool(p: &Payload, state: Option<&State>, context_guards: bool, brain: bool) -> Answer {
    let mut blocks: Vec<String> = attribution::check(p).into_iter().collect();
    blocks.extend(prune::check(p));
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
    if brain {
        notes.extend(recall::on_subagent_start(p, state));
    }
    notes.extend(touched::check(p, state));
    envelope("PreToolUse", &notes)
}

/// Plain stdout, the documented delivery for UserPromptSubmit and SessionStart.
fn plain(notes: &[String]) -> Answer {
    if notes.is_empty() {
        return Answer::Silent;
    }
    Answer::Say(notes.join("\n\n") + "\n")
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

/// `handoff [--json]`: what recent sessions on this project did.
pub fn handoff_command(args: &[String]) -> String {
    handoff_notes::command(args)
}

/// `recall [--json] <words>`: the same lookup for a person, or an agent whose
/// harness has no hooks. Asked for explicitly, so one matching word is enough
/// and nothing is remembered as said.
pub fn recall_command(args: &[String]) -> String {
    let json = args.iter().any(|a| a == "--json");
    let words: Vec<_> = args.iter().filter(|a| *a != "--json").cloned().collect();
    let notes = brain::search(&brain::Query::new(&words.join(" ")), 1);
    let notes = notes.iter().take(10);
    if json {
        return serde_json::Value::from_iter(notes.map(|n| n.json())).to_string() + "\n";
    }
    let lines: Vec<_> = notes.map(|n| n.line()).collect();
    if lines.is_empty() {
        return "No recorded lesson matches.\n".into();
    }
    lines.join("\n") + "\n"
}

/// A script of this plugin, as a command line in a message should name it.
pub(crate) fn plugin_script(name: &str) -> String {
    let root = std::env::var("CLAUDE_PLUGIN_ROOT")
        .unwrap_or_else(|_| "${CLAUDE_PLUGIN_ROOT}".into())
        .replace('\\', "/");
    format!("{root}/scripts/{name}")
}

pub(crate) fn project_root() -> Option<PathBuf> {
    std::env::var_os("CLAUDE_PROJECT_DIR")
        .map(PathBuf::from)
        .or_else(|| std::env::current_dir().ok())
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

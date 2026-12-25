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
    attribution, budget, capture, delegation, failures, file_length, handoff, handoff_notes,
    heavy_load, heredoc, open_turn, prune, recall, stale, subagent, takeover, test_workers, tier,
    told, touched,
};
use payload::Payload;
use state::State;
use std::path::PathBuf;

pub enum Answer {
    Silent,
    Say(String),
    Block(String),
}

/// The `AGENT_TEAM_SKIP_*` switches that turn a whole feature off.
#[derive(Clone, Copy)]
pub(crate) struct Switches {
    pub context_guards: bool,
    pub brain: bool,
    pub handoffs: bool,
    pub failure_classes: bool,
}

impl Switches {
    pub(crate) fn read() -> Self {
        Switches {
            context_guards: !env_flag("AGENT_TEAM_SKIP_CONTEXT_GUARD"),
            brain: !env_flag("AGENT_TEAM_SKIP_BRAIN"),
            handoffs: !env_flag("AGENT_TEAM_SKIP_HANDOFF"),
            failure_classes: !env_flag("AGENT_TEAM_SKIP_FAILURE_CLASSES"),
        }
    }
}

pub fn handle(event: &str, p: &Payload) -> Answer {
    let state = State::locate();
    let state = state.as_ref();
    let on = Switches::read();
    match event {
        "PreToolUse" => pre_tool(p, state, on),
        "PostToolUse" => {
            let mut notes = Vec::new();
            if on.context_guards {
                notes.extend(budget::check(p, state));
            }
            notes.extend(tool_passed(p, state, on));
            envelope(event, &notes)
        }
        "PostToolUseFailure" => {
            let mut notes = Vec::new();
            if on.failure_classes {
                notes.extend(failures::on_failure(p, state));
            }
            // The brain learns from shell commands only.
            if on.brain && p.tool() == "Bash" {
                notes.extend(command_failed(p, state));
            }
            envelope(event, &notes)
        }
        "UserPromptSubmit" => {
            // Before the new turn is recorded: telling closes the old one.
            let mut notes: Vec<String> = taken_over(p, on).into_iter().collect();
            if on.context_guards {
                notes.extend(budget::check(p, state));
            }
            notes.extend(prompted(p, state, on));
            if on.handoffs {
                open_turn::on_prompt(p);
            }
            plain(&notes)
        }
        "SessionStart" => plain(&session_started(p, state, on)),
        // Never says or blocks anything: it only leaves a record.
        "Stop" if on.handoffs => {
            handoff::on_stop(p);
            Answer::Silent
        }
        "StopFailure" if on.handoffs => {
            open_turn::on_failure(p);
            Answer::Silent
        }
        _ => Answer::Silent,
    }
}

// What each event says in either harness; the budget guard is Claude's alone.

/// After a tool call that succeeded.
pub(crate) fn tool_passed(p: &Payload, state: Option<&State>, on: Switches) -> Vec<String> {
    let mut notes: Vec<String> = file_length::check(p, state).into_iter().collect();
    if on.brain {
        notes.extend(capture::passed(p, state));
    }
    notes
}

/// After a command that failed, when the brain is on.
pub(crate) fn command_failed(p: &Payload, state: Option<&State>) -> Vec<String> {
    capture::failed(p, state);
    recall::on_failure(p, state).into_iter().collect()
}

pub(crate) fn prompted(p: &Payload, state: Option<&State>, on: Switches) -> Vec<String> {
    let mut notes = Vec::new();
    if on.brain {
        notes.extend(recall::on_prompt(p, state));
    }
    if on.handoffs {
        notes.extend(handoff_notes::on_prompt(p, state));
    }
    notes
}

pub(crate) fn session_started(p: &Payload, state: Option<&State>, on: Switches) -> Vec<String> {
    let mut notes: Vec<String> = taken_over(p, on).into_iter().collect();
    if on.handoffs {
        notes.extend(handoff_notes::on_start(p, state));
    }
    notes.extend(stale::on_start());
    if on.failure_classes {
        notes.extend(failures::reminders());
    }
    notes
}

/// What a session hears when another took over its unfinished work.
pub(crate) fn taken_over(p: &Payload, on: Switches) -> Option<String> {
    on.handoffs.then(|| told::check(p)).flatten()
}

fn pre_tool(p: &Payload, state: Option<&State>, on: Switches) -> Answer {
    let mut blocks: Vec<String> = attribution::check(p).into_iter().collect();
    blocks.extend(prune::check(p));
    blocks.extend(heredoc::check(p));
    blocks.extend(test_workers::check(p));
    let mut nudge = None;
    if on.context_guards {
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
    if on.context_guards {
        notes.extend(nudge.and_then(|n| n.fire()));
        notes.extend(subagent::check(p, state));
    }
    if on.brain {
        notes.extend(recall::on_subagent_start(p, state));
    }
    if on.failure_classes {
        notes.extend(failures::on_subagent_start(p, state));
    }
    notes.extend(touched::check(p, state));
    notes.extend(taken_over(p, on));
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

/// `handoff [--json]`: what recent sessions on this project did. `--open` for
/// the unfinished ones only, `--take <session>` to claim one. An error is why
/// a claim was refused.
pub fn handoff_command(args: &[String]) -> Result<String, String> {
    if let Some(at) = args.iter().position(|a| a == "--take") {
        return takeover::take(args.get(at + 1).map_or("", String::as_str));
    }
    if args.iter().any(|a| a == "--open") {
        return Ok(takeover::open(args.iter().any(|a| a == "--json")));
    }
    Ok(handoff_notes::command(args))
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

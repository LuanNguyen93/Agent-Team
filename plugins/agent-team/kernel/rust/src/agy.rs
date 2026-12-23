//! Antigravity mode: `agent-team-hook agy <Event>`. Turns its camelCase payload
//! into the Claude one, so that the same guards judge it, and answers in its
//! JSON. The answer is always one object, `{}` for nothing to say: unknown keys
//! make Antigravity drop the whole of it, and "allow" would approve the call.
//!
//! Its tool events cannot add context, so their notes wait in `queue` for the
//! conversation's next model call.

mod outcome;
mod queue;
mod translate;

use crate::guards::{attribution, handoff_agy, prune, touched};
use crate::state::State;
use outcome::Outcome;
use queue::Queue;
use serde_json::{json, Value};
use translate::Call;

pub const NOTHING: &str = "{}";

pub fn run(event: &str, raw: &[u8]) -> String {
    name_plugin_root();
    answer(event, raw).map_or_else(|| NOTHING.to_string(), |v| v.to_string())
}

/// Notes name the plugin's scripts. Hooks run in the plugin folder, which
/// Claude Code would have named. Only while the process has a single thread.
fn name_plugin_root() {
    if std::env::var_os("CLAUDE_PLUGIN_ROOT").is_some() {
        return;
    }
    if let Some(here) = std::env::current_dir()
        .ok()
        .filter(|d| d.join("scripts/hook.sh").exists())
    {
        std::env::set_var("CLAUDE_PLUGIN_ROOT", here);
    }
}

fn answer(event: &str, raw: &[u8]) -> Option<Value> {
    let raw = serde_json::from_slice(raw).ok()?;
    let call = Call::read(&raw)?;
    match event {
        "PreToolUse" => pre_tool(&call),
        "PostToolUse" => post_tool(&call),
        "PreInvocation" => pre_invocation(&call, &raw),
        "SessionStart" => session_start(&call),
        // Never says anything: it only leaves a record.
        "Stop" => {
            handoff_agy::on_stop(&call.payload, &raw);
            None
        }
        _ => None,
    }
}

/// A subagent already has its task from the session that started it.
fn session_start(call: &Call) -> Option<Value> {
    if call.payload.agent_id().is_some() {
        return None;
    }
    let on = crate::Switches::read();
    let notes = crate::session_started(&call.payload, State::locate().as_ref(), on);
    (!notes.is_empty()).then(|| {
        let message = json!({"systemMessage": notes.join("\n\n")});
        json!({"injectSteps": [{"systemMessage": message}]})
    })
}

fn pre_tool(call: &Call) -> Option<Value> {
    let p = &call.payload;
    let mut blocks: Vec<String> = attribution::check(p).into_iter().collect();
    blocks.extend(prune::check(p));
    if !blocks.is_empty() {
        return Some(json!({"decision": "deny", "reason": blocks.join("\n\n")}));
    }
    let state = State::locate();
    later(
        state.as_ref(),
        call,
        touched::check(p, state.as_ref()).into_iter(),
    );
    None
}

fn post_tool(call: &Call) -> Option<Value> {
    let state = State::locate();
    let state = state.as_ref();
    let on = crate::Switches::read();
    let notes = match call.outcome {
        Outcome::Passed => crate::tool_passed(&call.payload, state, on),
        Outcome::Failed if on.brain && call.payload.tool() == "Bash" => {
            crate::command_failed(&call.payload, state)
        }
        _ => Vec::new(),
    };
    later(state, call, notes.into_iter());
    None
}

/// Queues what the next model call of this conversation is to be told.
fn later(state: Option<&State>, call: &Call, notes: impl Iterator<Item = String>) {
    let mut notes = notes.peekable();
    if notes.peek().is_none() {
        return;
    }
    if let Some(queue) = state.and_then(|s| Queue::of(s, &call.conversation)) {
        queue.push(notes);
    }
}

fn pre_invocation(call: &Call, raw: &Value) -> Option<Value> {
    let state = State::locate();
    let state = state.as_ref();
    let mut notes = state
        .and_then(|s| Queue::of(s, &call.conversation))
        .map(|q| q.drain())
        .unwrap_or_default();
    let on = crate::Switches::read();
    // Every call: a turn can go on after a limit without a new prompt. And
    // before the new turn is recorded, since telling closes the old one.
    notes.extend(crate::taken_over(&call.payload, on));
    // Claude's UserPromptSubmit, which a subagent never gets.
    if call.starts_turn && call.payload.agent_id().is_none() {
        notes.extend(crate::prompted(&call.payload, state, on));
    }
    if call.starts_turn {
        handoff_agy::on_turn(&call.payload, raw);
    }
    (!notes.is_empty()).then(|| {
        let message = notes.join("\n\n");
        json!({"injectSteps": [{"ephemeralMessage": message}]})
    })
}

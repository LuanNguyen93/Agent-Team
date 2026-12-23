//! Tells a subagent, once, to wrap up when its own context has grown large.
//!
//! Measures growth since its first request, not the total. A subagent starts
//! with 40-66k of system prompt, tool definitions and preloaded skills that it
//! did nothing to earn and cannot shed; the old 100k-total rule left some with
//! 34k of room and sent the rest of the work to a fresh dispatch, which paid
//! that startup cost again. The total still has a ceiling.

use crate::payload::Payload;
use crate::state::State;
use crate::transcript::{first_size, latest_size};

pub fn check(p: &Payload, state: Option<&State>) -> Option<String> {
    let id = p.agent_id()?;
    if !matches!(
        p.tool(),
        "Bash" | "Read" | "Edit" | "Write" | "Grep" | "Glob" | "Task" | "Agent"
    ) {
        return None;
    }
    let state = state?;
    let stamp = format!("subagent-guard-stamp-{id}");
    if state.exists(&stamp) {
        return None;
    }
    let transcript = p.own_transcript()?;
    let size = latest_size(&transcript)?;
    let growth = size.saturating_sub(first_size(&transcript)?);
    if growth < crate::env_number("AGENT_TEAM_SUBAGENT_GROWTH", 60_000)
        && size < crate::env_number("AGENT_TEAM_SUBAGENT_LIMIT", 150_000)
    {
        return None;
    }
    state.claim(&stamp).then(|| {
        format!(
            "This subagent's own context is now ~{}k tokens, ~{}k of it added since it
started - past the working limit for a single dispatch.

Finish the red-green cycle you are currently in, write your handoff report per
the handoff-contract skill, and return - do not start new scope in this same
dispatch. Whoever spawned you can continue the rest as a fresh dispatch, which
starts with none of this context's cost.

This fires once for this subagent.",
            size / 1000,
            growth / 1000
        )
    })
}

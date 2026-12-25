//! One module per guard. Each returns the text to deliver, or None.

pub mod attribution;
pub mod budget;
pub mod capture;
pub mod delegation;
pub mod failures;
pub mod file_length;
pub mod handoff;
pub mod handoff_agy;
pub mod handoff_notes;
pub mod heavy_load;
pub mod heredoc;
pub mod open_turn;
pub mod prune;
pub mod recall;
pub mod stale;
pub mod subagent;
mod taken;
pub mod takeover;
pub mod test_workers;
pub mod tier;
pub mod told;
pub mod touched;
mod unfinished;

/// Past this many tokens the context is itself the dominant cost of a session.
pub(crate) fn context_limit() -> u64 {
    crate::env_number("AGENT_TEAM_CONTEXT_LIMIT", 150_000)
}

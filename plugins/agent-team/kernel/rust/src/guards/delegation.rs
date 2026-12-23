//! Notices when the main context keeps editing without ever delegating, and
//! says so once per gap. A subagent spawn resets the count and re-arms it.

use crate::payload::Payload;
use crate::state::State;

const THRESHOLD: u64 = 5;

/// A nudge that is due but not yet spent.
pub struct Nudge<'a> {
    state: &'a State,
    fired: String,
    count: u64,
}

pub fn count<'a>(p: &Payload, state: Option<&'a State>) -> Option<Nudge<'a>> {
    // A subagent's own edits must not spend the main context's nudge.
    if p.agent_id().is_some() {
        return None;
    }
    let state = state?;
    let counter = format!("delegation-nudge-count-{}", p.transcript_key());
    let fired = format!("delegation-nudge-fired-{}", p.transcript_key());
    match p.tool() {
        // "Agent" is this harness's spawn tool; "Task" was its older name.
        "Task" | "Agent" => {
            state.remove(&counter);
            state.remove(&fired);
            None
        }
        "Edit" | "Write" | "NotebookEdit" => {
            let before: u64 = state
                .read(&counter)
                .and_then(|c| c.trim().parse().ok())
                .unwrap_or(0);
            let count = before + 1;
            state.write(&counter, &count.to_string());
            (count >= THRESHOLD && !state.exists(&fired)).then_some(Nudge {
                state,
                fired,
                count,
            })
        }
        _ => None,
    }
}

impl Nudge<'_> {
    pub fn fire(self) -> Option<String> {
        let count = self.count;
        self.state.claim(&self.fired).then(|| {
            format!(
                "This is the {count}th consecutive edit in this session without spawning a
subagent. The workflow-router skill names a tier of agents for work like this
- planner, implementer, reviewer - and none of them has run.

Measured on this repository: the two most expensive sessions, $272 and $82,
delegated nothing. Every edit happened in the main context, which is billed
again on every turn that follows it.

If this stretch of edits is genuinely small, ignore this - it fires once per
delegation gap. If not, consider handing the rest to a subagent."
            )
        })
    }
}

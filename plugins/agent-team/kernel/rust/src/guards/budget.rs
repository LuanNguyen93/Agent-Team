//! Says how large the main context has become once it is the dominant cost of
//! the session, then again at every further 50k. Never blocks.

use crate::payload::Payload;
use crate::state::State;
use crate::transcript::latest_size;

const BAND: u64 = 50_000;

/// `per_prompt` says how often this runs. With nowhere to record that it spoke,
/// repeating once per prompt is still useful and once per tool call is noise.
pub fn check(p: &Payload, state: Option<&State>, per_prompt: bool) -> Option<String> {
    // guards::subagent measures a subagent's own context.
    if p.agent_id().is_some() {
        return None;
    }
    let limit = super::context_limit();
    let size = latest_size(p.transcript()?)?;
    if size < limit {
        return None;
    }
    let Some(state) = state else {
        return per_prompt.then(|| message(size, limit));
    };
    let stamp = format!("context-budget-band-{}", p.transcript_key());
    let band = (size / BAND).to_string();
    if state.read(&stamp).is_some_and(|b| b.trim() == band) || !state.write(&stamp, &band) {
        return None;
    }
    Some(message(size, limit))
}

fn message(size: u64, limit: u64) -> String {
    let (size_k, limit_k) = (size / 1000, limit / 1000);
    if size >= limit * 2 {
        format!(
            "Context is now ~{size_k}k tokens, more than twice the {limit_k}k working limit.
Every further turn re-reads all of it, so the rest of this session is being
billed mostly for material it is not using.

Compact or hand off before continuing. Follow the checklist in the
`context-discipline` skill (section 4) so the constraints survive: scope, the
dependency rule, the real gate commands, and what is still unverified.

If the remaining work is wide - a search, a file crawl, a noisy test run - run
it in a subagent instead and keep only what it returns."
        )
    } else {
        format!(
            "Context is ~{size_k}k tokens, past the {limit_k}k working limit. From here on,
each turn pays to re-read all of it.

Consider compacting, or folding the next wide sub-task into a subagent so its
intermediate material does not land here. See `context-discipline`."
        )
    }
}

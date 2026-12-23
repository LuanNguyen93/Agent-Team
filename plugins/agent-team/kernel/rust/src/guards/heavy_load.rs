//! Refuses, once per target, to pull a large payload into a context that is
//! already large. Measured on this repository: one Skill load took a context
//! from 317k to 707k, and WebFetch averaged ~14k tokens a call, re-read on
//! every later turn. In a subagent the same payload is paid for once.

use crate::payload::Payload;
use crate::state::State;
use crate::transcript::latest_size;

const STAMP: &str = "context-guard-stamp";

pub fn check(p: &Payload, state: Option<&State>) -> Option<String> {
    let tool = p.tool();
    let target = match tool {
        "Skill" => [p.input("skill"), p.input("name")]
            .into_iter()
            .find(|t| !t.is_empty())?,
        "WebFetch" => Some(p.input("url")).filter(|t| !t.is_empty())?,
        _ => return None,
    };
    // Without somewhere to record the warning, the second attempt could not
    // get through, and a guard nobody can pass is a guard that gets disabled.
    let state = state?;
    let limit = super::context_limit();
    let size = latest_size(&p.own_transcript()?)?;
    if size < limit {
        return None;
    }
    // The tool belongs in the key: a skill and a URL can read the same.
    let key = format!("{} {tool} {target}", p.transcript_key()).replace(['\r', '\n'], " ");
    let warned = state.read(STAMP).unwrap_or_default();
    if warned.lines().any(|l| l == key) || !state.append_line(STAMP, &key) {
        return None;
    }
    let (size, limit) = (size / 1000, limit / 1000);
    Some(if tool == "Skill" {
        format!(
            "Context is already ~{size}k tokens, past the {limit}k limit, and loading
`{target}` here adds its full text to every remaining turn of this session.

Read it in a subagent instead and keep only what it returns - the tokens die
with that context rather than being re-read for the rest of the session. This
is the fold described in `context-discipline` section 2.

If you genuinely need the doctrine in this context, ask again and it will go
through - this fires once per skill."
        )
    } else {
        format!(
            "Context is already ~{size}k tokens, past the {limit}k limit, and a fetch of
  {target}
lands its whole page here and is re-read on every turn that follows.

Fetch it in a subagent and have that subagent return the answer, not the page.
If you need the page itself in this context, ask again - this fires once per URL."
        )
    })
}

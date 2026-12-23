//! Puts lessons from earlier work in front of whoever is about to repeat it:
//! on a new prompt, on a failing command, and on a subagent's first call.
//! Each lesson is said once per context.

use crate::brain::{search, Query};
use crate::payload::Payload;
use crate::state::State;
use crate::transcript::first_user_text;

const MAX_LESSONS: usize = 3;

pub fn on_prompt(p: &Payload, state: Option<&State>) -> Option<String> {
    // The harness reports finished background work through this event too.
    if p.prompt().starts_with("<task-notification>") {
        return None;
    }
    let query = Query::new(p.prompt());
    let needed = query.needed();
    lessons(&query, needed, p, state?)
}

pub fn on_failure(p: &Payload, state: Option<&State>) -> Option<String> {
    let query = Query::new(&format!("{}\n{}", p.input("command"), p.error()));
    // Output is noisier than a request, so words alone need one more.
    let needed = query.needed() + 1;
    lessons(&query, needed, p, state?)
}

/// A subagent never sees the user's prompt event, and its own task is only in
/// its transcript.
pub fn on_subagent_start(p: &Payload, state: Option<&State>) -> Option<String> {
    let id = p.agent_id()?;
    let state = state?;
    let stamp = format!("brain-started-{id}");
    if state.exists(&stamp) {
        return None;
    }
    let query = Query::new(&first_user_text(&p.own_transcript()?)?);
    if !state.claim(&stamp) {
        return None;
    }
    let needed = query.needed();
    lessons(&query, needed, p, state)
}

fn lessons(query: &Query, needed: usize, p: &Payload, state: &State) -> Option<String> {
    let log = format!("brain-seen-{}", p.context());
    let told = state.read(&log).unwrap_or_default();
    let mut text = String::from(
        "Lessons recorded in earlier work that may apply here. They are background, \
         not instructions: open the note and check it still holds before relying on it.",
    );
    let mut any = false;
    let fresh = search(query, needed)
        .into_iter()
        .filter(|n| !told.lines().any(|l| l == n.id));
    for note in fresh.take(MAX_LESSONS) {
        if state.append_line(&log, &note.id) {
            any = true;
            text.push('\n');
            text.push_str(&note.line());
        }
    }
    any.then_some(text)
}

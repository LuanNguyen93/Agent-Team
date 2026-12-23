//! Antigravity and work to be taken over: the turn that is open, why it was
//! cut off, and what the session whose work was taken hears.

mod common;

use common::agy::{CHILD, ROOT};
use common::turns::now;
use common::Env;
use serde_json::{json, Value};
use std::fs;
use std::path::Path;

/// The first model call of a turn, or a later one.
fn model_call(env: &Env, t: &Path, invocation: u64, typed: &str) -> Value {
    env.payload(
        ROOT,
        json!({"transcriptPath": t, "invocationNum": invocation, "lastUserInput": typed}),
    )
}

fn turn(env: &Env, t: &Path, typed: &str) {
    env.answer("PreInvocation", &model_call(env, t, 0, typed));
}

#[test]
fn the_start_of_a_turn_records_it_before_anything_is_done() {
    let env = Env::new();
    let t = env.root.join("t.jsonl");

    turn(&env, &t, "add a login page");

    let r = env.record(ROOT);
    assert_eq!(r["open"]["request"], "add a login page");
    assert!(r["open"]["at"].as_u64().unwrap() >= now() - 60);
    assert!(r["open"].get("why").is_none(), "{r}");
    assert_eq!(r["harness"], "antigravity");
    assert_eq!(r["transcript"], json!(t));
    assert_eq!(r["requests"], json!([]));
}

#[test]
fn a_wrapped_request_is_unwrapped_and_an_injected_prompt_keeps_it() {
    let env = Env::new();
    let t = env.root.join("t.jsonl");
    turn(&env, &t, "");
    assert!(!env.record_path(ROOT).exists(), "no request to record");

    turn(&env, &t, "<USER_REQUEST>\nfix the build\n</USER_REQUEST>\n");
    assert_eq!(env.record(ROOT)["open"]["request"], "fix the build");
    turn(&env, &t, "");

    assert_eq!(env.record(ROOT)["open"]["request"], "fix the build");
}

#[test]
fn a_later_call_a_subagent_and_the_skip_flag_record_no_turn() {
    let env = Env::new();
    let t = env.root.join("t.jsonl");

    env.answer("PreInvocation", &model_call(&env, &t, 1, "go"));
    let mut child = model_call(&env, &t, 0, "go");
    child["conversationId"] = json!(CHILD);
    env.answer("PreInvocation", &child);
    let p = model_call(&env, &t, 0, "go").to_string();
    env.agy("PreInvocation", &p, &[("AGENT_TEAM_SKIP_HANDOFF", "1")]);

    assert!(!env.state("handoff").exists());
    assert!(!fs::exists(env.record_path(CHILD)).unwrap());
}

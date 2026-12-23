//! Antigravity and work to be taken over: the turn that is open, why it was
//! cut off, and what the session whose work was taken hears.

mod common;

use common::agy::{asked, said, CHILD, ROOT};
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

fn stop(env: &Env, t: &Path, reason: &str, idle: bool) {
    let p = env.payload(
        ROOT,
        json!({"transcriptPath": t, "fullyIdle": idle, "terminationReason": reason}),
    );
    assert_eq!(env.answer("Stop", &p), json!({}));
}

#[test]
fn a_cut_off_turn_says_why_and_how_far_it_got() {
    for reason in [
        "ERROR",
        "MAX_INVOCATIONS",
        "TERMINATION_REASON_MAX_TOKEN_BUDGET_EXCEEDED",
    ] {
        let env = Env::new();
        let t = env.write("t.jsonl", &[asked("one"), said("did one")]);
        stop(&env, &t, "NO_TOOL_CALL", true);
        turn(&env, &t, "two");
        let mut started = env.record(ROOT);
        started["open"]["at"] = json!(1_000);
        env.save_record(ROOT, &started);
        env.append(&t, &[asked("two"), said("Reading."), said("Half done.")]);

        // Cut off with work still running counts too.
        stop(&env, &t, reason, false);

        let r = env.record(ROOT);
        assert_eq!(
            r["open"],
            json!({"request": "two", "at": 1_000, "why": reason, "progress": "Half done."})
        );
        assert_eq!(r["requests"], json!(["one", "two"]));
        assert_eq!(r["reply"], "did one");
        assert_eq!(r["harness"], "antigravity");
    }
}

#[test]
fn what_antigravity_says_about_the_error_is_kept() {
    let env = Env::new();
    let t = env.write("t.jsonl", &[asked("build it")]);
    let p = env.payload(
        ROOT,
        json!({"transcriptPath": t, "fullyIdle": true, "terminationReason": "ERROR",
            "error": "quota exceeded, resets in 3h"}),
    );

    assert_eq!(env.answer("Stop", &p), json!({}));

    let r = env.record(ROOT);
    assert_eq!(r["open"]["said"], "quota exceeded, resets in 3h");
}

#[test]
fn a_first_turn_cut_off_with_no_record_and_one_with_nothing_asked() {
    let env = Env::new();
    let empty = env.write("e.jsonl", &[]);
    stop(&env, &empty, "ERROR", true);
    assert!(!env.record_path(ROOT).exists());

    let t = env.write("t.jsonl", &[asked("build it")]);
    stop(&env, &t, "ERROR", true);

    let r = env.record(ROOT);
    assert_eq!(r["open"]["request"], "build it");
    assert!(r["open"].get("progress").is_none(), "{r}");
    assert_eq!(r["reply"], "");
}

#[test]
fn cancelling_ends_the_turn_like_any_other() {
    let env = Env::new();
    let t = env.write("t.jsonl", &[asked("go"), said("stopped here")]);
    turn(&env, &t, "go");

    stop(&env, &t, "USER_CANCELED", true);

    let r = env.record(ROOT);
    assert!(r.get("open").is_none(), "{r}");
    assert_eq!(r["reply"], "stopped here");
}

#[test]
fn cancelling_ends_the_turn_with_work_still_running() {
    for reason in ["USER_CANCELED", "TERMINATION_REASON_USER_CANCELED"] {
        let env = Env::new();
        let t = env.write("t.jsonl", &[asked("go"), said("stopped here")]);
        turn(&env, &t, "go");

        stop(&env, &t, reason, false);

        let r = env.record(ROOT);
        assert!(r.get("open").is_none(), "{r}");
        assert_eq!(r["reply"], "stopped here");
    }
}

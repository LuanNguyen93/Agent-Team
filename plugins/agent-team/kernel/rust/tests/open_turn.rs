//! The turn that has begun and not ended: what Claude Code's events leave of it
//! in the session's record.

mod common;

use common::turns::{assistant, now, typed, LIMIT};
use common::Env;
use serde_json::json;
use std::fs;

#[test]
fn a_prompt_records_the_turn_before_anything_is_done() {
    let env = Env::new();
    fs::write(env.proj.join(".git/HEAD"), "ref: refs/heads/feat/x\n").unwrap();
    let t = env.root.join("a.jsonl");

    assert!(env.prompt("aaa", &t, "add a login page").silent());

    let r = env.record("aaa");
    assert_eq!(r["open"]["request"], "add a login page");
    assert!(r["open"]["at"].as_u64().unwrap() >= now() - 60);
    for absent in ["why", "said", "progress", "cwd", "updated"] {
        assert!(r["open"].get(absent).is_none(), "{absent}: {r}");
    }
    assert_eq!(r["branch"], "feat/x");
    assert_eq!(r["cwd"], json!(env.proj));
    assert_eq!(r["transcript"], json!(t));
    assert_eq!(r["requests"], json!([]));
    assert_eq!(r["offset"], 0);
}

#[test]
fn a_new_turn_keeps_what_the_last_one_left_and_the_end_drops_open() {
    let env = Env::new();
    let t = env.write("a.jsonl", &[typed("one")]);
    env.stop("aaa", &t, "did one");
    let before = env.record("aaa");

    env.prompt("aaa", &t, "two");

    let r = env.record("aaa");
    for kept in ["first", "requests", "reply", "offset"] {
        assert_eq!(r[kept], before[kept], "{kept}");
    }
    assert_eq!(r["open"]["request"], "two");
    env.append(&t, &[typed("two")]);
    env.stop("aaa", &t, "did two");
    let r = env.record("aaa");
    assert!(r.get("open").is_none(), "{r}");
    assert_eq!(r["requests"], json!(["one", "two"]), "not added twice");
}

#[test]
fn a_long_request_is_clipped_for_whoever_takes_over() {
    let env = Env::new();
    let long = format!("START {} END", "word ".repeat(2000));

    env.prompt("aaa", &env.root.join("a.jsonl"), &long);

    let request = env.record("aaa")["open"]["request"].clone();
    let request = request.as_str().unwrap();
    assert!(request.chars().count() <= 4000);
    assert!(request.starts_with("START") && request.ends_with("END"));
}

#[test]
fn an_injected_prompt_keeps_the_request_that_was_there() {
    let env = Env::new();
    let note = "<task-notification>\n<task-id>1</task-id>";
    let t = env.write("a.jsonl", &[typed("one"), typed("two")]);
    env.prompt("new", &t, note);
    assert!(!env.record_path("new").exists(), "no request to record");

    env.stop("aaa", &t, "did two");
    env.prompt("aaa", &t, note);
    assert_eq!(env.record("aaa")["open"]["request"], "two");

    env.prompt("bbb", &t, "watch the build");
    env.prompt("bbb", &t, note);
    assert_eq!(env.record("bbb")["open"]["request"], "watch the build");
}

#[test]
fn a_headless_run_the_skip_flag_and_an_unsafe_id_record_no_turn() {
    let env = Env::new();
    let t = env.write("a.jsonl", &[typed("go")]);
    for (name, value) in [
        ("CLAUDE_CODE_ENTRYPOINT", "sdk-cli"),
        ("AGENT_TEAM_SKIP_HANDOFF", "1"),
    ] {
        env.prompt_env("aaa", &t, "go", &[(name, value)]);
        env.run_env("StopFailure", &env.failure("aaa", &t), &[(name, value)]);
        assert!(!env.record_path("aaa").exists(), "{name}");
    }
    env.prompt("../escape", &t, "go");
    env.cut_off("../escape", &t);
    assert!(!env.state("escape.json").exists());
    // A person's session, in a terminal or the desktop app, is recorded.
    env.prompt_env("aaa", &t, "go", &[("CLAUDE_CODE_ENTRYPOINT", "cli")]);
    assert!(env.record_path("aaa").exists());
}

#[test]
fn a_cut_off_turn_says_why_and_how_far_it_got() {
    let env = Env::new();
    let t = env.write("a.jsonl", &[typed("one")]);
    env.stop("aaa", &t, "did one");
    env.prompt("aaa", &t, "two");
    let mut started = env.record("aaa");
    started["open"]["at"] = json!(1_000);
    env.save_record("aaa", &started);
    let mut error = assistant(LIMIT);
    error["isApiErrorMessage"] = json!(true);
    let mut side = assistant("a subagent's words");
    side["isSidechain"] = json!(true);
    env.append(
        &t,
        &[
            typed("two"),
            assistant("Reading the code."),
            assistant("Half of it is done."),
            side,
            error,
        ],
    );

    assert!(env.cut_off("aaa", &t).silent());

    let r = env.record("aaa");
    assert_eq!(
        r["open"],
        json!({"request": "two", "at": 1_000, "why": "rate_limit", "said": LIMIT,
            "progress": "Half of it is done."})
    );
    assert_eq!(r["requests"], json!(["one", "two"]));
    assert_eq!(r["reply"], "did one", "the error text is no reply");
    assert!(r["updated"].as_u64().unwrap() >= now() - 60);
}

#[test]
fn a_first_turn_cut_off_before_any_record_exists_is_recorded() {
    let env = Env::new();
    let t = env.write("a.jsonl", &[typed("build it")]);

    env.cut_off("aaa", &t);

    let r = env.record("aaa");
    assert_eq!(r["open"]["request"], "build it");
    assert_eq!(r["open"]["why"], "rate_limit");
    assert!(r["open"].get("progress").is_none(), "{r}");
    assert_eq!(r["requests"], json!(["build it"]));
    assert_eq!(r["reply"], "");
}

#[test]
fn a_cut_off_turn_with_nothing_asked_or_a_subagents_is_not_recorded() {
    let env = Env::new();
    let empty = env.write("e.jsonl", &[]);
    env.cut_off("aaa", &empty);
    assert!(!env.record_path("aaa").exists());

    let t = env.write("a.jsonl", &[typed("go")]);
    let mut p = env.failure("bbb", &t);
    p["agent_id"] = json!("sub1");
    env.run("StopFailure", &p);
    assert!(!env.record_path("bbb").exists());

    let mut sdk = typed("scripted");
    sdk["entrypoint"] = json!("sdk-cli");
    let t = env.write("s.jsonl", &[sdk]);
    env.cut_off("ccc", &t);
    assert!(!env.record_path("ccc").exists());
}

#[test]
fn the_end_of_a_turn_drops_open_even_with_nothing_else_to_record() {
    let env = Env::new();
    let gone = env.root.join("gone.jsonl");
    env.prompt("aaa", &gone, "go");

    env.stop("aaa", &gone, "");

    assert!(env.record("aaa").get("open").is_none());
}

/// One turn that is typed, gets as far as `progress` ("" for nowhere) and is
/// cut off.
fn limited(env: &Env, t: &std::path::Path, request: &str, progress: &str) {
    env.prompt("aaa", t, request);
    let mut lines = vec![typed(request)];
    if !progress.is_empty() {
        lines.push(assistant(progress));
    }
    env.append(t, &lines);
    env.cut_off("aaa", t);
}

#[test]
fn continue_typed_while_the_limit_holds_keeps_the_work() {
    let env = Env::new();
    let t = env.write("a.jsonl", &[]);
    limited(&env, &t, "build the page", "Wrote the form.");

    for _ in 0..4 {
        limited(&env, &t, "continue", "");
    }

    assert_eq!(
        env.record("aaa")["open"]["before"],
        json!([
            {"request": "build the page", "progress": "Wrote the form."},
            {"request": "continue"},
        ])
    );
    env.prompt("aaa", &t, "continue");
    env.stop("aaa", &t, "done");
    assert!(env.record("aaa").get("open").is_none());
}

#[test]
fn the_first_cut_off_request_and_the_newest_are_the_ones_kept() {
    let env = Env::new();
    let t = env.write("a.jsonl", &[]);
    for request in ["a", "b", "c", "d", "e", "f"] {
        limited(&env, &t, request, "");
    }
    limited(&env, &t, "f", "got further");

    env.prompt("aaa", &t, "g");

    assert_eq!(
        env.record("aaa")["open"]["before"],
        json!([{"request": "a"}, {"request": "c"}, {"request": "d"}, {"request": "e"},
            {"request": "f", "progress": "got further"}])
    );
    env.cut_off("aaa", &t);
    let open = env.record("aaa")["open"].clone();
    assert_eq!(open["before"][0]["request"], "a", "kept when cut off");
}

#[test]
fn a_second_cut_off_with_nothing_new_keeps_the_progress() {
    let env = Env::new();
    let t = env.write("a.jsonl", &[]);
    limited(&env, &t, "build the page", "Wrote the form.");

    env.cut_off("aaa", &t);

    assert_eq!(env.record("aaa")["open"]["progress"], "Wrote the form.");
}

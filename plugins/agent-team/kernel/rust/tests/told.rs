//! The session whose unfinished work was taken over hears it, once.

mod common;

use common::agy::{CHILD, ROOT};
use common::turns::{now, typed};
use common::{Env, Out};
use serde_json::{json, Value};
use std::fs;
use std::path::PathBuf;

const HEARD: &str = "While you were stopped, another session took over your unfinished request";

fn taken_path(env: &Env, session: &str) -> PathBuf {
    env.state("handoff").join(format!("{session}.taken"))
}

/// `session` was cut off, and `by` ("" for unknown) took its work an hour ago.
fn take(env: &Env, session: &str, by: &str) {
    let open = json!({"request": "add a login page", "at": now(), "why": "rate_limit"});
    env.save_record(
        session,
        &json!({"session": session, "updated": now(), "open": open}),
    );
    let taken = json!({"by": by, "harness": "antigravity", "env": "WSL", "at": now() - 3700});
    fs::write(taken_path(env, session), taken.to_string()).unwrap();
}

fn untold(env: &Env, session: &str) {
    assert!(taken_path(env, session).exists());
    assert!(env.record(session)["open"].is_object());
}

fn tool_call(env: &Env, session: &str, command: &str) -> Value {
    json!({"session_id": session, "cwd": env.proj, "tool_name": "Bash",
        "tool_input": {"command": command}})
}

/// A call the attribution guard refuses.
fn blocked_call(env: &Env, session: &str) -> Value {
    let trailer = ["Co-Authored", "By: Claude <noreply@anthropic.com>"].join("-");
    tool_call(env, session, &format!("git commit -m 'x\n\n{trailer}'"))
}

fn start(env: &Env, session: &str) -> Out {
    let p = json!({"session_id": session, "cwd": env.proj});
    env.run("SessionStart", &p)
}

#[test]
fn the_next_prompt_hears_who_took_the_work_and_where_to_look() {
    let env = Env::new();
    take(&env, "aaa", "bbb");
    env.save_record("bbb", &json!({"session": "bbb", "updated": 1}));
    let t = env.write("a.jsonl", &[typed("one")]);

    let out = env.prompt("aaa", &t, "go on").stdout;

    let expected = format!(
        "{HEARD} (antigravity, WSL, 1 h ago). See what it did (git log, git status, its record \
         {}) before doing any more of it.",
        env.record_path("bbb").display()
    );
    assert!(out.contains(&expected), "{out}");
    assert!(!taken_path(&env, "aaa").exists());
    assert!(!env.state("handoff").join("aaa.told").exists());
    // Told before the new turn was recorded, so the new one stays open.
    assert_eq!(env.record("aaa")["open"]["request"], "go on");
    let again = env.prompt("aaa", &t, "and then").stdout;
    assert!(!again.contains(HEARD), "{again}");
}

#[test]
fn a_session_start_hears_it_and_the_work_stops_being_unfinished() {
    let env = Env::new();
    take(&env, "aaa", "");

    let out = start(&env, "aaa").stdout;

    let expected = "(antigravity, WSL, 1 h ago). See what it did (git log, git status) before";
    assert!(out.contains(expected), "{out}");
    assert!(!taken_path(&env, "aaa").exists());
    assert!(env.record("aaa").get("open").is_none());
    assert_eq!(env.record("aaa")["session"], "aaa");
    assert!(!start(&env, "aaa").stdout.contains(HEARD));
}

#[test]
fn a_tool_call_spends_it_only_when_the_model_will_hear() {
    let env = Env::new();
    take(&env, "aaa", "gone");

    assert_eq!(env.run("PreToolUse", &blocked_call(&env, "aaa")).code, 2);
    let mut sub = tool_call(&env, "aaa", "ls");
    sub["agent_id"] = json!("sub1");
    assert!(env.run("PreToolUse", &sub).silent());
    untold(&env, "aaa");

    let heard = env.run("PreToolUse", &tool_call(&env, "aaa", "ls"));

    let text = heard.context("PreToolUse");
    assert!(text.contains(HEARD), "{text}");
    assert!(!text.contains("its record"), "no such record: {text}");
    assert!(env.record("aaa").get("open").is_none());
    let next = env.run("PreToolUse", &tool_call(&env, "aaa", "ls"));
    assert!(next.silent());
}

#[test]
fn one_of_two_hooks_tells_and_a_half_written_file_waits() {
    let env = Env::new();
    let ls = tool_call(&env, "aaa", "ls");
    take(&env, "aaa", "");
    let claim = env.state("handoff").join("aaa.told");
    fs::write(&claim, "").unwrap();
    assert!(env.run("PreToolUse", &ls).silent());
    untold(&env, "aaa");
    fs::remove_file(claim).unwrap();
    fs::write(taken_path(&env, "aaa"), "").unwrap();
    assert!(env.run("PreToolUse", &ls).silent());
    untold(&env, "aaa");

    take(&env, "aaa", "");
    let told = std::thread::scope(|s| {
        let calls: Vec<_> = (0..8)
            .map(|_| s.spawn(|| env.run("PreToolUse", &ls)))
            .collect();
        let outs = calls.into_iter().map(|c| c.join().unwrap());
        outs.filter(|o| o.stdout.contains(HEARD)).count()
    });

    assert_eq!(told, 1);
}

#[test]
fn the_skip_flag_leaves_it_untold() {
    let env = Env::new();
    take(&env, "aaa", "");

    let p = tool_call(&env, "aaa", "ls");
    let off = [("AGENT_TEAM_SKIP_HANDOFF", "1")];

    assert!(env.run_env("PreToolUse", &p, &off).silent());
    untold(&env, "aaa");
}

#[test]
fn antigravity_hears_it_at_any_model_call_of_the_root_conversation() {
    let env = Env::new();
    take(&env, ROOT, "");

    assert_eq!(env.told(CHILD), "");
    untold(&env, ROOT);

    let heard = env.told_env(ROOT, 3, &[]);
    assert!(heard.contains(HEARD), "{heard}");
    assert!(env.record(ROOT).get("open").is_none());
    assert_eq!(env.told(ROOT), "");
}

#[test]
fn antigravity_is_told_before_its_new_turn_is_recorded() {
    let env = Env::new();
    take(&env, ROOT, "");
    let p = env.payload(ROOT, json!({"invocationNum": 0, "lastUserInput": "go on"}));

    let answer = env.answer("PreInvocation", &p).to_string();

    assert!(answer.contains(HEARD), "{answer}");
    assert_eq!(env.record(ROOT)["open"]["request"], "go on");
}

#[test]
fn antigravity_hears_it_at_session_start() {
    let env = Env::new();
    take(&env, ROOT, "");

    let p = env.payload(ROOT, json!({}));
    let answer = env.answer("SessionStart", &p).to_string();

    assert!(answer.contains(HEARD), "{answer}");
    assert!(!taken_path(&env, ROOT).exists());
}

#[test]
fn old_taken_and_told_files_are_pruned_with_the_records() {
    let env = Env::new();
    fs::create_dir_all(env.state("handoff")).unwrap();
    let old = std::time::SystemTime::now() - std::time::Duration::from_secs(31 * 86_400);
    let files = ["x.taken", "x.told"].map(|f| env.state("handoff").join(f));
    for file in &files {
        fs::File::create(file).unwrap().set_modified(old).unwrap();
    }

    // Any save of a record prunes.
    env.prompt("aaa", &env.root.join("a.jsonl"), "go");

    for file in &files {
        assert!(!file.exists(), "{}", file.display());
    }
}

#[test]
fn a_turn_that_cannot_be_closed_stays_taken_and_untold() {
    let env = Env::new();
    // Long enough that the record's name fits a file system and the name of
    // its temporary file does not, so only the write fails.
    let session = "a".repeat(248);
    take(&env, &session, "");

    assert!(env
        .run("PreToolUse", &tool_call(&env, &session, "ls"))
        .silent());

    untold(&env, &session);
}

#[test]
fn a_record_that_is_gone_or_unreadable_counts_as_closed() {
    let env = Env::new();
    for body in [None, Some("half a rec")] {
        take(&env, "aaa", "");
        match body {
            None => fs::remove_file(env.record_path("aaa")).unwrap(),
            Some(body) => fs::write(env.record_path("aaa"), body).unwrap(),
        }

        let heard = env.run("PreToolUse", &tool_call(&env, "aaa", "ls"));

        assert!(heard.stdout.contains(HEARD), "{}", heard.stdout);
        assert!(!taken_path(&env, "aaa").exists());
    }
}

#[test]
fn a_claim_left_by_a_killed_hook_is_claimed_again_by_one() {
    let env = Env::new();
    let ls = tool_call(&env, "aaa", "ls");
    let claim = env.state("handoff").join("aaa.told");
    let killed = std::time::SystemTime::now() - std::time::Duration::from_secs(120);
    for _ in 0..5 {
        take(&env, "aaa", "");
        let left = fs::File::create(&claim).unwrap();
        left.set_modified(killed).unwrap();

        let told = std::thread::scope(|s| {
            let calls: Vec<_> = (0..8)
                .map(|_| s.spawn(|| env.run("PreToolUse", &ls)))
                .collect();
            let outs = calls.into_iter().map(|c| c.join().unwrap());
            outs.filter(|o| o.stdout.contains(HEARD)).count()
        });

        assert_eq!(told, 1);
        assert!(!claim.exists());
    }
}

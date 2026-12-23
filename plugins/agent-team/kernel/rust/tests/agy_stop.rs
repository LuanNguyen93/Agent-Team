//! Antigravity's Stop: the handoff record it leaves and what is heard of it.

mod common;

use common::agy::{CHILD, ROOT};
use common::Env;
use serde_json::{json, Value};
use std::fs;
use std::path::{Path, PathBuf};

fn step(kind: &str, content: &str) -> Value {
    json!({"step_index": 0, "source": "MODEL", "type": kind, "status": "DONE",
        "created_at": "2026-12-01T00:00:00Z", "content": content})
}

fn asked(text: &str) -> Value {
    let content = format!(
        "<USER_REQUEST>\n{text}\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\n\
         The current local time is noon.\n</ADDITIONAL_METADATA>"
    );
    step("USER_INPUT", &content)
}

fn said(text: &str) -> Value {
    step("PLANNER_RESPONSE", text)
}

fn record_path(env: &Env, id: &str) -> PathBuf {
    env.state("handoff").join(format!("{id}.json"))
}

fn record(env: &Env) -> Value {
    serde_json::from_slice(&fs::read(record_path(env, ROOT)).unwrap()).unwrap()
}

fn stop_payload(env: &Env, conversation: &str, transcript: &Path) -> Value {
    env.payload(
        conversation,
        json!({"transcriptPath": transcript, "fullyIdle": true,
            "terminationReason": "NO_TOOL_CALL", "hookEventName": "Stop"}),
    )
}

fn stop(env: &Env, transcript: &Path) {
    let payload = stop_payload(env, ROOT, transcript);
    assert_eq!(env.answer("Stop", &payload), json!({}));
}

#[test]
fn stop_leaves_claudes_record_marked_as_antigravitys() {
    let env = Env::new();
    fs::write(env.proj.join(".git/HEAD"), "ref: refs/heads/feat/agy\n").unwrap();
    let call = json!({"type": "PLANNER_RESPONSE", "content": "",
        "tool_calls": [{"name": "edit_file", "args": {"Path": "a.txt"}}]});
    let t = env.write(
        "t.jsonl",
        &[
            asked("add a login page"),
            said("I will read the file."),
            call,
            step("GENERIC", "a tool result quoting \"USER_INPUT\""),
            said("Login page added."),
            step("SYSTEM_MESSAGE", "<USER_REQUEST>not typed</USER_REQUEST>"),
            said(""),
        ],
    );

    stop(&env, &t);

    let r = record(&env);
    assert_eq!(r["harness"], "antigravity");
    assert_eq!(r["session"], ROOT);
    assert_eq!(r["branch"], "feat/agy");
    assert_eq!(r["cwd"], json!(env.proj));
    assert_eq!(r["first"], "add a login page");
    assert_eq!(r["requests"], json!(["add a login page"]));
    assert_eq!(r["reply"], "Login page added.");
    assert_eq!(r["transcript"], json!(t));
    assert_eq!(r["offset"], fs::metadata(&t).unwrap().len());
    assert!(r["updated"].as_u64().unwrap() > 1_700_000_000);
    assert!(r["env"].is_string());
}

#[test]
fn later_turns_keep_the_first_and_last_three_requests() {
    let env = Env::new();
    let t = env.write("t.jsonl", &[asked("one"), said("did one")]);
    stop(&env, &t);
    env.append(
        &t,
        &[asked("two"), asked("three"), asked("four"), said("ok")],
    );

    stop(&env, &t);

    let r = record(&env);
    assert_eq!(r["first"], "one");
    assert_eq!(r["requests"], json!(["two", "three", "four"]));
    assert_eq!(r["reply"], "ok");
}

#[test]
fn an_earlier_reply_stays_until_there_is_a_new_request() {
    let env = Env::new();
    let t = env.write("t.jsonl", &[asked("one"), said("did one")]);
    stop(&env, &t);
    stop(&env, &t);
    assert_eq!(record(&env)["reply"], "did one");
    env.append(&t, &[asked("two"), said("")]);

    stop(&env, &t);

    let r = record(&env);
    assert_eq!(r["requests"], json!(["one", "two"]));
    assert_eq!(r["reply"], "", "it answered the first request");
}

#[test]
fn long_text_is_clipped_as_claudes_is() {
    let env = Env::new();
    let long = |secret: &str| format!("START {}{secret}{} END", "a ".repeat(900), " b".repeat(900));
    let t = env.write(
        "t.jsonl",
        &[
            asked(&long("token=hunter2")),
            said(&long("password=swordfish")),
        ],
    );

    stop(&env, &t);

    let r = record(&env);
    for (value, max) in [
        (&r["first"], 500),
        (&r["requests"][0], 500),
        (&r["reply"], 1500),
    ] {
        let value = value.as_str().unwrap();
        assert!(value.chars().count() <= max, "{}", value.chars().count());
        assert!(
            value.starts_with("START") && value.ends_with("END"),
            "{value}"
        );
    }
    let body = r.to_string();
    assert!(
        !body.contains("hunter2") && !body.contains("swordfish"),
        "{body}"
    );
    assert!(!body.contains("local time"), "{body}");
}

#[test]
fn a_subagent_a_busy_session_and_the_skip_flag_leave_no_record() {
    let env = Env::new();
    let t = env.write("t.jsonl", &[asked("go"), said("done")]);

    let child = stop_payload(&env, CHILD, &t);
    assert_eq!(env.answer("Stop", &child), json!({}));
    let mut busy = stop_payload(&env, ROOT, &t);
    busy["fullyIdle"] = json!(false);
    assert_eq!(env.answer("Stop", &busy), json!({}));
    let payload = stop_payload(&env, ROOT, &t).to_string();
    let out = env.agy("Stop", &payload, &[("AGENT_TEAM_SKIP_HANDOFF", "1")]);
    assert_eq!(out.stdout, "{}");

    assert!(!env.state("handoff").exists());
}

#[test]
fn a_missing_transcript_or_nothing_said_still_answers_and_records_nothing() {
    let env = Env::new();
    stop(&env, &env.root.join("gone.jsonl"));
    let t = env.write("t.jsonl", &[step("SYSTEM_MESSAGE", "hi")]);
    stop(&env, &t);
    assert!(!record_path(&env, ROOT).exists());
}

#[test]
fn a_replaced_transcript_is_read_again_from_the_start() {
    let env = Env::new();
    let t = env.write("t.jsonl", &[asked("a long first request"), asked("two")]);
    stop(&env, &t);
    env.write("t.jsonl", &[asked("new")]);

    stop(&env, &t);

    assert_eq!(record(&env)["requests"], json!(["new"]));
}

#[test]
fn notes_and_the_command_say_how_to_resume_an_antigravity_session() {
    let env = Env::new();
    let t = env.write("t.jsonl", &[asked("add a login page"), said("Added.")]);
    stop(&env, &t);
    let resume = format!("Antigravity session (resume: agy --conversation {ROOT})");

    let start = json!({"session_id": "claude-one", "hook_event_name": "SessionStart"});
    let note = env.run("SessionStart", &start).stdout;
    assert!(note.contains(&resume), "{note}");
    assert!(note.contains("Last request: add a login page"), "{note}");

    let full = env.run_args(&["handoff"]).stdout;
    assert!(full.contains(&resume), "{full}");
    let json: Value = serde_json::from_str(&env.run_args(&["handoff", "--json"]).stdout).unwrap();
    assert_eq!(json[0]["harness"], "antigravity");
}

#[test]
fn a_claude_record_carries_no_harness() {
    let env = Env::new();
    let typed = json!({"type": "user", "message": {"role": "user", "content": "go"}});
    let t = env.write("c.jsonl", &[typed]);
    let p = json!({"session_id": "ccc", "transcript_path": t, "last_assistant_message": "ok"});
    env.run("Stop", &p);

    let body = fs::read_to_string(record_path(&env, "ccc")).unwrap();
    assert!(!body.contains("harness"), "{body}");
    let full = env.run_args(&["handoff"]).stdout;
    assert!(!full.contains("Antigravity"), "{full}");
}

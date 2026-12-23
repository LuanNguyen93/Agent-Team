//! What other sessions hear of a turn that was cut off or never ended.

mod common;

use common::turns::{assistant, now, typed, LIMIT};
use common::{Env, Out};
use serde_json::{json, Value};
use std::fs;

const HINT: &str = "If the person asks for unfinished work to go on, load the takeover skill \
    (/agent-team:takeover). Do not start on it unasked.";

/// A turn begun `ago` seconds ago on Windows and not ended.
fn open(env: &Env, session: &str, ago: u64, request: &str) -> Value {
    let body = json!({"session": session, "updated": now() - ago, "env": "Windows",
        "branch": "feat/x", "cwd": "D:\\work\\proj", "requests": ["earlier"],
        "reply": "did the earlier one",
        "open": {"request": request, "at": now() - ago}});
    env.save_record(session, &body);
    body
}

fn cut(env: &Env, session: &str, ago: u64, request: &str) -> Value {
    let mut body = open(env, session, ago, request);
    body["open"]["why"] = json!("rate_limit");
    body["open"]["said"] = json!(LIMIT);
    body["open"]["progress"] = json!("Wrote the form.\nNext the tests.");
    env.save_record(session, &body);
    body
}

fn done(env: &Env, session: &str, ago: u64, request: &str) {
    let body = json!({"session": session, "updated": now() - ago, "env": "Windows",
        "branch": "feat/x", "requests": [request], "reply": "all done"});
    env.save_record(session, &body);
}

/// The same place as the system running the test spells it.
fn here<'a>(unix: &'a str, windows: &'a str) -> &'a str {
    if cfg!(windows) {
        windows
    } else {
        unix
    }
}

fn start(env: &Env, session: &str) -> Out {
    env.run("SessionStart", &json!({"session_id": session}))
}

#[test]
fn a_cut_off_turn_is_announced_with_what_was_asked_and_how_far_it_got() {
    let env = Env::new();
    cut(&env, "aaa", 200, "add a login page");

    let note = start(&env, "mine").stdout;

    let path = env.record_path("aaa").display().to_string();
    let folder = here("/mnt/d/work/proj", r"D:\work\proj");
    let expected = format!(
        "- Windows, 3 min ago, branch feat/x: UNFINISHED, rate_limit ({LIMIT})\n  \
         Asked: add a login page\n  \
         Got as far as: Wrote the form. Next the tests.\n  \
         Folder: {folder}\n  \
         Record: {path}\n{HINT}"
    );
    assert!(note.contains(&expected), "{note}");
    assert!(!note.contains("Ended"), "{note}");
}

#[test]
fn the_note_names_the_work_cut_off_before_and_how_far_that_got() {
    let env = Env::new();
    let mut body = cut(&env, "aaa", 200, "continue");
    body["open"]["before"] = json!([
        {"request": "build\nthe site", "progress": "Drew it."},
        {"request": "add a login page", "progress": "Wrote the form."},
        {"request": "continue please"},
    ]);
    body["open"].as_object_mut().unwrap().remove("progress");
    env.save_record("aaa", &body);

    let note = start(&env, "mine").stdout;

    // Each with its own progress: "Asked" may be about something else.
    let lines = "  Asked: continue\n  Before that, also cut off: \
        build the site (got as far as: Drew it.); \
        add a login page (got as far as: Wrote the form.); continue please\n  Folder: ";
    assert!(note.contains(lines), "{note}");
}

#[test]
fn unfinished_work_comes_first_and_the_hint_is_said_once() {
    let env = Env::new();
    done(&env, "newest", 10, "finished work");
    cut(&env, "older", 3600, "first cut");
    cut(&env, "oldest", 7200, "second cut");
    done(&env, "fourth", 20, "left out");

    let note = start(&env, "mine").stdout;

    let at = |text| note.find(text).unwrap_or_else(|| panic!("{text}: {note}"));
    assert!(at("first cut") < at("second cut") && at("second cut") < at("finished work"));
    assert!(!note.contains("left out"), "{note}");
    assert!(at("and 1 more") < at(HINT), "{note}");
    assert_eq!(note.matches(HINT).count(), 1, "{note}");
}

#[test]
fn ordinary_records_alone_bring_no_hint() {
    let env = Env::new();
    done(&env, "aaa", 10, "finished work");

    let note = start(&env, "mine").stdout;

    assert!(!note.contains("takeover"), "{note}");
    assert!(!note.contains("UNFINISHED"), "{note}");
}

#[test]
fn a_turn_with_no_end_on_record_may_still_be_running() {
    let env = Env::new();
    open(&env, "aaa", 120, "watch the build");

    let note = start(&env, "mine").stdout;

    let header = "- Windows, 2 min ago, branch feat/x: \
        UNFINISHED or still running, last activity 2 min ago\n  Asked: watch the build\n";
    assert!(note.contains(header), "{note}");
    assert!(!note.contains("Got as far as"), "{note}");
    assert!(note.contains(HINT), "{note}");
}

fn points_at(env: &Env, session: &str, lines: &[Value]) {
    let t = env.write(&format!("{session}.jsonl"), lines);
    let mut r = env.record(session);
    r["transcript"] = json!(t);
    env.save_record(session, &r);
}

fn interruption() -> Value {
    typed("[Request interrupted by user for tool use]")
}

#[test]
fn a_turn_the_person_interrupted_is_not_unfinished() {
    let env = Env::new();
    open(&env, "aaa", 120, "watch the build");
    let block = json!({"type": "user", "message": {"role": "user",
        "content": [{"type": "text", "text": "[Request interrupted by user]"}]}});
    let mut side = assistant("a subagent's words");
    side["isSidechain"] = json!(true);
    let meta = json!({"type": "system", "content": "x"});
    for marker in [interruption(), block] {
        let long = assistant(&"word ".repeat(4000));
        points_at(&env, "aaa", &[long, marker, side.clone(), meta.clone()]);

        let note = start(&env, "mine").stdout;

        assert!(
            note.contains("branch feat/x\n  Last request: watch the build\n  Record:"),
            "{note}"
        );
        for absent in ["UNFINISHED", "Ended", "takeover"] {
            assert!(!note.contains(absent), "{absent}: {note}");
        }
    }
}

#[test]
fn tool_output_or_an_earlier_turn_quoting_the_marker_is_no_interruption() {
    let env = Env::new();
    open(&env, "aaa", 120, "watch the build");
    let output = json!({"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "content": "[Request interrupted by user]"}]}});
    let quoted = assistant("[Request interrupted by user]");
    for lines in [
        vec![output],
        vec![quoted],
        vec![interruption(), typed("go on")],
    ] {
        points_at(&env, "aaa", &lines);

        let note = start(&env, "mine").stdout;

        assert!(note.contains("UNFINISHED or still running"), "{note}");
    }
}

#[test]
fn a_cut_off_turn_stays_unfinished_whatever_the_transcript_ends_in() {
    let env = Env::new();
    cut(&env, "aaa", 200, "add a login page");
    points_at(&env, "aaa", &[interruption()]);

    assert!(start(&env, "mine")
        .stdout
        .contains("UNFINISHED, rate_limit"));
}

#[test]
fn a_transcript_written_since_is_the_last_activity() {
    let env = Env::new();
    open(&env, "aaa", 3600, "watch the build");
    points_at(&env, "aaa", &[assistant("still at it")]);

    let note = start(&env, "mine").stdout;

    assert!(note.contains("1 h ago, branch feat/x"), "{note}");
    assert!(note.contains("last activity 0 min ago"), "{note}");
}

#[test]
fn an_unreadable_transcript_or_taken_file_fails_nothing() {
    let env = Env::new();
    let mut r = open(&env, "aaa", 120, "watch the build");
    // A directory can be neither read as a transcript nor parsed.
    r["transcript"] = json!(env.proj);
    env.save_record("aaa", &r);

    let note = start(&env, "mine").stdout;

    assert!(note.contains("UNFINISHED or still running"), "{note}");
}

#[test]
fn a_taken_record_says_who_has_it_and_is_listed_as_ordinary() {
    let env = Env::new();
    cut(&env, "aaa", 200, "add a login page");
    let by = json!({"by": "bbb", "harness": "antigravity", "env": "WSL", "at": now() - 60});
    fs::write(env.state("handoff/aaa.taken"), by.to_string()).unwrap();
    done(&env, "newer", 10, "finished work");

    let note = start(&env, "mine").stdout;

    let taken = "- Windows, 3 min ago, branch feat/x: taken over by an antigravity session \
        on WSL, 1 min ago\n  Last request: add a login page\n  Record:";
    assert!(note.contains(taken), "{note}");
    assert!(note.find("finished work").unwrap() < note.find(taken).unwrap());
    for absent in ["UNFINISHED", "takeover", "did the earlier one"] {
        assert!(!note.contains(absent), "{absent}: {note}");
    }

    // Whoever took it could not be told apart.
    fs::write(env.state("handoff/aaa.taken"), "").unwrap();
    let note = start(&env, "mine").stdout;
    assert!(note.contains(": taken over by a session\n"), "{note}");
}

#[test]
fn a_record_from_before_open_turns_reads_as_it_did() {
    let env = Env::new();
    done(&env, "aaa", 120, "finished work");

    let note = start(&env, "mine").stdout;

    let path = env.record_path("aaa").display().to_string();
    let old = format!(
        "- Windows, 2 min ago, branch feat/x\n  Last request: finished work\n  \
         Ended: all done\n  Record: {path}\n"
    );
    assert!(note.ends_with(&old), "{note}");
}

fn prompt(env: &Env) -> Out {
    env.run(
        "UserPromptSubmit",
        &json!({"session_id": "mine", "prompt": "go on"}),
    )
}

fn heard(env: &Env) -> Value {
    serde_json::from_slice(&fs::read(env.state("handoff-heard-mine")).unwrap()).unwrap()
}

fn quiet_over(env: &Env) {
    let mut log = heard(env);
    log["at"] = json!(0);
    fs::write(env.state("handoff-heard-mine"), log.to_string()).unwrap();
}

#[test]
fn a_running_turn_is_no_news_until_its_end_is() {
    let env = Env::new();
    open(&env, "aaa", 120, "watch the build");
    // Listed at the start, and still not heard: a turn can be cut off within
    // the second it began in.
    start(&env, "mine");
    assert_eq!(heard(&env)["seen"], json!({}));
    assert!(prompt(&env).silent());

    done(&env, "bbb", 30, "other work");
    let note = prompt(&env).stdout;
    assert!(note.contains("other work"), "{note}");
    assert!(!note.contains("watch the build"), "{note}");
    assert!(heard(&env)["seen"].get("aaa").is_none());

    cut(&env, "aaa", 120, "watch the build");
    quiet_over(&env);
    let note = prompt(&env).stdout;
    assert!(note.contains("UNFINISHED, rate_limit"), "{note}");
    assert!(note.contains(HINT), "{note}");
    quiet_over(&env);
    assert!(prompt(&env).silent());
}

#[test]
fn what_the_harness_writes_after_the_marker_hides_no_interruption() {
    let env = Env::new();
    open(&env, "aaa", 120, "watch the build");
    let mut caveat = typed("Caveat: the messages below were generated by the user.");
    caveat["isMeta"] = json!(true);
    let exit = typed("<command-name>/exit</command-name>\n<command-args></command-args>");
    let output = typed("<local-command-stdout>Bye!</local-command-stdout>");
    let blocks = json!({"type": "user", "message": {"role": "user",
        "content": [{"type": "text", "text": "<system-reminder>x</system-reminder>"}]}});
    points_at(&env, "aaa", &[interruption(), caveat, exit, output, blocks]);

    let note = start(&env, "mine").stdout;

    assert!(!note.contains("UNFINISHED"), "{note}");
}

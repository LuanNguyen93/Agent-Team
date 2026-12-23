//! What other sessions hear of a turn that was cut off or never ended.

mod common;

use common::turns::{now, LIMIT};
use common::{Env, Out};
use serde_json::{json, Value};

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

fn start(env: &Env, session: &str) -> Out {
    env.run("SessionStart", &json!({"session_id": session}))
}

#[test]
fn a_cut_off_turn_is_announced_with_what_was_asked_and_how_far_it_got() {
    let env = Env::new();
    cut(&env, "aaa", 200, "add a login page");

    let note = start(&env, "mine").stdout;

    let path = env.record_path("aaa").display().to_string();
    let expected = format!(
        "- Windows, 3 min ago, branch feat/x: UNFINISHED, rate_limit ({LIMIT})\n  \
         Asked: add a login page\n  \
         Got as far as: Wrote the form. Next the tests.\n  \
         Folder: /mnt/d/work/proj\n  \
         Record: {path}\n{HINT}"
    );
    #[cfg(not(windows))]
    assert!(note.contains(&expected), "{note}");
    assert!(!note.contains("Ended"), "{note}");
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

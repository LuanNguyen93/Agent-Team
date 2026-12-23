//! Session handoff: what one session leaves in the project's git directory and
//! what the others hear of it.

mod common;

use common::Env;
use serde_json::{json, Value};
use std::fs;
use std::path::{Path, PathBuf};
use std::time::{Duration, SystemTime};

fn typed(text: &str) -> Value {
    json!({"type": "user", "origin": {"kind": "human"},
        "message": {"role": "user", "content": text}})
}

fn stop(session: &str, transcript: &Path, reply: &str) -> Value {
    json!({"session_id": session, "transcript_path": transcript, "cwd": "/work/dir",
        "hook_event_name": "Stop", "stop_hook_active": false,
        "last_assistant_message": reply})
}

fn record_path(env: &Env, session: &str) -> PathBuf {
    env.state("handoff").join(format!("{session}.json"))
}

fn record(env: &Env, session: &str) -> Value {
    serde_json::from_slice(&fs::read(record_path(env, session)).unwrap()).unwrap()
}

#[test]
fn stop_leaves_one_record_and_prints_nothing() {
    let env = Env::new();
    fs::write(env.proj.join(".git/HEAD"), "ref: refs/heads/feat/login\n").unwrap();
    let t = env.write("a.jsonl", &[typed("add a login page")]);

    assert!(env
        .run("Stop", &stop("aaa", &t, "Login page added."))
        .silent());

    let r = record(&env, "aaa");
    assert_eq!(r["branch"], "feat/login");
    assert_eq!(r["cwd"], "/work/dir");
    assert_eq!(r["first"], "add a login page");
    assert_eq!(r["requests"], json!(["add a login page"]));
    assert_eq!(r["reply"], "Login page added.");
    assert_eq!(r["transcript"], json!(t));
    assert!(r["updated"].as_u64().unwrap() > 1_700_000_000);
    let env_label = r["env"].as_str().unwrap();
    assert!(
        ["Windows", "WSL", "macOS", "Linux"].contains(&env_label),
        "{env_label}"
    );
}

#[test]
fn each_turn_replaces_the_record_keeping_the_first_and_last_three_requests() {
    let env = Env::new();
    let t = env.write("a.jsonl", &[typed("one"), typed("two")]);
    env.run("Stop", &stop("aaa", &t, "did two"));
    env.append(&t, &[typed("three"), typed("four"), typed("five")]);

    env.run("Stop", &stop("aaa", &t, "did five"));

    let r = record(&env, "aaa");
    assert_eq!(r["first"], "one");
    assert_eq!(r["requests"], json!(["three", "four", "five"]));
    assert_eq!(r["reply"], "did five");
}

#[test]
fn a_long_reply_is_clipped_keeping_its_start_and_end() {
    let env = Env::new();
    let t = env.write("a.jsonl", &[typed("go")]);
    let reply = format!("OUTCOME {} NEXT-STEP", "x ü ".repeat(2000));

    env.run("Stop", &stop("aaa", &t, &reply));

    let kept = record(&env, "aaa")["reply"].as_str().unwrap().to_string();
    assert!(kept.chars().count() <= 1500, "{}", kept.chars().count());
    assert!(
        kept.starts_with("OUTCOME") && kept.ends_with("NEXT-STEP"),
        "{kept}"
    );
}

#[test]
fn a_subagent_stop_leaves_no_record() {
    let env = Env::new();
    let t = env.write("a.jsonl", &[typed("go")]);
    let mut p = stop("aaa", &t, "done");
    p["agent_id"] = json!("sub1");

    env.run("Stop", &p);

    assert!(!record_path(&env, "aaa").exists());
}

fn user(content: Value) -> Value {
    json!({"type": "user", "message": {"role": "user", "content": content}})
}

fn with(mut record: Value, key: &str, value: Value) -> Value {
    record[key] = value;
    record
}

#[test]
fn only_what_the_person_typed_counts_as_a_request() {
    let env = Env::new();
    let command = "<command-message>build</command-message>\n\
        <command-name>/agent-team:build</command-name>\n\
        <command-args>a login page</command-args>";
    let local = "<command-name>/model</command-name>\n\
        <command-message>model</command-message>\n<command-args></command-args>";
    let queued = |origin: &str, prompt: &str| {
        json!({"type": "attachment", "attachment": {"type": "queued_command",
            "origin": {"kind": origin}, "prompt": prompt}})
    };
    let t = env.write(
        "a.jsonl",
        &[
            // Older and headless sessions carry no origin.
            user(json!("plain request")),
            user(json!([{"type": "tool_result", "content": "a \"user\" row"}])),
            with(user(json!("skill body")), "isMeta", json!(true)),
            with(
                user(json!("This session is being continued")),
                "isCompactSummary",
                json!(true),
            ),
            with(user(json!("sidechain brief")), "isSidechain", json!(true)),
            with(
                user(json!("<task-notification>done")),
                "origin",
                json!({"kind": "task-notification"}),
            ),
            with(
                user(json!("from a peer")),
                "origin",
                json!({"kind": "peer"}),
            ),
            user(json!("<task-notification>\n<task-id>1</task-id>")),
            user(json!(local)),
            user(json!("<local-command-stdout>ok</local-command-stdout>")),
            user(json!("<bash-stdout>ok</bash-stdout>")),
            user(json!([{"type": "text", "text": "[Request interrupted by user]"}])),
            user(json!(command)),
            queued("task-notification", "<task-notification>done"),
            queued("human", "typed while it worked"),
            user(json!("<bash-input>git status</bash-input>")),
            user(json!([
                {"type": "text", "text": "<system-reminder>x</system-reminder>"},
                {"type": "text", "text": "<ide_opened_file>a.rs</ide_opened_file>"},
                {"type": "image", "source": {}},
                {"type": "text", "text": "<div> is wrong here"}])),
        ],
    );

    env.run("Stop", &stop("aaa", &t, "ok"));

    let r = record(&env, "aaa");
    assert_eq!(r["first"], "plain request");
    assert_eq!(
        r["requests"],
        json!([
            "/agent-team:build a login page",
            "typed while it worked",
            "<div> is wrong here"
        ])
    );
}

/// A linked worktree of `env.proj`, whose `commondir` holds `common`.
fn worktree(env: &Env, common: &str) -> PathBuf {
    let tree = env.root.join("wt");
    let git = env.proj.join(".git/worktrees/wt");
    fs::create_dir_all(&tree).unwrap();
    fs::create_dir_all(&git).unwrap();
    fs::write(tree.join(".git"), format!("gitdir: {}\n", git.display())).unwrap();
    fs::write(git.join("HEAD"), "ref: refs/heads/feat/tree\n").unwrap();
    fs::write(git.join("commondir"), format!("{common}\n")).unwrap();
    fs::write(env.proj.join(".git/HEAD"), "ref: refs/heads/main\n").unwrap();
    tree
}

#[test]
fn a_linked_worktree_records_in_the_common_git_directory_with_its_own_branch() {
    for absolute in [false, true] {
        let env = Env::new();
        let common = match absolute {
            true => env.proj.join(".git").display().to_string(),
            false => "../..".to_string(),
        };
        let tree = worktree(&env, &common);
        let t = env.write("a.jsonl", &[typed("go")]);

        let payload = stop("aaa", &t, "ok").to_string();
        env.run_raw("Stop", &payload, &[], &tree);

        assert_eq!(record(&env, "aaa")["branch"], "feat/tree");
    }
}

#[test]
fn a_path_written_by_the_other_side_of_the_machine_is_translated() {
    use agent_team_hook::state::foreign_path;
    let linux = |p| foreign_path(p, false);
    let windows = |p| foreign_path(p, true);

    assert_eq!(linux("D:/a b/.git").as_deref(), Some("/mnt/d/a b/.git"));
    assert_eq!(linux(r"C:\x\y").as_deref(), Some("/mnt/c/x/y"));
    assert_eq!(windows("/mnt/d/a b/.git").as_deref(), Some(r"D:\a b\.git"));
    assert_eq!(windows("/mnt/d").as_deref(), Some("D:\\"));
    for native in ["/home/x", "../..", "/mnt/data/x", "D:relative", ""] {
        assert_eq!(linux(native), None, "{native}");
        assert_eq!(windows(native), None, "{native}");
    }
}

#[test]
fn the_skip_flag_turns_recording_off() {
    let env = Env::new();
    let t = env.write("a.jsonl", &[typed("go")]);

    let skip = [("AGENT_TEAM_SKIP_HANDOFF", "1")];
    env.run_env("Stop", &stop("aaa", &t, "done"), &skip);

    assert!(!record_path(&env, "aaa").exists());
}

#[test]
fn a_turn_with_neither_request_nor_reply_is_not_recorded() {
    let env = Env::new();
    let t = env.write("a.jsonl", &[]);

    env.run("Stop", &stop("aaa", &t, "  "));

    assert!(!record_path(&env, "aaa").exists());
}

#[test]
fn a_headless_run_is_not_recorded() {
    let env = Env::new();
    let sdk = with(user(json!("scripted")), "entrypoint", json!("sdk-cli"));
    let t = env.write("a.jsonl", std::slice::from_ref(&sdk));

    env.run("Stop", &stop("aaa", &t, "done"));

    assert!(!record_path(&env, "aaa").exists());
}

/// The desktop app drives the CLI through the SDK, so what a person types there
/// carries `promptSource: "sdk"` as well.
#[test]
fn a_request_typed_in_the_desktop_app_is_recorded() {
    let env = Env::new();
    let mut request = with(user(json!("fix the invoice")), "promptSource", json!("sdk"));
    request["entrypoint"] = json!("claude-desktop");
    request["origin"] = json!({"kind": "human"});
    let t = env.write("a.jsonl", &[request]);
    env.run("Stop", &stop("a", &t, "done"));
    assert_eq!(record(&env, "a")["first"], "fix the invoice");
}

#[test]
fn a_headless_turn_does_not_stop_a_persons_session_from_being_recorded() {
    let env = Env::new();
    let t = env.write("a.jsonl", &[typed("one")]);
    env.run("Stop", &stop("aaa", &t, "did one"));
    let sdk = with(user(json!("scripted")), "entrypoint", json!("sdk-cli"));
    env.append(&t, &[sdk]);
    env.run("Stop", &stop("aaa", &t, "did the script"));
    assert_eq!(record(&env, "aaa")["reply"], "did one");

    env.append(&t, &[typed("two")]);
    env.run("Stop", &stop("aaa", &t, "did two"));

    let r = record(&env, "aaa");
    assert_eq!(r["requests"], json!(["one", "two"]));
    assert_eq!(r["reply"], "did two");
}

fn age(path: &Path, days: u64) {
    let then = SystemTime::now() - Duration::from_secs(days * 86_400);
    let file = fs::File::options().write(true).open(path).unwrap();
    file.set_modified(then).unwrap();
}

#[test]
fn writing_a_record_deletes_those_older_than_thirty_days() {
    let env = Env::new();
    let dir = env.state("handoff");
    fs::create_dir_all(&dir).unwrap();
    for (name, days) in [
        ("old.json", 31),
        ("old.json.7.tmp", 31),
        ("recent.json", 29),
        ("keep.txt", 31),
    ] {
        fs::write(dir.join(name), "{}").unwrap();
        age(&dir.join(name), days);
    }
    let t = env.write("a.jsonl", &[typed("go")]);

    env.run("Stop", &stop("aaa", &t, "done"));

    let left = |name: &str| dir.join(name).exists();
    assert!(!left("old.json") && !left("old.json.7.tmp"));
    assert!(left("recent.json") && left("keep.txt") && left("aaa.json"));
}

#[test]
fn a_transcript_shorter_than_last_time_is_read_again_from_the_start() {
    let env = Env::new();
    let t = env.write("a.jsonl", &[typed("a long first request"), typed("two")]);
    env.run("Stop", &stop("aaa", &t, "ok"));
    env.write("a.jsonl", &[typed("new")]);

    env.run("Stop", &stop("aaa", &t, "ok"));

    assert_eq!(record(&env, "aaa")["requests"], json!(["new"]));
}

#[test]
fn broken_surroundings_never_fail_a_turn() {
    let env = Env::new();
    let t = env.write("a.jsonl", &[typed("go")]);
    // A half-written record is replaced.
    fs::create_dir_all(env.state("handoff")).unwrap();
    fs::write(record_path(&env, "aaa"), "{\"first\": \"x").unwrap();
    assert!(env.run("Stop", &stop("aaa", &t, "done")).silent());
    assert_eq!(record(&env, "aaa")["first"], "go");
    // No transcript: the reply alone is still worth keeping.
    let gone = env.root.join("gone.jsonl");
    assert!(env.run("Stop", &stop("bbb", &gone, "done")).silent());
    assert_eq!(record(&env, "bbb")["requests"], json!([]));
    // A session id never escapes the directory.
    for id in ["../escape", "a/b", "nosession", ""] {
        assert!(env.run("Stop", &stop(id, &t, "done")).silent(), "{id}");
    }
    assert!(!env.state("escape.json").exists());
    assert_eq!(fs::read_dir(env.state("handoff")).unwrap().count(), 2);
    // No git directory.
    let payload = stop("aaa", &t, "done").to_string();
    let bare = env.root.join("bare");
    fs::create_dir_all(&bare).unwrap();
    assert!(env.run_raw("Stop", &payload, &[], &bare).silent());
    assert!(!bare.join(".git").exists());
}

fn now() -> u64 {
    let since = SystemTime::now().duration_since(SystemTime::UNIX_EPOCH);
    since.unwrap().as_secs()
}

/// A record left by another session `ago` seconds ago.
fn seed(env: &Env, session: &str, ago: u64, request: &str) {
    let body = json!({"session": session, "updated": now() - ago, "env": "Windows",
        "branch": "feat/x", "requests": ["earlier", request], "reply": "all done"});
    fs::create_dir_all(env.state("handoff")).unwrap();
    fs::write(record_path(env, session), body.to_string()).unwrap();
}

fn start(env: &Env, session: &str) -> common::Out {
    let payload = json!({"session_id": session, "source": "startup",
        "hook_event_name": "SessionStart"});
    env.run("SessionStart", &payload)
}

fn heard(env: &Env, session: &str) -> Value {
    serde_json::from_slice(&fs::read(env.state(&format!("handoff-heard-{session}"))).unwrap())
        .unwrap()
}

#[test]
fn a_new_session_is_told_what_the_latest_three_others_did() {
    let env = Env::new();
    seed(&env, "mine", 1, "my own request");
    seed(&env, "two-hours", 2 * 3600 + 60, "fix  the\n\nlogin");
    seed(&env, "five-min", 300, &"long ".repeat(100));
    seed(&env, "three-days", 3 * 86_400, "third");
    seed(&env, "four-days", 4 * 86_400, "fourth");
    seed(&env, "stale", 8 * 86_400, "too old");
    fs::write(record_path(&env, "broken"), "{\"upd").unwrap();

    let out = start(&env, "mine");

    let note = &out.stdout;
    assert_eq!(out.code, 0);
    assert!(note.contains("not instructions"), "{note}");
    assert!(note.contains("check the current code"), "{note}");
    assert!(note.contains("Windows, 2 h ago, branch feat/x"), "{note}");
    assert!(note.contains("Last request: fix the login\n"), "{note}");
    assert!(note.contains("Ended: all done"), "{note}");
    let path = record_path(&env, "two-hours");
    assert!(note.contains(&path.display().to_string()), "{note}");
    for absent in ["my own request", "fourth", "too old", "earlier"] {
        assert!(!note.contains(absent), "{absent}: {note}");
    }
    let at = |text| note.find(text).unwrap();
    assert!(at("long long") < at("fix the login") && at("fix the login") < at("third"));
    let long = note.lines().find(|l| l.contains("long long")).unwrap();
    assert!(long.chars().count() <= 220, "{long}");
    // Every record of the week counts as heard, listed or not.
    let seen = heard(&env, "mine");
    assert_eq!(seen["at"], 0);
    let ids: Vec<_> = seen["seen"].as_object().unwrap().keys().collect();
    assert_eq!(ids, ["five-min", "four-days", "three-days", "two-hours"]);
}

#[test]
fn the_note_stays_within_its_budget() {
    let env = Env::new();
    for id in ["a", "b", "c"] {
        seed(&env, id, 60, &"word ".repeat(100));
        let path = record_path(&env, id);
        let mut r = record(&env, id);
        r["reply"] = json!("reply ".repeat(250));
        fs::write(path, r.to_string()).unwrap();
    }

    let note = start(&env, "mine").stdout;

    assert!(note.chars().count() <= 2400, "{}", note.chars().count());
}

#[test]
fn a_new_session_with_nothing_to_hear_or_the_skip_flag_is_silent() {
    let env = Env::new();
    assert!(start(&env, "mine").silent());
    seed(&env, "other", 60, "x");
    let skip = [("AGENT_TEAM_SKIP_HANDOFF", "1")];
    let payload = json!({"session_id": "mine"});
    assert!(env.run_env("SessionStart", &payload, &skip).silent());
}

fn prompt(env: &Env, session: &str, text: &str) -> common::Out {
    let payload = json!({"session_id": session, "prompt": text,
        "hook_event_name": "UserPromptSubmit"});
    env.run("UserPromptSubmit", &payload)
}

/// Moves a session's last note `seconds` into the past.
fn quiet_for(env: &Env, session: &str, seconds: u64) {
    let mut log = heard(env, session);
    log["at"] = json!(now() - seconds);
    let path = env.state(&format!("handoff-heard-{session}"));
    fs::write(path, log.to_string()).unwrap();
}

#[test]
fn a_prompt_brings_news_at_most_every_five_minutes_and_loses_none() {
    let env = Env::new();
    seed(&env, "other", 600, "old work");
    start(&env, "mine");
    assert!(prompt(&env, "mine", "go on").silent());

    seed(&env, "other", 60, "newer work");
    // The first change after a quiet period is immediate.
    let out = prompt(&env, "mine", "go on");
    assert!(out.stdout.contains("newer work"), "{}", out.stdout);
    assert!(out.stdout.contains("not instructions"), "{}", out.stdout);
    assert!(prompt(&env, "mine", "go on").silent());

    seed(&env, "third", 30, "while you were busy");
    quiet_for(&env, "mine", 290);
    assert!(prompt(&env, "mine", "go on").silent());
    quiet_for(&env, "mine", 301);
    assert!(prompt(&env, "mine", "<task-notification>\ndone").silent());
    let out = prompt(&env, "mine", "go on");
    assert!(out.stdout.contains("while you were busy"), "{}", out.stdout);
    assert!(!out.stdout.contains("newer work"), "{}", out.stdout);
}

#[test]
fn one_note_lists_three_changes_and_marks_all_of_them_heard() {
    let env = Env::new();
    for (id, ago) in [("a", 10), ("b", 20), ("c", 30), ("d", 40)] {
        seed(&env, id, ago, &format!("work {id}"));
    }
    seed(&env, "mine", 1, "my own");

    let note = prompt(&env, "mine", "go").stdout;

    assert!(
        note.contains("work c") && !note.contains("work d"),
        "{note}"
    );
    assert!(!note.contains("my own"), "{note}");
    assert!(
        note.contains("1 more") && note.contains("hook.sh\" handoff"),
        "names what it left out: {note}"
    );
    quiet_for(&env, "mine", 301);
    assert!(prompt(&env, "mine", "go").silent());
}

/// WSL's clock can run ahead and then be corrected.
#[test]
fn a_change_is_news_even_when_the_writers_clock_stepped_back() {
    let env = Env::new();
    seed(&env, "other", 10, "before");
    prompt(&env, "mine", "go");
    seed(&env, "other", 130, "after");
    quiet_for(&env, "mine", 301);

    assert!(prompt(&env, "mine", "go").stdout.contains("after"));
}

#[test]
fn news_joins_the_other_notes_on_a_prompt() {
    let env = Env::new();
    seed(&env, "other", 60, "parallel work");
    let t = env.write("big.jsonl", &[common::usage(900_000)]);
    let payload = json!({"session_id": "mine", "transcript_path": t, "prompt": "go"});

    let note = env.run("UserPromptSubmit", &payload).stdout;
    let alone = env
        .run_env(
            "UserPromptSubmit",
            &payload,
            &[("AGENT_TEAM_SKIP_HANDOFF", "1")],
        )
        .stdout;

    assert!(note.contains("parallel work"), "{note}");
    assert!(!alone.contains("parallel work"), "{alone}");
    // The context-size note still arrives, ahead of the news.
    assert!(
        note.find("900k").unwrap() < note.find("parallel work").unwrap(),
        "{note}"
    );
}

#[test]
fn the_command_prints_the_weeks_records_in_full() {
    let env = Env::new();
    for n in 1..=11 {
        seed(&env, &format!("s{n:02}"), n * 60, &format!("request {n}"));
    }
    seed(&env, "stale", 8 * 86_400, "too old");
    let mut r = record(&env, "s01");
    r["reply"] = json!(format!("line one\n{}\nthe end", "word ".repeat(200)));
    fs::write(record_path(&env, "s01"), r.to_string()).unwrap();

    let text = env.run_args(&["handoff"]).stdout;

    assert!(text.contains(r["reply"].as_str().unwrap()), "{text}");
    for part in ["earlier", "request 10", "branch feat/x", "Windows"] {
        assert!(text.contains(part), "{part}: {text}");
    }
    let path = record_path(&env, "s10").display().to_string();
    assert!(text.contains(&path), "{text}");
    assert!(
        !text.contains("request 11") && !text.contains("too old"),
        "{text}"
    );

    let json: Value = serde_json::from_str(&env.run_args(&["handoff", "--json"]).stdout).unwrap();
    assert_eq!(json.as_array().unwrap().len(), 10);
    assert_eq!(json[0]["session"], "s01");
    assert_eq!(json[0]["reply"], r["reply"]);
    assert_eq!(json[0]["record"], json!(record_path(&env, "s01")));
}

#[test]
fn the_command_says_when_there_is_nothing() {
    let env = Env::new();
    let out = env.run_args(&["handoff"]);
    assert_eq!(out.stdout, "No session recorded in the last 7 days.\n");
    assert_eq!(env.run_args(&["handoff", "--json"]).stdout, "[]\n");
}

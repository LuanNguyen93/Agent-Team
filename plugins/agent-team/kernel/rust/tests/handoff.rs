//! Session handoff: what one session leaves in the project's git directory and
//! what the others hear of it.

mod common;

use common::Env;
use serde_json::{json, Value};
use std::fs;
use std::path::{Path, PathBuf};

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
    env.state(&format!("handoff/{session}.json"))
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

//! Antigravity: notes about edits are queued, then delivered before the next
//! model call of the conversation they belong to.

mod common;

use common::agy::{call, json_of, CHILD, ROOT};
use common::Env;
use serde_json::{json, Value};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::Barrier;

const OTHER: &str = "0c0c0c0c-1111-2222-3333-444444444444";
const EDIT_TOOLS: [(&str, &str); 5] = [
    ("edit_file", "Path"),
    ("write_file", "Path"),
    ("write_to_file", "TargetFile"),
    ("replace_file_content", "TargetFile"),
    ("multi_replace_file_content", "TargetFile"),
];

fn lines(env: &Env, name: &str, n: usize) -> PathBuf {
    let path = env.proj.join(name);
    fs::write(&path, "x\n".repeat(n)).unwrap();
    path
}

fn edit(tool: &str, key: &str, file: impl AsRef<Path>) -> Value {
    call(tool, json!({ key: file.as_ref() }))
}

/// Queues a file-length note about `name` for `conversation`.
fn long_file(env: &Env, conversation: &str, name: &str) {
    let file = lines(env, name, 801);
    env.tool_event("PostToolUse", conversation, edit("edit_file", "Path", file));
}

fn queue_dir(env: &Env, conversation: &str) -> PathBuf {
    env.proj
        .join(".git/agent-team")
        .join(format!("agy-queue-{conversation}"))
}

#[test]
fn a_note_is_delivered_once_and_to_its_own_conversation() {
    let env = Env::new();
    long_file(&env, CHILD, "big.rs");

    assert_eq!(env.told(ROOT), "");
    assert_eq!(env.told(OTHER), "");
    let note = env.told(CHILD);
    assert!(
        note.contains("File length") && note.contains("801"),
        "{note}"
    );
    assert_eq!(env.told(CHILD), "");
}

#[test]
fn every_edit_tool_is_an_edit_and_a_relative_path_is_under_cwd() {
    let env = Env::new();
    for (i, (tool, key)) in EDIT_TOOLS.iter().enumerate() {
        let name = format!("big{i}.rs");
        lines(&env, &name, 801);

        env.tool_event("PostToolUse", ROOT, edit(tool, key, &name));

        let note = env.told(ROOT);
        assert!(note.contains(&name), "{tool}: {note}");
    }
}

#[test]
fn a_failed_edit_and_another_tool_queue_nothing() {
    let env = Env::new();
    let file = lines(&env, "big.rs", 801);
    let mut failed = edit("edit_file", "Path", &file);
    failed["error"] = json!("target not found");

    env.tool_event("PostToolUse", ROOT, failed);
    env.tool_event("PostToolUse", ROOT, edit("read_file", "Path", &file));
    env.tool_event("PreToolUse", ROOT, edit("view_file", "Path", &file));

    assert_eq!(env.told(ROOT), "");
    assert!(!env.state("handoff").exists(), "a read is not an edit");
}

#[test]
fn agents_of_one_root_do_not_warn_each_other_but_another_session_is_warned() {
    let env = Env::new();
    let file = env.proj.join("app.rs");
    let pre = || edit("edit_file", "Path", &file);

    env.tool_event("PreToolUse", ROOT, pre());
    env.tool_event("PreToolUse", CHILD, pre());
    assert_eq!(env.told(ROOT), "");
    assert_eq!(env.told(CHILD), "");

    let p = env.other_root(OTHER, pre());
    assert_eq!(env.answer("PreToolUse", &p), json!({}));
    let note = env.told(OTHER);
    assert!(
        note.contains("Another session edited app.rs"),
        "told: {note}"
    );
}

#[test]
fn only_the_eight_newest_notes_are_kept_each_clipped() {
    let env = Env::new();
    for i in 0..10 {
        long_file(&env, ROOT, &format!("big{i}.rs"));
    }

    let note = env.told(ROOT);

    assert_eq!(note.matches(" is now ").count(), 8, "{note}");
    assert!(!note.contains("big0.rs") && !note.contains("big1.rs"));
    let at = |i: usize| note.find(&format!("big{i}.rs")).unwrap();
    assert!(at(2) < at(9), "oldest first: {note}");
}

#[test]
fn a_long_note_is_clipped() {
    let env = Env::new();
    let dir = queue_dir(&env, ROOT);
    fs::create_dir_all(&dir).unwrap();
    fs::write(dir.join("1.note"), "é".repeat(20_000)).unwrap();

    let told = env.told(ROOT);

    assert!(told.chars().count() <= 4000, "{}", told.chars().count());
}

#[test]
fn drains_at_once_deliver_each_note_exactly_once() {
    let env = Env::new();
    for i in 0..8 {
        long_file(&env, ROOT, &format!("big{i}.rs"));
    }
    let start = Barrier::new(4);

    let heard: String = std::thread::scope(|s| {
        let drains: Vec<_> = (0..4)
            .map(|_| {
                s.spawn(|| {
                    start.wait();
                    env.told(ROOT)
                })
            })
            .collect();
        drains.into_iter().map(|d| d.join().unwrap()).collect()
    });

    for i in 0..8 {
        let name = format!("big{i}.rs is now");
        assert_eq!(heard.matches(&name).count(), 1, "{name}: {heard}");
    }
}

#[test]
fn a_conversation_id_cannot_leave_the_state_directory() {
    let env = Env::new();
    let file = lines(&env, "big.rs", 801);
    for id in ["../../escape", "..", "a/b", "a\\b", ""] {
        let p = env.other_root(id, edit("edit_file", "Path", &file));
        assert_eq!(env.answer("PostToolUse", &p), json!({}), "{id}");
        let p = env.other_root(id, json!({"invocationNum": 1}));
        assert_eq!(env.answer("PreInvocation", &p), json!({}), "{id}");
    }
    assert!(!env.proj.join("escape").exists());
    assert!(!env.proj.join(".git/escape").exists());
}

#[test]
fn draining_an_empty_queue_creates_nothing() {
    let env = Env::new();

    assert_eq!(env.told(ROOT), "");

    assert!(!queue_dir(&env, ROOT).exists());
}

#[test]
fn the_edit_switches_apply() {
    let env = Env::new();
    let file = lines(&env, "big.rs", 801);
    let post = env.payload(ROOT, edit("edit_file", "Path", &file));
    let off = [("AGENT_TEAM_SKIP_FILE_LENGTH_GUARD", "1")];
    json_of(env.agy("PostToolUse", &post.to_string(), &off));
    assert_eq!(env.told(ROOT), "");

    env.tool_event("PreToolUse", ROOT, edit("edit_file", "Path", &file));
    let other = env.other_root(OTHER, edit("edit_file", "Path", &file));
    let off = [("AGENT_TEAM_SKIP_PARALLEL", "1")];
    json_of(env.agy("PreToolUse", &other.to_string(), &off));
    assert_eq!(env.told(OTHER), "");
}

#[test]
fn the_parallel_switch_silences_the_touched_note() {
    let env = Env::new();
    let off = [("AGENT_TEAM_SKIP_PARALLEL", "1")];
    let edit = common::agy::call("edit_file", serde_json::json!({"Path": "a.rs"}));
    let theirs = env.other_root("other", edit.clone());
    env.answer("PreToolUse", &theirs);

    let mine = env.payload(ROOT, edit).to_string();
    env.agy("PreToolUse", &mine, &off);

    assert_eq!(env.told(ROOT), "");
}

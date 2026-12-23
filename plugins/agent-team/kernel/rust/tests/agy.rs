//! Antigravity mode: `agent-team-hook agy <Event>`.

mod common;

use common::agy::{call, json_of, ROOT};
use common::Env;
use serde_json::json;

const CREDITED: &str = "git commit -m 'x\n\nCo-Authored-By: Claude <a@b>'";

#[test]
fn every_event_answers_an_empty_object_whatever_arrives() {
    let env = Env::new();
    let events = [
        "PreToolUse",
        "PostToolUse",
        "PreInvocation",
        "SessionStart",
        "Stop",
        "Nonsense",
        "",
    ];
    for event in events {
        for stdin in ["", "not json", "[1]", "{}", "{\"toolCall\":7,\"cwd\":[]}"] {
            let out = env.agy(event, stdin, &[]);
            assert_eq!(out.stdout, "{}", "{event} {stdin:?}");
            assert_eq!((out.code, out.stderr.as_str()), (0, ""), "{event}");
        }
    }
}

#[test]
fn a_crediting_commit_is_denied_and_never_allowed() {
    let env = Env::new();
    let run = |cmd: &str| {
        let extra = call("run_command", json!({"CommandLine": cmd}));
        env.answer("PreToolUse", &env.payload(ROOT, extra))
    };

    let denied = run(CREDITED);

    assert_eq!(denied["decision"], "deny");
    assert!(denied["reason"]
        .as_str()
        .unwrap()
        .contains("Co-Authored-By"));
    assert_eq!(denied.as_object().unwrap().len(), 2, "{denied}");
    assert_eq!(run("git status"), json!({}));
}

#[test]
fn the_claude_switches_apply() {
    let env = Env::new();
    let extra = call("run_command", json!({"CommandLine": CREDITED}));
    let payload = env.payload(ROOT, extra).to_string();

    let out = env.agy(
        "PreToolUse",
        &payload,
        &[("AGENT_TEAM_ALLOW_ATTRIBUTION", "1")],
    );

    assert_eq!(json_of(out), json!({}));
}

//! Antigravity: what a conversation hears when it starts and at each turn.

mod common;

use common::agy::{CHILD, ROOT};
use common::Env;
use serde_json::{json, Value};
use std::fs;
use std::time::{SystemTime, UNIX_EPOCH};

const ASK: &str = "why does relation loyalty.tier does not exist happen";

fn lesson(env: &Env) {
    let vault = env.proj.join("docs/brain");
    fs::create_dir_all(&vault).unwrap();
    fs::write(
        vault.join("lesson-tier.md"),
        "---\nid: lesson-tier\ntitle: \"Tier table missing\"\ntype: lesson\n\
         signals:\n  - \"relation loyalty.tier does not exist\"\n---\n\n\
         > [!abstract] Essence\n> Run the init scripts in order.\n",
    )
    .unwrap();
}

/// What another session left behind.
fn another_session(env: &Env) {
    let dir = env.state("handoff");
    fs::create_dir_all(&dir).unwrap();
    let now = SystemTime::now().duration_since(UNIX_EPOCH).unwrap();
    let record = json!({"env": "Linux", "branch": "feat/x", "requests": ["add the login page"],
        "updated": now.as_secs()});
    fs::write(dir.join("other.json"), record.to_string()).unwrap();
}

/// The model call numbered `invocation`, asked `ASK`.
fn model_call(env: &Env, conversation: &str, invocation: u64, vars: &[(&str, &str)]) -> String {
    let extra = json!({"invocationNum": invocation, "lastUserInput": ASK});
    let p = env.payload(conversation, extra).to_string();
    env.agy("PreInvocation", &p, vars).stdout
}

#[test]
fn the_first_call_of_a_turn_hears_what_the_prompt_recalls() {
    let env = Env::new();
    lesson(&env);
    another_session(&env);

    assert_eq!(model_call(&env, ROOT, 1, &[]), "{}");
    let first = model_call(&env, ROOT, 0, &[]);

    assert!(first.contains("init scripts in order"), "{first}");
    assert!(first.contains("add the login page"), "{first}");
    assert!(first.contains("ephemeralMessage"), "{first}");
}

#[test]
fn queued_notes_come_before_the_prompts_own() {
    let env = Env::new();
    lesson(&env);
    let file = env.proj.join("big.rs");
    fs::write(&file, "x\n".repeat(801)).unwrap();
    let edit = common::agy::call("edit_file", json!({"Path": file}));
    env.tool_event("PostToolUse", ROOT, edit);

    let said: Value = serde_json::from_str(&model_call(&env, ROOT, 0, &[])).unwrap();

    let text = said["injectSteps"][0]["ephemeralMessage"].as_str().unwrap();
    let queued = text.find("File length").expect("queued note");
    assert!(
        queued < text.find("init scripts").expect("lesson"),
        "{text}"
    );
}

#[test]
fn a_subagents_call_recalls_nothing_for_the_prompt() {
    let env = Env::new();
    lesson(&env);

    assert_eq!(model_call(&env, CHILD, 0, &[]), "{}");
}

#[test]
fn the_brain_and_handoff_switches_silence_the_prompt() {
    let env = Env::new();
    lesson(&env);
    another_session(&env);

    let brainless = model_call(&env, ROOT, 0, &[("AGENT_TEAM_SKIP_BRAIN", "1")]);
    let alone = model_call(&env, ROOT, 0, &[("AGENT_TEAM_SKIP_HANDOFF", "1")]);

    assert!(brainless.contains("login page") && !brainless.contains("init scripts"));
    assert!(alone.contains("init scripts") && !alone.contains("login page"));
}

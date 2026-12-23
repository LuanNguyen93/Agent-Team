//! Antigravity: whether a command passed or failed, which only its result text
//! says.

mod common;

use common::agy::{call, ROOT};
use common::Env;
use serde_json::json;
use std::fs;

const TIMES: &str = "Created At: 2026-12-23T10:00:00Z\nCompleted At: 2026-12-23T10:00:05Z\n";

fn ran(env: &Env, result: &str, error: &str) {
    let mut extra = call("run_command", json!({"CommandLine": "cargo test"}));
    extra["result"] = json!(result);
    extra["error"] = json!(error);
    env.tool_event("PostToolUse", ROOT, extra);
}

fn exited(env: &Env, code: i64) {
    ran(
        env,
        &format!("{TIMES}Command exited with code {code}.\nout\n"),
        "",
    );
}

fn asks_for_a_lesson(env: &Env) -> bool {
    env.told(ROOT).contains("passes after 3 failures in a row")
}

fn failing_three_times() -> Env {
    let env = Env::new();
    for _ in 0..3 {
        exited(&env, 1);
    }
    assert_eq!(env.told(ROOT), "");
    env
}

#[test]
fn a_non_zero_exit_is_a_failure_and_zero_is_a_pass() {
    let env = failing_three_times();

    exited(&env, 0);

    assert!(asks_for_a_lesson(&env));
}

#[test]
fn a_reported_error_is_a_failure() {
    let env = Env::new();
    for _ in 0..3 {
        ran(&env, "", "the command could not start");
    }

    exited(&env, 0);

    assert!(asks_for_a_lesson(&env));
}

#[test]
fn the_exit_line_printed_further_down_is_the_commands_own_output() {
    let env = failing_three_times();

    ran(
        &env,
        &format!("{TIMES}Command exited with code 0.\nlog:\nCommand exited with code 1.\n"),
        "",
    );

    assert!(asks_for_a_lesson(&env));
}

#[test]
fn a_background_start_or_a_cut_result_is_neither_passed_nor_failed() {
    let env = failing_three_times();

    ran(&env, &format!("{TIMES}Task Description: cargo test"), "");
    ran(
        &env,
        "The tool's output was truncated.\nrunning 3 tests\n",
        "",
    );
    ran(
        &env,
        &format!("{TIMES}The tool's output was truncated.\n"),
        "",
    );

    assert_eq!(env.told(ROOT), "");
    exited(&env, 0);
    assert!(asks_for_a_lesson(&env), "the streak is as it was");
}

#[test]
fn a_cut_result_that_states_its_exit_code_is_judged_by_it() {
    let env = failing_three_times();
    let cut = "Command exited with code 0.\nThe tool's output was truncated.\n";

    ran(&env, &format!("{TIMES}{cut}"), "");

    assert!(asks_for_a_lesson(&env));
}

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

fn missing_table(env: &Env, vars: &[(&str, &str)]) -> String {
    let mut extra = call("run_command", json!({"CommandLine": "psql -f a.sql"}));
    extra["result"] = json!(format!(
        "{TIMES}Command exited with code 3.\nrelation loyalty.tier does not exist"
    ));
    let p = env.payload(ROOT, extra).to_string();
    assert_eq!(env.agy("PostToolUse", &p, vars).stdout, "{}");
    env.told(ROOT)
}

#[test]
fn a_failure_recalls_the_lesson_at_the_next_model_call() {
    let env = Env::new();
    lesson(&env);

    assert!(missing_table(&env, &[]).contains("init scripts in order"));
}

#[test]
fn the_brain_switch_silences_a_failure() {
    let env = Env::new();
    lesson(&env);

    assert_eq!(missing_table(&env, &[("AGENT_TEAM_SKIP_BRAIN", "1")]), "");
}

/// The openings seen in real results of agy 1.6.1, which put the exit line at
/// different depths.
#[test]
fn the_exit_line_is_found_under_every_opening_seen() {
    const CUT: &str = "The tool's output was truncated due to being too long. You can find the \
        full output in a file at file:///C:/x.txt\n\nHere is a preview with the middle of the \
        output truncated:\n";
    for opening in ["", "Duration: 12s\n", CUT, &format!("{CUT}Duration: 12s\n")] {
        let env = Env::new();
        for _ in 0..3 {
            ran(
                &env,
                &format!("{opening}Command exited with code 1.\nout"),
                "",
            );
        }
        ran(
            &env,
            &format!("{opening}Command exited with code 0.\nout"),
            "",
        );
        assert!(asks_for_a_lesson(&env), "{opening:?}");
    }
}

#[test]
fn a_result_without_an_exit_line_moves_no_streak() {
    let env = failing_three_times();
    ran(
        &env,
        "Tool is running as a background task with task id: 7",
        "",
    );
    ran(&env, "", "");
    assert!(!asks_for_a_lesson(&env));
    exited(&env, 0);
    assert!(asks_for_a_lesson(&env));
}

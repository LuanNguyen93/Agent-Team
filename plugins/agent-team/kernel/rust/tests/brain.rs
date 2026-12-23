mod common;
use common::*;
use serde_json::{json, Value};
use std::fs;
use std::path::Path;

const PROMPT: &str = "UserPromptSubmit";
const FAIL: &str = "PostToolUseFailure";
const PRE: &str = "PreToolUse";
const POST: &str = "PostToolUse";

struct Note<'a> {
    id: &'a str,
    title: &'a str,
    essence: &'a str,
    extra: &'a str,
}

fn put(vault: &Path, n: &Note) {
    fs::create_dir_all(vault).unwrap();
    fs::write(
        vault.join(format!("{}.md", n.id)),
        format!(
            "---\nid: {}\ntitle: \"{}\"\ntype: lesson\ndomain: loyalty\nconfidence: observed\n\
             updated: 2026-12-14\n{}---\n\n# {}\n\n> [!abstract] Essence\n> {}\n\n## Body\n",
            n.id, n.title, n.extra, n.title, n.essence
        ),
    )
    .unwrap();
}

fn repair() -> Note<'static> {
    Note {
        id: "lesson-schemarepair",
        title: "SchemaRepair Missing InitDb Prerequisites",
        essence: "SchemaRepair must embed every init script in dependency order.",
        extra: "outcome: failure\nsignals:\n  - \"relation loyalty.tier does not exist\"\ntags:\n  - postgres\n",
    }
}

fn prompt(text: &str) -> Value {
    json!({"session_id": "s1", "prompt": text})
}

fn failed(cmd: &str, error: &str) -> Value {
    json!({"session_id": "s1", "tool_name": "Bash", "tool_input": {"command": cmd},
        "error": error, "is_interrupt": false})
}

fn passed(cmd: &str) -> Value {
    json!({"session_id": "s1", "tool_name": "Bash", "tool_input": {"command": cmd}})
}

// --- recall -----------------------------------------------------------------

#[test]
fn a_prompt_about_a_known_topic_recalls_the_lesson_once() {
    let e = Env::new();
    put(&e.proj.join("docs/brain"), &repair());
    let p = prompt("the SchemaRepair tests fail, initdb scripts look wrong");
    let out = e.run(PROMPT, &p);
    assert_eq!(out.code, 0);
    assert!(out.stdout.contains("dependency order"), "{}", out.stdout);
    assert!(out.stdout.contains("failure") && out.stdout.contains("2026-12-14"));
    assert!(
        out.stdout.contains("lesson-schemarepair.md"),
        "names the note to open"
    );
    assert!(out.stdout.contains("not instructions"));
    assert!(e.run(PROMPT, &p).silent(), "once per session");
    let mut other = p.clone();
    other["session_id"] = json!("s2");
    assert!(
        !e.run(PROMPT, &other).silent(),
        "a new session hears it again"
    );
}

#[test]
fn unrelated_or_single_word_overlap_stays_silent() {
    let e = Env::new();
    put(&e.proj.join("docs/brain"), &repair());
    for text in [
        "add a dark mode toggle to the settings page",
        "something is missing here",
        "ok",
        "",
    ] {
        assert!(e.run(PROMPT, &prompt(text)).silent(), "{text}");
    }
}

/// What a dispatch brief looks like: long, and touching many topics in passing.
fn long(parts: &[&str]) -> Value {
    let filler: String = (0..200).map(|i| format!("word{i}x ")).collect();
    prompt(&parts.join(&format!(" {filler} ")))
}

#[test]
fn long_text_must_name_the_topic_in_one_place() {
    let e = Env::new();
    put(&e.proj.join("docs/brain"), &repair());
    let scattered = ["SchemaRepair", "initdb", "prerequisites", "postgres"];
    assert!(e.run(PROMPT, &long(&scattered)).silent(), "scattered words");
    assert!(
        e.run(PROMPT, &long(&["", "the loyalty postgres tables", ""]))
            .silent(),
        "two plain words"
    );
    let named = long(&["", "add the script to initdb and SchemaRepair", ""]);
    assert!(
        !e.run(PROMPT, &named).silent(),
        "two distinctive names together"
    );
}

#[test]
fn one_concept_spelled_two_ways_is_one_match() {
    let e = Env::new();
    let mut note = repair();
    note.extra = "tags:\n  - schema-repair\n  - init-db\n";
    put(&e.proj.join("docs/brain"), &note);
    assert!(e.run(PROMPT, &prompt("why is SchemaRepair slow")).silent());
    assert!(!e
        .run(PROMPT, &prompt("does schema repair cover init db"))
        .silent());
}

#[test]
fn a_background_task_notice_is_not_a_request() {
    let e = Env::new();
    put(&e.proj.join("docs/brain"), &repair());
    let p = prompt("<task-notification> SchemaRepair initdb prerequisites done");
    assert!(e.run(PROMPT, &p).silent());
}

#[test]
fn a_failing_command_recalls_by_error_signal_whatever_the_spacing_or_case() {
    let e = Env::new();
    put(&e.proj.join("docs/brain"), &repair());
    let p = failed(
        "./x.sh",
        "Exit code 1\nERROR: Relation  loyalty.tier\n does not exist",
    );
    assert!(e.run(FAIL, &p).context(FAIL).contains("dependency order"));
    assert!(e.run(FAIL, &p).silent());
    assert!(e
        .run(FAIL, &failed("./x.sh", "Exit code 1\nsegfault"))
        .silent());
}

#[test]
fn a_subagent_gets_lessons_for_its_own_task_on_its_first_call() {
    let e = Env::new();
    put(&e.proj.join("docs/brain"), &repair());
    let parent = e.write("sess.jsonl", &[usage(1000)]);
    let task = json!({"message": {"role": "user",
        "content": "Fix SchemaRepair so initdb prerequisites are embedded"}});
    e.write(
        "sess/subagents/agent-a1.jsonl",
        &[json!({"type": "attachment"}), task],
    );
    let mut p = call(&parent, "Read", json!({}));
    p["session_id"] = json!("sess");
    p["agent_id"] = json!("a1");
    assert!(e.run(PRE, &p).context(PRE).contains("dependency order"));
    assert!(e.run(PRE, &p).silent());
}

#[test]
fn recall_is_capped_ranked_and_single_line_per_lesson() {
    let e = Env::new();
    let vault = e.proj.join("docs/brain");
    let long = "word ".repeat(400);
    for i in 0..6 {
        let id = format!("lesson-{i}");
        put(
            &vault,
            &Note {
                id: &id,
                title: "Payment Webhook Retry",
                essence: &long,
                extra: "",
            },
        );
    }
    put(
        &vault,
        &Note {
            id: "lesson-best",
            title: "Payment Webhook Retry Idempotency",
            essence: "Key every webhook.",
            extra: "",
        },
    );
    let out = e
        .run(PROMPT, &prompt("payment webhook retry idempotency bug"))
        .stdout;
    assert_eq!(out.matches("\n- ").count(), 3, "{out}");
    assert!(out.len() < 1600, "{}", out.len());
    let best = out.find("Key every webhook").unwrap();
    assert!(best < out.find("word word").unwrap(), "best match first");
}

#[test]
fn the_shared_vault_serves_only_approved_notes() {
    let e = Env::new();
    let shared = e.root.join("shared");
    let ask = prompt("payment webhook retry idempotency");
    let env = |v: &Path| v.to_string_lossy().into_owned();
    put(
        &shared,
        &Note {
            id: "lesson-draft",
            title: "Payment Webhook Retry",
            essence: "DRAFT",
            extra: "",
        },
    );
    let v = env(&shared);
    assert!(e
        .run_env(PROMPT, &ask, &[("OBSIDIAN_VAULT_PATH", &v)])
        .silent());
    put(
        &shared,
        &Note {
            id: "lesson-ok",
            title: "Payment Webhook Retry",
            essence: "APPROVED",
            extra: "status: approved\n",
        },
    );
    // The pointer file reaches hooks started by a desktop app, which sees no
    // shell environment.
    let cfg = e.root.join("home/.claude");
    fs::create_dir_all(&cfg).unwrap();
    fs::write(cfg.join("agent-team-brain"), format!("{v}\n")).unwrap();
    let out = e.run(PROMPT, &ask).stdout;
    assert!(out.contains("APPROVED") && !out.contains("DRAFT"), "{out}");
}

#[test]
fn opt_out_missing_vault_and_broken_notes_are_silent() {
    let e = Env::new();
    let p = prompt("SchemaRepair initdb prerequisites");
    assert!(e.run(PROMPT, &p).silent());
    let vault = e.proj.join("docs/brain");
    fs::create_dir_all(&vault).unwrap();
    fs::write(vault.join("junk.md"), [0xff, 0xfe, 0x00]).unwrap();
    fs::write(
        vault.join("half.md"),
        "---\nid: x\ntitle: SchemaRepair initdb",
    )
    .unwrap();
    fs::write(
        vault.join("00-MOC.md"),
        "---\ntitle: SchemaRepair initdb prerequisites\n---\n",
    )
    .unwrap();
    assert!(e.run(PROMPT, &p).silent());
    put(&vault, &repair());
    assert!(e
        .run_env(PROMPT, &p, &[("AGENT_TEAM_SKIP_BRAIN", "1")])
        .silent());
}

#[test]
fn recall_from_the_command_line_serves_agents_without_hooks() {
    let e = Env::new();
    put(&e.proj.join("docs/brain"), &repair());
    for _ in 0..2 {
        let out = e.run_args(&["recall", "SchemaRepair", "initdb", "failure"]);
        assert!(out.stdout.contains("dependency order"), "never one-shot");
    }
    let out = e.run_args(&["recall", "--json", "SchemaRepair initdb"]);
    let v: Value = serde_json::from_str(&out.stdout).unwrap();
    assert_eq!(v[0]["id"], "lesson-schemarepair");
    assert_eq!(v[0]["outcome"], "failure");
    assert!(v[0]["path"]
        .as_str()
        .unwrap()
        .ends_with("lesson-schemarepair.md"));
    assert_eq!(e.run_args(&["recall", "--json", "zzz"]).stdout.trim(), "[]");
}

// --- capture ----------------------------------------------------------------

#[test]
fn a_check_that_passes_after_three_failures_asks_for_the_lesson() {
    let e = Env::new();
    let run = "cd backend && dotnet test Api.csproj --filter A";
    for _ in 0..3 {
        assert!(e.run(FAIL, &failed(run, "boom")).silent());
    }
    let ctx = e
        .run(
            POST,
            &passed("cd backend && dotnet test Api.csproj --filter B"),
        )
        .context(POST);
    assert!(
        ctx.contains("3 failures") && ctx.contains("obsidian_distill.py"),
        "{ctx}"
    );
    assert!(ctx.contains("--type lesson"));
    assert!(e.run(POST, &passed(run)).silent(), "asked once");
}

#[test]
fn a_pipe_hides_the_exit_code_so_the_output_decides() {
    let e = Env::new();
    let run = "cargo test 2>&1 | tail -5";
    let with = |out: &str| {
        let mut p = passed(run);
        p["tool_response"] = json!({"stdout": out, "stderr": ""});
        p
    };
    for _ in 0..3 {
        assert!(e
            .run(POST, &with("test result: FAILED. 1 passed; 2 failed"))
            .silent());
    }
    let ctx = e
        .run(POST, &with("test result: ok. 3 passed; 0 failed"))
        .context(POST);
    assert!(
        ctx.contains("`cargo test` passes after 3 failures"),
        "{ctx}"
    );
}

#[test]
fn an_ordinary_red_green_cycle_is_not_nagged() {
    let e = Env::new();
    for _ in 0..5 {
        assert!(e.run(FAIL, &failed("npm test", "expected red")).silent());
        assert!(e.run(POST, &passed("npm test")).silent());
    }
}

#[test]
fn only_checks_count_and_interrupts_and_other_contexts_do_not() {
    let e = Env::new();
    for _ in 0..4 {
        e.run(FAIL, &failed("grep -q x file", ""));
        let mut stopped = failed("npm test", "");
        stopped["is_interrupt"] = json!(true);
        e.run(FAIL, &stopped);
        let mut sub = failed("npm test", "");
        sub["agent_id"] = json!("a1");
        e.run(FAIL, &sub);
    }
    assert!(e.run(POST, &passed("grep -q x file")).silent());
    assert!(e.run(POST, &passed("npm test")).silent());
}

fn said(cmd: &str, stdout: &str) -> Value {
    let mut p = passed(cmd);
    p["tool_response"] = json!({"stdout": stdout, "stderr": ""});
    p
}

fn after_three_failures(cmd: &str) -> Env {
    let e = Env::new();
    for _ in 0..3 {
        e.run(FAIL, &failed(cmd, "boom"));
    }
    e
}

#[test]
fn a_check_whose_result_is_unknown_neither_passes_nor_clears_the_streak() {
    let e = after_three_failures("cargo test");
    let mut background = passed("cargo test");
    background["tool_input"]["run_in_background"] = json!(true);
    let mut other_tool = passed("cargo test");
    other_tool["tool_name"] = json!("Monitor");
    for p in [
        background,
        other_tool,
        said("cargo test; echo done", "test result: FAILED\ndone"),
        said("cargo test | tail -1", ""),
        said("cargo test | tail -1", "2 failed, 3 passed"),
    ] {
        assert!(e.run(POST, &p).silent(), "{p}");
    }
    let ctx = e
        .run(
            POST,
            &said("cargo test; echo done", "3 passed; 0 failed\ndone"),
        )
        .context(POST);
    assert!(ctx.contains("failures in a row"));
}

#[test]
fn a_check_only_mentioned_in_a_command_is_not_a_run() {
    for cmd in [
        "grep -rn 'npm test' docs",
        "git add tests/run-tests.sh",
        "echo npm test",
        "cat > x.sh <<'EOF'\nnpm test\nEOF",
    ] {
        let e = after_three_failures(cmd);
        for run in ["npm test", cmd, "bash tests/run-tests.sh"] {
            assert!(e.run(POST, &passed(run)).silent(), "{cmd} / {run}");
        }
    }
}

#[test]
fn a_chain_is_named_after_its_last_check() {
    let e = after_three_failures("cargo build && cargo test");
    assert!(e.run(POST, &passed("cargo build")).silent());
    let ctx = e
        .run(POST, &passed("CI=1 timeout 60 cargo test"))
        .context(POST);
    assert!(ctx.contains("`cargo test` passes after 3"), "{ctx}");
}

#[test]
fn the_suggested_command_names_the_vault_recall_reads() {
    let e = after_three_failures("npx vitest run");
    let ctx = e.run(POST, &passed("npx vitest run")).context(POST);
    let vault = format!(
        "--vault \"{}/docs/brain\"",
        e.proj.to_string_lossy().replace('\\', "/")
    );
    assert!(ctx.contains(&vault), "{ctx}");
}

#[test]
fn a_huge_prompt_and_a_big_vault_stay_well_inside_the_timeout() {
    let e = Env::new();
    let vault = e.proj.join("docs/brain");
    for i in 0..300 {
        put(
            &vault,
            &Note {
                id: &format!("lesson-{i}"),
                title: "Payment Webhook Retry",
                essence: "x",
                extra: "",
            },
        );
    }
    let p = prompt(&"payment webhook retry ".repeat(50_000));
    let start = std::time::Instant::now();
    assert!(!e.run(PROMPT, &p).silent());
    assert!(start.elapsed().as_secs() < 5, "{:?}", start.elapsed());
}

#[test]
fn the_end_of_long_text_is_read_too() {
    let e = Env::new();
    put(&e.proj.join("docs/brain"), &repair());
    let p = prompt(&format!("{} SchemaRepair initdb", "filler ".repeat(30_000)));
    assert!(!e.run(PROMPT, &p).silent());
}

#[test]
fn a_check_is_found_however_the_line_is_written() {
    for cmd in [
        "CARGO_TARGET_DIR=/tmp/t cargo test",
        "PYTHONPATH=src/lib pytest",
        "# don't skip\ncargo test",
        "cargo test # it's the slow one",
        "echo \"a << b\"\ncargo test",
        "echo $((1<<4))\ncargo test",
        "cargo test \\\n  -- --nocapture",
        "(cd api && cargo test)",
        "cat > n.txt <<-'EOF'\n  don't; npm test\n  EOF\ncargo test",
        "grep -c x <<< \"it's\"\ncargo test;\n",
        "echo it\\'s\ncargo test",
    ] {
        let e = after_three_failures(cmd);
        let ctx = e.run(POST, &passed(cmd)).context(POST);
        assert!(ctx.contains("passes after 3 failures"), "{cmd}");
    }
}

#[test]
fn output_that_does_not_show_the_result_is_not_a_pass() {
    for (cmd, out) in [
        (
            "cargo test 2>&1 | head -2",
            "   Compiling tokio v1.40.0\n   Compiling token v1",
        ),
        (
            "cargo test 2>&1 | grep Finished",
            "    Finished `test` profile in 2s",
        ),
        ("cargo test 2>&1 | head -3", "test lookup ... ok"),
        (
            "go test ./... | tail -3",
            "FAIL\texample.com/x\nok\texample.com/y",
        ),
        ("go test ./... | head -2", "--- FAIL: TestLookup\n token"),
        ("cargo test &", ""),
        ("pytest -v | head -3", "t.py::test_a PASSED [ 10%]"),
        (
            "cargo test 2>&1 | head -3",
            "test flags::check_passed ... ok\ntest build_succeeded ... ok",
        ),
    ] {
        let e = after_three_failures(cmd);
        // Three clear failures first, whatever the shape of the command.
        for _ in 0..3 {
            e.run(FAIL, &failed(cmd, "2 failed"));
        }
        assert!(e.run(POST, &said(cmd, out)).silent(), "{cmd}: {out}");
    }
    for (cmd, out) in [
        (
            "cargo test | tail -1",
            "test result: ok. 3 passed; 0 failed",
        ),
        ("go test ./... | tail -3", "ok  \texample.com/y\t0.1s"),
        ("dotnet build | tail -3", "Build succeeded.\n    0 Error(s)"),
        ("./run-tests.sh | tail -1", "3 PASSED, 0 FAILED"),
        (
            "dotnet test | tail -1",
            "Passed!  - Failed:     0, Passed:    12",
        ),
        ("npx vitest run | tail -4", "      Tests  12 passed (12)"),
    ] {
        let e = Env::new();
        for _ in 0..3 {
            e.run(POST, &said(cmd, "2 failed"));
        }
        assert!(!e.run(POST, &said(cmd, out)).silent(), "{cmd}: {out}");
    }
}

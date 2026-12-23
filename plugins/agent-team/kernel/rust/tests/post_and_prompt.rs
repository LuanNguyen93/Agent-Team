mod common;
use common::*;
use serde_json::{json, Value};
use std::fs;
use std::path::Path;

const POST: &str = "PostToolUse";
const PROMPT: &str = "UserPromptSubmit";

fn on(t: &Path) -> Value {
    json!({"transcript_path": t})
}

// --- context budget ---------------------------------------------------------

#[test]
fn budget_is_quiet_when_small_and_names_the_size_when_large() {
    let e = Env::new();
    let small = e.write("small.jsonl", &[usage(40_000)]);
    let big = e.write("big.jsonl", &[usage(405_000)]);
    assert!(e.run(PROMPT, &on(&small)).silent());
    let skip = [("AGENT_TEAM_SKIP_CONTEXT_GUARD", "1")];
    assert!(e.run_env(PROMPT, &on(&big), &skip).silent());
    // UserPromptSubmit delivers plain stdout, not the envelope.
    let out = e.run(PROMPT, &on(&big));
    assert_eq!(out.code, 0);
    assert!(out.stdout.contains("405k") && !out.stdout.starts_with('{'));
}

#[test]
fn budget_fires_once_per_band_and_again_in_the_next() {
    let e = Env::new();
    let t = e.write("t.jsonl", &[usage(210_000)]);
    assert!(e.run(POST, &on(&t)).context(POST).contains("210k"));
    assert!(e.run(POST, &on(&t)).silent());
    e.append(&t, &[usage(265_000)]);
    assert!(e.run(POST, &on(&t)).context(POST).contains("265k"));
}

#[test]
fn budget_without_a_git_dir_speaks_per_prompt_but_not_per_tool_call() {
    let e = Env::new();
    let nogit = e.root.join("nogit");
    fs::create_dir_all(&nogit).unwrap();
    let p = on(&e.write("t.jsonl", &[usage(400_000)])).to_string();
    assert!(e.run_raw(PROMPT, &p, &[], &nogit).stdout.contains("400k"));
    assert!(e.run_raw(POST, &p, &[], &nogit).silent());
}

#[test]
fn budget_skips_subagents() {
    let e = Env::new();
    let t = e.write("t.jsonl", &[usage(400_000)]);
    let mut p = on(&t);
    p["agent_id"] = json!("sub-1");
    assert!(e.run(POST, &p).silent());
}

#[test]
fn size_is_the_last_usage_record_past_noise_and_long_lines() {
    let e = Env::new();
    // The newest usage record sits behind one line larger than any read
    // window, trailing noise, and a half-written record.
    let huge = json!({"type": "user", "blob": "x".repeat(3_000_000)});
    let t = e.write(
        "t.jsonl",
        &[
            usage(500_000),
            usage(160_000),
            huge,
            json!({"type": "mode"}),
        ],
    );
    let body = fs::read_to_string(&t).unwrap();
    fs::write(&t, format!("{body}garbage\n{{\"message\":{{\"usa")).unwrap();
    assert!(e.run(POST, &on(&t)).context(POST).contains("160k"));

    let empty = e.write("empty.jsonl", &[]);
    assert!(e.run(POST, &on(&empty)).silent());
    assert!(e.run(POST, &on(&e.root.join("nope.jsonl"))).silent());
}

#[test]
fn size_adds_cache_reads_writes_and_input() {
    let e = Env::new();
    let t = e.write(
        "t.jsonl",
        &[
            json!({"message": {"usage": {"input_tokens": 3_000, "output_tokens": 90_000,
            "cache_creation_input_tokens": 8_000, "cache_read_input_tokens": 190_000}}}),
        ],
    );
    assert!(e.run(POST, &on(&t)).context(POST).contains("201k"));
}

// --- file length ------------------------------------------------------------

fn wrote(e: &Env, tool: &str, name: &str, lines: usize) -> Value {
    let f = e.proj.join(name);
    fs::write(&f, "line\n".repeat(lines)).unwrap();
    json!({"session_id": "s1", "tool_name": tool, "tool_input": {"file_path": f}})
}

#[test]
fn file_length_speaks_past_the_limit_once_per_file() {
    let e = Env::new();
    assert!(e.run(POST, &wrote(&e, "Write", "a.ts", 50)).silent());
    assert!(e.run(POST, &wrote(&e, "Edit", "b.ts", 800)).silent());
    let p = wrote(&e, "Edit", "c.ts", 801);
    let ctx = e.run(POST, &p).context(POST);
    assert!(ctx.contains("c.ts") && ctx.contains("801"));
    assert!(e.run(POST, &p).silent());
    e.run(POST, &wrote(&e, "Write", "d.ts", 900)).context(POST);
    let p = wrote(&e, "Write", "e.ts", 120);
    e.run_env(POST, &p, &[("AGENT_TEAM_MAX_FILE_LINES", "100")])
        .context(POST);
}

#[test]
fn file_length_reaches_subagents_and_survives_the_context_opt_out() {
    let e = Env::new();
    let mut p = wrote(&e, "Write", "a.ts", 900);
    p["agent_id"] = json!("sub-1");
    let skip = [("AGENT_TEAM_SKIP_CONTEXT_GUARD", "1")];
    e.run_env(POST, &p, &skip).context(POST);
}

#[test]
fn file_length_ignores_generated_files_other_tools_and_opt_out() {
    let e = Env::new();
    for name in [
        "package-lock.json",
        "Cargo.lock",
        "x.min.js",
        "y.snap",
        "z.svg",
        "go.sum",
    ] {
        assert!(
            e.run(POST, &wrote(&e, "Write", name, 3000)).silent(),
            "{name}"
        );
    }
    assert!(e.run(POST, &wrote(&e, "Read", "f.ts", 2000)).silent());
    let skip = [("AGENT_TEAM_SKIP_FILE_LENGTH_GUARD", "1")];
    assert!(e
        .run_env(POST, &wrote(&e, "Write", "g.ts", 2000), &skip)
        .silent());
    let gone = json!({"tool_name": "Write", "tool_input": {"file_path": e.proj.join("nope")}});
    assert!(e.run(POST, &gone).silent());
}

#[test]
fn both_post_tool_notes_arrive_in_one_envelope() {
    let e = Env::new();
    let t = e.write("t.jsonl", &[usage(210_000)]);
    let mut p = wrote(&e, "Write", "a.ts", 900);
    p["transcript_path"] = json!(t);
    let ctx = e.run(POST, &p).context(POST);
    assert!(ctx.contains("210k") && ctx.contains("a.ts"));
}

#[test]
fn build_info_identifies_the_source() {
    let e = Env::new();
    let out = e.run_raw("--build-info", "", &[], &e.proj);
    assert_eq!(out.code, 0);
    assert!(out.stdout.starts_with("agent-team-hook "));
    assert!(out.stdout.contains("srcHash: "));
}

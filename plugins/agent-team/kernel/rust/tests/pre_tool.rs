mod common;
use common::*;
use serde_json::{json, Value};
use std::fs;
use std::path::Path;

const PRE: &str = "PreToolUse";

fn edit(t: &Path) -> Value {
    call(t, "Edit", json!({"file_path": "x.txt"}))
}

fn bash(cmd: &str) -> Value {
    json!({"tool_name": "Bash", "tool_input": {"command": cmd}})
}

fn announced(tier: &str, tools: &[(&str, usize)]) -> Vec<Value> {
    let mut v = vec![text(&format!(
        "Routing this as `{tier}` - more than one file."
    ))];
    for (name, n) in tools {
        v.extend(std::iter::repeat_with(|| tool(name)).take(*n));
    }
    v
}

// --- commit attribution -----------------------------------------------------

#[test]
fn blocks_tool_attribution_in_commit_tag_and_pr_messages() {
    let e = Env::new();
    for cmd in [
        "git commit -m \"feat: x\n\nCo-Authored-By: Claude Opus 5 <noreply@anthropic.com>\"",
        "git commit -m \"fix: y\n\nco-authored-by: someone <bot@noreply@anthropic.com>\"",
        "gh pr create --body \"what changed\n\nGenerated with Claude Code\"",
        "git tag -a v1.0.0 -m \"release \u{1F916}\"",
    ] {
        let out = e.run(PRE, &bash(cmd));
        assert_eq!(out.code, 2, "should block: {cmd}");
        assert!(out.stderr.contains("Blocked"), "{}", out.stderr);
    }
}

#[test]
fn lets_ordinary_commands_and_human_coauthors_through() {
    let e = Env::new();
    for cmd in [
        "git commit -m \"feat: x\n\nwhy this changed, not how\"",
        "git commit -m \"feat: x\n\nCo-Authored-By: Jo Doe <jo@example.com>\"",
        "git log --format=%B | grep -c Co-Authored-By",
        "npm test",
    ] {
        assert!(e.run(PRE, &bash(cmd)).silent(), "should pass: {cmd}");
    }
    let mut other = bash("git commit -m \"Co-Authored-By: Claude\"");
    other["tool_name"] = json!("Edit");
    assert_eq!(e.run(PRE, &other).code, 0);
}

#[test]
fn attribution_opt_out_is_separate_from_the_context_opt_out() {
    let e = Env::new();
    let p = bash("git commit -m \"x\n\nCo-Authored-By: Claude <noreply@anthropic.com>\"");
    assert!(e
        .run_env(PRE, &p, &[("AGENT_TEAM_ALLOW_ATTRIBUTION", "1")])
        .silent());
    let out = e.run_env(PRE, &p, &[("AGENT_TEAM_SKIP_CONTEXT_GUARD", "1")]);
    assert_eq!(out.code, 2);
}

// --- heavy load -------------------------------------------------------------

#[test]
fn heavy_load_blocks_once_per_tool_and_target_in_a_large_context() {
    let e = Env::new();
    let small = e.write("small.jsonl", &[usage(40_000)]);
    let big = e.write("big.jsonl", &[usage(400_000)]);
    let skill = |t: &Path, s: &str| call(t, "Skill", json!({"skill": s}));
    let fetch = |t: &Path, u: &str| call(t, "WebFetch", json!({"url": u}));

    assert!(e.run(PRE, &skill(&small, "claude-api")).silent());
    let first = e.run(PRE, &skill(&big, "claude-api"));
    assert_eq!(first.code, 2);
    assert!(first.stderr.contains("subagent") && first.stderr.contains("claude-api"));
    assert!(e.run(PRE, &skill(&big, "claude-api")).silent());
    assert_eq!(e.run(PRE, &skill(&big, "other")).code, 2);

    let url = "https://example.com/b";
    let out = e.run(PRE, &fetch(&big, url));
    assert_eq!(out.code, 2);
    assert!(out.stderr.contains(url));
    assert!(e.run(PRE, &fetch(&big, url)).silent());
    // A skill named like a warned URL must not spend the URL's allowance.
    assert_eq!(e.run(PRE, &skill(&big, url)).code, 2);
    assert!(e
        .run(PRE, &call(&big, "Bash", json!({"command": "ls"})))
        .silent());
    let skip = [("AGENT_TEAM_SKIP_CONTEXT_GUARD", "1")];
    assert!(e.run_env(PRE, &skill(&big, "third"), &skip).silent());
}

#[test]
fn guards_work_and_stay_one_shot_outside_a_git_repository() {
    let e = Env::new();
    let big = e.write("big.jsonl", &[usage(400_000)]);
    let (a, b) = (e.root.join("nogit-a"), e.root.join("nogit-b"));
    fs::create_dir_all(&a).unwrap();
    fs::create_dir_all(&b).unwrap();
    let p = call(&big, "Skill", json!({"skill": "s"})).to_string();
    assert_eq!(e.run_raw(PRE, &p, &[], &a).code, 2);
    assert!(e.run_raw(PRE, &p, &[], &a).silent());
    assert_eq!(e.run_raw(PRE, &p, &[], &b).code, 2, "state is per project");
    assert!(!a.join(".git").exists() && fs::read_dir(&a).unwrap().next().is_none());
}

#[test]
fn a_guard_that_can_record_nothing_never_blocks() {
    let e = Env::new();
    let big = e.write("big.jsonl", &[usage(400_000)]);
    let nogit = e.root.join("nogit");
    fs::create_dir_all(&nogit).unwrap();
    // A file where the state directory should go.
    fs::write(e.root.join("home"), "").unwrap();
    let p = call(&big, "Skill", json!({"skill": "s"})).to_string();
    assert!(e.run_raw(PRE, &p, &[], &nogit).silent());
}

// --- delegation nudge -------------------------------------------------------

#[test]
fn delegation_nudge_fires_on_the_fifth_edit_once_and_rearms_after_a_spawn() {
    let e = Env::new();
    let t = e.write("t.jsonl", &[]);
    for spawn in ["Task", "Agent"] {
        for i in 1..=4 {
            assert!(e.run(PRE, &edit(&t)).silent(), "edit {i}");
        }
        let ctx = e.run(PRE, &edit(&t)).context(PRE);
        assert!(ctx.contains("without spawning a") && ctx.contains("5th") && ctx.contains("$272"));
        assert!(e.run(PRE, &edit(&t)).silent(), "fires once");
        assert!(e.run(PRE, &call(&t, spawn, json!({}))).silent());
    }
}

#[test]
fn delegation_counter_is_per_transcript_and_ignores_subagents_and_other_tools() {
    let e = Env::new();
    let (a, b) = (e.write("a.jsonl", &[]), e.write("b.jsonl", &[]));
    for _ in 0..4 {
        assert!(e.run(PRE, &edit(&a)).silent());
        assert!(e.run(PRE, &edit(&b)).silent());
    }
    assert!(e
        .run(PRE, &call(&a, "Bash", json!({"command": "ls"})))
        .silent());
    let mut sub = edit(&a);
    sub["agent_id"] = json!("sub-1");
    for _ in 0..6 {
        assert!(e.run(PRE, &sub).silent());
    }
    e.run(PRE, &edit(&a)).context(PRE);
    e.run(PRE, &edit(&b)).context(PRE);
}

#[test]
fn a_missing_transcript_path_still_counts_under_the_unknown_key() {
    let e = Env::new();
    let p = json!({"tool_name": "Edit", "tool_input": {"file_path": "x"}});
    for _ in 0..4 {
        assert!(e.run(PRE, &p).silent());
    }
    e.run(PRE, &p).context(PRE);
}

// --- tier guard -------------------------------------------------------------

#[test]
fn tier_guard_blocks_undelegated_work_once_and_names_the_tier() {
    let e = Env::new();
    for (tier, tools) in [
        ("FEATURE", vec![("Edit", 5)]),
        ("PROJECT", vec![("Write", 3), ("NotebookEdit", 2)]),
        ("FEATURE", vec![("Bash", 16)]),
    ] {
        let t = e.write(
            &format!("{tier}{}.jsonl", tools[0].0),
            &announced(tier, &tools),
        );
        let p = call(&t, "Grep", json!({}));
        let out = e.run(PRE, &p);
        assert_eq!(out.code, 2, "{tier} {tools:?}");
        assert!(out.stderr.contains(tier));
        assert!(e.run(PRE, &p).silent(), "one-shot");
    }
}

#[test]
fn tier_guard_passes_below_thresholds_after_a_spawn_and_for_other_tiers() {
    let e = Env::new();
    for (i, (tier, tools)) in [
        ("FEATURE", vec![("Edit", 5), ("Task", 1)]),
        ("FEATURE", vec![("Edit", 5), ("Agent", 1)]),
        ("QUICK", vec![("Edit", 5)]),
        ("FEATURE", vec![("Edit", 4), ("Bash", 14)]),
        ("NOTATIER", vec![("Edit", 9)]),
    ]
    .iter()
    .enumerate()
    {
        let t = e.write(&format!("p{i}.jsonl"), &announced(tier, tools));
        assert!(e.run(PRE, &call(&t, "Read", json!({}))).silent(), "{i}");
    }
}

#[test]
fn tier_guard_ignores_subagents_uncovered_tools_and_opt_out() {
    let e = Env::new();
    let t = e.write("t.jsonl", &announced("FEATURE", &[("Edit", 5)]));
    let mut sub = edit(&t);
    sub["agent_id"] = json!("sub-1");
    assert!(e.run(PRE, &sub).silent());
    assert!(e
        .run(PRE, &call(&t, "WebFetch", json!({"url": "u"})))
        .silent());
    let skip = [("AGENT_TEAM_SKIP_CONTEXT_GUARD", "1")];
    assert!(e.run_env(PRE, &edit(&t), &skip).silent());
}

#[test]
fn tier_guard_reads_only_what_the_assistant_said_at_top_level() {
    let e = Env::new();
    // Loading the workflow-router skill puts this very example line into a
    // user-role record. It is documentation, not an announcement.
    let mut skill = text("> `FEATURE` \u{2014} adds a new user-visible screen");
    skill["message"]["role"] = json!("user");
    let mut agent = text("`FEATURE` - from a subagent");
    agent["attributionAgent"] = json!("some-subagent");
    for (name, first) in [("skill", skill), ("agent", agent)] {
        let mut lines = vec![first];
        lines.extend(std::iter::repeat_with(|| tool("Edit")).take(6));
        let t = e.write(&format!("{name}.jsonl"), &lines);
        assert!(e.run(PRE, &call(&t, "Read", json!({}))).silent(), "{name}");
    }
}

#[test]
fn tier_scan_resumes_where_it_stopped_and_survives_partial_lines_and_rewrites() {
    let e = Env::new();
    let t = e.write("t.jsonl", &announced("FEATURE", &[("Edit", 3)]));
    let p = call(&t, "Read", json!({}));
    assert!(e.run(PRE, &p).silent());

    // A record caught mid-write must be counted once it completes, not lost.
    let line = tool("Edit").to_string();
    let (head, tail) = line.split_at(20);
    let body = fs::read_to_string(&t).unwrap();
    fs::write(&t, format!("{body}{head}")).unwrap();
    assert!(e.run(PRE, &p).silent());
    fs::write(&t, format!("{body}{head}{tail}\n")).unwrap();
    assert!(e.run(PRE, &p).silent(), "4 edits");
    e.append(&t, &[tool("Edit")]);
    assert_eq!(e.run(PRE, &p).code, 2, "5 edits across three runs");

    // A transcript that shrank was replaced: old counts must not carry over.
    let u = e.write(
        "u.jsonl",
        &announced("FEATURE", &[("Edit", 4), ("Bash", 9)]),
    );
    let q = call(&u, "Read", json!({}));
    assert!(e.run(PRE, &q).silent());
    e.write("u.jsonl", &announced("FEATURE", &[("Edit", 2)]));
    assert!(e.run(PRE, &q).silent());
}

// --- subagent guard ---------------------------------------------------------

/// A subagent whose first request carried `base` tokens and latest `now`.
fn subagent(e: &Env, id: &str, base: u64, now: u64) -> Value {
    let parent = e.write("sess.jsonl", &[usage(900_000)]);
    e.write(
        &format!("sess/subagents/agent-{id}.jsonl"),
        &[usage(base), usage(now)],
    );
    let mut p = call(&parent, "Bash", json!({"command": "ls"}));
    p["session_id"] = json!("sess");
    p["agent_id"] = json!(id);
    p
}

#[test]
fn subagent_guard_measures_growth_not_the_startup_baseline() {
    let e = Env::new();
    // 66k is what a subagent measured on the CMS project starts with. The old
    // 100k-total rule stopped it after 34k of actual work.
    assert!(e.run(PRE, &subagent(&e, "a", 66_000, 110_000)).silent());
    let ctx = e.run(PRE, &subagent(&e, "b", 66_000, 130_000)).context(PRE);
    assert!(ctx.contains("Finish the red-green cycle"));
    assert!(ctx.contains("130k") && ctx.contains("64k"), "{ctx}");
    assert!(e.state("subagent-guard-stamp-b").exists());
}

#[test]
fn subagent_guard_has_a_total_ceiling_and_fires_once_per_agent() {
    let e = Env::new();
    let p = subagent(&e, "a", 120_000, 155_000);
    e.run(PRE, &p).context(PRE);
    assert!(e.run(PRE, &p).silent());
    e.run(PRE, &subagent(&e, "b", 120_000, 155_000))
        .context(PRE);
}

#[test]
fn subagent_guard_limits_are_configurable_and_opt_out_works() {
    let e = Env::new();
    let p = subagent(&e, "a", 10_000, 25_000);
    assert!(e.run(PRE, &p).silent());
    assert!(e
        .run_env(
            PRE,
            &subagent(&e, "z", 10_000, 500_000),
            &[("AGENT_TEAM_SKIP_CONTEXT_GUARD", "1")]
        )
        .silent());
    e.run_env(PRE, &p, &[("AGENT_TEAM_SUBAGENT_GROWTH", "10000")])
        .context(PRE);
    let q = subagent(&e, "b", 10_000, 25_000);
    e.run_env(PRE, &q, &[("AGENT_TEAM_SUBAGENT_LIMIT", "20000")])
        .context(PRE);
}

#[test]
fn subagent_guard_skips_uncovered_tools_and_unknown_agents() {
    let e = Env::new();
    let mut p = subagent(&e, "a", 10_000, 500_000);
    p["tool_name"] = json!("WebSearch");
    assert!(e.run(PRE, &p).silent());
    // No transcript of its own: the parent's size says nothing about it.
    let mut q = subagent(&e, "a", 10_000, 500_000);
    q["agent_id"] = json!("nobody");
    assert!(e.run(PRE, &q).silent());
}

// --- one process, several guards -------------------------------------------

#[test]
fn a_block_wins_and_does_not_burn_the_nudge_it_suppressed() {
    let e = Env::new();
    let t = e.write("t.jsonl", &announced("FEATURE", &[("Edit", 5)]));
    e.write("q.jsonl", &[]);
    fs::create_dir_all(e.state("")).unwrap();
    fs::write(e.state("delegation-nudge-count-t.jsonl"), "4").unwrap();
    let out = e.run(PRE, &edit(&t));
    assert_eq!(out.code, 2);
    assert!(out.stdout.is_empty());
    e.run(PRE, &edit(&t)).context(PRE);
}

// --- fail open --------------------------------------------------------------

#[test]
fn unreadable_input_fails_open() {
    let e = Env::new();
    for raw in ["not json", "", "[]", "{}", "{\"tool_name\": 7}"] {
        assert!(e.run_raw(PRE, raw, &[], &e.proj).silent(), "{raw}");
    }
    assert!(e.run_raw("NoSuchEvent", "{}", &[], &e.proj).silent());
}

#[test]
fn state_goes_to_the_real_git_dir_of_a_worktree() {
    let e = Env::new();
    let (wt, gitdir) = (e.root.join("wt/sub"), e.root.join("main.git/worktrees/wt"));
    fs::create_dir_all(&wt).unwrap();
    fs::create_dir_all(&gitdir).unwrap();
    fs::write(e.root.join("wt/.git"), "gitdir: ../main.git/worktrees/wt\n").unwrap();
    let t = e.write("t.jsonl", &[]);
    assert!(e.run_raw(PRE, &edit(&t).to_string(), &[], &wt).silent());
    assert!(gitdir
        .join("agent-team/delegation-nudge-count-t.jsonl")
        .exists());
}

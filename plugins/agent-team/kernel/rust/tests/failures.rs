mod common;
use common::*;
use serde_json::{json, Value};
use std::fs;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

const FAIL: &str = "PostToolUseFailure";

/// Stands in for the live vocabulary, so a reworded remedy breaks no test.
/// Tabs are written as `~` to stay readable.
const ROWS: &str = "\
# comment
id~real~tool~exit~error_match~command_match~remedy~owner
heredoc-truncated~yes~Bash~*~unexpected EOF while looking for matching~<<~Use the Write tool.~t
edit-stale~yes~Edit,Write~*~has not been read yet|modified since read~*~Read it, then edit.~t
check-red~expected~Bash,PowerShell~*~*~@check~The check found something.~t
probe-exit~no~Bash~*~*~@probe~Not found is an answer.~t
unknown~yes~*~*~*~*~Read the error.~t
";

/// A project plus a plugin root that holds `rows` as its vocabulary.
fn project(rows: &str) -> (Env, PathBuf) {
    let env = Env::new();
    let plugin = env.root.join("plug");
    let dir = plugin.join("skills/tool-discipline/references");
    fs::create_dir_all(&dir).unwrap();
    fs::write(dir.join("failure-classes.tsv"), rows.replace('~', "\t")).unwrap();
    (env, plugin)
}

fn failed(tool: &str, command: &str, error: &str) -> Value {
    json!({"session_id": "s1", "tool_name": tool, "tool_input": {"command": command},
        "error": error, "is_interrupt": false})
}

fn shell(command: &str, exit: u32) -> Value {
    failed("Bash", command, &format!("Exit code {exit}\n"))
}

fn run(env: &Env, plugin: &Path, payload: &Value, vars: &[(&str, &str)]) -> Out {
    let root = plugin.to_string_lossy().into_owned();
    let mut all = vec![("CLAUDE_PLUGIN_ROOT", root.as_str())];
    all.extend_from_slice(vars);
    env.run_env(FAIL, payload, &all)
}

/// The classes that have counted a failure in this project.
fn counted(env: &Env) -> String {
    let Ok(dir) = fs::read_dir(env.state("")) else {
        return String::new();
    };
    let ids: Vec<String> = dir
        .flatten()
        .filter_map(|f| {
            let name = f.file_name().to_string_lossy().into_owned();
            name.strip_prefix("fail-").map(str::to_string)
        })
        .collect();
    ids.join(",")
}

/// One failure in a fresh project: the class that counted it, and what the
/// agent is told (empty when nothing).
fn judged(payload: Value) -> (String, String) {
    let (env, plugin) = project(ROWS);
    let out = run(&env, &plugin, &payload, &[]);
    let note = if out.silent() {
        String::new()
    } else {
        out.context(FAIL)
    };
    (counted(&env), note)
}

fn told(payload: Value) -> String {
    judged(payload).1
}

/// The class that counted a shell failure which nothing was said about.
fn silently(command: &str, exit: u32, output: &str) -> String {
    let error = format!("Exit code {exit}\n{output}");
    let (class, note) = judged(failed("Bash", command, &error));
    assert_eq!(note, "", "{command} {output}");
    class
}

#[test]
fn a_cut_heredoc_is_named_with_its_remedy() {
    let note = told(failed(
        "Bash",
        "cat > f <<'EOF'\nbody",
        "Exit code 2\nbash: unexpected EOF while looking for matching `''",
    ));
    assert!(note.contains("heredoc-truncated"), "{note}");
    assert!(note.contains("Use the Write tool."), "{note}");
}

#[test]
fn a_tool_other_than_a_shell_is_classified() {
    let note = told(json!({"session_id": "s1", "tool_name": "Edit",
        "tool_input": {"file_path": "a.rs"},
        "error": "File has not been read yet. Read it first."}));
    assert!(note.contains("edit-stale"), "{note}");
}

#[test]
fn only_a_row_whose_real_is_yes_speaks() {
    let rows = "\
quiet~no~*~*~quiet-error~*~Never said.~t
red~expected~*~*~red-error~*~Never said either.~t
loud~yes~*~*~loud-error~*~Say this.~t
";
    let (env, plugin) = project(rows);
    for id in ["quiet", "red"] {
        let out = run(&env, &plugin, &broke(id), &[]);
        assert!(out.silent(), "{id}: {}", out.stdout);
        assert!(env.state(&format!("fail-{id}")).exists(), "{id}");
    }
    let note = run(&env, &plugin, &broke("loud"), &[]).context(FAIL);
    assert_eq!(note, "Failed call, class `loud`.\nSay this.");
}

#[test]
fn a_probe_exit_says_nothing_and_is_counted() {
    for (command, exit) in [
        ("grep x f", 1),
        ("cd sub && /usr/bin/grep x f 2>/dev/null", 1),
        ("[ -f x ]", 1),
    ] {
        assert_eq!(silently(command, exit, ""), "probe-exit", "{command}");
    }
}

#[test]
fn a_probe_is_never_told_that_it_did_not_fail() {
    let (env, plugin) = project(&real_vocabulary());
    let out = run(&env, &plugin, &shell("grep x f", 1), &[]);
    for wording in ["not evidence", "Real failure: no"] {
        assert!(!out.stdout.contains(wording), "{}", out.stdout);
    }
}

#[test]
fn a_real_error_of_a_look_is_not_a_probe() {
    for (command, exit) in [
        ("grep x f", 2),
        ("diff a b", 2),
        ("ls x", 127),
        ("grep x f; rm y", 1),
    ] {
        assert_eq!(silently(command, exit, ""), "unknown", "{command} {exit}");
    }
}

#[test]
fn a_line_that_runs_a_check_is_never_a_probe() {
    for command in [
        "npm test | grep FAIL",
        "cargo test",
        "cargo test 2>&1 | grep FAILED",
        "docker run --rm img sh -c 'cargo test' | grep FAILED",
        "docker compose exec app npm test | grep FAIL",
    ] {
        assert_eq!(silently(command, 1, ""), "check-red", "{command}");
    }
}

#[test]
fn a_search_for_a_check_name_is_still_a_probe() {
    let class = silently("grep 'cargo test' README.md", 1, "");
    assert_eq!(class, "probe-exit");
}

#[test]
fn a_line_of_looks_that_ends_by_design_is_a_probe() {
    for (command, exit, output) in [
        ("grep -rn foo src", 1, ""),
        (
            "ls maybe-dir",
            2,
            "ls: cannot access 'maybe-dir': No such file or directory",
        ),
        (
            "ls maybe-dir",
            1,
            "ls: maybe-dir: No such file or directory",
        ),
        (
            "cd sub; /usr/bin/ls maybe",
            2,
            "/usr/bin/ls: cannot access 'maybe': No such file or directory",
        ),
        ("cd src && grep -c x f.ts", 1, "0"),
        ("command -v jq", 1, ""),
        ("which jq", 1, ""),
        ("LC_ALL=C grep x f", 1, ""),
        ("grep -E '(a|b) > <<c' f", 1, ""),
        ("grep x f 2>&1 | grep y >/dev/null", 1, ""),
        ("echo start; grep x f | head -3; test -d y", 1, "start"),
        ("diff a b # compare", 1, "1c1"),
        ("[ -f x ]", 1, ""),
        ("which nope", 1, ""),
        ("cmp a b", 1, "a b differ: byte 3, line 1"),
        ("diff a b", 1, "3c3\n< old: 1\n---\n> new: 2"),
        (
            "diff -r a b",
            1,
            "diff -r a/f b/f\n1c1\n< x\n---\n> y\nBinary files a/g and b/g differ",
        ),
    ] {
        assert_eq!(silently(command, exit, output), "probe-exit", "{command}");
    }
}

#[test]
fn one_command_that_is_not_a_look_means_it_is_not_a_probe() {
    for command in [
        "git push origin x && ls dist",
        "cat missing.txt",
        "cat f | grep x",
        "python3 gen.py | grep done",
        "command git push",
        "set -e; ./build_image.sh; ls out",
        "docker ps | grep pytest",
        "sudo grep x f",
        "for f in *; do grep x f; done",
        "echo \"$(git push)\"; grep x f",
        "echo `git push`; grep x f",
        "(git push); grep x f",
        "grep x f && echo found",
        "cd src && grep -c x f.ts | head -3",
    ] {
        assert_eq!(silently(command, 1, ""), "unknown", "{command}");
    }
}

#[test]
fn a_line_that_writes_a_file_is_not_a_probe() {
    for command in [
        "cat > /nope/f <<'EOF'\nbody\nEOF",
        "grep x <<EOF\nbody\nEOF",
        "grep x f > out.txt",
        "grep x f >> out.txt",
        "ls d 2> err.log",
        "echo hi >out; grep x f",
    ] {
        assert_eq!(silently(command, 1, ""), "unknown", "{command}");
    }
}

#[test]
fn an_error_in_the_output_means_it_is_not_a_probe() {
    for (command, exit, output) in [
        (
            "cd /nope && grep x f",
            1,
            "bash: line 1: cd: /nope: No such file or directory",
        ),
        ("cd /nope 2>/dev/null && grep x f", 1, ""),
        (
            "head missing && ls dist",
            1,
            "head: cannot open 'missing' for reading: No such file or directory",
        ),
        (
            "wc -l nope; grep x f",
            1,
            "wc: nope: No such file or directory",
        ),
        (
            "ls /root",
            2,
            "ls: cannot open directory '/root': Permission denied",
        ),
        ("grep x f", 1, "Traceback (most recent call last):"),
        ("grep x f", 1, "bash: foo: command not found"),
        ("grep x f", 1, "bash: syntax error near unexpected token"),
        (
            "sort d; grep x f",
            1,
            "sort: read failed: d: Is a directory",
        ),
    ] {
        assert_eq!(
            silently(command, exit, output),
            "unknown",
            "{command} {output}"
        );
    }
}

#[test]
fn a_complaint_the_row_does_not_know_means_it_is_not_a_probe() {
    let gone = "ls: cannot access 'a': No such file or directory";
    let shut = format!("{gone}\nls: cannot open directory 'b': Permission denied");
    let barred = format!("{gone}\nls: cannot open directory 'b': Operation not permitted");
    let called_noise: Vec<_> = [
        (
            "ls --bogus-option /tmp",
            2,
            "ls: unrecognized option '--bogus-option'\nTry 'ls --help' for more information.",
        ),
        (
            "ls -z .",
            1,
            "ls: illegal option -- z\nusage: ls [-@ABC] [file ...]",
        ),
        ("ls ~/Desktop", 1, "ls: Desktop: Operation not permitted"),
        (
            "ls /mnt/x",
            2,
            "ls: cannot access '/mnt/x': Input/output error",
        ),
        (
            "ls /mnt/y",
            2,
            "ls: cannot access '/mnt/y': Transport endpoint is not connected",
        ),
        (
            "head -n abc log | grep x",
            1,
            "head: invalid number of lines: 'abc'",
        ),
        (
            "sort -k0 log | grep x",
            1,
            "sort: -: invalid field specification '0'",
        ),
        ("cut -f0 log | grep x", 1, "cut: fields are numbered from 1"),
        ("ls a b", 2, shut.as_str()),
        ("ls a b", 2, barred.as_str()),
        ("ls a; grep x f", 1, gone),
        ("ls a 2>/dev/null", 2, ""),
        ("ls a", 1, ""),
        (
            "grep x f",
            1,
            "C:\\Git\\usr\\bin\\grep.exe: f: Input/output error",
        ),
        ("grep x f", 1, "/usr/bin/grep: f: Input/output error"),
        ("[ -f x ]", 1, "-bash: x: Input/output error"),
        ("[ -f x ]", 1, "/bin/sh: 1: x: Input/output error"),
        ("[ x -eq 1 ]", 1, "[: x: integer expression expected"),
    ]
    .into_iter()
    .filter(|&(command, exit, output)| silently(command, exit, output) != "unknown")
    .collect();
    assert_eq!(called_noise, []);
}

#[test]
fn a_zsh_diagnostic_means_it_is_not_a_probe() {
    for (command, output) in [
        (
            "grep -rn TODO . --include=*.tsx",
            "(eval):1: no matches found: --include=*.tsx",
        ),
        (
            "cd /nonexistent && grep -rn foo .",
            "(eval):cd:1: no such file or directory: /nonexistent",
        ),
        (
            "grep foo < missing.txt",
            "(eval):1: no such file or directory: missing.txt",
        ),
        ("grep foo logs/*.log", "zsh:1: no matches found: logs/*.log"),
    ] {
        assert_eq!(silently(command, 1, output), "unknown", "{command}");
    }
}

#[test]
fn a_companion_that_can_write_a_file_means_it_is_not_a_probe() {
    for command in ["sort -o out f; grep y out", "uniq in out; test -f nothing"] {
        assert_eq!(silently(command, 1, ""), "unknown", "{command}");
    }
}

#[test]
fn a_powershell_failure_is_never_a_probe() {
    let counted_as = |tool| {
        let (env, plugin) = project(&real_vocabulary());
        let payload = failed(tool, "grep x f", "Exit code 1\n");
        let out = run(&env, &plugin, &payload, &[]);
        assert!(out.silent(), "{}", out.stdout);
        counted(&env)
    };
    assert_eq!(counted_as("PowerShell"), "unknown");
    assert_eq!(counted_as("Bash"), "probe-exit");
}

#[test]
fn an_unknown_failure_says_nothing() {
    assert_eq!(told(shell("./x.sh", 3)), "");
}

#[test]
fn an_interrupted_call_says_nothing() {
    let mut payload = shell("grep x f", 1);
    payload["is_interrupt"] = json!(true);
    assert_eq!(told(payload), "");
}

#[test]
fn a_class_is_said_once_per_context() {
    let (env, plugin) = project(&many());
    let payload = broke("alpha");
    assert!(!run(&env, &plugin, &payload, &[]).silent());
    assert!(run(&env, &plugin, &payload, &[]).silent());
    let mut sub = payload.clone();
    sub["agent_id"] = json!("a1");
    assert!(!run(&env, &plugin, &sub, &[]).silent(), "a subagent");
    let mut other = payload;
    other["session_id"] = json!("s2");
    assert!(!run(&env, &plugin, &other, &[]).silent(), "another session");
}

#[test]
fn the_first_matching_row_wins_and_a_malformed_row_is_skipped() {
    let rows = "\
id~real~tool~exit~error_match~command_match~remedy~owner
short~yes~Bash~*~boom
bad-exit~yes~Bash~soon~boom~*~Never.~t
bad-real~maybe~Bash~*~boom~*~Never.~t
first~yes~Bash~7~nothing|boom~*~Take the first.~t
second~yes~*~*~boom~*~Take the second.~t
";
    let (env, plugin) = project(rows);
    let out = run(
        &env,
        &plugin,
        &failed("Bash", "x", "Exit code 7\nboom"),
        &[],
    );
    let note = out.context(FAIL);
    assert!(note.contains("first") && !note.contains("second"), "{note}");
}

#[test]
fn a_missing_vocabulary_is_silent() {
    let env = Env::new();
    let gone = env.root.join("nowhere");
    assert!(run(&env, &gone, &shell("grep x f", 1), &[]).silent());
    assert!(
        env.run(FAIL, &shell("grep x f", 1)).silent(),
        "no plugin root"
    );
}

#[test]
fn skipping_the_brain_keeps_the_classifier_and_its_own_switch_stops_it() {
    let (env, plugin) = project(&many());
    let payload = broke("alpha");
    let off = [("AGENT_TEAM_SKIP_FAILURE_CLASSES", "1")];
    assert!(run(&env, &plugin, &payload, &off).silent());
    let brainless = [("AGENT_TEAM_SKIP_BRAIN", "1")];
    let out = run(&env, &plugin, &payload, &brainless);
    assert!(out.context(FAIL).contains("alpha"));
}

#[test]
fn lessons_are_still_recalled_for_bash_only() {
    let (env, plugin) = project(ROWS);
    let vault = env.proj.join("docs/brain");
    fs::create_dir_all(&vault).unwrap();
    fs::write(
        vault.join("lesson-tier.md"),
        "---\nid: lesson-tier\ntitle: \"Tier table\"\ntype: lesson\nconfidence: observed\n\
         signals:\n  - \"relation loyalty.tier does not exist\"\n---\n\n\
         > [!abstract] Essence\n> Run the scripts in order.\n",
    )
    .unwrap();
    let error = "Exit code 1\nrelation loyalty.tier does not exist";
    let other = failed("PowerShell", "./x.ps1", error);
    assert!(run(&env, &plugin, &other, &[]).silent());
    let out = run(&env, &plugin, &failed("Bash", "./x.sh", error), &[]);
    assert!(out.context(FAIL).contains("Run the scripts in order."));
}

fn real_vocabulary() -> String {
    let path = concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../../skills/tool-discipline/references/failure-classes.tsv"
    );
    fs::read_to_string(path).unwrap()
}

#[test]
fn only_a_test_runner_out_of_memory_is_told_to_cap_its_workers() {
    let (env, plugin) = project(&real_vocabulary());
    let oom = "Exit code 134\nFATAL ERROR: JavaScript heap out of memory";
    for command in ["npx tsc --noEmit", "docker build ."] {
        let out = run(&env, &plugin, &failed("Bash", command, oom), &[]);
        assert!(!out.stdout.contains("runner-unbounded"), "{command}");
    }
    let out = run(&env, &plugin, &failed("Bash", "npx jest", oom), &[]);
    assert!(out.context(FAIL).contains("runner-unbounded"));
}

#[test]
fn every_row_of_the_real_vocabulary_loads() {
    let text = real_vocabulary();
    let written = text
        .lines()
        .filter(|l| !l.starts_with('#') && !l.starts_with("id\t") && !l.trim().is_empty())
        .count();
    assert!(written > 0);
    assert_eq!(
        agent_team_hook::guards::failures::rows(&text).len(),
        written
    );
}

// --- recurrences --------------------------------------------------------------

/// Four real classes, told apart by their error, above the usual rows.
fn many() -> String {
    let real: String = ["alpha", "beta", "gamma", "delta"]
        .iter()
        .map(|id| format!("{id}~yes~*~*~{id}-error~*~Mend {id}.~t\n"))
        .collect();
    real + ROWS
}

fn fail_times(env: &Env, plugin: &Path, payload: &Value, times: usize) {
    for _ in 0..times {
        run(env, plugin, payload, &[]);
    }
}

fn broke(id: &str) -> Value {
    failed("Bash", "x", &format!("Exit code 1\n{id}-error"))
}

fn started(env: &Env, plugin: &Path, vars: &[(&str, &str)]) -> String {
    let root = plugin.to_string_lossy().into_owned();
    let mut all = vec![("CLAUDE_PLUGIN_ROOT", root.as_str())];
    all.extend_from_slice(vars);
    let out = env.run_env("SessionStart", &json!({"session_id": "s9"}), &all);
    assert_eq!(out.code, 0, "{}", out.stderr);
    out.stdout
}

fn first_call(env: &Env, plugin: &Path, agent: &str) -> Out {
    let root = plugin.to_string_lossy().into_owned();
    let mut call = bash("echo hi");
    call["session_id"] = json!("s9");
    call["agent_id"] = json!(agent);
    env.run_env("PreToolUse", &call, &[("CLAUDE_PLUGIN_ROOT", &root)])
}

#[test]
fn a_class_that_failed_three_times_is_brought_back_at_session_start() {
    let (env, plugin) = project(&many());
    fail_times(&env, &plugin, &broke("alpha"), 2);
    assert!(!started(&env, &plugin, &[]).contains("Seen"), "twice");
    fail_times(&env, &plugin, &broke("alpha"), 1);
    let told = started(&env, &plugin, &[]);
    assert!(
        told.contains("Seen 3 times in this project: alpha — Mend alpha."),
        "{told}"
    );
}

#[test]
fn only_the_three_most_frequent_real_classes_are_listed() {
    let (env, plugin) = project(&many());
    for (times, id) in [(3, "alpha"), (4, "beta"), (6, "gamma"), (5, "delta")] {
        fail_times(&env, &plugin, &broke(id), times);
    }
    let told = started(&env, &plugin, &[]);
    let listed: Vec<&str> = told.lines().filter(|l| l.starts_with("Seen")).collect();
    assert_eq!(listed.len(), 3, "{told}");
    for (line, id) in listed.iter().zip(["gamma", "delta", "beta"]) {
        assert!(line.contains(id), "{told}");
    }
}

#[test]
fn answers_red_checks_and_unknowns_are_counted_but_never_listed() {
    let (env, plugin) = project(ROWS);
    for payload in [
        shell("grep x f", 1),
        shell("cargo test", 1),
        shell("./x.sh", 3),
    ] {
        fail_times(&env, &plugin, &payload, 3);
    }
    for id in ["probe-exit", "check-red", "unknown"] {
        let lines = fs::read_to_string(env.state(&format!("fail-{id}"))).unwrap();
        assert_eq!(lines.lines().count(), 3, "{id}");
    }
    assert!(!started(&env, &plugin, &[]).contains("Seen"));
}

#[test]
fn an_interrupted_call_is_not_counted() {
    let (env, plugin) = project(&many());
    let mut payload = broke("alpha");
    payload["is_interrupt"] = json!(true);
    fail_times(&env, &plugin, &payload, 3);
    assert!(!env.state("fail-alpha").exists());
}

#[test]
fn linked_worktrees_share_one_count() {
    let (env, plugin) = project(&many());
    let tree = env.root.join("wt");
    let admin = env.proj.join(".git").join("worktrees").join("wt");
    fs::create_dir_all(&tree).unwrap();
    fs::create_dir_all(&admin).unwrap();
    fs::write(tree.join(".git"), format!("gitdir: {}\n", admin.display())).unwrap();
    fs::write(admin.join("commondir"), "../..\n").unwrap();
    let root = plugin.to_string_lossy().into_owned();
    let payload = broke("alpha").to_string();
    env.run_raw(FAIL, &payload, &[("CLAUDE_PLUGIN_ROOT", &root)], &tree);
    fail_times(&env, &plugin, &broke("alpha"), 2);
    assert!(started(&env, &plugin, &[]).contains("Seen 3 times"));
}

#[test]
fn a_subagent_hears_the_recurrences_on_its_first_call_only() {
    let (env, plugin) = project(&many());
    fail_times(&env, &plugin, &broke("alpha"), 3);
    let note = first_call(&env, &plugin, "a1").context("PreToolUse");
    assert!(note.contains("Seen 3 times"), "{note}");
    assert!(!first_call(&env, &plugin, "a1").stdout.contains("Seen"));
    assert!(first_call(&env, &plugin, "a2").stdout.contains("Seen"));
}

#[test]
fn the_switch_and_a_missing_vocabulary_silence_the_recurrences() {
    let (env, plugin) = project(&many());
    let off = [("AGENT_TEAM_SKIP_FAILURE_CLASSES", "1")];
    for _ in 0..3 {
        run(&env, &plugin, &broke("alpha"), &off);
    }
    assert!(!env.state("fail-alpha").exists(), "nothing counted");
    fail_times(&env, &plugin, &broke("alpha"), 3);
    assert!(!started(&env, &plugin, &off).contains("Seen"));
    let gone = env.root.join("nowhere");
    assert!(!started(&env, &gone, &[]).contains("Seen"));
}

/// Writes a tally of failures that happened `days_ago`, as the hook would.
fn seed(env: &Env, id: &str, days_ago: &[u64]) {
    let now = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_secs();
    let body: String = days_ago
        .iter()
        .map(|d| format!("{:010}\n", now - d * 86_400))
        .collect();
    let path = env.state(&format!("fail-{id}"));
    fs::create_dir_all(path.parent().unwrap()).unwrap();
    fs::write(path, body).unwrap();
}

#[test]
fn only_failures_of_the_last_fourteen_days_recur() {
    let (env, plugin) = project(&many());
    seed(&env, "alpha", &[15, 20, 400]);
    seed(&env, "beta", &[0, 1, 13]);
    seed(&env, "gamma", &[0, 1, 15, 16, 17]);
    seed(&env, "delta", &[30, 30, 30, 0, 0, 0, 0]);
    let told = started(&env, &plugin, &[]);
    assert!(!told.contains("alpha"), "all old: {told}");
    assert!(!told.contains("gamma"), "two recent: {told}");
    assert!(
        told.contains("Seen 3 times in this project: beta"),
        "{told}"
    );
    assert!(
        told.contains("Seen 4 times in this project: delta"),
        "{told}"
    );
}

#[test]
fn a_long_tally_is_cut_to_its_newest_lines() {
    let (env, plugin) = project(&many());
    seed(&env, "alpha", &[30; 500]);
    fail_times(&env, &plugin, &broke("alpha"), 3);
    let body = fs::read_to_string(env.state("fail-alpha")).unwrap();
    assert_eq!(body.lines().count(), 203, "200 kept, then 3 more");
    assert!(started(&env, &plugin, &[]).contains("Seen 3 times"));
}

#[test]
fn only_timestamps_are_written_down() {
    let (env, plugin) = project(&many());
    let payload = failed(
        "Bash",
        "x --token hunter2",
        "Exit code 1\nalpha-error hunter2",
    );
    fail_times(&env, &plugin, &payload, 2);
    let dir = env.proj.join(".git").join("agent-team");
    for file in fs::read_dir(dir).unwrap().flatten() {
        let name = file.file_name().to_string_lossy().into_owned();
        let body = fs::read_to_string(file.path()).unwrap();
        assert!(
            !name.contains("hunter2") && !body.contains("hunter2"),
            "{name}"
        );
        if name == "fail-alpha" {
            assert_eq!(body.len(), 22);
            assert!(body.lines().all(|l| l.bytes().all(|b| b.is_ascii_digit())));
        }
    }
    assert!(env.state("fail-alpha").exists());
}

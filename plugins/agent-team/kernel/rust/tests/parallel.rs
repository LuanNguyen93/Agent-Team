//! Parallel sessions on one repository: who else edited a file, and how far
//! behind the checkout is.

mod common;

use agent_team_hook::guards::stale::answer_within;
use common::Env;
use serde_json::{json, Value};
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, SystemTime};

const PRE: &str = "PreToolUse";

/// `proj` as a repository on `branch`.
fn repo(branch: &str) -> Env {
    let env = Env::new();
    fs::write(
        env.proj.join(".git/HEAD"),
        format!("ref: refs/heads/{branch}\n"),
    )
    .unwrap();
    env
}

fn edit(session: &str, file: &Path) -> Value {
    json!({"session_id": session, "transcript_path": format!("{session}.jsonl"),
        "tool_name": "Edit", "tool_input": {"file_path": file}})
}

fn said(env: &Env, session: &str, file: &Path) -> String {
    env.run(PRE, &edit(session, file)).context(PRE)
}

fn touched(env: &Env, session: &str) -> PathBuf {
    env.state("handoff").join(format!("{session}.touched"))
}

fn age(path: &Path, hours: u64) {
    let then = SystemTime::now() - Duration::from_secs(hours * 3600);
    let file = fs::File::options().write(true).open(path).unwrap();
    file.set_modified(then).unwrap();
}

#[test]
fn an_edit_of_a_file_another_session_edited_is_noted_once_and_not_blocked() {
    let env = repo("feat/a");
    let file = env.proj.join("src").join("app.rs");
    assert!(env.run(PRE, &edit("one", &file)).silent());

    let note = said(&env, "two", &file);

    let path = Path::new("src").join("app.rs").display().to_string();
    let path = path.replace('\\', "/");
    for part in [
        path.as_str(),
        "branch feat/a",
        "0 min ago",
        "merge the integration branch early",
    ] {
        assert!(note.contains(part), "{part}: {note}");
    }
    assert!(env.run(PRE, &edit("two", &file)).silent());
    // Its own edits are no news, and the other side now hears of them.
    assert!(said(&env, "one", &file).contains(&path));
    assert!(env
        .run(PRE, &edit("two", &env.proj.join("other.rs")))
        .silent());
}

#[test]
fn the_same_file_in_another_worktree_matches() {
    let env = repo("main");
    let tree = env.root.join("wt");
    let admin = env.proj.join(".git").join("worktrees").join("wt");
    fs::create_dir_all(&tree).unwrap();
    fs::create_dir_all(&admin).unwrap();
    fs::write(tree.join(".git"), format!("gitdir: {}\n", admin.display())).unwrap();
    fs::write(admin.join("HEAD"), "ref: refs/heads/feat/tree\n").unwrap();
    fs::write(admin.join("commondir"), "../..\n").unwrap();
    env.run(PRE, &edit("one", &tree.join("a").join("b.rs")));

    let note = said(&env, "two", &env.proj.join("a").join("b.rs"));

    assert!(
        note.contains("a/b.rs") && note.contains("feat/tree"),
        "{note}"
    );
}

#[test]
fn a_subagent_counts_as_its_session() {
    let env = repo("main");
    let file = env.proj.join("a.rs");
    let mut inside = edit("one", &file);
    inside["agent_id"] = json!("sub1");
    env.run(PRE, &inside);

    assert!(env.run(PRE, &edit("one", &file)).silent());
    assert!(said(&env, "two", &file).contains("a.rs"));
}

#[test]
fn a_notebook_and_a_path_relative_to_the_working_directory_count() {
    let env = repo("main");
    let mut notebook = edit("one", Path::new(""));
    notebook["tool_name"] = json!("NotebookEdit");
    notebook["tool_input"] = json!({"notebook_path": "n.ipynb"});
    notebook["cwd"] = json!(env.proj);
    env.run(PRE, &notebook);

    assert!(said(&env, "two", &env.proj.join("n.ipynb")).contains("n.ipynb"));
}

#[test]
fn matching_ignores_case_on_windows_only() {
    let env = repo("main");
    env.run(PRE, &edit("one", &env.proj.join("Readme.md")));

    let out = env.run(PRE, &edit("two", &env.proj.join("README.md")));

    assert_eq!(!out.silent(), cfg!(windows), "{}", out.stdout);
}

#[test]
fn paths_outside_the_repository_are_not_recorded() {
    let env = repo("main");
    fs::create_dir_all(env.root.join("another").join(".git")).unwrap();
    for file in [
        env.root.join("loose.txt"),
        env.root.join("another").join("x.rs"),
        env.proj.join(".git").join("config"),
    ] {
        env.run(PRE, &edit("one", &file));
        assert!(env.run(PRE, &edit("two", &file)).silent());
    }
    assert!(!touched(&env, "one").exists());
}

#[test]
fn an_edit_older_than_a_day_is_not_mentioned() {
    let env = repo("main");
    let file = env.proj.join("a.rs");
    env.run(PRE, &edit("one", &file));
    let old = fs::read_to_string(touched(&env, "one")).unwrap();
    let (at, rest) = old.split_once('\t').unwrap();
    let at = at.parse::<u64>().unwrap() - 25 * 3600;
    fs::write(touched(&env, "one"), format!("{at}\t{rest}")).unwrap();

    assert!(env.run(PRE, &edit("two", &file)).silent());
}

/// Parallel subagents write to their parent's list at the same time.
#[test]
fn simultaneous_edits_of_one_session_are_all_kept() {
    let env = repo("main");
    std::thread::scope(|scope| {
        for n in 0..24 {
            let env = &env;
            scope.spawn(move || env.run(PRE, &edit("one", &env.proj.join(format!("f{n}")))));
        }
    });
    for n in 0..24 {
        let note = said(&env, "two", &env.proj.join(format!("f{n}")));
        assert!(note.contains(&format!("edited f{n} ")), "f{n}: {note}");
    }
}

#[test]
fn a_long_list_is_cut_to_its_200_latest_paths() {
    let env = repo("main");
    env.run(PRE, &edit("one", &env.proj.join("f0")));
    let line = fs::read_to_string(touched(&env, "one")).unwrap();
    let long: String = (0..3000)
        .map(|n| line.replace("f0", &format!("f{n}")))
        .collect();
    fs::write(touched(&env, "one"), long).unwrap();

    env.run(PRE, &edit("one", &env.proj.join("last")));

    let kept = fs::read_to_string(touched(&env, "one")).unwrap();
    assert_eq!(kept.lines().count(), 200);
    assert!(kept.contains("\tlast\n") && kept.contains("\tf2999\n"));
    assert!(!kept.contains("\tf2800\n"), "{kept}");
}

#[test]
fn records_older_than_thirty_days_are_deleted() {
    let env = repo("main");
    env.run(PRE, &edit("old", &env.proj.join("a")));
    age(&touched(&env, "old"), 31 * 24);

    env.run(PRE, &edit("new", &env.proj.join("b")));

    assert!(!touched(&env, "old").exists() && touched(&env, "new").exists());
}

#[test]
fn the_handoff_reader_ignores_the_list() {
    let env = repo("main");
    env.run(PRE, &edit("one", &env.proj.join("a")));

    let out = env.run_args(&["handoff"]);

    assert!(out.stdout.contains("No session recorded"), "{}", out.stdout);
}

#[test]
fn the_skip_flag_stops_recording_and_notes() {
    let env = repo("main");
    let file = env.proj.join("a.rs");
    let skip = [("AGENT_TEAM_SKIP_PARALLEL", "1")];
    env.run_env(PRE, &edit("one", &file), &skip);
    assert!(!touched(&env, "one").exists());

    env.run(PRE, &edit("one", &file));
    assert!(env.run_env(PRE, &edit("two", &file), &skip).silent());
}

fn git(dir: &Path, args: &[&str], stdin: &str) {
    let mut child = Command::new("git")
        .args(args)
        .current_dir(dir)
        .stdin(Stdio::piped())
        .spawn()
        .unwrap();
    let mut input = child.stdin.take().unwrap();
    input.write_all(stdin.as_bytes()).unwrap();
    drop(input);
    assert!(child.wait().unwrap().success(), "git {args:?}");
}

/// `proj` on `main`, with `refs/remotes/origin/<branch>` `ahead` commits on.
fn behind(branch: &str, ahead: usize) -> Env {
    let env = Env::new();
    git(&env.proj, &["init", "-q", "-b", "main"], "");
    let commit =
        |name: &str| format!("commit {name}\ncommitter t <t@t> 1700000000 +0000\ndata 0\n");
    let remote = format!("refs/remotes/origin/{branch}");
    let mut stream = commit("refs/heads/main\nmark :1");
    for n in 0..ahead {
        stream.push_str(&commit(&remote));
        if n == 0 {
            stream.push_str("from :1\n");
        }
    }
    git(&env.proj, &["fast-import", "--quiet"], &stream);
    env
}

fn started(env: &Env, vars: &[(&str, &str)]) -> String {
    let mut all = vec![("CLAUDE_PLUGIN_ROOT", "/plug")];
    all.extend_from_slice(vars);
    let out = env.run_env("SessionStart", &json!({"session_id": "me"}), &all);
    assert_eq!(out.code, 0, "stderr: {}", out.stderr);
    out.stdout
}

#[test]
fn a_checkout_50_commits_behind_is_told_at_session_start() {
    let note = started(&behind("develop", 50), &[]);

    for part in [
        "50 commits behind origin/develop",
        "bash \"/plug/scripts/worktree.sh\" new <branch>",
        "merge origin/develop before testing",
    ] {
        assert!(note.contains(part), "{part}: {note}");
    }
    assert!(note.lines().count() <= 2, "{note}");
    assert_eq!(started(&behind("develop", 49), &[]), "");
}

#[test]
fn skipping_handoffs_keeps_the_note_and_skipping_parallel_drops_it() {
    let env = behind("develop", 50);

    let skip_handoff = [("AGENT_TEAM_SKIP_HANDOFF", "1")];
    assert!(started(&env, &skip_handoff).contains("commits behind"));
    assert_eq!(started(&env, &[("AGENT_TEAM_SKIP_PARALLEL", "1")]), "");
}

#[test]
fn the_note_follows_what_other_sessions_did() {
    let env = behind("develop", 50);
    env.run(
        "Stop",
        &json!({"session_id": "other", "last_assistant_message": "done it"}),
    );

    let note = started(&env, &[]);

    let (records, stale) = (note.find("done it"), note.find("commits behind"));
    assert!(records.is_some() && records < stale, "{note}");
}

#[test]
fn more_than_8_linked_worktrees_are_pointed_out() {
    let env = repo("main");
    let admins = env.proj.join(".git").join("worktrees");
    for n in 0..8 {
        fs::create_dir_all(admins.join(format!("w{n}"))).unwrap();
    }
    assert_eq!(started(&env, &[]), "");
    fs::create_dir_all(admins.join("w8")).unwrap();

    let note = started(&env, &[]);

    for part in [
        "9 linked worktrees",
        "bash \"/plug/scripts/worktree.sh\" list",
    ] {
        assert!(note.contains(part), "{part}: {note}");
    }
    assert_eq!(note.lines().count(), 1, "{note}");
    assert_eq!(started(&env, &[("AGENT_TEAM_SKIP_PARALLEL", "1")]), "");
}

fn configure(dir: &Path, branch: &str) {
    let config = json!({"integrationBranch": branch}).to_string();
    fs::write(dir.join(".agent-team.json"), config).unwrap();
}

/// Another remote-tracking ref, at the commit `like` is at.
fn also(env: &Env, name: &str, like: &str) {
    let name = format!("refs/remotes/origin/{name}");
    let like = format!("refs/remotes/origin/{like}");
    git(&env.proj, &["update-ref", &name, &like], "");
}

fn names(env: &Env, branch: &str) {
    let note = started(env, &[]);
    let part = format!("behind origin/{branch}.");
    assert!(note.contains(&part), "{part}: {note}");
}

#[test]
fn the_configured_branch_comes_first_with_or_without_the_remote_name() {
    let env = behind("uat", 50);
    also(&env, "develop", "uat");
    for written in ["uat", "origin/uat"] {
        configure(&env.proj, written);
        names(&env, "uat");
    }
}

#[test]
fn without_a_configured_branch_develop_then_the_remote_head_then_main() {
    let env = behind("main", 50);
    names(&env, "main");

    also(&env, "trunk", "main");
    let head = "refs/remotes/origin/HEAD";
    git(
        &env.proj,
        &["symbolic-ref", head, "refs/remotes/origin/trunk"],
        "",
    );
    names(&env, "trunk");

    also(&env, "develop", "main");
    names(&env, "develop");
}

#[test]
fn a_packed_ref_is_found() {
    let env = behind("develop", 50);
    git(&env.proj, &["pack-refs", "--all"], "");
    let loose = env.proj.join(".git/refs/remotes/origin/develop");
    assert!(!loose.exists());

    names(&env, "develop");
}

#[test]
fn a_worktree_without_the_setting_reads_the_main_checkouts() {
    let env = behind("uat", 50);
    also(&env, "develop", "uat");
    configure(&env.proj, "uat");
    let tree = env.root.join("wt");
    let path = tree.to_str().unwrap();
    git(&env.proj, &["worktree", "add", "-q", "--detach", path], "");
    let start = || {
        env.run_raw("SessionStart", "{}", &[], &tree)
            .stdout
            .to_string()
    };

    assert!(start().contains("behind origin/uat."), "{}", start());
    configure(&tree, "develop");
    assert!(start().contains("behind origin/develop."), "{}", start());
}

#[test]
fn a_missing_or_odd_configured_branch_says_nothing() {
    let env = behind("develop", 50);
    let origin = env.proj.join(".git/refs/remotes/origin");
    let tip = fs::read_to_string(origin.join("develop")).unwrap();
    // Git would not make these; the name must be refused all the same.
    fs::write(origin.join("-x"), &tip).unwrap();
    fs::write(origin.join("a b"), &tip).unwrap();
    for written in ["nope", "-x", "origin/-x", "a b", "../origin/develop", ""] {
        configure(&env.proj, written);
        assert_eq!(started(&env, &[]), "", "{written:?}");
    }
}

/// The kernel waiting for a payload stands in for a git that does not answer.
#[test]
fn a_program_that_does_not_answer_in_time_is_killed() {
    let kernel = env!("CARGO_BIN_EXE_agent-team-hook");
    let mut silent = Command::new(kernel);
    silent.arg("SessionStart").stdin(Stdio::piped());
    let asked = std::time::Instant::now();

    let answer = answer_within(&mut silent, Duration::from_millis(200));

    assert_eq!(answer, None);
    assert!(asked.elapsed() < Duration::from_secs(20));
    let mut prompt = Command::new(kernel);
    prompt.arg("--build-info").stdin(Stdio::null());
    let answer = answer_within(&mut prompt, Duration::from_secs(20)).unwrap();
    assert!(answer.contains("srcHash"), "{answer}");
}

/// Whoever wrote the repository chose this file, links included.
#[cfg(unix)]
#[test]
fn a_configuration_that_is_not_an_ordinary_file_is_not_read() {
    let env = behind("uat", 50);
    std::os::unix::fs::symlink("/dev/zero", env.proj.join(".agent-team.json")).unwrap();
    let asked = std::time::Instant::now();
    started(&env, &[]);
    assert!(asked.elapsed() < Duration::from_secs(1));
}

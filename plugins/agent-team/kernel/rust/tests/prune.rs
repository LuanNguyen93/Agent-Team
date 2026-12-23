//! `git worktree prune` must not drop a worktree that the other side of the
//! machine (Windows, WSL) registered: here its path only looks missing.

mod common;

use agent_team_hook::guards::prune::judge;
use common::Env;
use std::fs;
use std::path::PathBuf;

/// As the other side wrote it.
const FOREIGN: &str = "D:/other/wt/.git";

fn register(env: &Env, name: &str, gitdir: &str) -> PathBuf {
    let admin = env.proj.join(".git").join("worktrees").join(name);
    fs::create_dir_all(&admin).unwrap();
    fs::write(admin.join("gitdir"), format!("{gitdir}\n")).unwrap();
    admin
}

/// The verdict when the foreign path leads to a file that does exist here.
fn verdict(env: &Env, command: &str, cwd: &std::path::Path) -> Option<String> {
    let there = env.root.join("there");
    fs::write(&there, "").unwrap();
    judge(command, cwd, &|w| (w == FOREIGN).then(|| there.clone()))
}

#[test]
fn a_prune_that_would_drop_the_other_sides_worktree_is_refused() {
    let env = Env::new();
    register(&env, "wt", FOREIGN);
    let proj = env.proj.display().to_string();
    for command in [
        "git worktree prune".to_string(),
        "git worktree prune -v --expire=now".to_string(),
        "git status && git --no-pager worktree prune 2>&1 | tail -3".to_string(),
        "ls\nLANG=C /usr/bin/git -c core.quotePath=false worktree prune".to_string(),
        "(git.exe worktree prune)".to_string(),
        // A subshell's `cd` ends with it.
        "(cd / && ls); git worktree prune".to_string(),
        "x=$(cd / && pwd); git worktree prune".to_string(),
        "LOG=$(mktemp); git worktree prune > \"$LOG\"".to_string(),
        "D=$(mktemp -d); (cd \"$D\" && ls); git worktree prune".to_string(),
        "R=/some/repo; git -C \"$R\" worktree prune".to_string(),
    ] {
        let message = verdict(&env, &command, &env.proj).unwrap_or_else(|| panic!("{command}"));
        assert!(message.contains("git worktree remove"), "{message}");
        assert!(message.contains("worktree.sh\" repair"), "{message}");
    }
    for command in [
        format!("git -C '{proj}' worktree prune"),
        format!("cd '{proj}' && git worktree prune"),
    ] {
        assert!(verdict(&env, &command, &env.root).is_some(), "{command}");
    }
}

#[test]
fn a_dry_run_and_a_mere_mention_pass() {
    let env = Env::new();
    register(&env, "wt", FOREIGN);
    for command in [
        "git worktree prune -n",
        "git worktree prune --dry-run",
        "git worktree prune -vn",
        "git worktree prune -h",
        "git worktree prune --help",
        "cat > notes.md <<'END-OF'\ngit worktree prune\nEND-OF",
        "cat <<A <<-\"B C\"\none\nA\ngit worktree prune\n\tB C\necho done",
        // A temporary repository is not this one.
        "cd \"$(mktemp -d)\" && git init -q && git worktree prune",
        "T=$(mktemp -d); git -C \"$T\" init -q; git -C \"$T\" worktree prune",
        "git worktree list",
        "git worktree add ../prune",
        "git commit -m \"never run git worktree prune; it breaks\"",
        "grep -rn 'git worktree prune' docs",
        "echo git worktree prune",
        "ls # && git worktree prune",
        "git commit -F - <<'EOF'\ngit worktree prune\nEOF",
        "git commit -m \"$(cat <<EOF\nsay \"no\ngit worktree prune\nEOF\n)\"",
    ] {
        assert_eq!(verdict(&env, command, &env.proj), None, "{command}");
    }
}

#[test]
fn worktrees_that_are_really_gone_or_locked_may_be_pruned() {
    let env = Env::new();
    let gone = env.root.join("gone").join(".git").display().to_string();
    register(&env, "gone", &gone);
    register(&env, "elsewhere", "E:/not/mounted/.git");
    let locked = register(&env, "locked", FOREIGN);
    fs::write(locked.join("locked"), "").unwrap();

    assert_eq!(verdict(&env, "git worktree prune", &env.proj), None);
}

#[test]
fn the_hook_lets_an_ordinary_prune_through() {
    let env = Env::new();
    let gone = env.root.join("gone").join(".git").display().to_string();
    register(&env, "gone", &gone);

    let payload = common::bash("git worktree prune");

    assert!(env.run("PreToolUse", &payload).silent());
}

/// Only Windows can name a temporary directory the way the other side would;
/// elsewhere `judge` above covers the decision.
#[cfg(windows)]
#[test]
fn the_hook_blocks_with_exit_2_unless_allowed() {
    let env = Env::new();
    let there = env.root.join("there");
    fs::write(&there, "").unwrap();
    let path = there.display().to_string().replace('\\', "/");
    let (drive, rest) = path.split_once(':').unwrap();
    register(&env, "wt", &format!("/mnt/{}{rest}", drive.to_lowercase()));
    let payload = common::bash("git worktree prune");

    let out = env.run("PreToolUse", &payload);
    assert_eq!(out.code, 2, "{}", out.stderr);
    assert!(out.stderr.contains("Blocked"), "{}", out.stderr);
    let allow = [("AGENT_TEAM_ALLOW_PRUNE", "1")];
    assert!(env.run_env("PreToolUse", &payload, &allow).silent());
}

#[test]
fn the_refusal_says_where_the_override_has_to_be_set() {
    let env = Env::new();
    register(&env, "wt", FOREIGN);

    let message = verdict(&env, "git worktree prune", &env.proj).unwrap();

    for part in [
        "AGENT_TEAM_ALLOW_PRUNE=1 in the environment this session starts with",
        "a prefix on the command has no effect",
    ] {
        assert!(message.contains(part), "{part}: {message}");
    }
}

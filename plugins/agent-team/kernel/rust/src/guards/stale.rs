//! Says at session start that the checkout is far behind the integration
//! branch, so that nobody builds or tests on old code, or that linked worktrees
//! have piled up. Never fetches.

use crate::state::{common_dir, git_dir};
use std::io::Read;
use std::path::Path;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

/// Commits behind before it is worth a line.
const BEHIND: u64 = 50;
/// Linked worktrees a repository may hold before it is worth a line.
const WORKTREES: usize = 8;
/// The hook has ten seconds in all; a session must not wait for a slow disk.
const PATIENCE: Duration = Duration::from_secs(2);
const POLL: Duration = Duration::from_millis(5);
const REMOTE: &str = "refs/remotes/origin/";

pub fn on_start() -> Option<String> {
    if crate::env_flag("AGENT_TEAM_SKIP_PARALLEL") {
        return None;
    }
    let root = crate::project_root()?;
    let common = common_dir(&git_dir(&root)?);
    let script = crate::plugin_script("worktree.sh");
    let lines: Vec<_> = [outdated(&root, &common, &script), crowded(&common, &script)]
        .into_iter()
        .flatten()
        .collect();
    (!lines.is_empty()).then(|| lines.join("\n"))
}

fn outdated(root: &Path, common: &Path, script: &str) -> Option<String> {
    let name = integration_branch(root, common)?;
    let count = behind(root, &format!("{REMOTE}{name}"))?;
    (count >= BEHIND).then(|| {
        format!(
            "This checkout is {count} commits behind origin/{name}. Start new work with \
             bash \"{script}\" new <branch>, and merge origin/{name} before testing."
        )
    })
}

/// The branch of `origin` that work is integrated on, if its ref is here. A
/// configured one that is unusable or missing is not replaced by a guess.
fn integration_branch(root: &Path, common: &Path) -> Option<String> {
    let exists = |name: &str| ref_exists(common, &format!("{REMOTE}{name}"));
    if let Some(written) = configured(root, common) {
        let name = written.strip_prefix("origin/").unwrap_or(&written);
        return (usable(name) && exists(name)).then(|| name.to_string());
    }
    let head = || {
        let head = std::fs::read_to_string(common.join(REMOTE).join("HEAD")).ok()?;
        let name = head.trim().strip_prefix("ref:")?.trim_start();
        name.strip_prefix(REMOTE).map(str::to_string)
    };
    let usual = Some("develop".to_string()).filter(|n| exists(n));
    usual
        .or_else(head)
        .or_else(|| Some("main".to_string()))
        .filter(|n| usable(n) && exists(n))
}

/// `integrationBranch` of the project's `.agent-team.json`, or else of the main
/// checkout's.
fn configured(root: &Path, common: &Path) -> Option<String> {
    let read = |dir: &Path| {
        let path = dir.join(".agent-team.json");
        // The repository's author chose this file: it may link to an endless one.
        let about = std::fs::metadata(&path).ok()?;
        if !about.is_file() || about.len() > 1 << 20 {
            return None;
        }
        let text = std::fs::read(path).ok()?;
        let config: serde_json::Value = serde_json::from_slice(&text).ok()?;
        config["integrationBranch"].as_str().map(str::to_string)
    };
    read(root).or_else(|| {
        // A worktree's `commondir` is relative: resolve it to get the parent.
        let common = common.canonicalize().ok()?;
        read(common.parent().filter(|_| common.ends_with(".git"))?)
    })
}

/// A name that stays inside the refs directory and can never be an option.
fn usable(name: &str) -> bool {
    !name.starts_with(['-', '.', '/'])
        && !name.is_empty()
        && !name.contains("..")
        && name
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || "._/-".contains(c))
}

fn ref_exists(common: &Path, name: &str) -> bool {
    common.join(name).is_file()
        || std::fs::read_to_string(common.join("packed-refs")).is_ok_and(|packed| {
            packed
                .lines()
                .any(|l| l.split_once(' ').is_some_and(|(_, n)| n == name))
        })
}

fn crowded(common: &Path, script: &str) -> Option<String> {
    let admins = std::fs::read_dir(common.join("worktrees")).ok()?;
    let count = admins.flatten().filter(|a| a.path().is_dir()).count();
    (count > WORKTREES).then(|| {
        format!("This repository has {count} linked worktrees: bash \"{script}\" list shows them.")
    })
}

fn behind(root: &Path, remote_ref: &str) -> Option<u64> {
    let mut git = Command::new("git");
    git.args(["rev-list", "--count", &format!("HEAD..{remote_ref}")])
        .current_dir(root)
        .env("GIT_NO_LAZY_FETCH", "1")
        .env("GIT_OPTIONAL_LOCKS", "0")
        .stdin(Stdio::null());
    answer_within(&mut git, PATIENCE)?.trim().parse().ok()
}

/// What `command` prints, if it succeeds within `limit`; it is killed if not.
/// For short answers only: nothing is read until it has exited.
pub fn answer_within(command: &mut Command, limit: Duration) -> Option<String> {
    let mut child = command
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .ok()?;
    let asked = Instant::now();
    loop {
        match child.try_wait() {
            Ok(Some(status)) if status.success() => break,
            Ok(None) if asked.elapsed() < limit => std::thread::sleep(POLL),
            _ => {
                let _ = child.kill();
                let _ = child.wait();
                return None;
            }
        }
    }
    let mut answer = String::new();
    child.stdout.take()?.read_to_string(&mut answer).ok()?;
    Some(answer)
}

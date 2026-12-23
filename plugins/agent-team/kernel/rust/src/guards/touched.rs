//! Says, before an edit, that another session edited the same file lately, so
//! that parallel work meets early rather than in a merge conflict. Never
//! blocks. Each session appends to its own list beside the handoff records; its
//! subagents share that list and edit at the same time, so a line is added in
//! one write rather than by rewriting the file. A worktree's file matches the
//! same file elsewhere because paths are relative to the worktree root.

use super::handoff::{branch, environment, file_name, locate, now, prune};
use super::handoff_notes::age;
use crate::payload::Payload;
use crate::state::{common_dir, fnv1a, git_dir, State};
use std::collections::HashSet;
use std::fs::OpenOptions;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::time::Duration;

const KEPT_PATHS: usize = 200;
/// Cutting a list rewrites it, which can lose a line being added at that
/// moment, so it is done seldom.
const MAX_BYTES: usize = 64 * 1024;
const WINDOW: u64 = 86_400;
const EXTENSION: &str = "touched";

/// One line of a list: `time, environment, branch, path`, tab separated.
struct Edit<'a> {
    at: u64,
    env: &'a str,
    branch: &'a str,
    path: &'a str,
}

fn parse(line: &str) -> Option<Edit<'_>> {
    let mut fields = line.splitn(4, '\t');
    Some(Edit {
        at: fields.next()?.parse().ok()?,
        env: fields.next()?,
        branch: fields.next()?,
        path: fields.next()?,
    })
}

/// What two spellings of one file share.
fn key(path: &str) -> String {
    if cfg!(windows) {
        path.to_lowercase()
    } else {
        path.to_string()
    }
}

struct Target {
    /// Relative to its worktree root, with forward slashes.
    path: String,
    git: PathBuf,
    records: PathBuf,
}

/// The file this call edits, if it belongs to the project's repository.
fn target(p: &Payload) -> Option<Target> {
    let file = [p.input("file_path"), p.input("notebook_path")]
        .into_iter()
        .find(|f| !f.is_empty())?;
    let file = Path::new(p.cwd()).join(file);
    let root = file.ancestors().skip(1).find(|d| d.join(".git").exists())?;
    let git = git_dir(root)?;
    let (records, _) = locate()?;
    let project = records.parent()?.parent()?;
    let same = common_dir(&git).canonicalize().ok()? == project.canonicalize().ok()?;
    let inside = file.strip_prefix(root).ok()?;
    let path = inside.to_str()?;
    let path = if cfg!(windows) {
        path.replace('\\', "/")
    } else {
        path.to_string()
    };
    let listable = !inside.starts_with(".git") && !path.chars().any(char::is_control);
    (same && listable).then_some(Target { path, git, records })
}

pub fn check(p: &Payload, state: Option<&State>) -> Option<String> {
    if !matches!(p.tool(), "Edit" | "Write" | "NotebookEdit")
        || crate::env_flag("AGENT_TEAM_SKIP_PARALLEL")
    {
        return None;
    }
    // A subagent's calls carry its parent's session id (HARNESS-NOTES 15).
    let name = file_name(p.session(), EXTENSION)?;
    let target = target(p)?;
    let wanted = key(&target.path);
    remember(&target, &name);
    let note = latest_other(&target.records, &name, &wanted)?;
    let stamp = format!("touch-told-{}-{:016x}", p.session(), fnv1a(&wanted));
    state?.claim(&stamp).then_some(note)
}

/// Adds this edit to the end of the session's list.
fn remember(target: &Target, name: &str) -> Option<()> {
    let records = State::at(target.records.clone())?;
    let path = records.path(name);
    if !path.exists() {
        prune(&target.records);
    }
    let line = format!(
        "{}\t{}\t{}\t{}\n",
        now(),
        environment(),
        branch(&target.git),
        target.path
    );
    let mut file = OpenOptions::new()
        .create(true)
        .append(true)
        .open(path)
        .ok()?;
    file.write_all(line.as_bytes()).ok()?;
    if file.metadata().ok()?.len() > MAX_BYTES as u64 {
        records.write(name, &latest_paths(&records.read(name)?));
    }
    Some(())
}

/// The list with one line for each of its latest paths.
fn latest_paths(list: &str) -> String {
    let mut seen = HashSet::new();
    let newest_first = list
        .lines()
        .rev()
        .filter(|l| parse(l).is_some_and(|e| seen.insert(key(e.path))));
    let mut kept: Vec<_> = newest_first.take(KEPT_PATHS).collect();
    kept.reverse();
    kept.join("\n") + "\n"
}

/// The newest edit of the file by another session within the window.
fn latest_other(records: &Path, own: &str, wanted: &str) -> Option<String> {
    let since = now().saturating_sub(WINDOW);
    let mut latest: Option<(u64, String)> = None;
    for file in std::fs::read_dir(records).ok()?.flatten() {
        let path = file.path();
        // A list not written within the window holds nothing that recent.
        let fresh = file.metadata().and_then(|m| m.modified()).is_ok_and(|m| {
            m.elapsed()
                .map_or(true, |a| a <= Duration::from_secs(WINDOW))
        });
        if path.extension().is_none_or(|e| e != EXTENSION) || file.file_name() == own || !fresh {
            continue;
        }
        let list = std::fs::read_to_string(path).unwrap_or_default();
        let Some(edit) = list
            .lines()
            .rev()
            .filter_map(parse)
            .find(|e| key(e.path) == wanted)
        else {
            continue;
        };
        if edit.at >= since && latest.as_ref().is_none_or(|(at, _)| edit.at > *at) {
            let note = format!(
                "Another session edited {} {} ({}, branch {}). It may be changing it still: keep \
                 your change small and merge the integration branch early, so that a conflict \
                 shows now rather than at the end.",
                edit.path,
                age(edit.at),
                edit.env,
                edit.branch
            );
            latest = Some((edit.at, note));
        }
    }
    latest.map(|(_, note)| note)
}

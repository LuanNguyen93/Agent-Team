//! One-shot stamps and counters. They live in `<git dir>/agent-team`, not the
//! working tree: nothing to gitignore, nothing for `git status` to trip over.
//! A project without a usable git directory gets one under the user's own
//! Claude directory, so the guards work there too.

use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};

pub struct State {
    dir: PathBuf,
}

impl State {
    pub fn locate() -> Option<Self> {
        let root = crate::project_root()?;
        [
            git_dir(&root).map(|g| g.join("agent-team")),
            user_dir(&root),
        ]
        .into_iter()
        .flatten()
        .find_map(Self::at)
    }

    /// State kept in `dir`, created if need be.
    pub fn at(dir: PathBuf) -> Option<Self> {
        fs::create_dir_all(&dir).ok()?;
        Some(State { dir })
    }

    pub fn path(&self, name: &str) -> PathBuf {
        let safe: String = name
            .chars()
            .map(|c| match c {
                '/' | '\\' | ':' | '*' | '?' | '"' | '<' | '>' | '|' => '_',
                c if c.is_control() => '_',
                c => c,
            })
            .collect();
        self.dir.join(safe)
    }

    pub fn exists(&self, name: &str) -> bool {
        self.path(name).exists()
    }

    pub fn read(&self, name: &str) -> Option<String> {
        fs::read_to_string(self.path(name)).ok()
    }

    /// Replaces the file whole: hooks for parallel tool calls overlap, and a
    /// reader must never see half a record.
    pub fn write(&self, name: &str, body: &str) -> bool {
        let tmp = self.path(&format!("{name}.{}.tmp", std::process::id()));
        if fs::write(&tmp, body).is_err() {
            return false;
        }
        let done = fs::rename(&tmp, self.path(name)).is_ok();
        if !done {
            let _ = fs::remove_file(&tmp);
        }
        done
    }

    pub fn append_line(&self, name: &str, line: &str) -> bool {
        fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(self.path(name))
            .and_then(|mut f| f.write_all(format!("{line}\n").as_bytes()))
            .is_ok()
    }

    /// True for exactly one caller, ever. False when already claimed and when
    /// it cannot be recorded, so a guard never repeats itself unbounded.
    pub fn claim(&self, name: &str) -> bool {
        fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(self.path(name))
            .is_ok()
    }

    pub fn remove(&self, name: &str) {
        let _ = fs::remove_file(self.path(name));
    }
}

/// The user's own Claude directory.
pub(crate) fn claude_dir() -> Option<PathBuf> {
    std::env::var_os("CLAUDE_CONFIG_DIR")
        .map(PathBuf::from)
        .or_else(|| {
            let home = std::env::var_os("USERPROFILE").or_else(|| std::env::var_os("HOME"))?;
            Some(PathBuf::from(home).join(".claude"))
        })
}

fn user_dir(root: &Path) -> Option<PathBuf> {
    let config = claude_dir()?;
    let project = fnv1a(&root.to_string_lossy());
    Some(
        config
            .join("agent-team-state")
            .join(format!("{project:016x}")),
    )
}

/// Names a file after a path, which holds characters a file name cannot.
pub(crate) fn fnv1a(s: &str) -> u64 {
    s.bytes().fold(0xcbf2_9ce4_8422_2325, |h, b| {
        (h ^ u64::from(b)).wrapping_mul(0x0100_0000_01b3)
    })
}

/// `git rev-parse --absolute-git-dir` without spawning git.
pub(crate) fn git_dir(root: &Path) -> Option<PathBuf> {
    for dir in root.ancestors() {
        let dot = dir.join(".git");
        if dot.is_dir() {
            return Some(dot);
        }
        // A worktree or submodule: `.git` is a file naming the real directory.
        if let Ok(link) = fs::read_to_string(&dot) {
            return named_dir(dir, link.strip_prefix("gitdir:")?);
        }
    }
    None
}

/// The git directory all checkouts share: a linked worktree's own directory
/// names it in `commondir`.
pub(crate) fn common_dir(git: &Path) -> PathBuf {
    fs::read_to_string(git.join("commondir"))
        .ok()
        .and_then(|c| named_dir(git, &c))
        .unwrap_or_else(|| git.to_path_buf())
}

/// The directory git `written` down, relative to `base` or absolute, possibly
/// by the git on the other side of the same machine.
fn named_dir(base: &Path, written: &str) -> Option<PathBuf> {
    let written = written.trim();
    let literal = base.join(written);
    if literal.is_dir() {
        return Some(literal);
    }
    foreign_path(written, cfg!(windows))
        .map(PathBuf::from)
        .filter(|p| p.is_dir())
}

/// Windows and WSL name one drive `D:\x` and `/mnt/d/x`. Turns the form
/// written by one into the form the other reads; `windows` says who is reading.
pub fn foreign_path(path: &str, windows: bool) -> Option<String> {
    if windows {
        let mut rest = path.strip_prefix("/mnt/")?.chars();
        let drive = rest.next().filter(char::is_ascii_alphabetic)?;
        let rest = rest.as_str();
        let rest = if rest.is_empty() { "/" } else { rest };
        return rest.starts_with('/').then(|| {
            let drive = drive.to_ascii_uppercase();
            format!("{drive}:{}", rest.replace('/', "\\"))
        });
    }
    let mut chars = path.chars();
    let drive = chars.next().filter(char::is_ascii_alphabetic)?;
    let rest = chars.as_str().strip_prefix(':')?;
    rest.starts_with(['/', '\\']).then(|| {
        let drive = drive.to_ascii_lowercase();
        format!("/mnt/{drive}{}", rest.replace('\\', "/"))
    })
}

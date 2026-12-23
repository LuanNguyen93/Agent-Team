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
            let target = dir.join(link.strip_prefix("gitdir:")?.trim());
            return target.is_dir().then_some(target);
        }
    }
    None
}

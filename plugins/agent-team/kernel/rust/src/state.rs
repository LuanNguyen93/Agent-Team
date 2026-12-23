//! One-shot stamps and counters. They live in `<git dir>/agent-team`, not the
//! working tree: nothing to gitignore, nothing for `git status` to trip over.

use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};

pub struct State {
    dir: PathBuf,
}

impl State {
    pub fn locate() -> Option<Self> {
        let root = std::env::var_os("CLAUDE_PROJECT_DIR")
            .map(PathBuf::from)
            .or_else(|| std::env::current_dir().ok())?;
        let dir = git_dir(&root)?.join("agent-team");
        fs::create_dir_all(&dir).ok()?;
        Some(State { dir })
    }

    fn path(&self, name: &str) -> PathBuf {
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

/// `git rev-parse --absolute-git-dir` without spawning git.
fn git_dir(root: &Path) -> Option<PathBuf> {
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

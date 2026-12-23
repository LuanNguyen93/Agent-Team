//! Says at session start that the checkout is far behind the integration
//! branch, so that nobody builds or tests on old code. Never fetches.

use std::path::Path;
use std::process::{Command, Stdio};

/// Commits behind before it is worth a line.
const BEHIND: u64 = 50;

pub fn on_start() -> Option<String> {
    if crate::env_flag("AGENT_TEAM_SKIP_PARALLEL") {
        return None;
    }
    let root = crate::project_root()?;
    let branch = "origin/develop";
    let count = behind(&root, &format!("refs/remotes/{branch}"))?;
    let script = crate::plugin_script("worktree.sh");
    (count >= BEHIND).then(|| {
        format!(
            "This checkout is {count} commits behind {branch}. Start new work with \
             bash \"{script}\" new <branch>, and merge {branch} before testing."
        )
    })
}

fn behind(root: &Path, remote_ref: &str) -> Option<u64> {
    let out = Command::new("git")
        .args(["rev-list", "--count", &format!("HEAD..{remote_ref}")])
        .current_dir(root)
        .env("GIT_NO_LAZY_FETCH", "1")
        .env("GIT_OPTIONAL_LOCKS", "0")
        .stdin(Stdio::null())
        .stderr(Stdio::null())
        .output()
        .ok()?;
    String::from_utf8(out.stdout).ok()?.trim().parse().ok()
}

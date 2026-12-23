//! After a write, says once per file per session that the file has outgrown
//! the limit. Doctrine: skills/quality-gates/SKILL.md, "File length". Never
//! blocks, and applies to whichever context wrote the file. The Antigravity
//! edition is scripts/file-length-guard.sh; keep the skip list in step.

use crate::payload::Payload;
use crate::state::State;
use std::fs::File;
use std::io::{BufRead, BufReader};
use std::path::Path;

/// Generated rather than written.
const SKIP: [&str; 10] = [
    "go.sum",
    ".lock",
    ".json",
    ".min.js",
    ".min.css",
    ".snap",
    ".svg",
    ".map",
    "pnpm-lock.yaml",
    "package-lock.json",
];

pub fn check(p: &Payload, state: Option<&State>) -> Option<String> {
    if !matches!(p.tool(), "Edit" | "Write" | "NotebookEdit")
        || crate::env_flag("AGENT_TEAM_SKIP_FILE_LENGTH_GUARD")
    {
        return None;
    }
    let file = [p.input("file_path"), p.input("notebook_path")]
        .into_iter()
        .find(|f| !f.is_empty())?;
    if SKIP.iter().any(|s| file.ends_with(s)) {
        return None;
    }
    let lines = count_lines(Path::new(file))?;
    let limit = crate::env_number("AGENT_TEAM_MAX_FILE_LINES", 800);
    if lines <= limit {
        return None;
    }
    let stamp = format!("file-length-stamp-{}-{:016x}", p.session(), fnv1a(file));
    state?.claim(&stamp).then(|| {
        format!(
            "File length: {file} is now {lines} lines, over the {limit}-line limit
(quality-gates skill, \"File length\").

Split it before moving on - by responsibility, not by line count: extract the
cohesive cluster (a type family, a handler group, a helper set) into its own
module and import it. Do it inside the current red-green cycle so the suite
stays green. The reviewer blocks on files over the limit that the plan did not
explicitly exempt.

This fires once per file per session."
        )
    })
}

fn count_lines(path: &Path) -> Option<u64> {
    let mut reader = BufReader::new(File::open(path).ok()?);
    let mut lines = 0;
    loop {
        let buf = reader.fill_buf().ok()?;
        if buf.is_empty() {
            return Some(lines);
        }
        lines += buf.iter().filter(|b| **b == b'\n').count() as u64;
        let n = buf.len();
        reader.consume(n);
    }
}

/// Paths hold characters a file name cannot, so the stamp carries a hash.
fn fnv1a(s: &str) -> u64 {
    s.bytes().fold(0xcbf2_9ce4_8422_2325, |h, b| {
        (h ^ u64::from(b)).wrapping_mul(0x0100_0000_01b3)
    })
}

//! Asks for a lesson at the one moment it is both known and still in context:
//! when a check passes after failing several times in a row.
//!
//! One red run is ordinary test-first work and stays silent.

use crate::payload::Payload;
use crate::state::State;

const STREAK: u32 = 3;
const RUNNERS: [&str; 16] = [
    "bun", "cargo", "composer", "dotnet", "flutter", "go", "gradle", "gradlew", "just", "make",
    "mvn", "npm", "npx", "pnpm", "python", "yarn",
];
const VERBS: [&str; 15] = [
    "analyze",
    "build",
    "check",
    "clippy",
    "eslint",
    "jest",
    "lint",
    "playwright",
    "pytest",
    "test",
    "tsc",
    "typecheck",
    "unittest",
    "vet",
    "vitest",
];
const ALONE: [&str; 9] = [
    "eslint", "jest", "mypy", "phpunit", "pytest", "rspec", "ruff", "tsc", "vitest",
];
/// Printed by common runners on failure, and not by a passing run.
const FAILED: [&str; 7] = [
    "FAILED",
    "FAIL ",
    "Failed!",
    "error:",
    "error[",
    "npm ERR!",
    "Traceback (most recent call last)",
];

pub fn failed(p: &Payload, state: Option<&State>) {
    if p.interrupted() {
        return;
    }
    if let (Some(check), Some(state)) = (check_name(p.input("command")), state) {
        bump(&stamp(p, &check), state);
    }
}

pub fn passed(p: &Payload, state: Option<&State>) -> Option<String> {
    let command = p.input("command");
    let check = check_name(command)?;
    let state = state?;
    let stamp = stamp(p, &check);
    // `cargo test | tail` exits 0 whatever the tests did.
    if command.contains('|') && FAILED.iter().any(|m| p.output().contains(m)) {
        bump(&stamp, state);
        return None;
    }
    let streak = streak(&stamp, state);
    if streak > 0 {
        state.remove(&stamp);
    }
    (streak >= STREAK).then(|| message(&check, streak))
}

fn stamp(p: &Payload, check: &str) -> String {
    format!("brain-streak-{}-{check}", p.context())
}

fn streak(stamp: &str, state: &State) -> u32 {
    state
        .read(stamp)
        .and_then(|n| n.trim().parse().ok())
        .unwrap_or(0)
}

fn bump(stamp: &str, state: &State) {
    state.write(stamp, &(streak(stamp, state) + 1).to_string());
}

/// `cd api && dotnet test X.csproj --filter Y` -> `dotnet test`, so narrowing
/// the filter between runs still counts as the same check.
fn check_name(command: &str) -> Option<String> {
    for part in command.split(['&', '|', ';', '\n']) {
        let words: Vec<&str> = part
            .split_whitespace()
            .map(|w| w.trim_matches(['"', '\'']))
            .map(|w| w.rsplit(['/', '\\']).next().unwrap_or(w))
            .collect();
        for (i, word) in words.iter().enumerate() {
            let name = word.trim_end_matches(".exe").trim_end_matches(".cmd");
            let runner = name.trim_end_matches(|c: char| c.is_ascii_digit() || c == '.');
            if RUNNERS.contains(&runner) {
                let verb = words[i + 1..]
                    .iter()
                    .take(3)
                    .find(|w| VERBS.contains(&w.split(':').next().unwrap_or(w)));
                if let Some(verb) = verb {
                    return Some(format!("{runner} {verb}"));
                }
            }
            let script = [".sh", ".ps1", ".py"].iter().any(|x| name.ends_with(x));
            // Only what is being run: `git add tests/x.sh` checks nothing.
            let run = i == 0
                || matches!(words[0], "bash" | "sh" | "pwsh" | "python" | "python3")
                || words[0].starts_with("powershell");
            if run && ((i == 0 && ALONE.contains(&name)) || (script && name.contains("test"))) {
                return Some(name.to_string());
            }
        }
    }
    None
}

fn message(check: &str, streak: u32) -> String {
    let root = std::env::var("CLAUDE_PLUGIN_ROOT")
        .unwrap_or_else(|_| "${CLAUDE_PLUGIN_ROOT}".to_string())
        .replace('\\', "/");
    format!(
        "`{check}` passes after {streak} failures in a row. If the cause was not obvious, record
it now, while what was tried is still known, so the next agent starts from it:

python3 \"{root}/skills/obsidian-second-brain/scripts/obsidian_distill.py\" \\
  --vault docs/brain --type lesson --outcome success --domain <area> \\
  --title \"<the mechanism>\" --summary \"<the rule to follow next time>\" \\
  --signal \"<the stable part of the error text>\" \\
  --tried \"<what did not work, and why>\" --reuse-when \"<when this applies>\" \\
  --verified-by \"<the exact command>\"

Skip it for a typo, a deliberate red test, or something the notes already say.
Never put secrets or customer data in a note."
    )
}

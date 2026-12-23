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
const SHELLS: [&str; 5] = ["bash", "sh", "zsh", "pwsh", "powershell"];
/// Run the command that follows them.
const PREFIXES: [&str; 6] = ["sudo", "time", "env", "nice", "timeout", "exec"];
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
const PASSED: [&str; 6] = ["pass", "ok", "0 failed", "0 error", "succe", "finished"];

pub fn failed(p: &Payload, state: Option<&State>) {
    if !p.interrupted() {
        record(p, state, false);
    }
}

pub fn passed(p: &Payload, state: Option<&State>) -> Option<String> {
    record(p, state, true)
}

fn record(p: &Payload, state: Option<&State>, exit_ok: bool) -> Option<String> {
    // A background command reports its launch here, not its result.
    if p.tool() != "Bash" || p.input_flag("run_in_background") {
        return None;
    }
    let check = last_check(p.input("command"))?;
    let state = state?;
    let output = if exit_ok { p.output() } else { p.error() };
    let ok = if check.decides_exit {
        exit_ok
    } else {
        verdict(output)?
    };
    let stamp = format!("brain-streak-{}-{}", p.context(), check.name);
    let streak: u32 = state
        .read(&stamp)
        .and_then(|n| n.trim().parse().ok())
        .unwrap_or(0);
    if !ok {
        state.write(&stamp, &(streak + 1).to_string());
        return None;
    }
    if streak > 0 {
        state.remove(&stamp);
    }
    (streak >= STREAK).then(|| message(&check.name, streak))
}

/// What the output says when the exit code belongs to another command, as in
/// `cargo test | tail`. None when it does not say.
fn verdict(output: &str) -> Option<bool> {
    let lower = output.to_lowercase();
    let words: Vec<&str> = lower
        .split(|c: char| !c.is_alphanumeric())
        .filter(|w| !w.is_empty())
        .collect();
    // "2 failed", "1 failing", "3 errors"
    let counted = words.windows(2).any(|w| {
        w[0].parse::<u64>().is_ok_and(|n| n > 0)
            && matches!(w[1], "failed" | "failing" | "failures" | "error" | "errors")
    });
    if counted || FAILED.iter().any(|m| output.contains(m)) {
        return Some(false);
    }
    PASSED.iter().any(|m| lower.contains(m)).then_some(true)
}

struct Check {
    /// `dotnet test X.csproj --filter Y` -> `dotnet test`, so narrowing the
    /// filter between runs still counts as the same check.
    name: String,
    /// Whether the command's exit code is this check's.
    decides_exit: bool,
}

/// The last check a command line runs. In `build && test` that is the one a
/// success vouches for.
fn last_check(command: &str) -> Option<Check> {
    let mut last = None;
    for (words, followed_by) in commands(&without_heredocs(command)) {
        if let Some(name) = check_name(&words) {
            last = Some(Check {
                name,
                decides_exit: true,
            });
        }
        if let Some(check) = last.as_mut() {
            check.decides_exit &= matches!(followed_by, Next::And | Next::End);
        }
    }
    last
}

#[derive(Clone, Copy)]
enum Next {
    And,
    Other,
    End,
}

/// Splits a shell line into simple commands and what follows each. Quoted text
/// stays one word, so a check that is only mentioned is not taken for a run.
fn commands(line: &str) -> Vec<(Vec<String>, Next)> {
    let mut out: Vec<(Vec<String>, Next)> = Vec::new();
    let mut words: Vec<String> = Vec::new();
    let mut word = String::new();
    let mut quote = None;
    let mut chars = line.chars().peekable();
    while let Some(c) = chars.next() {
        match (quote, c) {
            (Some(q), c) if c == q => quote = None,
            (Some(_), c) => word.push(c),
            (None, '"' | '\'') => quote = Some(c),
            // `2>&1` and `&>file` redirect; they do not end a command.
            (None, '&') if word.ends_with('>') || chars.peek() == Some(&'>') => word.push(c),
            (None, '&' | '|' | ';' | '\n') => {
                let double = c != '\n' && chars.next_if_eq(&c).is_some();
                words.extend((!word.is_empty()).then(|| std::mem::take(&mut word)));
                let next = if c == '&' && double {
                    Next::And
                } else {
                    Next::Other
                };
                if !words.is_empty() {
                    out.push((std::mem::take(&mut words), next));
                }
            }
            (None, c) if c.is_whitespace() => {
                words.extend((!word.is_empty()).then(|| std::mem::take(&mut word)));
            }
            (None, c) => word.push(c),
        }
    }
    words.extend((!word.is_empty()).then_some(word));
    if !words.is_empty() {
        out.push((words, Next::End));
    } else if let Some(last) = out.last_mut() {
        // A trailing newline or `;` ends nothing further.
        if line.trim_end().ends_with(';') || line.ends_with('\n') {
            last.1 = Next::End;
        }
    }
    out
}

/// Drops heredoc bodies: they are data, and an apostrophe in one would read as
/// an open quote.
fn without_heredocs(command: &str) -> String {
    let mut out = String::new();
    let mut lines = command.lines();
    while let Some(line) = lines.next() {
        out.push_str(line);
        out.push('\n');
        let end: String = match line.split_once("<<") {
            Some((_, rest)) => rest
                .trim_start_matches(['-', ' ', '"', '\'', '\\'])
                .chars()
                .take_while(|c| c.is_alphanumeric() || *c == '_')
                .collect(),
            None => continue,
        };
        if !end.is_empty() {
            lines.by_ref().find(|l| l.trim() == end);
        }
    }
    out
}

fn check_name(words: &[String]) -> Option<String> {
    let mut words = words
        .iter()
        .map(|w| w.rsplit(['/', '\\']).next().unwrap_or(w))
        .map(|w| w.trim_end_matches(".exe").trim_end_matches(".cmd"))
        // `CI=1 timeout 60 cargo test` runs cargo.
        .skip_while(|w| {
            w.contains('=')
                || PREFIXES.contains(w)
                || w.starts_with(|c: char| c == '-' || c.is_ascii_digit())
        });
    let program = words.next()?;
    let is_script =
        |w: &str| w.contains("test") && [".sh", ".ps1", ".py"].iter().any(|x| w.ends_with(x));
    let runner = program.trim_end_matches(|c: char| c.is_ascii_digit() || c == '.');
    if ALONE.contains(&program) || is_script(program) {
        return Some(program.to_string());
    }
    let mut args = words;
    if RUNNERS.contains(&runner) {
        let args: Vec<&str> = args.take(4).collect();
        let verb = args
            .iter()
            .find(|w| VERBS.contains(&w.split(':').next().unwrap_or(w)));
        return match verb {
            Some(verb) => Some(format!("{runner} {verb}")),
            None if runner == "python" => args.iter().find(|w| is_script(w)).map(|w| w.to_string()),
            None => None,
        };
    }
    if SHELLS.contains(&program) {
        return args.find(|w| is_script(w)).map(str::to_string);
    }
    None
}

fn message(check: &str, streak: u32) -> String {
    let root = std::env::var("CLAUDE_PLUGIN_ROOT")
        .unwrap_or_else(|_| "${CLAUDE_PLUGIN_ROOT}".to_string())
        .replace('\\', "/");
    // Absolute: the shell may have moved to a subdirectory since, and recall
    // reads only the project's own vault.
    let vault = crate::project_root()
        .map(|r| r.to_string_lossy().replace('\\', "/") + "/")
        .unwrap_or_default();
    format!(
        "`{check}` passes after {streak} failures in a row. If the cause was not obvious, record
it now, while what was tried is still known, so the next agent starts from it:

python3 \"{root}/skills/obsidian-second-brain/scripts/obsidian_distill.py\" \\
  --vault \"{vault}docs/brain\" --type lesson --outcome success --domain <area> \\
  --title \"<the mechanism>\" --summary \"<the rule to follow next time>\" \\
  --signal \"<the stable part of the error text>\" \\
  --tried \"<what did not work, and why>\" --reuse-when \"<when this applies>\" \\
  --verified-by \"<the exact command>\"

Skip it for a typo, a deliberate red test, or something the notes already say.
Never put secrets or customer data in a note."
    )
}

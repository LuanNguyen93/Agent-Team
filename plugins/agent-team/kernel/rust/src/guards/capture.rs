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
/// Run a command handed to them, so a check may sit among their arguments.
const WRAPPERS: [&str; 10] = [
    "bash",
    "docker",
    "kubectl",
    "podman",
    "powershell",
    "pwsh",
    "sh",
    "ssh",
    "wsl",
    "zsh",
];
/// Printed by common runners on failure, and not by a passing run.
const FAILED: [&str; 5] = [
    "Failed!",
    "error:",
    "error[",
    "npm ERR!",
    "Traceback (most recent call last)",
];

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
/// `cargo test | tail`. None when it does not say: a run cut short by `head`
/// can show passing tests, so only a summary counts as a pass.
fn verdict(output: &str) -> Option<bool> {
    let words: Vec<&str> = output
        .split(|c: char| !c.is_alphanumeric())
        .filter(|w| !w.is_empty())
        .collect();
    let before = |i: usize| i.checked_sub(1).and_then(|b| words[b].parse::<u64>().ok());
    let failed = words.iter().enumerate().any(|(i, w)| match *w {
        "FAIL" | "FAILED" => before(i) != Some(0),
        "failed" | "failing" | "failures" | "error" | "errors" => before(i).is_some_and(|n| n > 0),
        _ => false,
    });
    if failed || FAILED.iter().any(|m| output.contains(m)) {
        return Some(false);
    }
    // "3 passed", not a test called check_passed.
    let counted = words.iter().enumerate().any(|(i, w)| {
        matches!(w.to_lowercase().as_str(), "passed" | "passing") && before(i).is_some()
    });
    let summary = output.lines().any(|l| {
        [
            "test result: ok",
            "ok ",
            "ok\t",
            "Passed!",
            "Build succeeded",
        ]
        .iter()
        .any(|s| l.trim_start().starts_with(s))
    });
    (counted || summary).then_some(true)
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
    for (words, followed_by) in commands(command) {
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
    /// `&&`: reached only on success.
    And,
    /// `;` or a new line: matters only if something follows.
    Then,
    /// `|`, `||`, `&`: the exit code is no longer this command's.
    Other,
    End,
}

/// Splits a shell script into simple commands and what follows each. Quoted
/// text stays one word, and comments and heredoc bodies are dropped, so a check
/// that is only mentioned is not taken for a run. Not a full parser: a line it
/// misreads costs one missed reminder.
fn commands(script: &str) -> Vec<(Vec<String>, Next)> {
    let script = script.replace("\r\n", "\n").replace("\\\n", " ");
    let mut out: Vec<(Vec<String>, Next)> = Vec::new();
    let mut words: Vec<String> = Vec::new();
    let mut word = String::new();
    let mut heredocs: Vec<String> = Vec::new();
    let mut rest = script.as_str();
    while let Some(c) = rest.chars().next() {
        let after = &rest[c.len_utf8()..];
        rest = after;
        match c {
            '"' | '\'' => {
                let end = closing_quote(after, c);
                word.push_str(&after[..end]);
                rest = after.get(end + 1..).unwrap_or("");
            }
            '\\' if after.starts_with(['"', '\'', ' ', ';', '&', '|', '#', '(', ')']) => {
                word.push_str(&after[..1]);
                rest = &after[1..];
            }
            '#' if word.is_empty() => rest = &after[after.find('\n').unwrap_or(after.len())..],
            // Arithmetic, where `<<` is a shift.
            '(' if after.starts_with('(') => {
                rest = after.split_once("))").map_or("", |(_, r)| r);
            }
            '(' | ')' => {}
            '<' if after.starts_with("<<") => rest = &after[2..],
            '<' if after.starts_with('<') => {
                let spec = after[1..].trim_start_matches(['-', ' ', '"', '\'', '\\']);
                let len = spec
                    .find(|c: char| !c.is_alphanumeric() && c != '_')
                    .unwrap_or(spec.len());
                heredocs.push(spec[..len].to_string());
                rest = spec[len..].trim_start_matches(['"', '\'']);
            }
            // `2>&1` and `&>file` redirect; they do not end a command.
            '&' if word.ends_with('>') || after.starts_with('>') => word.push(c),
            '&' | '|' | ';' | '\n' => {
                let double = c != '\n' && after.starts_with(c);
                if double {
                    rest = &after[1..];
                }
                if c == '\n' {
                    for end in heredocs.drain(..) {
                        rest = after_heredoc(rest, &end);
                    }
                }
                words.extend((!word.is_empty()).then(|| std::mem::take(&mut word)));
                if !words.is_empty() {
                    let next = match c {
                        '&' if double => Next::And,
                        ';' | '\n' => Next::Then,
                        _ => Next::Other,
                    };
                    out.push((std::mem::take(&mut words), next));
                }
            }
            c if c.is_whitespace() => {
                words.extend((!word.is_empty()).then(|| std::mem::take(&mut word)));
            }
            c => word.push(c),
        }
    }
    words.extend((!word.is_empty()).then_some(word));
    if !words.is_empty() {
        out.push((words, Next::End));
    } else if let Some((_, next @ Next::Then)) = out.last_mut() {
        *next = Next::End;
    }
    out
}

/// Where the quote opened just before `text` closes. A backslash escapes only
/// inside double quotes.
fn closing_quote(text: &str, quote: char) -> usize {
    let mut escaped = false;
    for (i, c) in text.char_indices() {
        if escaped {
            escaped = false;
        } else if c == '\\' && quote == '"' {
            escaped = true;
        } else if c == quote {
            return i;
        }
    }
    text.len()
}

fn after_heredoc<'a>(body: &'a str, end: &str) -> &'a str {
    let mut at = 0;
    for line in body.split_inclusive('\n') {
        at += line.len();
        if line.trim() == end {
            break;
        }
    }
    &body[at..]
}

/// Whether a check runs anywhere in the line, including one handed to a
/// wrapper: `docker run img sh -c 'cargo test'`.
pub(crate) fn runs_check(command: &str) -> bool {
    commands(command).iter().any(|(words, _)| {
        check_name(words).is_some()
            || invocation(words)
                .next()
                .is_some_and(|program| WRAPPERS.contains(&program))
                && (1..words.len()).any(|i| {
                    check_name(&words[i..]).is_some()
                        || words[i].contains(' ') && runs_check(&words[i])
                })
    })
}

/// The words of each simple command in the line, as written but unquoted.
pub(crate) fn simple_commands(command: &str) -> Vec<Vec<String>> {
    commands(command)
        .into_iter()
        .map(|(words, _)| words)
        .collect()
}

/// The words from the program on, without their folders: `CI=1 timeout 60
/// /usr/bin/cargo test` runs cargo.
fn invocation(words: &[String]) -> impl Iterator<Item = &str> {
    words
        .iter()
        .skip_while(|w| {
            w.contains('=')
                || PREFIXES.contains(&w.as_str())
                || w.starts_with(|c: char| c == '-' || c.is_ascii_digit())
        })
        .map(|w| w.rsplit(['/', '\\']).next().unwrap_or(w))
        .map(|w| w.trim_end_matches(".exe").trim_end_matches(".cmd"))
}

fn check_name(words: &[String]) -> Option<String> {
    let mut words = invocation(words);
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

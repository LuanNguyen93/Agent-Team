//! Names the class of a failed tool call, from the vocabulary the
//! tool-discipline skill keeps, and counts it for the whole project. Only a
//! real failure is spoken of, once per context, so no agent is ever told that
//! a failure is not one. Those that keep coming back are said again before the
//! next agent repeats them.

use crate::guards::{capture, handoff};
use crate::payload::Payload;
use crate::state::{common_dir, git_dir, State};
use std::cmp::Reverse;
use std::path::Path;
use std::str::Chars;

/// Read when a call fails, not built in: the file is outside the sources the
/// binary's hash covers.
const VOCABULARY: &str = "skills/tool-discipline/references/failure-classes.tsv";
/// Looks whose exit 1 is an answer: no match, not true, not found, files
/// differ. `ls` and `command -v` join them.
const ANSWERS: [&str; 7] = ["[", "cmp", "diff", "grep", "rg", "test", "which"];
/// Harmless company for them in a line that only looks. None can write a file
/// without a redirection.
const COMPANIONS: [&str; 9] = [
    "cd", "cut", "echo", "head", "printf", "pwd", "tail", "true", "wc",
];
/// Shells, which sign their own complaints.
const SHELLS: [&str; 5] = ["-bash", "bash", "dash", "sh", "zsh"];
/// Each says that more went wrong than a look finding nothing, wherever it is.
const TROUBLE: [&str; 5] = [
    "Permission denied",
    "Traceback",
    "command not found",
    "syntax error",
    "cd: ",
];

/// A `fail-<id>` file holds one line of seconds per failure. No command or
/// error text reaches the disk.
const RECURRING: usize = 3;
/// Failures older than this are no longer a habit worth repeating.
const WINDOW: u64 = 14 * 24 * 60 * 60;
/// A tally that reaches twice this many lines is cut back to this many.
const KEPT: usize = 200;
const MAX_REMINDERS: usize = 3;

pub struct Class {
    id: String,
    /// Whether the `real` column says `yes`.
    real: bool,
    tools: String,
    /// None for any exit code.
    exit: Option<u32>,
    error: String,
    command: String,
    remedy: String,
}

impl Class {
    /// None for a row that is not one: the rest of the file still counts.
    fn parse(line: &str) -> Option<Self> {
        let columns: Vec<&str> = line.split('\t').collect();
        let [id, real, tools, exit, error, command, remedy, _owner] =
            <[&str; 8]>::try_from(columns).ok()?;
        Some(Class {
            id: id.to_string(),
            real: match real {
                "yes" => true,
                "no" | "expected" => false,
                _ => return None,
            },
            tools: tools.to_string(),
            exit: match exit {
                "*" => None,
                code => Some(code.parse().ok()?),
            },
            error: error.to_string(),
            command: command.to_string(),
            remedy: remedy.to_string(),
        })
    }

    /// The other rows are only counted, and an unknown failure has nothing to
    /// teach.
    fn speaks(&self) -> bool {
        self.real && self.id != "unknown"
    }

    fn matches(&self, p: &Payload, exit: Option<u32>) -> bool {
        let command = p.input("command");
        (self.tools == "*" || self.tools.split(',').any(|t| t == p.tool()))
            && self.exit.is_none_or(|code| exit == Some(code))
            && (self.error == "*" || self.error.split('|').any(|e| p.error().contains(e)))
            && (self.command == "*"
                || self.command.split('|').any(|c| match c {
                    "@check" => capture::runs_check(command),
                    "@probe" => probe(command, p.error(), exit),
                    text => command.contains(text),
                }))
    }
}

pub fn rows(text: &str) -> Vec<Class> {
    text.lines()
        .filter(|l| !l.starts_with('#') && !l.starts_with("id\t"))
        .filter_map(Class::parse)
        .collect()
}

/// Empty when there is no vocabulary to read, which silences the feature.
fn vocabulary() -> Vec<Class> {
    std::env::var_os("CLAUDE_PLUGIN_ROOT")
        .and_then(|root| std::fs::read_to_string(Path::new(&root).join(VOCABULARY)).ok())
        .map_or_else(Vec::new, |text| rows(&text))
}

pub fn on_failure(p: &Payload, state: Option<&State>) -> Option<String> {
    if p.interrupted() {
        return None;
    }
    let exit = exit_code(p.error());
    let classes = vocabulary();
    let class = classes.iter().find(|c| c.matches(p, exit))?;
    count(&class.id);
    if !class.speaks() {
        return None;
    }
    let state = state?;
    let said = format!("failsaid-{}-{}", p.context(), class.id);
    state
        .claim(&said)
        .then(|| format!("Failed call, class `{}`.\n{}", class.id, class.remedy))
}

/// A subagent never sees the session's start.
pub fn on_subagent_start(p: &Payload, state: Option<&State>) -> Option<String> {
    let stamp = format!("failrecur-{}", p.agent_id()?);
    state?.claim(&stamp).then(reminders).flatten()
}

/// The real classes that keep failing in this project, most frequent first.
pub fn reminders() -> Option<String> {
    let state = project_state()?;
    let since = handoff::now().saturating_sub(WINDOW);
    let mut recurring: Vec<(usize, Class)> = vocabulary()
        .into_iter()
        .filter(Class::speaks)
        .filter_map(|c| {
            let times = failed_since(&state, &c.id, since);
            (times >= RECURRING).then_some((times, c))
        })
        .collect();
    recurring.sort_by_key(|(times, _)| Reverse(*times));
    let lines: Vec<String> = recurring
        .iter()
        .take(MAX_REMINDERS)
        .map(|(times, c)| {
            format!(
                "Seen {times} times in this project: {} — {}",
                c.id, c.remedy
            )
        })
        .collect();
    (!lines.is_empty()).then(|| lines.join("\n"))
}

/// Shared by every checkout of the project, linked worktrees included.
fn project_state() -> Option<State> {
    let root = crate::project_root()?;
    git_dir(&root)
        .and_then(|git| State::at(common_dir(&git).join("agent-team")))
        .or_else(State::locate)
}

fn tally(id: &str) -> String {
    format!("fail-{id}")
}

fn failed_since(state: &State, id: &str, since: u64) -> usize {
    state.read(&tally(id)).map_or(0, |body| {
        body.lines()
            .filter(|l| l.parse::<u64>().is_ok_and(|at| at > since))
            .count()
    })
}

fn count(id: &str) {
    if let Some(state) = project_state() {
        let name = tally(id);
        trim(&state, &name);
        state.append_line(&name, &format!("{:010}", handoff::now()));
    }
}

/// The rewrite can lose a failure that a parallel call records meanwhile, so it
/// runs only once in `KEPT` failures.
fn trim(state: &State, name: &str) {
    let Some(body) = state.read(name) else {
        return;
    };
    let lines: Vec<&str> = body.lines().collect();
    if lines.len() >= 2 * KEPT {
        let newest = lines[lines.len() - KEPT..].join("\n");
        state.write(name, &format!("{newest}\n"));
    }
}

/// A failed shell command's error opens with `Exit code N`.
fn exit_code(error: &str) -> Option<u32> {
    let code = error.strip_prefix("Exit code ")?;
    code.split_whitespace().next()?.parse().ok()
}

/// A line that only looks, and ended the way its last look can by design. It
/// only decides which count the failure lands in; in doubt it is not one.
fn probe(command: &str, error: &str, exit: Option<u32>) -> bool {
    if !syntax(command).is_some_and(|line| writes_no_file(&line)) {
        return false;
    }
    let commands = capture::simple_commands(command);
    let Some(looks) = commands
        .iter()
        .map(|words| look(words))
        .collect::<Option<Vec<_>>>()
    else {
        return false;
    };
    let Some(&last) = looks.last() else {
        return false;
    };
    let answered = match last {
        // GNU ls says 2 for a missing path, BSD ls says 1.
        "ls" => matches!(exit, Some(1 | 2)),
        program => exit == Some(1) && (program == "command" || ANSWERS.contains(&program)),
    };
    answered && fits(error, last)
}

/// The program of a simple command that only looks; None for anything else.
fn look(words: &[String]) -> Option<&str> {
    let at = words.iter().position(|w| !w.contains('='))?;
    let program = words[at].rsplit(['/', '\\']).next()?;
    let program = program.trim_end_matches(".exe");
    let looks = match program {
        "command" => matches!(words.get(at + 1).map(String::as_str), Some("-v" | "-V")),
        // With its errors hidden, a failed `cd` would pass for an empty search.
        "cd" => !words.iter().any(|w| w.contains('>')),
        "ls" => true,
        _ => ANSWERS.contains(&program) || COMPANIONS.contains(&program),
    };
    looks.then_some(program)
}

/// Whether the output fits a look that found nothing. A program signs the line
/// that says what went wrong, and the one complaint allowed is `ls` missing a
/// path. `ls` must have made it: its exit alone does not say why. zsh puts a
/// line number after its name, so its complaints are told by how they open.
fn fits(output: &str, last: &str) -> bool {
    let mut missing = false;
    for line in output.lines() {
        let from_zsh = line.starts_with("(eval):") || line.starts_with("zsh:");
        if from_zsh || TROUBLE.iter().any(|t| line.contains(t)) {
            return false;
        }
        match signer(line) {
            Some("ls") if last == "ls" && line.ends_with("No such file or directory") => {
                missing = true;
            }
            Some(_) => return false,
            None => {}
        }
    }
    missing || last != "ls"
}

/// The look or shell that a line names as its author, with or without folders.
fn signer(line: &str) -> Option<&str> {
    let (author, _) = line.split_once(": ")?;
    let name = author.rsplit(['/', '\\']).next()?;
    let name = name.trim_end_matches(".exe");
    let mut known = ANSWERS.iter().chain(&COMPANIONS).chain(&SHELLS);
    (name == "ls" || name == "command" || known.any(|&k| k == name)).then_some(name)
}

/// The line's shell syntax, with quoted text, escapes and comments blanked.
/// None for what cannot be vouched for: a heredoc, an unclosed quote, or a
/// command run inside another (`$(..)`, backticks, parentheses).
fn syntax(command: &str) -> Option<String> {
    let mut line = String::new();
    let mut chars = command.chars();
    while let Some(c) = chars.next() {
        match c {
            '\'' => {
                chars.find(|&c| c == '\'')?;
                line.push('_');
            }
            '"' => {
                skip_double_quoted(&mut chars)?;
                line.push('_');
            }
            '\\' => {
                if chars.next() != Some('\n') {
                    line.push('_');
                }
            }
            '#' if line.is_empty() || line.ends_with([' ', '\t', '\n', ';', '&', '|']) => {
                chars.find(|&c| c == '\n');
                line.push('\n');
            }
            '`' | '(' => return None,
            c => line.push(c),
        }
    }
    (!line.contains("<<")).then_some(line)
}

/// Moves past the closing quote. None without one, or with a command inside.
fn skip_double_quoted(chars: &mut Chars) -> Option<()> {
    let mut before = ' ';
    while let Some(c) = chars.next() {
        match c {
            '"' => return Some(()),
            '`' => return None,
            '(' if before == '$' => return None,
            '\\' => {
                chars.next();
            }
            _ => {}
        }
        before = c;
    }
    None
}

/// Whether every output redirection goes to `/dev/null` or to another stream.
fn writes_no_file(line: &str) -> bool {
    line.match_indices('>').all(|(at, _)| {
        let after = &line[at + 1..];
        // The first `>` of `>>` is judged by the second.
        let stream = after
            .strip_prefix('&')
            .is_some_and(|fd| fd.starts_with(|c: char| c.is_ascii_digit() || c == '-'));
        let target = after
            .trim_start_matches(['&', ' ', '\t'])
            .split([' ', '\t', '\n', ';', '&', '|', '<'])
            .next();
        after.starts_with('>') || stream || target == Some("/dev/null")
    })
}

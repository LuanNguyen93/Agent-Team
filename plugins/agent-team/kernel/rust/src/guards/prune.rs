//! Blocks a `git worktree prune` that would drop worktrees registered by the
//! other side of the same machine. A worktree records its path in the form of
//! the side that made it (`D:\x`, `/mnt/d/x`), so the other side sees it as
//! missing and deletes the link.

use crate::payload::Payload;
use crate::state::{common_dir, foreign_path, git_dir};
use std::path::{Path, PathBuf};

/// Reads a path written by the other side.
type Translate<'a> = &'a dyn Fn(&str) -> Option<PathBuf>;

pub fn check(p: &Payload) -> Option<String> {
    if p.tool() != "Bash" || crate::env_flag("AGENT_TEAM_ALLOW_PRUNE") {
        return None;
    }
    let cwd = match p.cwd() {
        "" => crate::project_root()?,
        cwd => PathBuf::from(cwd),
    };
    judge(p.input("command"), &cwd, &|written| {
        foreign_path(written, cfg!(windows)).map(PathBuf::from)
    })
}

/// The refusal for `command` run in `cwd`, if it needs one.
pub fn judge(command: &str, cwd: &Path, translate: Translate) -> Option<String> {
    // Cheap way out for the calls that are not about this at all.
    if !command.contains("prune") {
        return None;
    }
    // A repository made in a temporary directory is not the one worked in. Any
    // other unknown directory counts as the current one.
    let temporary = |to: &str| to.contains('$') && command.contains("mktemp");
    let mut dir = Some(cwd.to_path_buf());
    let mut outer = Vec::new();
    for words in commands(&without_heredocs(command)) {
        // A subshell's `cd` ends with it.
        match words.first().map(String::as_str) {
            Some("(") => outer.push(dir.clone()),
            Some(")") => dir = outer.pop().unwrap_or(dir),
            _ => {}
        }
        let mut words = words.iter().map(String::as_str).skip_while(|w| leads_in(w));
        let program = words.next().unwrap_or("");
        match program.rsplit(['/', '\\']).next().unwrap_or("") {
            "cd" => {
                if let Some(to) = words.next() {
                    dir = (!temporary(to)).then(|| {
                        let from = dir.unwrap_or_else(|| cwd.to_path_buf());
                        resolve(&from, to, translate).unwrap_or(from)
                    });
                }
            }
            "git" | "git.exe" => {
                let lost = dir
                    .as_ref()
                    .and_then(|dir| pruned_in(words, dir, &temporary, translate))
                    .map(|git| at_risk(&common_dir(&git), translate))
                    .unwrap_or_default();
                if !lost.is_empty() {
                    return Some(refusal(&lost));
                }
            }
            _ => {}
        }
    }
    None
}

/// Words that may stand before the program name.
pub(crate) fn leads_in(word: &str) -> bool {
    let assignment = word.split_once('=').is_some_and(|(name, _)| {
        !name.is_empty() && name.chars().all(|c| c.is_ascii_alphanumeric() || c == '_')
    });
    assignment
        || matches!(
            word,
            "env"
                | "command"
                | "sudo"
                | "time"
                | "nohup"
                | "exec"
                | "if"
                | "then"
                | "do"
                | "!"
                | "{"
        )
}

/// The git directory that `git <words>` would prune, if that is what it does.
fn pruned_in<'a>(
    mut words: impl Iterator<Item = &'a str>,
    cwd: &Path,
    temporary: &dyn Fn(&str) -> bool,
    translate: Translate,
) -> Option<PathBuf> {
    let mut dir = cwd.to_path_buf();
    let mut named = None;
    loop {
        match words.next()? {
            "-C" => {
                let to = words.next()?;
                if temporary(to) {
                    return None;
                }
                dir = resolve(&dir, to, translate).unwrap_or(dir);
            }
            "--git-dir" => named = resolve(&dir, words.next()?, translate),
            "-c" | "--work-tree" | "--namespace" => {
                words.next()?;
            }
            "worktree" => break,
            option if option.starts_with('-') => {
                if let Some(to) = option.strip_prefix("--git-dir=") {
                    named = resolve(&dir, to, translate);
                }
            }
            _ => return None,
        }
    }
    let dry = |w: &str| {
        matches!(w, "--dry-run" | "--help")
            || (w.starts_with('-') && !w.starts_with("--") && w.contains(['n', 'h']))
    };
    if words.next()? != "prune" || words.any(dry) {
        return None;
    }
    named.or_else(|| git_dir(&dir))
}

/// A directory as a shell on either side might write it, if it exists.
/// (Shared, like the tokenizer below, with the test_workers guard.)
pub(crate) fn resolve(base: &Path, written: &str, translate: Translate) -> Option<PathBuf> {
    let literal = base.join(written);
    if literal.is_dir() {
        return Some(literal);
    }
    // Git Bash writes `D:\x` as `/d/x`.
    let msys = || {
        cfg!(windows)
            .then(|| foreign_path(&format!("/mnt{written}"), true))
            .flatten()
            .map(PathBuf::from)
    };
    translate(written).or_else(msys).filter(|p| p.is_dir())
}

/// Registered worktrees that are missing only as written.
fn at_risk(common: &Path, translate: Translate) -> Vec<String> {
    let admins = std::fs::read_dir(common.join("worktrees"));
    admins
        .into_iter()
        .flatten()
        .flatten()
        .filter_map(|entry| {
            let admin = entry.path();
            let written = std::fs::read_to_string(admin.join("gitdir")).ok()?;
            let written = written.trim();
            // Git leaves a locked one alone.
            let lost = !admin.join("locked").exists()
                && !admin.join(written).exists()
                && translate(written).is_some_and(|there| there.exists());
            lost.then(|| entry.file_name().to_string_lossy().into_owned())
        })
        .collect()
}

fn refusal(lost: &[String]) -> String {
    let some: Vec<_> = lost.iter().take(3).map(String::as_str).collect();
    let script = crate::plugin_script("worktree.sh");
    format!(
        "Blocked: `git worktree prune` here would delete the links of {count} worktree(s) that
still exist, such as {names}. Each was made on the other side of this machine
(Windows or WSL), so its path only looks missing from here.

Safe ways:
- remove one you no longer need with `git worktree remove <path>`, from the
  side that made it
- convert them so both sides can read them: bash \"{script}\" repair

If they really are meant to be dropped, the person can set
AGENT_TEAM_ALLOW_PRUNE=1 in the environment this session starts with. This check
runs outside the command, so a prefix on the command has no effect.",
        count = lost.len(),
        names = some.join(", "),
    )
}

/// The command without here-document bodies, which are data, not commands.
pub(crate) fn without_heredocs(command: &str) -> String {
    let lines: Vec<_> = command.lines().collect();
    let mut kept = Vec::new();
    let mut next = 0;
    while let Some(line) = lines.get(next) {
        kept.push(*line);
        next += 1;
        for end in heredoc_ends(line) {
            // Without its end line it was not a here-document (`1<<n`).
            if let Some(at) = lines[next..].iter().position(|l| l.trim_start() == end) {
                next += at + 1;
            }
        }
    }
    kept.join("\n")
}

/// The end words of the here-documents a line opens, in order.
pub(crate) fn heredoc_ends(line: &str) -> Vec<&str> {
    // `<<<` opens a here-string, which has no body.
    let opened = line.split("<<").skip(1).filter(|o| !o.starts_with('<'));
    opened
        .filter_map(|after| {
            let after = after.strip_prefix('-').unwrap_or(after).trim_start();
            let word = match after.chars().next()? {
                quote @ ('\'' | '"') => after[1..].split(quote).next()?,
                _ => after
                    .trim_start_matches('\\')
                    .split(|c: char| c.is_whitespace() || ";|&<>()".contains(c))
                    .next()?,
            };
            Some(word).filter(|w| !w.is_empty())
        })
        .collect()
}

/// The simple commands of a shell line, each as its words. Quoted text stays
/// inside one word, so a message that mentions a command is not one.
pub(crate) fn commands(line: &str) -> Vec<Vec<String>> {
    let mut all = vec![Vec::new()];
    let mut word: Option<String> = None;
    let mut chars = line.chars();
    while let Some(c) = chars.next() {
        match c {
            '\'' => word
                .get_or_insert_default()
                .extend(chars.by_ref().take_while(|c| *c != '\'')),
            '"' => double_quoted(&mut chars, word.get_or_insert_default()),
            '\\' => match chars.next() {
                Some('\n') | None => {}
                Some(next) => word.get_or_insert_default().push(next),
            },
            '#' if word.is_none() => {
                chars.by_ref().find(|c| *c == '\n');
                all.push(Vec::new());
            }
            ' ' | '\t' | '\r' => end_word(&mut all, &mut word),
            ';' | '|' | '&' | '\n' | '`' => {
                end_word(&mut all, &mut word);
                all.push(Vec::new());
            }
            // Subshell bounds stand as commands of their own.
            '(' | ')' => {
                end_word(&mut all, &mut word);
                all.push(vec![c.to_string()]);
                all.push(Vec::new());
            }
            c => word.get_or_insert_default().push(c),
        }
    }
    end_word(&mut all, &mut word);
    all
}

fn end_word(all: &mut [Vec<String>], word: &mut Option<String>) {
    if let (Some(word), Some(last)) = (word.take(), all.last_mut()) {
        last.push(word);
    }
}

fn double_quoted(chars: &mut std::str::Chars, word: &mut String) {
    while let Some(c) = chars.next() {
        match c {
            '"' => return,
            '\\' => word.extend(chars.next()),
            c => word.push(c),
        }
    }
}

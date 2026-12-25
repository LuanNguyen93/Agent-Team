//! Class `runner-unbounded` (skills/tool-discipline): jest and vitest start
//! about one worker per CPU core. One jest run on a 28-core, 32 GB machine held
//! 27 workers of ~435 MB, and several agents testing at once run out of memory.
//! The runners are the project's own, so the cap goes on the call.
//!
//! Conservative on purpose: whatever cannot be read or resolved is allowed. A
//! false refusal costs a turn; a miss costs nothing new.

use crate::guards::prune::{commands, leads_in, resolve, without_heredocs};
use crate::payload::Payload;
use crate::state::foreign_path;
use serde_json::Value;
use std::path::{Path, PathBuf};

/// Flags that bound the pool, matched as prefixes. `--maxConcurrency` does not.
const CAP_FLAGS: [&str; 6] = [
    "--maxWorkers",
    "--max-workers",
    "--runInBand",
    "--run-in-band",
    "--no-file-parallelism",
    "--fileParallelism=false",
];
/// Config keys that bound it.
const CAP_KEYS: [&str; 6] = [
    "maxWorkers",
    "maxForks",
    "maxThreads",
    "singleFork",
    "singleThread",
    "fileParallelism",
];
const CONFIGS: [&str; 17] = [
    "jest.config.js",
    "jest.config.cjs",
    "jest.config.mjs",
    "jest.config.ts",
    "jest.config.json",
    "vitest.config.ts",
    "vitest.config.js",
    "vitest.config.mts",
    "vitest.config.mjs",
    "vitest.config.cjs",
    "vitest.config.cts",
    "vite.config.ts",
    "vite.config.js",
    "vite.config.mts",
    "vite.config.mjs",
    "vite.config.cjs",
    "vite.config.cts",
];
/// These run no tests, so they start no pool.
const INFORMATIONAL: [&str; 8] = [
    "--version",
    "-v",
    "--help",
    "-h",
    "--listTests",
    "--showConfig",
    "--clearCache",
    "--init",
];
/// Options naming the folder a package manager works in.
const DIR_FLAGS: [&str; 4] = ["--prefix", "--dir", "--cwd", "-C"];
/// Options that send a script to other packages, which are not looked up.
const ELSEWHERE: [&str; 7] = [
    "--workspace",
    "--workspaces",
    "--filter",
    "--recursive",
    "-w",
    "-F",
    "-r",
];
/// Commands that change folder, in either shell; PowerShell ignores case.
const CHDIR: [&str; 8] = [
    "cd",
    "chdir",
    "sl",
    "set-location",
    "pushd",
    "push-location",
    "popd",
    "pop-location",
];
const LARGEST_FILE: u64 = 256 * 1024;

#[derive(Debug)]
enum Call<'a> {
    /// The runner is named on the command line, at word `at`.
    Direct { runner: &'static str, at: usize },
    /// The `test` script of a package.
    Script {
        manager: &'a str,
        folder: Option<&'a str>,
    },
}

/// A runner call found on a line, and where it stands there.
struct Seen<'a> {
    call: Call<'a>,
    words: Vec<&'a str>,
    /// Where it runs, or None when the line alone does not say.
    dir: Option<PathBuf>,
    /// Whether nothing follows it on the line.
    last: bool,
}

pub fn check(p: &Payload) -> Option<String> {
    let tool = p.tool();
    let command = p.input("command");
    let may_run = ["jest", "vitest", "npm", "yarn"]
        .iter()
        .any(|w| command.contains(w));
    if !matches!(tool, "Bash" | "PowerShell") || !may_run || command.contains("VITEST_MAX_") {
        return None;
    }
    let cores = std::thread::available_parallelism().map_or(1, |n| n.get()) as u64;
    let workers = crate::env_number("AGENT_TEAM_TEST_WORKERS", (cores / 4).clamp(2, 4));
    if workers == 0 {
        return None;
    }
    let line = if tool == "PowerShell" {
        // `\` only separates folders there.
        without_powershell_text(command).replace('\\', "/")
    } else {
        without_heredocs(command)
    };
    let cwd = match p.cwd() {
        "" => crate::project_root()?,
        cwd => PathBuf::from(cwd),
    };
    let fixes = uncapped(&line, &cwd, workers);
    (!fixes.is_empty()).then(|| refusal(&fixes, cores))
}

/// What to tell each distinct uncapped runner call of the line.
fn uncapped(line: &str, cwd: &Path, workers: u64) -> Vec<String> {
    let mut fixes = Vec::new();
    for seen in calls(&commands(&without_redirections(line)), cwd) {
        let Some(dir) = seen.dir.as_deref() else {
            continue;
        };
        let fix = match seen.call {
            Call::Direct { runner, at } => {
                let home = package_dir(dir).unwrap_or(dir);
                open_pool(runner, at, &seen.words, &[home, dir, cwd])
                    .then(|| direct_advice(runner, &seen.words, workers))
            }
            Call::Script { manager, folder } => {
                script_advice(manager, folder, &seen.words, [dir, cwd], workers)
            }
        };
        fixes.extend(fix.filter(|fix| !fixes.contains(fix)));
    }
    fixes
}

/// A PowerShell command without its here-strings and comments, which are text:
/// an apostrophe in one would end the tokenizer's quote early. A backtick there
/// continues a line or escapes a character, so each such pair goes too.
fn without_powershell_text(command: &str) -> String {
    let mut out = String::with_capacity(command.len());
    let mut rest = command;
    while let Some(c) = rest.chars().next() {
        let taken = if let Some(after) = after_here_string(rest) {
            out.push_str("''");
            rest.len() - after.len()
        } else if let Some(body) = rest.strip_prefix("<#") {
            out.push(' ');
            body.find("#>").map_or(rest.len(), |at| at + 4)
        } else if c == '#' && starts_word(&out) {
            rest.find('\n').unwrap_or(rest.len())
        } else if c == '`' {
            let escaped = &rest[1..];
            let newline = escaped.starts_with(['\r', '\n']);
            out.push(if newline { ' ' } else { '_' });
            let crlf = if escaped.starts_with("\r\n") { 2 } else { 0 };
            1 + escaped.chars().next().map_or(0, char::len_utf8).max(crlf)
        } else if c == '"' {
            let quoted = &rest[..quoted_len(rest, '`')];
            let mut chars = quoted.chars();
            while let Some(c) = chars.next() {
                match c {
                    '`' => drop(chars.next()),
                    c => out.push(c),
                }
            }
            quoted.len()
        } else {
            let len = match c {
                '\'' => quoted_len(rest, '`'),
                c => c.len_utf8(),
            };
            out.push_str(&rest[..len]);
            len
        };
        rest = &rest[taken..];
    }
    out
}

/// What follows the here-string that opens `text`, if one does. Its end mark
/// starts a line; without one, the rest is still inside it.
fn after_here_string(text: &str) -> Option<&str> {
    let after = text.strip_prefix('@')?;
    let quote = after.chars().next().filter(|c| matches!(c, '\'' | '"'))?;
    let body = &after[1..];
    let opened = body.find('\n')?;
    if !body[..opened].trim().is_empty() {
        return None;
    }
    let end = format!("\n{quote}@");
    let at = body[opened..].find(&end);
    Some(at.map_or("", |at| &body[opened + at + end.len()..]))
}

/// The line without its redirections: `commands` would split at the `&` of
/// `2>&1`, though they belong to the call and a flag added after them still
/// reaches it.
fn without_redirections(line: &str) -> String {
    let mut out = String::with_capacity(line.len());
    let mut rest = line;
    while let Some(c) = rest.chars().next() {
        let taken = if c == '>' || rest.starts_with("&>") {
            // A number or `*` before `>` names the stream.
            let stream = out.trim_end_matches(|c: char| c.is_ascii_digit() || c == '*');
            if c == '>' && starts_word(stream) {
                out.truncate(stream.len());
            }
            out.push(' ');
            redirection_len(rest)
        } else {
            let len = match c {
                '\'' | '"' => quoted_len(rest, '\\'),
                '#' if starts_word(&out) => rest.find('\n').unwrap_or(rest.len()),
                '\\' => 1 + rest[1..].chars().next().map_or(0, char::len_utf8),
                '&' if rest.starts_with("&&") => 2,
                c => c.len_utf8(),
            };
            out.push_str(&rest[..len]);
            len
        };
        rest = &rest[taken..];
    }
    out
}

/// Bytes of the redirection that starts `text`: its operator and its target.
fn redirection_len(text: &str) -> usize {
    let after = text.strip_prefix('&').unwrap_or(text);
    let after = after.trim_start_matches('>');
    let after = after.strip_prefix(['&', '|']).unwrap_or(after);
    let mut target = after.trim_start_matches([' ', '\t']);
    while let Some(c) = target.chars().next() {
        if c.is_whitespace() || ";|&()<>`".contains(c) {
            break;
        }
        let len = match c {
            '\'' | '"' => quoted_len(target, '\\'),
            c => c.len_utf8(),
        };
        target = &target[len..];
    }
    text.len() - target.len()
}

/// Bytes of the quoted text that starts `text`, quotes included.
fn quoted_len(text: &str, escape: char) -> usize {
    let mut chars = text.char_indices();
    let Some((_, quote)) = chars.next() else {
        return 0;
    };
    while let Some((at, c)) = chars.next() {
        if c == quote {
            return at + 1;
        }
        if c == escape && quote == '"' {
            chars.next();
        }
    }
    text.len()
}

/// Whether the text written so far ends where a new word would begin.
fn starts_word(before: &str) -> bool {
    let last = before.chars().next_back();
    last.is_none_or(|c| c.is_whitespace() || ";|&()".contains(c))
}

/// The runner calls among the simple commands of a line that starts in `start`.
fn calls<'a>(all: &'a [Vec<String>], start: &Path) -> Vec<Seen<'a>> {
    let data = data(all);
    let last = all.iter().rposition(|words| !words.is_empty());
    let mut dir = Some(start.to_path_buf());
    let mut outer = Vec::new();
    let mut seen = Vec::new();
    for (i, words) in all.iter().enumerate() {
        // A subshell's `cd` ends with it.
        match words.first().map(String::as_str) {
            Some("(") => outer.push(dir.clone()),
            Some(")") => dir = outer.pop().unwrap_or(dir),
            _ => {}
        }
        if data[i] {
            continue;
        }
        let words: Vec<&str> = words.iter().map(String::as_str).collect();
        let words = unwrapped(&words);
        let Some(&program) = words.first() else {
            continue;
        };
        if CHDIR.iter().any(|cd| cd.eq_ignore_ascii_case(program)) {
            dir = changed(dir, program, &words[1..]);
        } else if let Some(call) = call(words) {
            seen.push(Seen {
                call,
                words: words.to_vec(),
                dir: dir.clone(),
                last: last == Some(i),
            });
        }
    }
    seen
}

/// Which entries of a split line are data rather than commands: the patterns of
/// a `case` and the items of an array literal.
fn data(all: &[Vec<String>]) -> Vec<bool> {
    let mut data = vec![false; all.len()];
    // Per open parenthesis, whether it is part of an array literal.
    let mut open: Vec<bool> = Vec::new();
    for (i, words) in all.iter().enumerate() {
        match words.first().map(String::as_str) {
            Some("(") => {
                let before = i.checked_sub(1).and_then(|i| all[i].last());
                let assigned = before.is_some_and(|w| w.ends_with('='));
                open.push(assigned || open.last() == Some(&true));
            }
            // A `)` that nothing opened ends a `case` pattern: `a|b)`.
            Some(")") => {
                if open.pop().is_none() {
                    let alternative = |w: &&Vec<String>| w.len() == 1 && w[0] != ")";
                    let count = all[..i].iter().rev().take_while(alternative).count();
                    data[i - count..i].fill(true);
                }
            }
            _ => data[i] = open.last() == Some(&true),
        }
    }
    data
}

/// The words from the program on: assignments, `env`, `timeout 60` set aside.
fn unwrapped<'a, 'w>(mut words: &'a [&'w str]) -> &'a [&'w str] {
    while let Some((&first, rest)) = words.split_first() {
        if first == "timeout" {
            let value = |w: &&str| w.starts_with(|c: char| c == '-' || c.is_ascii_digit());
            words = &rest[rest.iter().take_while(|w| value(w)).count()..];
        } else if first == "cross-env" || leads_in(first) {
            words = rest;
        } else {
            break;
        }
    }
    words
}

/// Where a `cd` leads, or None when the line alone does not say.
fn changed(dir: Option<PathBuf>, program: &str, args: &[&str]) -> Option<PathBuf> {
    let to = args.iter().find(|a| !a.starts_with('-'))?;
    if program.to_ascii_lowercase().starts_with("pop") || to.contains(['$', '*', '~']) {
        return None;
    }
    moved(&dir?, to)
}

fn moved(from: &Path, to: &str) -> Option<PathBuf> {
    resolve(from, to, &|written| {
        foreign_path(written, cfg!(windows)).map(PathBuf::from)
    })
}

/// The program or package a word names: `./node_modules/.bin/jest.cmd`, `jest@29`.
fn name(word: &str) -> &str {
    let file = word.rsplit(['/', '\\']).next().unwrap_or(word);
    let file = [".cmd", ".exe", ".ps1"]
        .iter()
        .find_map(|ext| file.strip_suffix(ext))
        .unwrap_or(file);
    file.split('@').next().unwrap_or(file)
}

fn runner(word: &str) -> Option<&'static str> {
    match name(word) {
        "jest" | "jest.js" => Some("jest"),
        "vitest" | "vitest.js" | "vitest.mjs" => Some("vitest"),
        _ => None,
    }
}

/// What runner call a simple command makes, if any.
fn call<'a>(words: &[&'a str]) -> Option<Call<'a>> {
    let program = name(words.first()?);
    if runner(words[0]).is_some() {
        return direct(words, 0);
    }
    match program {
        "npx" | "bunx" => direct(words, operand(words, 1, &["-p", "--package", "--prefix"])?),
        "node" => {
            if words.iter().any(|w| matches!(*w, "-e" | "--eval" | "-p")) {
                return None;
            }
            let valued = ["-r", "--require", "--import", "--loader", "--env-file"];
            direct(words, operand(words, 1, &valued)?)
        }
        "npm" | "pnpm" | "yarn" => managed(program, words),
        _ => None,
    }
}

fn direct<'a>(words: &[&str], at: usize) -> Option<Call<'a>> {
    let runner = runner(words.get(at)?)?;
    Some(Call::Direct { runner, at })
}

/// The first word from `from` on that is neither an option nor an option's value.
fn operand(words: &[&str], from: usize, valued: &[&str]) -> Option<usize> {
    let mut at = from;
    while words.get(at)?.starts_with('-') {
        at += if valued.contains(&words[at]) { 2 } else { 1 };
    }
    Some(at)
}

fn managed<'a>(manager: &'a str, words: &[&'a str]) -> Option<Call<'a>> {
    let at = operand(words, 1, &DIR_FLAGS)?;
    let script = match *words.get(at)? {
        "test" | "t" | "tst" => true,
        "run" | "run-script" => words.get(at + 1) == Some(&"test"),
        "exec" | "dlx" => return direct(words, operand(words, at + 1, &[])?),
        // `yarn jest` and `pnpm vitest` run the installed binary.
        _ if manager != "npm" => return direct(words, at),
        _ => false,
    };
    // Past `--` the words belong to the script, not to the manager.
    let own = words.split(|w| *w == "--").next().unwrap_or(words);
    let away = own
        .iter()
        .any(|w| ELSEWHERE.contains(&w.split('=').next().unwrap_or(w)));
    (script && !away).then(|| Call::Script {
        manager,
        folder: option(own, &DIR_FLAGS),
    })
}

/// The value of the first of `flags`, as `--flag value` or `--flag=value`.
fn option<'a>(words: &[&'a str], flags: &[&str]) -> Option<&'a str> {
    words
        .iter()
        .enumerate()
        .find_map(|(at, word)| match word.split_once('=') {
            Some((flag, value)) => flags.contains(&flag).then_some(value),
            None => flags
                .contains(word)
                .then(|| words.get(at + 1).copied())
                .flatten(),
        })
}

fn capped<'a>(runner: &str, words: impl IntoIterator<Item = &'a str>) -> bool {
    words.into_iter().any(|word| {
        // `-w` is `--watch` to vitest.
        let short = runner == "jest"
            && (word == "-i"
                || word.strip_prefix("-w").is_some_and(|n| {
                    n.chars()
                        .all(|c| c.is_ascii_digit() || c == '=' || c == '%')
                }));
        // `--pool=forks` only picks a kind of worker; its options can bound it.
        short
            || CAP_FLAGS.iter().any(|flag| word.starts_with(flag))
            || (word.starts_with("--poolOptions.") && names_a_cap(word))
    })
}

/// Whether this runner call starts a pool that neither its words nor a config
/// in one of `folders` bounds.
fn open_pool(runner: &str, at: usize, words: &[&str], folders: &[&Path]) -> bool {
    let runs_nothing = words.iter().any(|w| INFORMATIONAL.contains(w))
        || (runner == "vitest" && matches!(words.get(at + 1), Some(&"list" | &"init")));
    !runs_nothing
        && !capped(runner, forwarded(words).iter().copied())
        && !folders.iter().any(|folder| configured(folder, words))
        && !(runner == "vitest" && folders.iter().any(|folder| configured_above(folder)))
}

/// The words a runner can receive: npm keeps the flags before `--` for itself,
/// both for `exec` and for a script.
fn forwarded<'s, 'w>(words: &'s [&'w str]) -> &'s [&'w str] {
    if words.first().is_none_or(|w| name(w) != "npm") {
        return words;
    }
    let at = words.iter().position(|w| *w == "--");
    at.map_or(&[], |at| &words[at + 1..])
}

/// What to tell a `test` script call whose runner nothing bounds.
fn script_advice(
    manager: &str,
    folder: Option<&str>,
    words: &[&str],
    [dir, start]: [&Path; 2],
    workers: u64,
) -> Option<String> {
    if words.iter().any(|w| INFORMATIONAL.contains(w)) {
        return None;
    }
    let dir = match folder {
        Some(folder) => moved(dir, folder)?,
        None => dir.to_path_buf(),
    };
    let home = package_dir(&dir)?;
    let script = without_redirections(manifest(home)?["scripts"]["test"].as_str()?);
    let all = commands(&script);
    let mut inside = calls(&all, home);
    inside.retain(|seen| matches!(seen.call, Call::Direct { .. }));
    // What follows `<manager> test` lands at the end of the script, and only there.
    let appends =
        matches!(inside.as_slice(), [only] if only.last && takes_more(&script, &only.words));
    let runner = inside.iter().find_map(|seen| {
        let Call::Direct { runner, at } = seen.call else {
            return None;
        };
        let mut given = seen.words.clone();
        if appends {
            given.extend_from_slice(forwarded(words));
        }
        let folders = [home, seen.dir.as_deref()?, start];
        open_pool(runner, at, &given, &folders).then_some(runner)
    })?;
    Some(if appends {
        appended_advice(manager, runner, workers)
    } else {
        unreached_advice(manager, runner, workers)
    })
}

/// Whether text added after the script would still be the runner's arguments.
fn takes_more(script: &str, runner_words: &[&str]) -> bool {
    !script.contains('#')
        && !script.trim_end().ends_with([';', '&', '|'])
        && !runner_words.contains(&"--")
}

/// The package a command run in `dir` uses, looked for no further up than the
/// repository.
fn package_dir(dir: &Path) -> Option<&Path> {
    for folder in dir.ancestors() {
        if folder.join("package.json").is_file() {
            return Some(folder);
        }
        if folder.join(".git").exists() {
            break;
        }
    }
    None
}

fn manifest(home: &Path) -> Option<Value> {
    let text = read(&home.join("package.json"))?;
    serde_json::from_str(text.trim_start_matches('\u{feff}')).ok()
}

/// A file's text: empty when there is none, None when it cannot be judged.
fn read(path: &Path) -> Option<String> {
    match std::fs::metadata(path) {
        Err(_) => Some(String::new()),
        // A device such as `/dev/zero` reports no size and never ends.
        Ok(file) if !file.is_file() || file.len() > LARGEST_FILE => None,
        Ok(_) => std::fs::read_to_string(path).ok(),
    }
}

fn names_a_cap(text: &str) -> bool {
    CAP_KEYS.iter().any(|key| text.contains(key))
}

/// Whether a config of the package, or one the call names, bounds the pool. A
/// config that cannot be judged counts as doing so.
fn configured(home: &Path, words: &[&str]) -> bool {
    let named = option(words, &["-c", "--config"]);
    let in_manifest = if home.join("package.json").is_file() {
        manifest(home).is_none_or(|m| names_a_cap(&m["jest"].to_string()))
    } else {
        false
    };
    in_manifest || capped_file(home, CONFIGS.into_iter().chain(named))
}

/// Whether one of these files of `folder` bounds the pool, or cannot be judged.
fn capped_file<'a>(folder: &Path, files: impl IntoIterator<Item = &'a str>) -> bool {
    files
        .into_iter()
        .any(|file| read(&folder.join(file)).is_none_or(|text| names_a_cap(&text)))
}

/// Vitest looks for its config upwards, so one higher in the repository bounds
/// a run from a subfolder. Outside a repository nothing above is read.
fn configured_above(dir: &Path) -> bool {
    let Some(top) = dir.ancestors().position(|f| f.join(".git").exists()) else {
        return false;
    };
    let own = CONFIGS.into_iter().filter(|file| file.starts_with("vite"));
    dir.ancestors()
        .take(top + 1)
        .any(|folder| capped_file(folder, own.clone()))
}

/// A direct call of the runner, built from fixed words only.
fn example(runner: &str, workers: u64) -> String {
    // A bare `vitest` watches, so its example says `run`.
    let run = if runner == "vitest" { " run" } else { "" };
    format!("npx {runner}{run} --maxWorkers={workers}")
}

// The advice never retypes the user's command: quotes, pipes and assignments
// would be lost on the way.
fn direct_advice(runner: &str, words: &[&str], workers: u64) -> String {
    let example = example(runner, workers);
    if words.first().is_some_and(|w| name(w) == "npm") {
        return format!(
            "`npm exec` keeps flags for itself: add `--maxWorkers={workers}` after a `--`, or use npx
with the same {runner} arguments:
  {example}"
        );
    }
    let place = if words.contains(&"--") {
        " (before any `--`)"
    } else {
        ""
    };
    format!(
        "Add `--maxWorkers={workers}` to the {runner} call{place} and keep the rest of the command unchanged.
For example:
  {example}"
    )
}

fn appended_advice(manager: &str, runner: &str, workers: u64) -> String {
    let test = match manager {
        "npm" => "npm test --",
        // Yarn and pnpm can pass a `--` on to the runner; pnpm needs `run`.
        "pnpm" => "pnpm run test",
        _ => "yarn test",
    };
    format!(
        "Add `--maxWorkers={workers}` to the {runner} call: the `test` script ends with it, so arguments
reach it. Keep the rest of the command unchanged. For example:
  {test} --maxWorkers={workers}"
    )
}

fn unreached_advice(manager: &str, runner: &str, workers: u64) -> String {
    let example = example(runner, workers);
    format!(
        "A flag added after `{manager} test` would not cap {runner}: the `test` script does not end
with that one call. Do one of these, and `{manager} test` passes after the first two:
- set `maxWorkers` in the jest/vitest config;
- put `--maxWorkers={workers}` on the runner inside the `test` script;
- or call the runner directly, from the package folder:
  {example}"
    )
}

fn refusal(fixes: &[String], cores: u64) -> String {
    let fixes = fixes.join("\n\n");
    format!(
        "Blocked (runner-unbounded): the test runner would start about one worker per CPU core
({cores} here) at several hundred MB each, and test runs side by side run the
machine out of memory.

{fixes}

All tests still run; only the number of workers changes. The durable fix is
setting `maxWorkers` in the project's jest or vitest config."
    )
}

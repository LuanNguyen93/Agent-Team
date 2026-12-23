//! One record per session in the project's git directory, so that a session on
//! the other side of the same machine (Windows, WSL), or beside this one, can
//! be told what it did without anyone explaining it again (docs/adr/0011).

use crate::payload::Payload;
use crate::state::{common_dir, git_dir, State};
use crate::transcript::records_from;
use serde_json::{json, Value};
use std::path::{Path, PathBuf};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

const KEPT_REQUESTS: usize = 3;
pub(super) const REQUEST_CHARS: usize = 500;
const REPLY_CHARS: usize = 1500;
const KEPT: Duration = Duration::from_secs(30 * 86_400);

/// Where this project's records are, and the git directory of this checkout.
pub(super) fn locate() -> Option<(PathBuf, PathBuf)> {
    let git = git_dir(&crate::project_root()?)?;
    Some((common_dir(&git).join("agent-team").join("handoff"), git))
}

/// A session id names a file, so anything else is refused.
pub(super) fn file_name(session: &str, extension: &str) -> Option<String> {
    let safe = session != "nosession"
        && session
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_');
    safe.then(|| format!("{session}.{extension}"))
}

pub fn on_stop(p: &Payload) {
    if p.agent_id().is_none() {
        record(p);
    }
}

fn record(p: &Payload) -> Option<()> {
    let log = Log::open(p)?;
    let mut said = log.said();
    if let Some(transcript) = p.transcript() {
        read_turn(transcript, &mut said, false)?;
    }
    log.save(p, said, p.last_reply(), p.transcript(), None, None)
}

/// What the part of a transcript not yet read holds.
#[derive(Default)]
pub(super) struct Turn {
    /// The last thing typed, unclipped.
    pub request: Option<String>,
    /// The last thing the model said after it, when asked for.
    pub progress: String,
}

/// Adds what was typed since the last read to `said`. None for a headless run,
/// which would crowd out the person's own sessions.
pub(super) fn read_turn(transcript: &Path, said: &mut Said, progress: bool) -> Option<Turn> {
    said.rewind_if_replaced(transcript);
    let mut scripted = false;
    let mut turn = Turn::default();
    // Tool results are the bulk of the file and hold neither.
    let wanted = |l: &str| {
        (l.contains("\"user\"") && !l.contains("\"tool_result\""))
            || l.contains("\"queued_command\"")
            || (progress && l.contains("\"assistant\""))
    };
    let read = records_from(transcript, said.offset, wanted, |r| {
        scripted |= is_scripted(r);
        if let Some(request) = typed_request(r) {
            said.ask(&request);
            turn.request = Some(request);
            turn.progress.clear();
        } else if let Some(text) = model_text(r).filter(|_| progress) {
            turn.progress = text;
        }
    });
    said.offset = read.unwrap_or(said.offset);
    (!scripted || turn.request.is_some()).then_some(turn)
}

/// The words of the model's own turn. Not a subagent's, and not the error the
/// harness writes in the model's name.
fn model_text(r: &Value) -> Option<String> {
    let flagged = ["isSidechain", "isApiErrorMessage"]
        .iter()
        .any(|flag| r[*flag] == true);
    if flagged || r["type"] != "assistant" {
        return None;
    }
    let blocks = r["message"]["content"].as_array()?;
    let texts: Vec<_> = blocks.iter().filter_map(|b| b["text"].as_str()).collect();
    Some(texts.join("\n")).filter(|t| !t.trim().is_empty())
}

/// What a session's transcript has said up to byte `offset`.
pub(super) struct Said {
    first: String,
    requests: Vec<String>,
    pub offset: u64,
}

impl Said {
    /// Shorter than what was read: the file was replaced.
    pub fn rewind_if_replaced(&mut self, transcript: &Path) {
        if std::fs::metadata(transcript).is_ok_and(|m| m.len() < self.offset) {
            self.offset = 0;
            self.requests.clear();
        }
    }

    pub fn latest(&self) -> Option<&str> {
        self.requests.last().map(String::as_str)
    }

    pub fn ask(&mut self, request: &str) {
        let request = clip(request, REQUEST_CHARS);
        if self.first.is_empty() {
            self.first.clone_from(&request);
        }
        self.requests.push(request);
        if self.requests.len() > KEPT_REQUESTS {
            self.requests.remove(0);
        }
    }
}

/// One session's record on disk, whichever harness ran it.
pub(super) struct Log {
    name: String,
    dir: PathBuf,
    git: PathBuf,
    records: State,
    /// The last record, which says how far the transcript has been read.
    pub old: Value,
}

impl Log {
    pub fn open(p: &Payload) -> Option<Self> {
        let name = file_name(p.session(), "json")?;
        let (dir, git) = locate()?;
        let records = State::at(dir.clone())?;
        let old: Value = records
            .read(&name)
            .and_then(|r| serde_json::from_str(&r).ok())
            .unwrap_or_default();
        Some(Log {
            name,
            dir,
            git,
            records,
            old,
        })
    }

    pub fn said(&self) -> Said {
        Said {
            first: self.old["first"].as_str().unwrap_or("").to_string(),
            requests: strings(&self.old["requests"]),
            offset: self.old["offset"].as_u64().unwrap_or(0),
        }
    }

    /// `harness` is left out of Claude's records, and `open` once the turn
    /// has ended.
    pub fn save(
        &self,
        p: &Payload,
        said: Said,
        reply: &str,
        transcript: Option<&Path>,
        harness: Option<&str>,
        open: Option<Value>,
    ) -> Option<()> {
        // An empty turn is still saved when it closes one that was open.
        let nothing = said.requests.is_empty() && reply.trim().is_empty();
        if nothing && open.is_none() && self.old["open"].is_null() {
            return None;
        }
        let mut body = json!({
            "session": p.session(),
            "updated": now(),
            "env": environment(),
            "cwd": p.cwd(),
            "branch": branch(&self.git),
            "first": said.first,
            "requests": said.requests,
            "reply": clip(reply, REPLY_CHARS),
            "transcript": transcript,
            "offset": said.offset,
        });
        if let Some(harness) = harness {
            body["harness"] = json!(harness);
        }
        if let Some(open) = open {
            body["open"] = open;
        }
        prune(&self.dir);
        self.records
            .write(&self.name, &body.to_string())
            .then_some(())
    }
}

/// Drops records, and writes cut short, that nothing will read again.
pub(super) fn prune(dir: &Path) {
    for file in std::fs::read_dir(dir).into_iter().flatten().flatten() {
        let path = file.path();
        let ours = path.extension().is_some_and(|e| {
            ["json", "tmp", "touched", "taken", "told"]
                .iter()
                .any(|o| e == *o)
        });
        let modified = file.metadata().and_then(|m| m.modified());
        if ours && modified.is_ok_and(|m| m.elapsed().is_ok_and(|age| age > KEPT)) {
            let _ = std::fs::remove_file(path);
        }
    }
}

/// Blocks and records the harness writes in the user's name.
const INJECTED: [&str; 7] = [
    "<task-notification",
    "<local-command-",
    "<command-name>",
    "<bash-",
    "<system-reminder",
    "<ide_",
    "[Request interrupted",
];

/// A program's run, such as `claude -p`. Not `promptSource: "sdk"`: the desktop
/// app sets that on what a person types too.
fn is_scripted(r: &Value) -> bool {
    r["entrypoint"]
        .as_str()
        .is_some_and(|e| e.starts_with("sdk"))
}

/// What the person typed, if this transcript record holds it. Tool results,
/// meta records, compaction summaries, notifications and peer messages share
/// the user role. A message sent mid-turn is stored as an attachment instead.
fn typed_request(r: &Value) -> Option<String> {
    let flagged = ["isMeta", "isCompactSummary", "isSidechain"]
        .iter()
        .any(|flag| r[*flag] == true);
    let (origin, content) = match r["type"].as_str()? {
        "user" => (&r["origin"], &r["message"]["content"]),
        "attachment" if r["attachment"]["type"] == "queued_command" => {
            (&r["attachment"]["origin"], &r["attachment"]["prompt"])
        }
        _ => return None,
    };
    // Older sessions record no origin.
    let scripted = is_scripted(r);
    if flagged || scripted || origin["kind"].as_str().is_some_and(|k| k != "human") {
        return None;
    }
    let text = match content {
        Value::String(s) => Some(s.as_str()).filter(typed)?.to_string(),
        Value::Array(blocks) => {
            let texts = blocks.iter().filter_map(|b| b["text"].as_str());
            texts.filter(typed).collect::<Vec<_>>().join("\n")
        }
        _ => return None,
    };
    request_of(&text)
}

/// Did a person write this block, rather than the harness in their name?
pub(super) fn typed(text: &&str) -> bool {
    !INJECTED
        .iter()
        .any(|tag| text.trim_start().starts_with(tag))
}

/// The request in a typed text, if it holds one.
pub(super) fn request_of(text: &str) -> Option<String> {
    let text = Some(text).filter(typed)?.to_string();
    let text = slash_command(&text).unwrap_or(text);
    Some(text.trim().to_string()).filter(|t| !t.is_empty())
}

/// A typed slash command is stored as markup. A local one (`/model`) puts the
/// name first and asks nothing of the agent, so `INJECTED` drops it.
fn slash_command(text: &str) -> Option<String> {
    if !text.starts_with("<command-message>") {
        return None;
    }
    let tag = |name: &str| {
        let rest = text.split_once(&format!("<{name}>"))?.1;
        Some(rest.split_once(&format!("</{name}>"))?.0)
    };
    let args = tag("command-args").unwrap_or("");
    Some(format!("{} {args}", tag("command-name")?))
}

pub(super) fn strings(list: &Value) -> Vec<String> {
    let items = list.as_array().into_iter().flatten();
    items
        .filter_map(|v| v.as_str().map(str::to_string))
        .collect()
}

/// At most `max` characters, keeping the start and the end: a report leads
/// with its outcome and closes with what is left to do.
pub(crate) fn clip(text: &str, max: usize) -> String {
    let text = text.trim();
    let len = text.chars().count();
    if len <= max {
        return text.to_string();
    }
    let head = max / 3;
    let tail = max - head - 5;
    let mut out: String = text.chars().take(head).collect();
    out.push_str(" ... ");
    out.extend(text.chars().skip(len - tail));
    out
}

pub(super) fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |d| d.as_secs())
}

pub(super) fn environment() -> &'static str {
    if cfg!(windows) {
        "Windows"
    } else if cfg!(target_os = "macos") {
        "macOS"
    } else if std::fs::read_to_string("/proc/sys/kernel/osrelease")
        .is_ok_and(|r| r.to_ascii_lowercase().contains("microsoft"))
    {
        "WSL"
    } else {
        "Linux"
    }
}

/// The checked-out branch, or the commit when HEAD is detached.
pub(super) fn branch(git: &Path) -> String {
    let head = std::fs::read_to_string(git.join("HEAD")).unwrap_or_default();
    let head = head.trim();
    match head.strip_prefix("ref: refs/heads/") {
        Some(name) => name.to_string(),
        None => head.chars().take(12).collect(),
    }
}

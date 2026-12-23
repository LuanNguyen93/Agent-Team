//! The fields the guards read from a hook payload. A missing or mistyped field
//! reads as empty, never as an error.

use serde_json::Value;
use std::path::{Path, PathBuf};

pub struct Payload {
    root: Value,
}

impl Payload {
    pub fn parse(raw: &[u8]) -> Option<Self> {
        let root: Value = serde_json::from_slice(raw).ok()?;
        root.is_object().then_some(Payload { root })
    }

    fn field(&self, name: &str) -> &str {
        self.root[name].as_str().unwrap_or("")
    }

    pub fn tool(&self) -> &str {
        self.field("tool_name")
    }

    pub fn input(&self, name: &str) -> &str {
        self.root["tool_input"][name].as_str().unwrap_or("")
    }

    pub fn input_flag(&self, name: &str) -> bool {
        self.root["tool_input"][name].as_bool().unwrap_or(false)
    }

    pub fn cwd(&self) -> &str {
        self.field("cwd")
    }

    pub fn last_reply(&self) -> &str {
        self.field("last_assistant_message")
    }

    pub fn prompt(&self) -> &str {
        self.field("prompt")
    }

    pub fn error(&self) -> &str {
        self.field("error")
    }

    pub fn interrupted(&self) -> bool {
        self.root["is_interrupt"].as_bool().unwrap_or(false)
    }

    /// What a Bash call that exited 0 printed.
    pub fn output(&self) -> &str {
        self.root["tool_response"]["stdout"].as_str().unwrap_or("")
    }

    /// Names the context this event belongs to: a subagent, or the session.
    pub fn context(&self) -> &str {
        self.agent_id().unwrap_or_else(|| self.session())
    }

    pub fn session(&self) -> &str {
        match self.field("session_id") {
            "" => "nosession",
            id => id,
        }
    }

    /// Present only inside a subagent invocation (HARNESS-NOTES section 11).
    pub fn agent_id(&self) -> Option<&str> {
        Some(self.field("agent_id")).filter(|id| !id.is_empty())
    }

    pub fn transcript(&self) -> Option<&Path> {
        Some(self.field("transcript_path"))
            .filter(|p| !p.is_empty())
            .map(Path::new)
    }

    /// Per-session state key. Falls back to a shared one rather than turning
    /// the guard off, since some harness builds omit `transcript_path`.
    pub fn transcript_key(&self) -> &str {
        match self.field("transcript_path").rsplit(['/', '\\']).next() {
            None | Some("") => "unknown",
            Some(name) => name,
        }
    }

    /// The transcript of the context making this call. Inside a subagent
    /// `transcript_path` names the PARENT's file (HARNESS-NOTES section 15);
    /// the subagent's own is `<session>/subagents/agent-<id>.jsonl` beside it.
    /// None when that file is missing: the parent's size says nothing about it.
    pub fn own_transcript(&self) -> Option<PathBuf> {
        let parent = self.transcript()?;
        let Some(id) = self.agent_id() else {
            return Some(parent.to_path_buf());
        };
        let session = match self.field("session_id") {
            "" => parent.file_stem()?.to_str()?,
            s => s,
        };
        let dir = parent.parent()?.join(session).join("subagents");
        let exact = dir.join(format!("agent-{id}.jsonl"));
        if exact.is_file() {
            return Some(exact);
        }
        // A harness that prefixes the file differently still resolves.
        let suffix = format!("{id}.jsonl");
        std::fs::read_dir(dir)
            .ok()?
            .flatten()
            .filter(|f| f.file_name().to_string_lossy().ends_with(&suffix))
            .max_by_key(|f| f.metadata().and_then(|m| m.modified()).ok())
            .map(|f| f.path())
    }
}

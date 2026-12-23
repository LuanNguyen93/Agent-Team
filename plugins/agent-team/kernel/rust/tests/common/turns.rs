//! Claude's turn events and the records they leave.

use super::{Env, Out};
use serde_json::{json, Value};
use std::fs;
use std::path::{Path, PathBuf};
use std::time::SystemTime;

pub const LIMIT: &str = "You've hit your weekly limit · resets Dec 26, 11pm";

pub fn typed(text: &str) -> Value {
    json!({"type": "user", "origin": {"kind": "human"},
        "message": {"role": "user", "content": text}})
}

pub fn assistant(text: &str) -> Value {
    json!({"type": "assistant",
        "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}})
}

pub fn now() -> u64 {
    let since = SystemTime::now().duration_since(SystemTime::UNIX_EPOCH);
    since.unwrap().as_secs()
}

impl Env {
    pub fn record_path(&self, session: &str) -> PathBuf {
        self.state("handoff").join(format!("{session}.json"))
    }

    pub fn record(&self, session: &str) -> Value {
        serde_json::from_slice(&fs::read(self.record_path(session)).unwrap()).unwrap()
    }

    pub fn save_record(&self, session: &str, body: &Value) {
        fs::create_dir_all(self.state("handoff")).unwrap();
        fs::write(self.record_path(session), body.to_string()).unwrap();
    }

    pub fn prompt(&self, session: &str, transcript: &Path, text: &str) -> Out {
        self.prompt_env(session, transcript, text, &[])
    }

    pub fn prompt_env(&self, session: &str, t: &Path, text: &str, env: &[(&str, &str)]) -> Out {
        let payload = json!({"session_id": session, "transcript_path": t, "cwd": self.proj,
            "prompt": text, "hook_event_name": "UserPromptSubmit"});
        self.run_env("UserPromptSubmit", &payload, env)
    }

    pub fn stop(&self, session: &str, transcript: &Path, reply: &str) -> Out {
        let payload = json!({"session_id": session, "transcript_path": transcript,
            "cwd": self.proj, "hook_event_name": "Stop", "last_assistant_message": reply});
        self.run("Stop", &payload)
    }

    pub fn failure(&self, session: &str, transcript: &Path) -> Value {
        json!({"session_id": session, "transcript_path": transcript, "cwd": self.proj,
            "hook_event_name": "StopFailure", "error": "rate_limit",
            "last_assistant_message": LIMIT})
    }

    pub fn cut_off(&self, session: &str, transcript: &Path) -> Out {
        self.run("StopFailure", &self.failure(session, transcript))
    }
}

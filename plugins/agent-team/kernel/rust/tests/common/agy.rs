//! Antigravity payloads, shaped like the ones observed on agy 1.6.1.

use super::{Env, Out};
use serde_json::{json, Value};

pub const ROOT: &str = "1b88b752-dac1-4a54-abfe-b3fa45dd4744";
pub const CHILD: &str = "9e4c56b6-263f-4d03-9ae8-e1e7ed4b4d47";

impl Env {
    /// A payload of the root conversation unless `conversation` says otherwise.
    pub fn payload(&self, conversation: &str, extra: Value) -> Value {
        let mut p = json!({"conversationId": conversation, "rootConversationId": ROOT,
            "cwd": self.proj, "workspacePaths": [self.proj], "lastUserInput": "",
            "modelName": "gemini", "transcriptPath": self.root.join("none.jsonl")});
        for (k, v) in extra.as_object().unwrap() {
            p[k] = v.clone();
        }
        p
    }

    /// Runs the event and reads the one JSON object it must answer with.
    pub fn answer(&self, event: &str, payload: &Value) -> Value {
        json_of(self.agy(event, &payload.to_string(), &[]))
    }
}

pub fn json_of(out: Out) -> Value {
    assert_eq!(out.code, 0, "stderr: {}", out.stderr);
    let v: Value = serde_json::from_str(&out.stdout)
        .unwrap_or_else(|e| panic!("not one JSON value ({e}): {:?}", out.stdout));
    assert!(v.is_object(), "{v}");
    v
}

pub fn call(name: &str, args: Value) -> Value {
    json!({"toolCall": {"id": "call_1", "name": name, "args": args}, "stepIdx": 1})
}

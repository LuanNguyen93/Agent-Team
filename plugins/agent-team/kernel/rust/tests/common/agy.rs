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

impl Env {
    /// What the conversation's next model call is told, "" for nothing.
    pub fn told(&self, conversation: &str) -> String {
        self.told_env(conversation, 1, &[])
    }

    pub fn told_env(&self, conversation: &str, invocation: u64, env: &[(&str, &str)]) -> String {
        let p = self.payload(conversation, json!({"invocationNum": invocation}));
        let v = json_of(self.agy("PreInvocation", &p.to_string(), env));
        if v == json!({}) {
            return String::new();
        }
        assert_eq!(v.as_object().unwrap().len(), 1, "{v}");
        let steps = v["injectSteps"].as_array().expect("injectSteps");
        assert_eq!(steps.len(), 1, "{v}");
        steps[0]["ephemeralMessage"].as_str().unwrap().to_string()
    }

    /// A tool event of `conversation`, which must answer `{}`.
    pub fn tool_event(&self, event: &str, conversation: &str, extra: Value) {
        let p = self.payload(conversation, extra);
        assert_eq!(self.answer(event, &p), json!({}), "{event} {p}");
    }

    /// A conversation that is its own root: another session on the project.
    pub fn other_root(&self, conversation: &str, extra: Value) -> Value {
        let mut p = self.payload(conversation, extra);
        p["rootConversationId"] = json!(conversation);
        p
    }
}

pub fn step(kind: &str, content: &str) -> Value {
    json!({"step_index": 0, "source": "MODEL", "type": kind, "status": "DONE",
        "created_at": "2026-12-01T00:00:00Z", "content": content})
}

pub fn asked(text: &str) -> Value {
    let content = format!(
        "<USER_REQUEST>\n{text}\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\n\
         The current local time is noon.\n</ADDITIONAL_METADATA>"
    );
    step("USER_INPUT", &content)
}

pub fn said(text: &str) -> Value {
    step("PLANNER_RESPONSE", text)
}

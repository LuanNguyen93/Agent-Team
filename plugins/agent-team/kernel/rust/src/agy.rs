//! Antigravity mode: `agent-team-hook agy <Event>`. Turns its camelCase payload
//! into the Claude one, so that the same guards judge it, and answers in its
//! JSON. The answer is always one object, `{}` for nothing to say: unknown keys
//! make Antigravity drop the whole of it, and "allow" would approve the call.

use crate::guards::{attribution, prune};
use crate::payload::Payload;
use serde_json::{json, Value};

pub const NOTHING: &str = "{}";

pub fn run(event: &str, raw: &[u8]) -> String {
    answer(event, raw).map_or_else(|| NOTHING.to_string(), |v| v.to_string())
}

fn answer(event: &str, raw: &[u8]) -> Option<Value> {
    let call: Value = serde_json::from_slice(raw).ok()?;
    // The process runs in the plugin folder, so the payload must say where.
    let cwd = call["cwd"]
        .as_str()
        .filter(|c| !c.is_empty())
        .or_else(|| call["workspacePaths"][0].as_str())?;
    let payload = translate(&call, cwd)?;
    match event {
        "PreToolUse" => deny(&payload),
        _ => None,
    }
}

/// The tool call under Claude's names. Only commands are judged so far.
fn translate(call: &Value, cwd: &str) -> Option<Payload> {
    let tool = &call["toolCall"];
    if tool["name"] != "run_command" {
        return None;
    }
    let root = json!({"tool_name": "Bash", "cwd": cwd,
        "tool_input": {"command": tool["args"]["CommandLine"]}});
    Payload::parse(root.to_string().as_bytes())
}

fn deny(p: &Payload) -> Option<Value> {
    let mut blocks: Vec<String> = attribution::check(p).into_iter().collect();
    blocks.extend(prune::check(p));
    (!blocks.is_empty()).then(|| json!({"decision": "deny", "reason": blocks.join("\n\n")}))
}

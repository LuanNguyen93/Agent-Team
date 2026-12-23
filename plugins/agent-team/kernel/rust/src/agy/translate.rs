//! An Antigravity payload under Claude's names.

use super::outcome::{self, Outcome};
use crate::payload::Payload;
use serde_json::{json, Value};
use std::path::Path;

const EDIT_TOOLS: [&str; 5] = [
    "edit_file",
    "write_file",
    "write_to_file",
    "replace_file_content",
    "multi_replace_file_content",
];

pub struct Call {
    pub payload: Payload,
    /// Who the notes are for: the root conversation or one of its subagents.
    pub conversation: String,
    pub outcome: Outcome,
    /// The model call that begins a user turn.
    pub starts_turn: bool,
}

impl Call {
    /// None when nothing says which project this is: the process runs in the
    /// plugin folder.
    pub fn read(raw: &Value) -> Option<Self> {
        let text = |name: &str| raw[name].as_str().filter(|s| !s.is_empty());
        let cwd = text("cwd").or_else(|| raw["workspacePaths"][0].as_str())?;
        let conversation = text("conversationId").unwrap_or("");
        let root = text("rootConversationId").unwrap_or(conversation);
        let mut fields = json!({"session_id": root, "cwd": cwd,
            "prompt": text("lastUserInput").unwrap_or("")});
        if conversation != root {
            fields["agent_id"] = json!(conversation);
        }
        set_project(raw, cwd);
        let tool = &raw["toolCall"];
        let args = &tool["args"];
        let error = text("error").unwrap_or("");
        let mut outcome = match error {
            "" => Outcome::Passed,
            _ => Outcome::Failed,
        };
        match tool["name"].as_str() {
            Some("run_command") => {
                fields["tool_name"] = json!("Bash");
                fields["tool_input"] = json!({"command": args["CommandLine"]});
                let result = text("result").unwrap_or("");
                outcome = outcome::of_command(result, error);
                if outcome == Outcome::Failed {
                    fields["error"] = json!(format!("{error}\n{result}").trim());
                } else {
                    fields["tool_response"] = json!({"stdout": result});
                }
            }
            Some(name) if EDIT_TOOLS.contains(&name) => {
                let file = args["Path"].as_str().or(args["TargetFile"].as_str())?;
                fields["tool_name"] = json!("Edit");
                fields["tool_input"] = json!({"file_path": Path::new(cwd).join(file)});
            }
            _ => {}
        }
        Some(Call {
            payload: Payload::parse(fields.to_string().as_bytes())?,
            conversation: conversation.to_string(),
            outcome,
            starts_turn: raw["invocationNum"].as_u64() == Some(0),
        })
    }
}

/// Names the project for every guard: the innermost workspace holding `cwd`. Only while
/// the process has a single thread.
fn set_project(raw: &Value, cwd: &str) {
    std::env::set_var("CLAUDE_PROJECT_DIR", project(raw, cwd));
}

fn project<'a>(raw: &'a Value, cwd: &'a str) -> &'a str {
    let workspaces = raw["workspacePaths"].as_array().into_iter().flatten();
    workspaces
        .filter_map(Value::as_str)
        .filter(|w| holds(w, cwd))
        .max_by_key(|w| w.len())
        .unwrap_or(cwd)
}

/// Is `path` the workspace or under it? Drive paths differ in case and slashes
/// between the two fields.
fn holds(workspace: &str, path: &str) -> bool {
    let plain = |p: &str| match p.as_bytes().get(1) {
        Some(b':') => p.replace('\\', "/").to_lowercase(),
        _ => p.to_string(),
    };
    let (workspace, path) = (plain(workspace), plain(path));
    !workspace.is_empty() && Path::new(&path).starts_with(&workspace)
}

#[cfg(test)]
mod tests {
    use super::{holds, project};
    use serde_json::json;

    #[test]
    fn a_workspace_holds_what_is_under_it() {
        assert!(holds("/w/app", "/w/app"));
        assert!(holds("/w/app/", "/w/app/src"));
        assert!(!holds("/w/app", "/w/app2"));
        assert!(!holds("/w/App", "/w/app"));
        assert!(!holds("", "/w/app"));
    }

    #[test]
    fn the_deepest_workspace_is_the_project() {
        let raw = json!({"workspacePaths": ["/w", "/w/app", "/x"]});
        assert_eq!(project(&raw, "/w/app/src"), "/w/app");
        assert_eq!(project(&raw, "/y"), "/y");
    }

    #[test]
    fn drive_paths_ignore_case_and_the_kind_of_slash() {
        assert!(holds("d:\\Work\\App", "D:/work/app/src"));
        assert!(!holds("D:\\work\\app", "D:\\work\\app2"));
        assert!(!holds("C:\\work", "D:\\work"));
    }
}

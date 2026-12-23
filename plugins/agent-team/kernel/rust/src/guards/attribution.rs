//! Blocks a commit, tag or PR command whose message credits a tool. Doctrine:
//! skills/quality-gates/SKILL.md, "Atomic commits". The Antigravity edition
//! enforces the same rule in scripts/commit-attribution-guard.sh; keep the
//! two pattern lists in step.

use crate::payload::Payload;

const WRITES_A_MESSAGE: [&str; 6] = [
    "git commit",
    "git tag",
    "gh pr create",
    "gh pr edit",
    "glab mr create",
    "az repos pr create",
];

const TOOLS: [&str; 7] = [
    "claude",
    "anthropic",
    "gemini",
    "antigravity",
    " ai ",
    "copilot",
    "cursor",
];

pub fn check(p: &Payload) -> Option<String> {
    if p.tool() != "Bash" || crate::env_flag("AGENT_TEAM_ALLOW_ATTRIBUTION") {
        return None;
    }
    let cmd = p.input("command");
    if !WRITES_A_MESSAGE.iter().any(|c| cmd.contains(c)) {
        return None;
    }
    let lower = cmd.to_lowercase().replace(['\r', '\n'], " ");
    let credits_a_tool = lower
        .split_once("co-authored-by:")
        .is_some_and(|(_, after)| TOOLS.iter().any(|t| after.contains(t)));
    let found = if credits_a_tool {
        "a Co-Authored-By trailer naming an AI"
    } else if lower.contains("generated with") {
        "a \"generated with\" line"
    } else if cmd.contains('\u{1F916}') {
        "a robot badge"
    } else {
        return None;
    };
    Some(format!(
        "Blocked: this command's message carries {found}.

Re-issue it with the attribution removed. A commit's authorship line
says who is accountable for the change, and that is the person who
reviewed it and pressed the button, not the tool that typed it.
See skills/quality-gates/SKILL.md, \"Atomic commits\".

If the user explicitly asked for the attribution, set
AGENT_TEAM_ALLOW_ATTRIBUTION=1 in the environment this session starts with. This
check runs outside the command, so a prefix on the command has no effect."
    ))
}

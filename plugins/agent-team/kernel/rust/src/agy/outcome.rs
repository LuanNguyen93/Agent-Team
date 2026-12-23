//! How a tool call ended. A command that exits non-zero is no `error` to
//! Antigravity: only a line at the top of its result says so.

#[derive(Clone, Copy, PartialEq)]
pub enum Outcome {
    Passed,
    Failed,
    /// The result does not say, so no streak may be moved by it.
    Unknown,
}

pub fn of_command(result: &str, error: &str) -> Outcome {
    if !error.is_empty() {
        return Outcome::Failed;
    }
    // Only the top of the text is Antigravity's: the rest is the command's.
    let first = result
        .lines()
        .find(|l| !l.starts_with("Created At:") && !l.starts_with("Completed At:"))
        .unwrap_or("");
    let code = first
        .strip_prefix("Command exited with code ")
        .and_then(|rest| rest.strip_suffix('.'))
        .and_then(|code| code.parse::<i64>().ok());
    match code {
        Some(0) => Outcome::Passed,
        Some(_) => Outcome::Failed,
        // A background task has only started.
        None if first.starts_with("Task Description:") => Outcome::Unknown,
        None if first.starts_with("The tool's output was truncated") => Outcome::Unknown,
        None => Outcome::Passed,
    }
}

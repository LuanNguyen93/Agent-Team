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
    // Antigravity's own lines come first; from the first other line on, the
    // text is the command's.
    let first = result.lines().find(|l| !is_opening(l)).unwrap_or("");
    let code = first
        .strip_prefix("Command exited with code ")
        .and_then(|rest| rest.trim_end().strip_suffix('.'))
        .and_then(|code| code.parse::<i64>().ok());
    match code {
        Some(0) => Outcome::Passed,
        Some(_) => Outcome::Failed,
        // Every finished command states its code. Without it, this one runs in
        // the background or the wording has changed.
        None => Outcome::Unknown,
    }
}

/// The lines seen above the exit line in results of agy 1.6.1.
fn is_opening(line: &str) -> bool {
    const OPENINGS: [&str; 5] = [
        "Created At:",
        "Completed At:",
        "Duration:",
        "The tool's output was truncated",
        "Here is a preview with",
    ];
    line.trim().is_empty() || OPENINGS.iter().any(|o| line.starts_with(o))
}

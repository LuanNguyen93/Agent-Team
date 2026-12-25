//! Class `heredoc-truncated` (skills/tool-discipline): refuses a long Bash
//! command that carries a here-document before it fails. Seen in 14 days of
//! transcripts on Windows: 47 `unexpected EOF` failures above ~7,000 bytes,
//! none in about 1,170 such commands below. The cause is inferred (the command
//! line is cut off), so the default applies to Windows alone.

use crate::payload::Payload;

pub fn check(p: &Payload) -> Option<String> {
    if p.tool() != "Bash" {
        return None;
    }
    let default = if cfg!(windows) { 6000 } else { 0 };
    let limit = crate::env_number("AGENT_TEAM_HEREDOC_LIMIT", default);
    let command = p.input("command");
    let size = command.len() as u64;
    if limit == 0 || size <= limit || !opens_heredoc(command) {
        return None;
    }
    Some(format!(
        "Blocked (heredoc-truncated): this command is {size} bytes and has a here-document; the
limit is {limit}. On Windows a long one is cut off and fails with `unexpected EOF
while looking for matching`.

Write the content to a file with the Write tool, then run the file. Do not retry
the same heredoc.

(AGENT_TEAM_HEREDOC_LIMIT sets the limit in bytes, 0 turns it off, in the
environment the session starts with.)"
    ))
}

/// Whether the command opens a here-document. `<<` inside quotes, a comment or
/// arithmetic is not one; inside `"$(...)"` it is, which the other scanners of
/// this crate read as quoted text. Nothing is skipped before the first one, so
/// bodies need no handling.
fn opens_heredoc(command: &str) -> bool {
    let text = command.as_bytes();
    // The `"` and `(` around the byte being read, innermost last.
    let mut open: Vec<u8> = Vec::new();
    let mut at = 0;
    while let Some(&c) = text.get(at) {
        let rest = &text[at + 1..];
        let quoted = open.last() == Some(&b'"');
        match c {
            b'\\' => at += 1,
            b'"' if quoted => {
                open.pop();
            }
            b'$' if rest.starts_with(b"((") => at += parenthesized(rest),
            b'$' if rest.starts_with(b"(") => {
                open.push(b'(');
                at += 1;
            }
            _ if quoted => {}
            b'"' => open.push(b'"'),
            b'\'' => at += 1 + rest.iter().position(|&c| c == b'\'').unwrap_or(rest.len()),
            b'(' if rest.starts_with(b"(") => at += parenthesized(&text[at..]) - 1,
            b'(' => open.push(b'('),
            b')' => {
                open.pop();
            }
            b'#' if at == 0 || b" \t\n;&|(".contains(&text[at - 1]) => {
                at += rest.iter().position(|&c| c == b'\n').unwrap_or(rest.len());
            }
            // `<<<` opens a here-string, which has no body.
            b'<' if rest.starts_with(b"<<") => at += 2,
            b'<' if rest.starts_with(b"<") => {
                let spec = &rest[1..];
                let word = spec.strip_prefix(b"-").unwrap_or(spec).trim_ascii_start();
                if word.first().is_some_and(|c| !b";|&<>()".contains(c)) {
                    return true;
                }
                at += 1;
            }
            _ => {}
        }
        at += 1;
    }
    false
}

/// The length of the parenthesized text that `text` starts with.
fn parenthesized(text: &[u8]) -> usize {
    let mut depth = 0usize;
    for (i, &c) in text.iter().enumerate() {
        match c {
            b'(' => depth += 1,
            b')' if depth <= 1 => return i + 1,
            b')' => depth -= 1,
            _ => {}
        }
    }
    text.len()
}

//! Reads the JSONL transcript the harness appends to. It grows to tens of
//! megabytes and is consulted on every tool call, so nothing here reads the
//! whole file more than once.

use serde_json::Value;
use std::fs::File;
use std::io::{BufRead, BufReader, Read, Seek, SeekFrom};
use std::path::Path;

const FIRST_WINDOW: u64 = 64 * 1024;

/// Context size of the most recent request: what it read from cache, wrote to
/// cache, and sent uncached. The answer is almost always in the last few
/// lines, so this reads a growing window from the end.
pub fn latest_size(path: &Path) -> Option<u64> {
    let mut file = File::open(path).ok()?;
    let len = file.metadata().ok()?.len();
    let mut window = FIRST_WINDOW;
    loop {
        let start = len.saturating_sub(window);
        file.seek(SeekFrom::Start(start)).ok()?;
        let mut buf = Vec::new();
        (&mut file).take(len - start).read_to_end(&mut buf).ok()?;
        // Unless the window reaches the start of the file, its first line is a
        // fragment. It fails to parse and is found whole by a wider window.
        if let Some(size) = buf.split(|b| *b == b'\n').rev().find_map(usage) {
            return Some(size);
        }
        if start == 0 {
            return None;
        }
        window *= 4;
    }
}

/// Context size of the first request: what this context cost before it did
/// any work.
pub fn first_size(path: &Path) -> Option<u64> {
    BufReader::new(File::open(path).ok()?)
        .split(b'\n')
        .map_while(Result::ok)
        .find_map(|line| usage(&line))
}

fn usage(line: &[u8]) -> Option<u64> {
    if !std::str::from_utf8(line).ok()?.contains("\"usage\"") {
        return None;
    }
    let record: Value = serde_json::from_slice(line).ok()?;
    let usage = record["message"]["usage"].as_object()?;
    let sum = [
        "input_tokens",
        "cache_creation_input_tokens",
        "cache_read_input_tokens",
    ]
    .iter()
    .filter_map(|k| usage.get(*k)?.as_u64())
    .sum();
    // Records the harness synthesises itself carry zeros, not a request.
    (sum > 0).then_some(sum)
}

/// The first user message: in a subagent's own transcript, its task. It comes
/// after a few harness records.
pub fn first_user_text(path: &Path) -> Option<String> {
    BufReader::new(File::open(path).ok()?)
        .split(b'\n')
        .map_while(Result::ok)
        .take(50)
        .filter_map(|line| serde_json::from_slice::<Value>(&line).ok())
        .find(|r| r["message"]["role"] == "user")
        .and_then(|r| match &r["message"]["content"] {
            Value::String(s) => Some(s.clone()),
            Value::Array(blocks) => Some(
                blocks
                    .iter()
                    .filter_map(|b| b["text"].as_str())
                    .collect::<Vec<_>>()
                    .join("\n"),
            ),
            _ => None,
        })
}

/// Feeds every complete record from byte `offset` on to `each`, and returns
/// the offset to resume from. A trailing line without its newline is still
/// being written and is left for the next call.
pub fn records_from(path: &Path, offset: u64, mut each: impl FnMut(&Value)) -> Option<u64> {
    let mut file = File::open(path).ok()?;
    file.seek(SeekFrom::Start(offset)).ok()?;
    let mut reader = BufReader::new(file);
    let mut at = offset;
    let mut line = Vec::new();
    loop {
        line.clear();
        let n = reader.read_until(b'\n', &mut line).ok()?;
        if line.last() != Some(&b'\n') {
            return Some(at);
        }
        at += n as u64;
        // Tool results are the bulk of the file and never matter here.
        let wanted = std::str::from_utf8(&line)
            .is_ok_and(|l| l.contains("\"tool_use\"") || l.contains("\"text\""));
        if wanted {
            if let Ok(record) = serde_json::from_slice(&line) {
                each(&record);
            }
        }
    }
}

//! `<session>.taken`, beside a session's record: another session took over the
//! work it was cut off from (docs/adr/0013).

use super::handoff::{environment, file_name, now};
use serde_json::{json, Value};
use std::io::Write;
use std::path::{Path, PathBuf};

pub(super) struct Taken {
    /// The session that took it, or empty when that could not be told.
    pub by: String,
    /// `claude`, `antigravity` or empty.
    pub harness: String,
    pub env: String,
    pub at: u64,
}

pub(super) fn path(dir: &Path, session: &str) -> Option<PathBuf> {
    let name = file_name(session, "taken").filter(|_| !session.is_empty())?;
    Some(dir.join(name))
}

pub(super) fn read(dir: &Path, session: &str) -> Option<Taken> {
    let body = std::fs::read(path(dir, session)?).ok()?;
    let body: Value = serde_json::from_slice(&body).unwrap_or_default();
    let field = |name: &str| body[name].as_str().unwrap_or("").to_string();
    Some(Taken {
        by: field("by"),
        harness: field("harness"),
        env: field("env"),
        at: body["at"].as_u64().unwrap_or(0),
    })
}

/// False when somebody has it already: of two at once, one creates the file.
pub(super) fn create(dir: &Path, session: &str, by: &str, harness: &str) -> std::io::Result<bool> {
    let path = path(dir, session).ok_or(std::io::ErrorKind::InvalidInput)?;
    let body = json!({"by": by, "harness": harness, "env": environment(), "at": now()});
    match std::fs::File::create_new(path) {
        Ok(mut file) => file.write_all(body.to_string().as_bytes()).map(|()| true),
        Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => Ok(false),
        Err(e) => Err(e),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_of_two_gets_it_and_an_unsafe_id_names_no_file() {
        let dir = std::env::temp_dir().join(format!("taken-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();

        assert!(create(&dir, "s1", "s2", "claude").unwrap());
        assert!(!create(&dir, "s1", "s3", "antigravity").unwrap());
        assert_eq!(read(&dir, "s1").unwrap().by, "s2");
        assert!(create(&dir, "../s1", "s2", "claude").is_err());
        assert!(create(&dir, "", "s2", "claude").is_err());

        std::fs::remove_dir_all(&dir).unwrap();
    }
}

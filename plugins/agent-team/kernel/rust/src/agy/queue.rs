//! Notes waiting for a conversation's next model call: one file each, so that
//! hooks running at once neither lose one nor say one twice.

use crate::guards::handoff::clip;
use crate::state::State;
use std::fs;
use std::path::PathBuf;
use std::time::{SystemTime, UNIX_EPOCH};

const MAX_NOTES: usize = 8;
const MAX_CHARS: usize = 4000;

pub struct Queue {
    dir: PathBuf,
}

impl Queue {
    /// None for an id that could name anything but a directory of its own.
    pub fn of(state: &State, conversation: &str) -> Option<Self> {
        let safe = !conversation.is_empty()
            && conversation
                .chars()
                .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_');
        safe.then(|| Queue {
            dir: state.path(&format!("agy-queue-{conversation}")),
        })
    }

    /// Adds the notes, dropping the oldest ones past the limit.
    pub fn push(&self, notes: impl Iterator<Item = String>) -> Option<()> {
        fs::create_dir_all(&self.dir).ok()?;
        for (i, note) in notes.enumerate() {
            // Zero padded, so that names sort by age.
            let at = SystemTime::now().duration_since(UNIX_EPOCH).ok()?;
            let name = format!("{:024}-{}-{i}", at.as_nanos(), std::process::id());
            let tmp = self.dir.join(format!("{name}.tmp"));
            fs::write(&tmp, note).ok()?;
            fs::rename(&tmp, self.dir.join(format!("{name}.note"))).ok()?;
        }
        let waiting = self.waiting();
        for old in &waiting[..waiting.len().saturating_sub(MAX_NOTES)] {
            let _ = fs::remove_file(old);
        }
        Some(())
    }

    /// The notes, oldest first, each returned to one caller only.
    pub fn drain(&self) -> Vec<String> {
        let waiting = self.waiting();
        let newest = &waiting[waiting.len().saturating_sub(MAX_NOTES)..];
        newest
            .iter()
            .filter_map(|note| {
                // Whoever creates the claim has the note. A rename does not
                // decide it: on Windows two at once can both succeed. The note
                // goes before the claim, so a late reader finds nothing.
                let claim = note.with_extension("claim");
                fs::File::create_new(&claim).ok()?;
                let text = fs::read_to_string(note).ok();
                let _ = fs::remove_file(note);
                let _ = fs::remove_file(&claim);
                text.map(|t| clip(&t, MAX_CHARS))
            })
            .collect()
    }

    fn waiting(&self) -> Vec<PathBuf> {
        let files = fs::read_dir(&self.dir).into_iter().flatten().flatten();
        let mut notes: Vec<_> = files
            .map(|f| f.path())
            .filter(|p| p.extension().is_some_and(|e| e == "note"))
            .collect();
        notes.sort();
        notes
    }
}

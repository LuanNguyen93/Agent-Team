//! Reads second-brain vaults and ranks their notes against a piece of text.
//!
//! The format is what `obsidian_distill.py` writes. Matching is plain word and
//! substring overlap: a vault holds tens to hundreds of notes, and a wrong
//! lesson costs more than a missed one, so the thresholds favour silence.

use serde_json::{json, Value};
use std::collections::{HashMap, HashSet};
use std::fs::{self, File};
use std::io::Read;
use std::path::{Path, PathBuf};

const KINDS: [&str; 5] = ["lesson", "rca", "adr", "domain", "pattern"];
/// Frontmatter and essence sit at the top; the rest is for whoever opens it.
const HEAD_BYTES: u64 = 16 * 1024;
const MAX_NOTES: usize = 2000;
/// A shorter signal ("error", "1") would match nearly any output.
const MIN_SIGNAL: usize = 8;
/// Says nothing about which lesson applies.
const COMMON: [&str; 35] = [
    "adr",
    "after",
    "agent",
    "before",
    "code",
    "domain",
    "engineering",
    "error",
    "errors",
    "fail",
    "failed",
    "failing",
    "fails",
    "failure",
    "file",
    "files",
    "fix",
    "from",
    "into",
    "lesson",
    "missing",
    "over",
    "pattern",
    "rca",
    "should",
    "team",
    "test",
    "tests",
    "that",
    "this",
    "using",
    "when",
    "with",
    "without",
    "work",
];

#[derive(Default)]
pub struct Note {
    pub id: String,
    pub path: PathBuf,
    title: String,
    kind: String,
    outcome: String,
    updated: String,
    status: String,
    essence: String,
    signals: Vec<String>,
    /// Words from the title, tags, domain and paths.
    topics: Vec<Topic>,
}

pub struct Query {
    flat: String,
    /// Where each word, and each part of a compound word, appears.
    at: HashMap<String, Vec<usize>>,
    len: usize,
}

/// Topic words count together only this close to each other. A dispatch brief
/// runs to a thousand words and mentions most of a project somewhere.
const NEARBY: usize = 40;
const LONG_TEXT: usize = 150;
/// Words read from each end of the text: a request opens with its subject and
/// a failure ends with its cause. Bounds the work on a pasted log.
const END_WORDS: usize = 2000;

impl Query {
    pub fn new(text: &str) -> Self {
        let words: Vec<&str> = split(text).collect();
        let tail = words.len().saturating_sub(END_WORDS).max(END_WORDS);
        let mut at: HashMap<String, Vec<usize>> = HashMap::new();
        for (i, word) in words.iter().enumerate() {
            if i >= END_WORDS && i < tail {
                continue;
            }
            let whole = word.to_lowercase();
            for part in humps(word).into_iter().filter(|p| *p != whole) {
                at.entry(part).or_default().push(i);
            }
            at.entry(whole).or_default().push(i);
        }
        Query {
            flat: flatten(text),
            at,
            len: words.len(),
        }
    }

    /// The weight that must match in one place. Long text has more places to
    /// match by chance, so it needs more.
    pub fn needed(&self) -> usize {
        if self.len < LONG_TEXT {
            2
        } else {
            3
        }
    }

    fn places(&self, word: &str) -> &[usize] {
        self.at.get(word).map_or(&[], Vec::as_slice)
    }

    /// Where a topic is named: `SchemaRepair` also by "schema repair", and
    /// `schema` also by "SchemaRepair".
    fn named(&self, topic: &Topic) -> Vec<usize> {
        let mut places = self.places(&topic.word).to_vec();
        if topic.parts.len() > 1 {
            let spelled_out = self.places(&topic.parts[0]).iter().filter(|&&start| {
                topic
                    .parts
                    .iter()
                    .enumerate()
                    .all(|(k, part)| self.places(part).binary_search(&(start + k)).is_ok())
            });
            places.extend(spelled_out);
        }
        places
    }

    /// The most topic weight, and topics, found within `NEARBY` words.
    fn nearby(&self, topics: &[Topic]) -> (usize, usize) {
        let mut hits: Vec<(usize, usize)> = topics
            .iter()
            .enumerate()
            .flat_map(|(t, topic)| self.named(topic).into_iter().map(move |at| (at, t)))
            .collect();
        hits.sort_unstable();
        // Slide over the hits, counting each topic in the window once.
        let mut inside = vec![0usize; topics.len()];
        let (mut weight, mut distinct, mut first) = (0, 0, 0);
        let mut best = (0, 0);
        for &(at, t) in &hits {
            while at - hits[first].0 >= NEARBY {
                let gone = hits[first].1;
                inside[gone] -= 1;
                if inside[gone] == 0 {
                    weight -= topics[gone].weight();
                    distinct -= 1;
                }
                first += 1;
            }
            inside[t] += 1;
            if inside[t] == 1 {
                weight += topics[t].weight();
                distinct += 1;
            }
            best = best.max((weight, distinct));
        }
        best
    }

    fn score(&self, note: &Note, needed: usize) -> Option<usize> {
        let signals = note
            .signals
            .iter()
            .filter(|s| self.flat.contains(s.as_str()))
            .count();
        let (weight, topics) = self.nearby(&note.topics);
        // One word is never enough unasked, however distinctive.
        if signals == 0 && (weight < needed || topics < needed.min(2)) {
            return None;
        }
        Some(signals * 1000 + weight)
    }
}

struct Topic {
    word: String,
    parts: Vec<String>,
}

impl Topic {
    /// A compound name says which thing is meant; a plain word may be passing.
    fn weight(&self) -> usize {
        if self.parts.len() > 1 {
            2
        } else {
            1
        }
    }
}

/// Distinct topic words, dropping those that only repeat part of a compound:
/// the tag `schema-repair` adds nothing to a title that says SchemaRepair.
fn topics(text: &str) -> Vec<Topic> {
    let mut seen = HashSet::new();
    let all: Vec<Topic> = split(text)
        .map(|w| Topic {
            word: w.to_lowercase(),
            parts: humps(w),
        })
        .filter(|t| significant(&t.word) && seen.insert(t.word.clone()))
        .collect();
    let covered: HashSet<String> = all
        .iter()
        .filter(|t| t.parts.len() > 1)
        .flat_map(|t| t.parts.clone())
        .collect();
    all.into_iter()
        .filter(|t| !covered.contains(&t.word))
        .collect()
}

/// Notes matching `query`, best first. The project's own copy of a lesson
/// wins over the shared one.
pub fn search(query: &Query, needed: usize) -> Vec<Note> {
    let mut seen = HashSet::new();
    let mut hits: Vec<(usize, Note)> = Vec::new();
    for (dir, shared) in vaults() {
        for note in read_vault(&dir) {
            // The shared vault speaks to every project, so a person has to
            // have approved what is in it.
            if (shared && note.status != "approved") || !seen.insert(note.id.clone()) {
                continue;
            }
            if let Some(score) = query.score(&note, needed) {
                hits.push((score, note));
            }
        }
    }
    hits.sort_by(|(a, x), (b, y)| {
        b.cmp(a)
            .then_with(|| y.updated.cmp(&x.updated))
            .then_with(|| x.id.cmp(&y.id))
    });
    hits.into_iter().map(|(_, note)| note).collect()
}

/// (directory, is it the shared one)
fn vaults() -> Vec<(PathBuf, bool)> {
    let project = crate::project_root().map(|r| (r.join("docs").join("brain"), false));
    let shared = shared_vault().map(|dir| (dir, true));
    project.into_iter().chain(shared).collect()
}

/// `OBSIDIAN_VAULT_PATH`, else the path in `<claude dir>/agent-team-brain`.
/// The file exists because a desktop app starts hooks without the user's shell
/// environment.
fn shared_vault() -> Option<PathBuf> {
    let named = std::env::var("OBSIDIAN_VAULT_PATH").ok().or_else(|| {
        fs::read_to_string(crate::state::claude_dir()?.join("agent-team-brain")).ok()
    })?;
    let named = named.trim();
    (!named.is_empty()).then(|| PathBuf::from(named))
}

fn read_vault(dir: &Path) -> Vec<Note> {
    let Ok(entries) = fs::read_dir(dir) else {
        return Vec::new();
    };
    entries
        .flatten()
        .map(|e| e.path())
        .filter(|p| p.extension().is_some_and(|x| x == "md"))
        .take(MAX_NOTES)
        .filter_map(|p| read_note(&p))
        .collect()
}

fn read_note(path: &Path) -> Option<Note> {
    let mut raw = Vec::new();
    File::open(path)
        .ok()?
        .take(HEAD_BYTES)
        .read_to_end(&mut raw)
        .ok()?;
    let text = String::from_utf8_lossy(&raw).replace("\r\n", "\n");
    let (front, body) = text.strip_prefix("---\n")?.split_once("\n---\n")?;

    let mut note = Note {
        path: path.to_path_buf(),
        ..Note::default()
    };
    let mut named = String::new();
    let mut list = "";
    for line in front.lines() {
        if let Some(item) = line.trim_start().strip_prefix("- ") {
            match list {
                "signals" => note.signals.push(flatten(&scalar(item))),
                "tags" | "paths" => named.push_str(&format!(" {}", scalar(item))),
                _ => {}
            }
            continue;
        }
        let Some((key, value)) = line.split_once(':') else {
            continue;
        };
        list = key;
        let value = scalar(value);
        match key {
            "id" => note.id = value,
            "title" => note.title = value,
            "type" => note.kind = value,
            "outcome" => note.outcome = value,
            "status" => note.status = value,
            "updated" => note.updated = value,
            "domain" => named.push_str(&format!(" {value}")),
            _ => {}
        }
    }
    if note.id.is_empty() || note.title.is_empty() || !KINDS.contains(&note.kind.as_str()) {
        return None;
    }
    note.signals.retain(|s| s.chars().count() >= MIN_SIGNAL);
    named.push_str(&format!(" {}", note.title));
    note.topics = self::topics(&named);
    note.essence = body
        .split_once("> [!abstract]")
        .map(|(_, rest)| {
            rest.lines()
                .skip(1)
                .map_while(|l| l.strip_prefix('>'))
                .collect::<Vec<_>>()
                .join(" ")
        })
        .unwrap_or_default();
    Some(note)
}

impl Note {
    pub fn line(&self) -> String {
        let label = if self.outcome.is_empty() {
            &self.kind
        } else {
            &self.outcome
        };
        let path = crate::project_root()
            .and_then(|r| self.path.strip_prefix(r).ok().map(Path::to_path_buf))
            .unwrap_or_else(|| self.path.clone());
        format!(
            "- [{}, {}] {}: {} ({})",
            clip(label, 12),
            clip(&self.updated, 10),
            clip(&self.title, 100),
            clip(&self.essence, 240),
            path.display()
        )
    }

    pub fn json(&self) -> Value {
        json!({"id": self.id, "title": self.title, "type": self.kind,
            "outcome": self.outcome, "updated": self.updated,
            "essence": clip(&self.essence, usize::MAX), "path": self.path.to_string_lossy()})
    }
}

/// One line, no control characters, at most `max` characters.
fn clip(s: &str, max: usize) -> String {
    let line = s
        .split(|c: char| c.is_whitespace() || c.is_control())
        .filter(|w| !w.is_empty())
        .collect::<Vec<_>>()
        .join(" ");
    if line.chars().count() <= max {
        return line;
    }
    line.chars().take(max - 3).collect::<String>() + "..."
}

fn scalar(value: &str) -> String {
    let v = value.trim();
    // A double-quoted YAML scalar as written by the tool is a JSON string.
    serde_json::from_str(v).unwrap_or_else(|_| v.trim_matches(['"', '\'']).to_string())
}

fn flatten(s: &str) -> String {
    s.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase()
}

fn split(s: &str) -> impl Iterator<Item = &str> {
    s.split(|c: char| !c.is_alphanumeric())
        .filter(|w| !w.is_empty())
}

fn significant(word: &str) -> bool {
    word.chars().count() > 3 && !word.chars().all(|c| c.is_ascii_digit()) && !COMMON.contains(&word)
}

/// `SchemaRepair` -> `schema`, `repair`.
fn humps(word: &str) -> Vec<String> {
    let mut parts: Vec<String> = Vec::new();
    let mut after_lower = false;
    for c in word.chars() {
        if parts.is_empty() || (after_lower && c.is_uppercase()) {
            parts.push(String::new());
        }
        after_lower = c.is_lowercase();
        if let Some(part) = parts.last_mut() {
            part.extend(c.to_lowercase());
        }
    }
    parts
}

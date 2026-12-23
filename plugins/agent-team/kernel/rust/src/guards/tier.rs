//! Enforces "announced a tier -> spawn the agents it names": blocks once per
//! transcript and tier when the main context announced FEATURE or PROJECT and
//! then did the work itself.
//!
//! The scan is incremental. Its running totals and the byte offset they cover
//! are kept in the state directory, so each call reads only what was appended
//! since the last one.

use crate::payload::Payload;
use crate::state::State;
use crate::transcript::records_from;
use serde_json::Value;

const MAX_EDITS: u64 = 5;
const MAX_READS: u64 = 15;

#[derive(Default)]
struct Scan {
    offset: u64,
    tier: Option<&'static str>,
    edits: u64,
    reads: u64,
    spawned: bool,
}

pub fn check(p: &Payload, state: Option<&State>) -> Option<String> {
    if p.agent_id().is_some() || !(is_edit(p.tool()) || is_read(p.tool())) {
        return None;
    }
    let state = state?;
    let transcript = p.transcript()?;
    let name = format!("tier-scan-{}", p.transcript_key());

    let len = transcript.metadata().ok()?.len();
    let mut scan = state
        .read(&name)
        .and_then(|s| Scan::parse(&s))
        // Shorter than what was already read: a different file by now.
        .filter(|s| s.offset <= len)
        .unwrap_or_default();
    let before = scan.offset;
    // Tool results are the bulk of the file and never matter here.
    let wanted = |l: &str| l.contains("\"tool_use\"") || l.contains("\"text\"");
    scan.offset = records_from(transcript, before, wanted, |r| scan_record(&mut scan, r))?;
    if scan.offset != before {
        state.write(&name, &scan.format());
    }

    let tier = scan.tier.filter(|t| *t != "QUICK")?;
    let over = scan.edits >= MAX_EDITS || scan.reads >= MAX_READS;
    if scan.spawned || !over {
        return None;
    }
    if !state.claim(&format!("tier-guard-stamp-{}-{tier}", p.transcript_key())) {
        return None;
    }
    let agents = if tier == "FEATURE" {
        "analyst/planner -> implementer(s) -> reviewer"
    } else {
        "analyst -> pm -> architect -> per-story chain"
    };
    Some(format!(
        "This session announced tier `{tier}` and has made {} edits and
{} read-only calls since without spawning a single subagent.
{tier} names: {agents}.

Re-read the workflow-router skill's \"Routing means spawning, not
imitating\" section and delegate the rest of this work instead of
continuing to do it inline.

This blocks once per announced tier per session - the next call goes
through if you decide to proceed anyway.",
        scan.edits, scan.reads
    ))
}

fn is_edit(tool: &str) -> bool {
    matches!(tool, "Edit" | "Write" | "NotebookEdit")
}

fn is_read(tool: &str) -> bool {
    matches!(tool, "Bash" | "Read" | "Grep" | "Glob")
}

fn scan_record(scan: &mut Scan, record: &Value) {
    // Only what the main context itself said and did. The router skill's own
    // text contains an example announcement and arrives in a user record.
    if !record["attributionAgent"].is_null() || record["message"]["role"] != "assistant" {
        return;
    }
    let Some(blocks) = record["message"]["content"].as_array() else {
        return;
    };
    for block in blocks.iter().filter(|b| b["type"] == "text") {
        if let Some(tier) = block["text"].as_str().and_then(announced) {
            *scan = Scan {
                offset: scan.offset,
                tier: Some(tier),
                ..Scan::default()
            };
        }
    }
    if scan.tier.is_none() {
        return;
    }
    for block in blocks.iter().filter(|b| b["type"] == "tool_use") {
        match block["name"].as_str().unwrap_or("") {
            "Task" | "Agent" => scan.spawned = true,
            t if is_edit(t) => scan.edits += 1,
            t if is_read(t) => scan.reads += 1,
            _ => {}
        }
    }
}

/// The first `` `TIER` `` followed by a dash of any common flavour.
fn announced(text: &str) -> Option<&'static str> {
    text.match_indices('`').find_map(|(at, _)| {
        let rest = &text[at + 1..];
        tier_named(rest.split('`').next()?).filter(|tier| {
            rest.get(tier.len() + 1..).is_some_and(|after| {
                after
                    .trim_start()
                    .starts_with(['-', '\u{2013}', '\u{2014}'])
            })
        })
    })
}

fn tier_named(s: &str) -> Option<&'static str> {
    ["QUICK", "FEATURE", "PROJECT"]
        .into_iter()
        .find(|t| t.eq_ignore_ascii_case(s))
}

impl Scan {
    fn format(&self) -> String {
        format!(
            "{} {} {} {} {}",
            self.offset,
            self.tier.unwrap_or("NONE"),
            self.edits,
            self.reads,
            u8::from(self.spawned)
        )
    }

    fn parse(s: &str) -> Option<Self> {
        let f: Vec<&str> = s.split_whitespace().collect();
        let [offset, tier, edits, reads, spawned] = f[..] else {
            return None;
        };
        Some(Scan {
            offset: offset.parse().ok()?,
            tier: tier_named(tier),
            edits: edits.parse().ok()?,
            reads: reads.parse().ok()?,
            spawned: spawned == "1",
        })
    }
}

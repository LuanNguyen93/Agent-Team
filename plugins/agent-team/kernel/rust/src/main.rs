//! `agent-team-hook <EventName>`: payload on stdin, answer on stdout/stderr.
//! `agent-team-hook recall [--json] <words>` searches the second brain.
//! `agent-team-hook handoff [--json]` prints what recent sessions did;
//! `handoff --open [--json]` what they left unfinished, `handoff --take
//! <session>` claims one, exit 1 when it cannot be.
//! `agent-team-hook agy <Event>` is Antigravity's form (see `agy`).
//! Exit 2 blocks the tool call; everything else exits 0 (docs/HARNESS-NOTES.md
//! sections 1 and 14).

use agent_team_hook::{handle, payload::Payload, Answer};
use std::io::{Read, Write};
use std::process::ExitCode;

fn main() -> ExitCode {
    let event = std::env::args().nth(1).unwrap_or_default();
    if event == "--build-info" {
        println!("agent-team-hook {}", env!("CARGO_PKG_VERSION"));
        println!("target: {}", env!("BUILD_TARGET"));
        println!("srcHash: {}", env!("SRC_HASH"));
        println!("build date: {}", env!("BUILD_DATE"));
        return ExitCode::SUCCESS;
    }
    if event == "agy" {
        return antigravity(&std::env::args().nth(2).unwrap_or_default());
    }
    if event == "recall" || event == "handoff" {
        let args: Vec<String> = std::env::args().skip(2).collect();
        let answer = match event.as_str() {
            "recall" => Ok(agent_team_hook::recall_command(&args)),
            _ => agent_team_hook::handoff_command(&args),
        };
        let answer = match answer {
            Ok(answer) => answer,
            Err(reason) => {
                let _ = writeln!(std::io::stderr(), "{reason}");
                return ExitCode::FAILURE;
            }
        };
        // Not `print!`, which panics when the reader has gone.
        let _ = std::io::stdout().write_all(answer.as_bytes());
        return ExitCode::SUCCESS;
    }

    let mut raw = Vec::new();
    if std::io::stdin().read_to_end(&mut raw).is_err() {
        return ExitCode::SUCCESS;
    }
    let Some(payload) = Payload::parse(&raw) else {
        return ExitCode::SUCCESS;
    };
    match handle(&event, &payload) {
        Answer::Silent => ExitCode::SUCCESS,
        Answer::Say(text) => {
            let _ = std::io::stdout().write_all(text.as_bytes());
            ExitCode::SUCCESS
        }
        Answer::Block(reason) => {
            let _ = std::io::stderr().write_all(reason.as_bytes());
            ExitCode::from(2)
        }
    }
}

/// Always one JSON object and exit 0, a panic included.
fn antigravity(event: &str) -> ExitCode {
    // A release build aborts on panic, so only a hook can still answer.
    std::panic::set_hook(Box::new(|_| {
        let _ = std::io::stdout().write_all(agent_team_hook::agy::NOTHING.as_bytes());
        std::process::exit(0);
    }));
    let mut raw = Vec::new();
    let _ = std::io::stdin().read_to_end(&mut raw);
    let answer = agent_team_hook::agy::run(event, &raw);
    let _ = std::io::stdout().write_all(answer.as_bytes());
    ExitCode::SUCCESS
}

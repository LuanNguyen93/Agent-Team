//! `agent-team-hook <EventName>`: payload on stdin, answer on stdout/stderr.
//! `agent-team-hook recall [--json] <words>` searches the second brain.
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
    if event == "recall" {
        let args: Vec<String> = std::env::args().skip(2).collect();
        print!("{}", agent_team_hook::recall_command(&args));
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

//! Shared harness: runs the real binary the way Claude Code does - payload on
//! stdin, event name in argv - inside a throwaway project directory.
#![allow(dead_code)]

use serde_json::{json, Value};
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicUsize, Ordering};

pub mod agy;
pub mod turns;

static NEXT: AtomicUsize = AtomicUsize::new(0);

pub struct Out {
    pub code: i32,
    pub stdout: String,
    pub stderr: String,
}

impl Out {
    pub fn silent(&self) -> bool {
        self.code == 0 && self.stdout.is_empty() && self.stderr.is_empty()
    }

    /// The text delivered through the non-blocking JSON envelope for `event`.
    pub fn context(&self, event: &str) -> String {
        assert_eq!(self.code, 0, "stderr: {}", self.stderr);
        let v: Value = serde_json::from_str(&self.stdout)
            .unwrap_or_else(|e| panic!("not an envelope ({e}): {:?}", self.stdout));
        assert_eq!(v["hookSpecificOutput"]["hookEventName"], event);
        v["hookSpecificOutput"]["additionalContext"]
            .as_str()
            .expect("additionalContext")
            .to_string()
    }
}

pub struct Env {
    pub root: PathBuf,
    pub proj: PathBuf,
}

impl Drop for Env {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.root);
    }
}

impl Env {
    pub fn new() -> Self {
        let id = NEXT.fetch_add(1, Ordering::Relaxed);
        let root = std::env::temp_dir().join(format!("at-hook-{}-{id}", std::process::id()));
        let proj = root.join("proj");
        fs::create_dir_all(proj.join(".git")).unwrap();
        Env { root, proj }
    }

    pub fn state(&self, name: &str) -> PathBuf {
        self.proj.join(".git").join("agent-team").join(name)
    }

    pub fn write(&self, name: &str, lines: &[Value]) -> PathBuf {
        let path = self.root.join(name);
        fs::create_dir_all(path.parent().unwrap()).unwrap();
        let body: String = lines.iter().map(|l| format!("{l}\n")).collect();
        fs::write(&path, body).unwrap();
        path
    }

    pub fn append(&self, path: &Path, lines: &[Value]) {
        let mut f = fs::OpenOptions::new().append(true).open(path).unwrap();
        for l in lines {
            writeln!(f, "{l}").unwrap();
        }
    }

    pub fn run(&self, event: &str, payload: &Value) -> Out {
        self.run_raw(event, &payload.to_string(), &[], &self.proj)
    }

    pub fn run_env(&self, event: &str, payload: &Value, env: &[(&str, &str)]) -> Out {
        self.run_raw(event, &payload.to_string(), env, &self.proj)
    }

    pub fn run_args(&self, args: &[&str]) -> Out {
        self.exec(args, "", &[], &self.proj)
    }

    pub fn run_args_env(&self, args: &[&str], env: &[(&str, &str)]) -> Out {
        self.exec(args, "", env, &self.proj)
    }

    pub fn run_raw(&self, event: &str, stdin: &str, env: &[(&str, &str)], proj: &Path) -> Out {
        self.exec(&[event], stdin, env, proj)
    }

    /// The way Antigravity runs a hook: from the plugin folder, with the
    /// project named only in the payload.
    pub fn agy(&self, event: &str, stdin: &str, env: &[(&str, &str)]) -> Out {
        let plugin = self.root.join("plugin");
        fs::create_dir_all(&plugin).unwrap();
        let mut cmd = self.command(&["agy", event]);
        cmd.current_dir(plugin).envs(env.iter().copied());
        finish(cmd, stdin)
    }

    fn exec(&self, args: &[&str], stdin: &str, env: &[(&str, &str)], proj: &Path) -> Out {
        let mut cmd = self.command(args);
        cmd.env("CLAUDE_PROJECT_DIR", proj)
            .envs(env.iter().copied());
        finish(cmd, stdin)
    }

    fn command(&self, args: &[&str]) -> Command {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_agent-team-hook"));
        cmd.args(args)
            .env_remove("CLAUDE_PROJECT_DIR")
            .env("HOME", self.root.join("home"))
            .env("USERPROFILE", self.root.join("home"))
            .env_remove("CLAUDE_CONFIG_DIR")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        for name in [
            "AGENT_TEAM_SKIP_CONTEXT_GUARD",
            "AGENT_TEAM_SKIP_FILE_LENGTH_GUARD",
            "AGENT_TEAM_ALLOW_ATTRIBUTION",
            "AGENT_TEAM_CONTEXT_LIMIT",
            "AGENT_TEAM_SUBAGENT_LIMIT",
            "AGENT_TEAM_SUBAGENT_GROWTH",
            "AGENT_TEAM_MAX_FILE_LINES",
            "AGENT_TEAM_SKIP_BRAIN",
            "AGENT_TEAM_SKIP_FAILURE_CLASSES",
            "AGENT_TEAM_SKIP_HANDOFF",
            "AGENT_TEAM_SKIP_PARALLEL",
            "AGENT_TEAM_ALLOW_PRUNE",
            "AGENT_TEAM_HEREDOC_LIMIT",
            "AGENT_TEAM_TEST_WORKERS",
            "OBSIDIAN_VAULT_PATH",
            "CLAUDE_PLUGIN_ROOT",
            // The tests may run inside either tool.
            "CLAUDE_CODE_ENTRYPOINT",
            "CLAUDE_CODE_SESSION_ID",
            "ANTIGRAVITY_CONVERSATION_ID",
        ] {
            cmd.env_remove(name);
        }
        cmd
    }
}

fn finish(mut cmd: Command, stdin: &str) -> Out {
    let mut child = cmd.spawn().unwrap();
    // A hook that ignores the payload may exit before reading it all.
    let _ = child.stdin.take().unwrap().write_all(stdin.as_bytes());
    let out = child.wait_with_output().unwrap();
    Out {
        code: out.status.code().unwrap_or(-1),
        stdout: String::from_utf8(out.stdout).unwrap(),
        stderr: String::from_utf8(out.stderr).unwrap(),
    }
}

pub fn bash(command: &str) -> Value {
    json!({"tool_name": "Bash", "tool_input": {"command": command}})
}

pub fn usage(tokens: u64) -> Value {
    json!({"message": {"role": "assistant", "usage": {
        "input_tokens": 0, "output_tokens": 10,
        "cache_creation_input_tokens": 0, "cache_read_input_tokens": tokens}}})
}

pub fn text(t: &str) -> Value {
    json!({"message": {"role": "assistant", "content": [{"type": "text", "text": t}]}})
}

pub fn tool(name: &str) -> Value {
    json!({"message": {"role": "assistant",
        "content": [{"type": "tool_use", "name": name, "input": {}}]}})
}

pub fn call(transcript: &Path, tool: &str, input: Value) -> Value {
    json!({"transcript_path": transcript, "tool_name": tool, "tool_input": input})
}

//! Class `heredoc-truncated`: a long command carrying a here-document.
mod common;
use common::*;

const PRE: &str = "PreToolUse";

const HEREDOC_100: (&str, &str) = ("AGENT_TEAM_HEREDOC_LIMIT", "100");

fn long_heredoc() -> String {
    format!("cat > f.py <<'EOF'\n{}\nEOF", "x = 1\n".repeat(40))
}

#[test]
fn long_heredoc_is_blocked_and_sent_to_the_write_tool() {
    let e = Env::new();
    let cmd = long_heredoc();
    let out = e.run_env(PRE, &bash(&cmd), &[HEREDOC_100]);
    assert_eq!(out.code, 2);
    for part in ["heredoc-truncated", "Write", "100", &cmd.len().to_string()] {
        assert!(out.stderr.contains(part), "{part}: {}", out.stderr);
    }
    let off = [HEREDOC_100, ("AGENT_TEAM_SKIP_CONTEXT_GUARD", "1")];
    assert_eq!(e.run_env(PRE, &bash(&cmd), &off).code, 2);
}

#[test]
fn only_a_long_command_with_a_heredoc_is_blocked() {
    let e = Env::new();
    let filler = "y".repeat(200);
    for cmd in [
        "cat <<EOF\nhi\nEOF".to_string(),
        format!("echo {filler}"),
        format!("grep y <<< \"{filler}\""),
    ] {
        let out = e.run_env(PRE, &bash(&cmd), &[HEREDOC_100]);
        assert!(out.silent(), "should pass: {cmd}: {}", out.stderr);
    }
    let zero = [("AGENT_TEAM_HEREDOC_LIMIT", "0")];
    assert!(e.run_env(PRE, &bash(&long_heredoc()), &zero).silent());
}

#[test]
fn unset_heredoc_limit_applies_on_windows_only() {
    let e = Env::new();
    let cmd = format!("cat <<EOF\n{}\nEOF", "z".repeat(6100));
    let out = e.run(PRE, &bash(&cmd));
    assert_eq!(
        out.code,
        if cfg!(windows) { 2 } else { 0 },
        "{}",
        out.stderr
    );
}

#[test]
fn shifts_and_quoted_operators_are_not_here_documents() {
    let e = Env::new();
    let filler = "y".repeat(200);
    for cmd in [
        format!("echo $((1<<20)) {filler}"),
        format!("(( x = 1 << 4 )); echo {filler}"),
        format!("git commit -m \"shift << left {filler}\""),
        format!("node -e \"a << 2; // {filler}\""),
        format!("grep 'std::cout << x' {filler}"),
        format!("echo {filler} # see <<EOF"),
        format!("grep y <<<\"{filler}\""),
        format!("echo \"$((1<<20))\" {filler}"),
    ] {
        let out = e.run_env(PRE, &bash(&cmd), &[HEREDOC_100]);
        assert!(out.silent(), "should pass: {cmd}: {}", out.stderr);
    }
    let body = "x = 1\n".repeat(40);
    for cmd in [
        format!("cat <<-EOF\n{body}EOF"),
        format!("cat << \"EOF\" > f\n{body}EOF"),
        format!("cat <<\\EOF\n{body}EOF"),
        format!("git commit -m \"$(cat <<'EOF'\n{body}EOF\n)\""),
        format!("echo 'a' \"b\" $((1<<2)) && python3 - <<PY\n{body}PY"),
    ] {
        let out = e.run_env(PRE, &bash(&cmd), &[HEREDOC_100]);
        assert_eq!(out.code, 2, "should block: {cmd}: {}", out.stderr);
    }
}

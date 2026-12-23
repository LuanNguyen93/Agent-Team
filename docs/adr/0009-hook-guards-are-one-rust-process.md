# ADR-0009: The per-tool-call guards are one Rust process, not bash plus node

- **Status**: accepted
- **Date**: 2026-12-23
- **Deciders**: user (asked for Rust in place of node)
- **Builds on**: ADR-0002 (targets, committed binaries, `MANIFEST`, `srcHash`)

## Context

Seven guards ran on tool calls, each a bash script that spawned node one to
three times. One Bash call in the main context started six node processes across
four hooks. The measurements are in `docs/HARNESS-NOTES.md` section 18. In
short: guards timed out when the machine was busy starting processes, and where
node was missing they were silently off.

## Decision

- One Rust binary, `agent-team-hook`, holds every guard Claude Code runs per
  tool call. `hooks.json` registers it once per event.
- `scripts/hook.sh` picks the binary from bash's own `$OSTYPE`/`$HOSTTYPE` and
  `exec`s it. It forks nothing.
- The crate has one dependency, `serde_json`. It is separate from the TUI crate
  so a hook never pays for a terminal library, and a TUI change never makes the
  hook binaries stale.
- Targets, layout, `MANIFEST` and `srcHash` follow ADR-0002. `build.rs` and
  `check-binaries.sh` are shared with the TUI, not copied.
- The node and bash versions are deleted. There is no fallback: two
  implementations of one rule drift, and the fallback would be the version that
  stalls. Where no binary runs, `hook.sh --check` fails and session start says
  the guards are off.

Behaviours that changed on purpose:

- **The subagent guard measures growth.** It fires at 60k added since the first
  request, or 150k total. The old rule was 100k total, but a subagent was
  measured starting at 66k, so it had 34k to work with before being told to
  stop, and the replacement dispatch paid the 66k again.
- **The tier guard reads only assistant records.** The `workflow-router` skill
  contains an example announcement, so loading it used to count as one.
- **The guards work outside git.** State goes to `~/.claude/agent-team-state/`
  when there is no writable git directory. Before, most guards were silently off
  there and the heavy-load guard blocked every attempt.
- **An unknown size stays unknown.** With no `transcript_path`, or no transcript
  for a subagent, the size guards stay silent instead of measuring some other
  context. Zero-token records the harness writes itself are skipped.

## How binaries are produced

`.github/workflows/hook-kernel-release.yml` runs on a push to a
`kernel-release/**` branch. It tests and builds on native runners, then commits
`kernel/bin/` back to that branch, so new binaries are reviewed in the same
pull request as the source they came from. The TUI pipeline pushes to `main`
instead. That does not work here: an installer keys off the plugin version, so
binaries that land after the version that needs them reach nobody.

## Consequences

- A guard change needs a build on a `kernel-release/**` branch before it can
  ship. `plugin-shipping.test.sh` fails until it has one. No pull request
  workflow runs it, so merging before the binaries land would ship a version
  with every guard off.
- About 2.5 MB of binaries per kernel release, permanently in history.
- `aarch64-unknown-linux-musl` is built but not run by CI, as in ADR-0002.
- Antigravity kept `commit-attribution-guard.sh` and `file-length-guard.sh`,
  whose pattern lists had to be kept in step by hand. Since 0.14.0 it runs the
  same kernel through `hook.sh agy <Event>` and both scripts are gone.
- `run-gates.sh` still uses node to read `package.json`. It runs on task
  completion, not on every tool call.

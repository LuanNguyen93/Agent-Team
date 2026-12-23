#!/usr/bin/env bash
# Picks the hook kernel built for this machine and hands the event over.
#
#   bash hook.sh <EventName>   payload on stdin; the kernel's answer passes through
#   bash hook.sh recall [--json] <words>   search the second brain by hand
#   bash hook.sh handoff [--json]          what recent sessions on this project did
#   bash hook.sh handoff --open [--json]   what they were cut off from
#   bash hook.sh handoff --take <session>  mark that as taken over
#   bash hook.sh agy <EventName>           the same for Antigravity, which must
#                              always get one JSON object and exit 0
#   bash hook.sh --check       exit 0 when the kernel runs here, else 1 + reason
#
# Runs on every tool call, so it must not fork: the platform comes from bash's
# own variables rather than `uname`, and the kernel replaces this shell.
#
# With no usable kernel the guards are off and the call goes ahead. That is
# reported once per session by session-routing.sh through --check, because
# "absent" must never read as "checked and fine".
#
# AGENT_TEAM_HOOK_BIN overrides the choice, for running a local build.

KERNEL_DIR="${BASH_SOURCE[0]%/*}/../kernel/bin"
case "$OSTYPE/$HOSTTYPE" in
  # ARM Windows runs the x86_64 build under emulation (ADR-0002).
  msys*/* | cygwin* | win32*) TRIPLE=x86_64-pc-windows-msvc ;;
  darwin*/arm64 | darwin*/aarch64) TRIPLE=aarch64-apple-darwin ;;
  darwin*/x86_64) TRIPLE=x86_64-apple-darwin ;;
  linux*/x86_64) TRIPLE=x86_64-unknown-linux-musl ;;
  linux*/aarch64 | linux*/arm64) TRIPLE=aarch64-unknown-linux-musl ;;
  *) TRIPLE="" ;;
esac
case "$TRIPLE" in
  *windows*) BIN="$KERNEL_DIR/$TRIPLE/agent-team-hook.exe" ;;
  *) BIN="$KERNEL_DIR/$TRIPLE/agent-team-hook" ;;
esac
BIN="${AGENT_TEAM_HOOK_BIN:-$BIN}"

if [ "${1:-}" = "--check" ]; then
  if [ -z "$TRIPLE" ] && [ -z "${AGENT_TEAM_HOOK_BIN:-}" ]; then
    echo "no hook kernel is built for $OSTYPE/$HOSTTYPE"
    exit 1
  fi
  [ -f "$BIN" ] || { echo "hook kernel missing: $BIN"; exit 1; }
  [ -x "$BIN" ] || chmod +x "$BIN" 2>/dev/null
  "$BIN" --build-info >/dev/null 2>&1 && exit 0
  echo "hook kernel does not run here: $BIN"
  exit 1
fi

# A copied install can lose the executable bit; --check restores it.
if [ ! -x "$BIN" ]; then
  # Whoever asked must not read silence as "nothing there".
  case "${1:-}" in
    agy) echo '{}'; exit 0 ;;
    recall) echo "recall unavailable, search docs/brain/ by hand: no kernel at $BIN" >&2 ;;
    handoff) echo "handoff unavailable: no kernel at $BIN" >&2 ;;
    *) exit 0 ;;
  esac
  exit 1
fi
if [ "${1:-}" = "agy" ]; then
  # Antigravity wants an object even from a kernel that cannot start.
  "$BIN" "$@" || echo '{}'
  exit 0
fi
exec "$BIN" "$@"

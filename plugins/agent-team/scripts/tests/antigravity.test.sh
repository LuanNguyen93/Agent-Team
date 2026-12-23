#!/usr/bin/env bash
# Tests for the Antigravity edition
#
#   build-antigravity.sh  derives the Antigravity plugin from the Claude Code
#                         sources - manifest, hooks.json, converted agents.
#   hooks.json            the Antigravity wiring: session-routing.sh and
#                         hook.sh agy <Event>. What the guards decide is tested
#                         in kernel/rust/tests; a stub stands in here.
#
# Runs without node on purpose: Antigravity's shell often has none, and the
# hooks must not need it there.

set -u
unset AGENT_TEAM_HOOK_BIN AGENT_TEAM_NO_AUTOROUTE

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILD="$SCRIPT_DIR/../build-antigravity.sh"

PASS=0
FAIL=0
ok()   { PASS=$((PASS+1)); printf '  ok   %s\n' "$1"; }
nope() { FAIL=$((FAIL+1)); printf '  FAIL %s\n     %s\n' "$1" "$2"; }

TMP="$(mktemp -d 2>/dev/null || mktemp -d -t agentteam)"
trap 'rm -rf "$TMP"' EXIT
export TMPDIR="$TMP"

DEST="$TMP/plugins/agent-team"
WS="$TMP/ws"
mkdir -p "$WS"

echo "build-antigravity.sh"

t="builds into an empty destination"
OUT="$(bash "$BUILD" "$DEST" 2>&1)"; RC=$?
[ $RC -eq 0 ] && [ -f "$DEST/plugin.json" ] && [ -f "$DEST/hooks.json" ] && ok "$t" || nope "$t" "rc=$RC out='$OUT'"

t="refuses a destination it did not build"
mkdir -p "$TMP/foreign"
OUT="$(bash "$BUILD" "$TMP/foreign" 2>&1)"; RC=$?
[ $RC -ne 0 ] && ok "$t" || nope "$t" "rc=$RC"

t="rebuilds over its own output"
OUT="$(bash "$BUILD" "$DEST" 2>&1)"; RC=$?
[ $RC -eq 0 ] && ok "$t" || nope "$t" "rc=$RC out='$OUT'"

t="manifest carries only fields Antigravity reads"
grep -q '"author"\|"keywords"\|"license"' "$DEST/plugin.json" && nope "$t" "$(cat "$DEST/plugin.json")" || ok "$t"

t="hook commands go through bash with absolute script paths"
BAD="$(grep '"command"' "$DEST/hooks.json" | grep -v "\"bash $DEST/scripts/")"
[ -z "$BAD" ] && ok "$t" || nope "$t" "$BAD"

t="no agent keeps a Claude-only key or a bare skill name"
BAD="$(grep -l -E '^(skills|disallowedTools|color):|^model: (sonnet|opus|haiku)' "$DEST"/agents/*.md)"
[ -z "$BAD" ] && ok "$t" || nope "$t" "$BAD"

t="every agent declares tools"
BAD=""
for f in "$DEST"/agents/*.md; do grep -q '^tools:' "$f" || BAD="$BAD $f"; done
[ -z "$BAD" ] && ok "$t" || nope "$t" "$BAD"

t="read-only agents get no write tools"
BAD="$(grep -l -E '^  - (write_file|edit_file)$' "$DEST/agents/reviewer.md" "$DEST/agents/planner.md" "$DEST/agents/router.md")"
[ -z "$BAD" ] && ok "$t" || nope "$t" "$BAD"

t="implementer can write and run commands"
grep -q '^  - edit_file$' "$DEST/agents/implementer.md" && grep -q '^  - run_command$' "$DEST/agents/implementer.md" && ok "$t" || nope "$t" "$(sed -n '1,14p' "$DEST/agents/implementer.md")"

t="model tiers map haiku->flash, opus->pro"
grep -q '^model: flash$' "$DEST/agents/router.md" && grep -q '^model: pro$' "$DEST/agents/architect.md" && ok "$t" || nope "$t" "router/architect model wrong"

t="skills are listed as absolute SKILL.md paths that exist"
BAD=""
for p in $(grep -h -o "\`$DEST/skills/[^\`]*SKILL.md\`" "$DEST"/agents/*.md | tr -d '\`'); do [ -f "$p" ] || BAD="$BAD $p"; done
[ -z "$BAD" ] && ok "$t" || nope "$t" "$BAD"

t="no unresolved CLAUDE_PLUGIN_ROOT in skills or agents"
BAD="$(grep -rl 'CLAUDE_PLUGIN_ROOT' "$DEST/skills" "$DEST/agents")"
[ -z "$BAD" ] && ok "$t" || nope "$t" "$BAD"

t="commands ship as skills, with no commands/ folder"
BAD=""
for c in build pr ship spec stack-init upgrade; do
  grep -q "^name: $c$" "$DEST/skills/$c/SKILL.md" 2>/dev/null || BAD="$BAD $c"
done
[ -d "$DEST/commands" ] && BAD="$BAD commands/"
grep -l -E 'ARGUMENTS|^argument-hint:' "$DEST"/skills/*/SKILL.md >/dev/null 2>&1 && BAD="$BAD leftover-arguments"
[ -z "$BAD" ] && ok "$t" || nope "$t" "$BAD"

t="shipped scripts are executable"
BAD=""
for f in "$DEST"/scripts/*.sh; do [ -x "$f" ] || BAD="$BAD $f"; done
[ -z "$BAD" ] && ok "$t" || nope "$t" "$BAD"

t="ships the hook kernel, executable, without its source"
BAD=""
[ -f "$DEST/kernel/bin/MANIFEST" ] || BAD="no MANIFEST"
[ -e "$DEST/kernel/rust" ] && BAD="$BAD kernel/rust"
N=0
for f in "$DEST"/kernel/bin/*/agent-team-hook*; do
  [ -x "$f" ] || BAD="$BAD not-executable:$f"; N=$((N+1))
done
[ "$N" -eq 5 ] || BAD="$BAD binaries=$N"
[ -z "$BAD" ] && ok "$t" || nope "$t" "$BAD"

t="the shell guards are gone"
BAD="$(ls "$DEST"/scripts/*-guard.sh "$SCRIPT_DIR"/../*-guard.sh 2>/dev/null)"
[ -z "$BAD" ] && ok "$t" || nope "$t" "$BAD"

t="hooks.json registers the events of the contract"
WANT="SessionStart $DEST/scripts/session-routing.sh
SessionStart $DEST/scripts/hook.sh agy SessionStart
PreToolUse $DEST/scripts/hook.sh agy PreToolUse
PostToolUse $DEST/scripts/hook.sh agy PostToolUse
PreInvocation $DEST/scripts/hook.sh agy PreInvocation
Stop $DEST/scripts/hook.sh agy Stop"
GOT="$(awk '/^    "[A-Za-z]+": \[/ { split($0, q, "\""); event = q[2] }
  match($0, /"command": "bash [^"]*"/) { print event " " substr($0, RSTART + 17, RLENGTH - 18) }' "$DEST/hooks.json")"
[ "$GOT" = "$WANT" ] && ok "$t" || nope "$t" "$GOT"

t="tool hooks match the same tools, and every handler has timeout 10"
M='"matcher": "run_command|edit_file|write_file|write_to_file|replace_file_content|multi_replace_file_content"'
[ "$(grep -cF "$M" "$DEST/hooks.json")" = 2 ] && [ "$(grep -c '"timeout": 10 ' "$DEST/hooks.json")" = 6 ] \
  && ok "$t" || nope "$t" "$(cat "$DEST/hooks.json")"

echo
echo "hooks, as Antigravity runs them"

COMMON="\"conversationId\":\"conv-1\",\"rootConversationId\":\"conv-1\",\"workspacePaths\":[\"$WS\"],\"modelName\":\"auto\""
SUB="\"conversationId\":\"conv-2\",\"rootConversationId\":\"conv-1\",\"workspacePaths\":[\"$WS\"]"
printf '#!/usr/bin/env bash\n[ "$1" = --build-info ] && exit 0\nprintf "argv=%%s,%%s payload=%%s" "$1" "$2" "$(cat)"\n' > "$TMP/stub"
chmod +x "$TMP/stub"
hook() { # "script args" payload - runs like Antigravity: sh -c, cwd = plugin root
  (cd "$DEST" && printf '%s' "$2" | sh -c "bash ./scripts/$1" 2>/dev/null)
}

t="every kernel hook reaches the kernel as: agy <Event>"
BAD=""
for e in SessionStart PreToolUse PostToolUse PreInvocation Stop; do
  OUT="$(AGENT_TEAM_HOOK_BIN="$TMP/stub" hook "hook.sh agy $e" "{$COMMON}")"
  [ "$OUT" = "argv=agy,$e payload={$COMMON}" ] || BAD="$BAD $e:$OUT"
done
[ -z "$BAD" ] && ok "$t" || nope "$t" "$BAD"

t="session-routing injects a system message"
OUT="$(hook session-routing.sh "{$COMMON}")"
case "$OUT" in '{"injectSteps":[{"systemMessage":{"systemMessage":"The agent-team plugin is active.'*) ok "$t" ;; *) nope "$t" "out='$OUT'" ;; esac

t="session-routing reads .agent-team.json from the workspace, not the cwd"
echo '{"ui": false}' > "$WS/.agent-team.json"
OUT="$(hook session-routing.sh "{$COMMON}")"
case "$OUT" in *"no UI surface"*) ok "$t" ;; *) nope "$t" "out='$OUT'" ;; esac
rm -f "$WS/.agent-team.json"

t="session-routing says nothing to a subagent"
OUT="$(hook session-routing.sh "{$SUB}")"
[ "$OUT" = "{}" ] && ok "$t" || nope "$t" "out='$OUT'"

t="a kernel that cannot run is reported inside the one JSON object"
OUT="$(AGENT_TEAM_HOOK_BIN="$TMP/nokernel" hook session-routing.sh "{$COMMON}")"
case "$OUT" in '{"injectSteps"'*"guards are OFF"*'"}}]}') ok "$t" ;; *) nope "$t" "out='$OUT'" ;; esac
t="with routing off, only the warning is injected"
OUT="$(AGENT_TEAM_NO_AUTOROUTE=1 AGENT_TEAM_HOOK_BIN="$TMP/nokernel" hook session-routing.sh "{$COMMON}")"
case "$OUT" in *workflow-router*) nope "$t" "out='$OUT'" ;; '{"injectSteps"'*"guards are OFF"*'"}}]}') ok "$t" ;; *) nope "$t" "out='$OUT'" ;; esac
t="routing off and a working kernel answers {}"
OUT="$(AGENT_TEAM_NO_AUTOROUTE=1 hook session-routing.sh "{$COMMON}")"
[ "$OUT" = "{}" ] && ok "$t" || nope "$t" "out='$OUT'"

echo
echo "passed: $PASS  failed: $FAIL"
[ "$FAIL" -eq 0 ]

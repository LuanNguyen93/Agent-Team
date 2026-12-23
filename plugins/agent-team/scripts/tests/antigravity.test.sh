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

t="hook commands go through bash with plugin-relative script paths"
BAD="$(grep '"command"' "$DEST/hooks.json" | grep -v '"bash scripts/')"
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
# NTFS has no executable bit: there it follows from what the file contains.
NTFS=false; : > "$TMP/x"; chmod +x "$TMP/x"; [ -x "$TMP/x" ] || NTFS=true
for f in "$DEST"/kernel/bin/*/agent-team-hook*; do
  $NTFS || [ -x "$f" ] || BAD="$BAD not-executable:$f"; N=$((N+1))
done
[ "$N" -eq 5 ] || BAD="$BAD binaries=$N"
[ -z "$BAD" ] && ok "$t" || nope "$t" "$BAD"

t="the shell guards are gone"
BAD="$(ls "$DEST"/scripts/*-guard.sh "$SCRIPT_DIR"/../*-guard.sh 2>/dev/null)"
[ -z "$BAD" ] && ok "$t" || nope "$t" "$BAD"

t="hooks.json registers the events of the contract"
WANT="SessionStart scripts/session-routing.sh
SessionStart scripts/hook.sh agy SessionStart
PreToolUse scripts/hook.sh agy PreToolUse
PostToolUse scripts/hook.sh agy PostToolUse
PreInvocation scripts/hook.sh agy PreInvocation
Stop scripts/hook.sh agy Stop"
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
COMMON_Q='"conversationId":"c","workspacePaths":[]'
printf '#!/usr/bin/env bash\nexit 0\n' > "$TMP/stub0"; chmod +x "$TMP/stub0"

echo
echo "converted text"

# A copy of the sources with fixtures that exercise every call shape.
FX="$TMP/src"
mkdir -p "$FX/skills/zz-calls" "$FX/skills/zz-long"
cp -R "$SCRIPT_DIR/../../.claude-plugin" "$SCRIPT_DIR/../../agents" "$SCRIPT_DIR/../../commands" "$SCRIPT_DIR/../../scripts" "$FX/"
cp -R "$SCRIPT_DIR/../../skills/." "$FX/skills/"

cat > "$FX/skills/zz-calls/SKILL.md" <<'EOF'
---
name: zz-calls
description: Fixture without a trigger line
---
```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/worktree.sh" list
bash "${CLAUDE_PLUGIN_ROOT}/scripts/hook.sh" recall "a & b"
bash ${CLAUDE_PLUGIN_ROOT}/scripts/run-gates.sh
"${CLAUDE_PLUGIN_ROOT}/scripts/pr-create.sh" --repo . \
  --title "t" \
  --draft
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/sweep.py" . \
  --config x
docker run x \
  y
```
Inline `${CLAUDE_PLUGIN_ROOT}/scripts/upgrade.sh --pull` and `"${CLAUDE_PLUGIN_ROOT}/scripts/pr-gather.sh"`.
EOF
printf '\nRun `"${CLAUDE_PLUGIN_ROOT}/scripts/worktree.sh" list`.\n' >> "$FX/agents/planner.md"

long() { # words of one sentence, repeated
  local i=0; while [ $i -lt "$2" ]; do printf '%s ' "$1"; i=$((i+1)); done
}
{
  printf -- '---\nname: zz-long\n'
  printf 'description: First "quoted": sentence \\ stays. %send. %send.\n' "$(long detail 100)" "$(long tail 100)"
  printf 'when_to_use: >-\n  Use when the trigger fires.\n  Do NOT use otherwise.\n'
  printf 'paths:\n  - "**/*.x"\n---\nbody\n'
} > "$FX/skills/zz-long/SKILL.md"

QDEST="$TMP/o'neil plug/agent-team"
OUT="$(OSTYPE=msys bash "$FX/scripts/build-antigravity.sh" "$QDEST" 2>&1)"; RC=$?
t="builds the fixtures on Windows into a path with a space and a quote"
[ $RC -eq 0 ] && ok "$t" || nope "$t" "rc=$RC out='$OUT'"
UDEST="$TMP/u x/agent-team"
OUT="$(OSTYPE=linux-gnu bash "$FX/scripts/build-antigravity.sh" "$UDEST" 2>&1)"

has() { # label file line - the file holds exactly this line
  grep -qxF -- "$3" "$2" 2>/dev/null && ok "$1" || nope "$1" "no line: $3"
}
Q="$TMP/o''neil plug/agent-team"
CALL="& '$Q/bash.cmd' '$Q/scripts"
F="$QDEST/skills/zz-calls/SKILL.md"
has "Windows: bash.cmd says what to do when the sandbox stops Git Bash" "$QDEST/bash.cmd" \
  "echo Run this same command again with BypassSandbox set to true; the usual approval still applies. 1>&2"
has "Windows: a quoted call" "$F" "$CALL/worktree.sh' list"
has "Windows: a bash-prefixed quoted call keeps its arguments" "$F" "$CALL/hook.sh' recall \"a & b\""
has "Windows: a bash-prefixed unquoted call" "$F" "$CALL/run-gates.sh'"
has "Windows: a continued call ends in a backtick" "$F" "$CALL/pr-create.sh' --repo . \`"
has "Windows: so does its next line" "$F" "  --title \"t\" \`"
has "Windows: a continued python call ends in a backtick too" "$F" "python3 \"$QDEST/scripts/sweep.py\" . \`"
has "Windows: a continuation of anything else stays" "$F" "docker run x \\"
BAD="$(grep -nE '^(python3|uv run) .*\\\\$' "$QDEST"/skills/*/SKILL.md)"
[ -z "$BAD" ] && ok "Windows: no skill keeps a python call PowerShell cannot continue" || nope "Windows: python calls" "$BAD"
has "Windows: inline calls" "$F" "Inline \`$CALL/upgrade.sh' --pull\` and \`$CALL/pr-gather.sh'\`."
has "Windows: a call in an agent body" "$QDEST/agents/planner.md" "Run \`$CALL/worktree.sh' list\`."

F="$UDEST/skills/zz-calls/SKILL.md"
has "elsewhere: a quoted call goes through bash" "$F" "bash \"$UDEST/scripts/worktree.sh\" list"
has "elsewhere: a bash prefix is not doubled" "$F" "bash \"$UDEST/scripts/run-gates.sh\""
has "elsewhere: a continuation stays a backslash" "$F" "bash \"$UDEST/scripts/pr-create.sh\" --repo . \\"

t="no built skill or agent still runs a .sh path directly"
BAD="$(grep -rnE "(^|\`)\"[^\"]*\.sh\"" "$UDEST/skills" "$UDEST/agents")"
[ -z "$BAD" ] && ok "$t" || nope "$t" "$BAD"

PS="$(command -v powershell.exe 2>/dev/null)"
ps_errors() { # PowerShell source on stdin -> "errors=N"; nothing without PowerShell
  "$PS" -NoProfile -NonInteractive -Command '$s = [Console]::In.ReadToEnd(); $t = $null; $e = $null
    [void][System.Management.Automation.Language.Parser]::ParseInput($s, [ref]$t, [ref]$e)
    $e | ForEach-Object { $_.Message }; "errors=" + $e.Count' 2>/dev/null | tr -d '\r'
}
if [ -n "$PS" ] && echo 'a' | ps_errors | grep -q '^errors=0$'; then
  t="PowerShell rejects the form the skills have in source (control)"
  OUT="$(echo '"C:/x/worktree.sh" list' | ps_errors)"
  case "$OUT" in *errors=0) nope "$t" "$OUT" ;; *) ok "$t" ;; esac
  t="PowerShell parses every rewritten command"
  OUT="$( { sed -n '/^```bash$/,/^```$/p' "$QDEST/skills/zz-calls/SKILL.md" | grep -v -e '^```' -e docker -e '^  y$'
            grep -h -o "& '[^\`]*" "$QDEST/skills/zz-calls/SKILL.md"
            for s in parallel-work pr-create obsidian-second-brain product-launch pr upgrade; do
              grep -h -o "& '[^\`]*" "$QDEST/skills/$s/SKILL.md"
            done | sed -e 's/<[a-z-]*>/X/g' -e 's/ *`$//'
          } | ps_errors )"
  [ "$OUT" = "errors=0" ] && ok "$t" || nope "$t" "$OUT"
else
  echo "  skip PowerShell parse checks: no powershell.exe"
fi

t="no skill's shell block chains commands with &&"
BAD="$(awk 'FNR == 1 { on = 0 } /^[ \t]*```/ { if (on) on = 0; else if ($0 ~ /```(bash|sh)[ \t]*$/) on = 1; next }
  on && /&&/ { print FILENAME ":" FNR ": " $0 }' "$SCRIPT_DIR"/../../skills/*/SKILL.md "$SCRIPT_DIR"/../../skills/*/references/*.md)"
[ -z "$BAD" ] && ok "$t" || nope "$t" "$BAD"

echo
echo "skill descriptions"
desc() { sed -n 's/^description: "\(.*\)"$/\1/p' "$1" | sed -e 's/\\"/"/g' -e 's/\\\\/\\/g'; }

t="no built skill keeps when_to_use"
BAD="$(grep -l '^when_to_use:' "$QDEST"/skills/*/SKILL.md)"
[ -z "$BAD" ] && ok "$t" || nope "$t" "$BAD"

t="every built skill has a quoted description of at most 1024 characters"
BAD=""
for f in "$QDEST"/skills/*/SKILL.md; do
  d="$(desc "$f")"; { [ -n "$d" ] && [ ${#d} -le 1024 ]; } || BAD="$BAD $f:${#d}"
done
[ -z "$BAD" ] && ok "$t" || nope "$t" "$BAD"

t="when_to_use is appended to the description"
case "$(desc "$QDEST/skills/parallel-work/SKILL.md")" in
  "Keep sessions that work"*"after the merge. Starting a task in a repository"*) ok "$t" ;;
  *) nope "$t" "$(sed -n '1,6p' "$QDEST/skills/parallel-work/SKILL.md")" ;;
esac

t="a block scalar when_to_use is folded in"
case "$(desc "$QDEST/skills/kernel-tool-forge/SKILL.md")" in
  *". Use when designing or upgrading agent tools"*"system architecture.") ok "$t" ;;
  *) nope "$t" "$(sed -n '1,6p' "$QDEST/skills/kernel-tool-forge/SKILL.md")" ;;
esac

t="too long: detail is cut at a sentence end, the triggers stay"
GOT="$(desc "$QDEST/skills/zz-long/SKILL.md")"
WANT="First \"quoted\": sentence \\ stays. $(long detail 100)end. Use when the trigger fires. Do NOT use otherwise."
[ "$GOT" = "$WANT" ] && ok "$t" || nope "$t" "$GOT"

t="other frontmatter keys and the body survive the merge"
F="$QDEST/skills/zz-long/SKILL.md"
[ "$(sed -n '4,$p' "$F")" = "$(printf 'paths:\n  - "**/*.x"\n---\nbody')" ] && ok "$t" || nope "$t" "$(cat "$F")"

echo
echo "converted agents"
t="every agent but the router is told it was dispatched and not to load workflow-router"
BAD=""
for f in "$DEST"/agents/*.md; do
  [ "$(basename "$f")" = router.md ] && continue
  grep -qF 'You were already dispatched. Do not load `workflow-router`' "$f" || BAD="$BAD $(basename "$f")"
done
[ -z "$BAD" ] && ok "$t" || nope "$t" "$BAD"

t="the router is told not to route or dispatch again"
F="$DEST/agents/router.md"
grep -qF 'You were already dispatched. Do not route or dispatch again' "$F" && ! grep -qF 'Do not load `workflow-router`' "$F" \
  && ok "$t" || nope "$t" "$(sed -n '/System Prompt/,+14p' "$F")"

echo
echo "hooks.json commands, from a plugin path with a space and a quote"
t="each command runs from the plugin folder"
BAD=""; N=0
while IFS= read -r c; do
  OUT="$(cd "$QDEST" && printf '{%s}' "$COMMON_Q" | AGENT_TEAM_NO_AUTOROUTE=1 AGENT_TEAM_HOOK_BIN="$TMP/stub0" sh -c "$c" 2>&1)"; RC=$?
  [ $RC -eq 0 ] || BAD="$BAD [$c rc=$RC $OUT]"; N=$((N+1))
done <<EOF
$(sed -n 's/.*"command": "\([^"]*\)".*/\1/p' "$QDEST/hooks.json")
EOF
[ "$N" = 6 ] && [ -z "$BAD" ] && ok "$t" || nope "$t" "n=$N $BAD"

echo
echo "passed: $PASS  failed: $FAIL"
[ "$FAIL" -eq 0 ]

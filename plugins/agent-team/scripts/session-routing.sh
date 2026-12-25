#!/usr/bin/env bash
# SessionStart hook: make the team the default path for build-shaped work.
#
# Without this, the plugin is inert until the user types /build - skills only
# load when the model judges them relevant, and nothing otherwise tells it to
# route. Claude Code adds SessionStart stdout to context; Antigravity wants the
# same text wrapped as an injected system message.
#
# Keep it SHORT. It costs context on every request of every session.
#
# Opt out with AGENT_TEAM_NO_AUTOROUTE=1.

set -uo pipefail

PAYLOAD="$(cat)"

. "$(dirname "$0")/agy-lib.sh"
AGY=0
agy_is_payload "$PAYLOAD" && AGY=1

# An Antigravity subagent fires its own SessionStart. It was dispatched with its
# task, so routing and notes are for the root conversation only.
if [ "$AGY" = "1" ]; then
  ROOT_ID="$(agy_string_field "$PAYLOAD" rootConversationId)"
  if [ -n "$ROOT_ID" ] && [ "$ROOT_ID" != "$(agy_string_field "$PAYLOAD" conversationId)" ]; then
    echo '{}'
    exit 0
  fi
fi

# Antigravity takes one JSON object; Claude Code takes plain text.
say() {
  if [ "$AGY" = "1" ]; then
    printf '{"injectSteps":[{"systemMessage":{"systemMessage":%s}}]}\n' "$(agy_json_string "$1")"
  else
    printf '%s\n' "$1"
  fi
}

# The per-tool-call guards all live in the hook kernel. If it cannot run here
# they are silently off, which looks exactly like "nothing to report" - so say
# it, even to someone who opted out of routing. --check also restores a lost
# executable bit.
WARNING=""
if ! PROBLEM="$(bash "$(dirname "$0")/hook.sh" --check 2>/dev/null)"; then
  if [ "$AGY" = "1" ]; then
    UNCHECKED="Nothing will check commit attribution, worktree pruning or file length, and no
session memory is kept or recalled."
  else
    UNCHECKED="Nothing will check commit attribution, tier delegation, context size, heavy
loads, subagent budgets or file length."
  fi
  WARNING="agent-team guards are OFF in this session: ${PROBLEM:-the hook kernel failed}.
$UNCHECKED Tell the user once, in one line."
fi

if [ "${AGENT_TEAM_NO_AUTOROUTE:-}" = "1" ]; then
  if [ -n "$WARNING" ]; then say "$WARNING"; elif [ "$AGY" = "1" ]; then echo '{}'; fi
  exit 0
fi

MSG='The agent-team plugin is active. For any request to build, change, fix, or
design software in this session:

- Load `workflow-router` and route through it. Do not implement directly or
  wait for /build.
- Before work, state the decision record (kind and risk, with the rule). Count
  review passes and fix attempts with `loop_ledger.py`, not from memory.
- No code before a plan; a small fix may state it in one sentence.
- Write the failing test first and report the actual result. Never claim a
  gate passed that you did not run.
- Review runs on a fresh context via the `reviewer` agent - never the one that
  wrote the code.
- Do not pause for routine approval. Decide reversible in-scope choices
  yourself; ask before irreversible, outward, paid or scope-changing ones.
- "Tests pass" is not done. If the instructions your user wrote (CLAUDE.md,
  AGENTS.md) ask for finishing steps such as commit, push, PR or merge, do each
  one, in order, once gates and review are clean.
- Exception: if the user asks to vibe or prototype, use VIBE mode from
  `workflow-router`. It covers only that prototype, and replaces the plan, test,
  review and finishing-step rules above. VIBE never pushes or opens a PR.

The rules above are for build requests. Answer a question yourself when one or
two lookups settle it. When it needs reading several files or checking an outside
source, dispatch `researcher`. Never state a version, price or limit from memory.
Reply in the language the user writes in. Code identifiers stay English; files,
docs and UI text follow the project'\''s language and instructions.'

# Tell the session when the owned scope has no UI, so it does not waste context
# considering UI-only agents and skills. Absent key means unknown, not "no UI" -
# only an explicit `false` triggers the hint. Keep it to one line; see the note
# above about cost per request.
if [ "$AGY" = "1" ]; then
  ROOT="$(agy_workspace "$PAYLOAD")"
else
  ROOT="${CLAUDE_PROJECT_DIR:-$PWD}"
fi
# Plain text match, not a JSON parser - works without node, which is often
# absent on the Go/Python/.NET projects this hint targets most. Only an
# explicit `false` matches; absent key, `true`, and malformed JSON all stay
# silent because none of them contain this literal.
if [ -n "$ROOT" ] && [ -f "$ROOT/.agent-team.json" ] && grep -Eq '"ui"[[:space:]]*:[[:space:]]*false' "$ROOT/.agent-team.json" 2>/dev/null; then
  MSG="$MSG
no UI surface in this project - ux-designer, frontend-implementer, design-intelligence, ui-layout, react-performance, browser-verify are not in play"
fi

[ -z "$WARNING" ] || MSG="$MSG

$WARNING"

say "$MSG"

exit 0

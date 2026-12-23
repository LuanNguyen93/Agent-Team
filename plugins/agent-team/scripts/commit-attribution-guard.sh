#!/usr/bin/env bash
# Antigravity PreToolUse hook on run_command: block a git
# commit, git tag or PR-creating command whose message carries tool attribution
# - a `Co-Authored-By` trailer naming an AI or its vendor, a "generated with"
# line, or a robot badge.
#
# Doctrine lives in skills/quality-gates/SKILL.md ("Atomic commits"). Prose was
# not enough: the harness adds the trailer by default at message-composition
# time, and any commit made outside /ship never reads that skill. This hook is
# the enforcement that reaches every context, main or subagent, at the moment
# the command is about to run.
#
# Claude Code enforces the same rule in the hook kernel
# (kernel/rust/src/guards/attribution.rs); keep the pattern lists in step.
#
# Answers {"decision":"deny"} to block and {} otherwise. Never
# "allow" - that would auto-approve every command and skip the user's own
# permission prompt.
#
# Fails open on: a non-shell tool, a payload that is not Antigravity's, or
# a command that is not a commit/tag/PR.
#
# The doctrine is a default, not a prohibition on what the user may want:
# AGENT_TEAM_ALLOW_ATTRIBUTION=1 opts out for a user who asks for the trailer.

set -uo pipefail

PAYLOAD="$(cat)"

. "$(dirname "$0")/agy-lib.sh"

pass() {
  echo '{"decision": "allow"}'
  exit 0
}

agy_is_payload "$PAYLOAD" || exit 0
[ "${AGENT_TEAM_ALLOW_ATTRIBUTION:-}" = "1" ] && pass

# The matcher already limits this to run_command, and the patterns below are
# distinctive enough to match against the raw payload: JSON escaping leaves
# "git commit" and "co-authored-by:" intact.
[ "$(agy_string_field "$PAYLOAD" name)" = "run_command" ] || pass
CMD="$(agy_string_field "$PAYLOAD" CommandLine)"
BADGE=""
# The badge arrives either as raw UTF-8 or as a JSON surrogate-pair escape.
if printf '%s' "$PAYLOAD" | LC_ALL=C grep -q -e "$(printf '\360\237\244\226')" || printf '%s' "$PAYLOAD" | LC_ALL=C grep -q -i -e '\\ud83e\\udd16'; then
  BADGE="badge"
fi

[ -n "$CMD" ] || pass

# Only commands that write a message someone will read later.
case "$CMD" in
  *"git commit"*|*"git tag"*|*"gh pr create"*|*"gh pr edit"*|*"glab mr create"*|*"az repos pr create"*) ;;
  *) pass ;;
esac

LOWER="$(printf '%s' "$CMD" | tr '[:upper:]' '[:lower:]')"

FOUND=""
case "$LOWER" in
  *"co-authored-by:"*claude*|*"co-authored-by:"*anthropic*|*"co-authored-by:"*"noreply@anthropic"*)
    FOUND="a Co-Authored-By trailer naming an AI" ;;
  *"co-authored-by:"*gemini*|*"co-authored-by:"*antigravity*)
    FOUND="a Co-Authored-By trailer naming an AI" ;;
  *"generated with"*|*"co-authored-by:"*" ai "*|*"co-authored-by:"*copilot*|*"co-authored-by:"*cursor*)
    FOUND="a \"generated with\" line" ;;
esac

# The robot badge, flagged above.
if [ -z "$FOUND" ] && [ "$BADGE" = "badge" ]; then
  FOUND="a robot badge"
fi

[ -n "$FOUND" ] || pass

REASON="Blocked: this command's message carries $FOUND.

Re-issue it with the attribution removed. A commit's authorship line
says who is accountable for the change, and that is the person who
reviewed it and pressed the button, not the tool that typed it.
See skills/quality-gates/SKILL.md, \"Atomic commits\".

If the user explicitly asked for the attribution, set
AGENT_TEAM_ALLOW_ATTRIBUTION=1 for that command."

printf '{"decision":"deny","reason":%s}\n' "$(agy_json_string "$REASON")"
exit 0

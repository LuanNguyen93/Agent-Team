#!/usr/bin/env bash
# Antigravity PostToolUse hook on edit_file|write_file: after a file is
# written, if it now exceeds AGENT_TEAM_MAX_FILE_LINES (default 800) lines,
# tell the writer once - per file, per session - to split it before moving on.
#
# Doctrine lives in skills/quality-gates/SKILL.md ("File length"); this hook is
# the reminder that reaches whichever context is doing the writing, main or
# subagent, at the moment the file crosses the line. It never blocks: a file
# mid-refactor may legitimately be long for one edit, and the reviewer holds
# the hard line.
#
# Claude Code does the same in the hook kernel
# (kernel/rust/src/guards/file_length.rs). Here, PostToolUse can only
# answer {}, so the note is queued and the same script, registered on
# PreInvocation, delivers it as an ephemeral message before the next model call.
#
# Fails open on: non-matching tool, missing file, unparseable payload, or an
# unwritable state dir. Skips files that are generated rather than written
# (lockfiles, minified bundles, snapshots).
#
# Opt out with AGENT_TEAM_SKIP_FILE_LENGTH_GUARD=1.

set -uo pipefail

PAYLOAD="$(cat)"

. "$(dirname "$0")/agy-lib.sh"

pass() {
  echo '{}'
  exit 0
}

agy_is_payload "$PAYLOAD" || exit 0
[ "${AGENT_TEAM_SKIP_FILE_LENGTH_GUARD:-}" = "1" ] && pass

SESSION="$(agy_string_field "$PAYLOAD" conversationId)"
[ -n "$SESSION" ] || pass
DIR_STATE="$(agy_state_dir)" || pass
PENDING="$DIR_STATE/file-length-pending-$SESSION"

# PreInvocation: hand over whatever PostToolUse queued.
case "$PAYLOAD" in
  *'"invocationNum"'*|*'"initialNumSteps"'*)
    [ -s "$PENDING" ] || pass
    NOTE="$(cat "$PENDING" 2>/dev/null)"
    rm -f "$PENDING" 2>/dev/null
    [ -n "$NOTE" ] || pass
    printf '{"injectSteps":[{"ephemeralMessage":%s}]}\n' "$(agy_json_string "$NOTE")"
    exit 0
    ;;
esac

TOOL="$(agy_string_field "$PAYLOAD" name)"
FILE="$(agy_string_field "$PAYLOAD" Path)"
[ -n "$FILE" ] || FILE="$(agy_string_field "$PAYLOAD" TargetFile)"
case "$TOOL" in
  edit_file|write_file|write_to_file|replace_file_content|multi_replace_file_content) ;;
  *) pass ;;
esac

[ -n "$FILE" ] && [ -f "$FILE" ] || pass

BASE="$(basename "$FILE")"
case "$BASE" in
  package-lock.json|yarn.lock|pnpm-lock.yaml|Cargo.lock|go.sum|poetry.lock|Gemfile.lock|composer.lock|*.min.js|*.min.css|*.snap|*.svg|*.json|*.lock|*.map) pass ;;
esac

LINES="$(wc -l < "$FILE" 2>/dev/null | tr -d '[:space:]')"
case "$LINES" in ''|*[!0-9]*) pass ;; esac

LIMIT="${AGENT_TEAM_MAX_FILE_LINES:-800}"
[ "$LINES" -le "$LIMIT" ] && pass

# One nudge per file per session. Key by a hash of the path so odd characters
# never reach the filesystem; cksum is POSIX, unlike md5sum/shasum.
KEY="$(printf '%s' "$FILE" | cksum | cut -d' ' -f1)"
STAMP="$DIR_STATE/file-length-stamp-$SESSION-$KEY"
[ -f "$STAMP" ] && pass
{ printf '' > "$STAMP"; } 2>/dev/null || pass

MESSAGE="File length: $FILE is now $LINES lines, over the $LIMIT-line limit
(quality-gates skill, \"File length\").

Split it before moving on - by responsibility, not by line count: extract the
cohesive cluster (a type family, a handler group, a helper set) into its own
module and import it. Do it inside the current red-green cycle so the suite
stays green. The reviewer blocks on files over the limit that the plan did not
explicitly exempt.

This fires once per file per session."

{ printf '%s\n\n' "$MESSAGE" >> "$PENDING"; } 2>/dev/null
pass

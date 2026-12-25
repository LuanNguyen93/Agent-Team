#!/usr/bin/env bash
# Tests for tools/release.sh, and for the change-fragment rule in check 3 of
# plugin-shipping.test.sh. Everything runs in throwaway repositories.
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RELEASE="$SCRIPT_DIR/release.sh"
SHIPPING="$SCRIPT_DIR/../plugins/agent-team/scripts/tests/plugin-shipping.test.sh"
PASS=0; FAIL=0
ok()   { PASS=$((PASS+1)); printf '  ok   %s\n' "$1"; }
nope() { FAIL=$((FAIL+1)); printf '  FAIL %s\n     %s\n' "$1" "$2"; }
command -v node >/dev/null 2>&1 || { echo "node not available - skipping"; exit 0; }

TMP="$(mktemp -d 2>/dev/null || mktemp -d -t agentteam)"; trap 'rm -rf "$TMP"' EXIT
MANIFEST_PATH=plugins/agent-team/.claude-plugin/plugin.json
N=0

manifest() { # version, line ending
  printf '{%s  "name": "agent-team",%s  "version": "%s",%s  "keywords": ["a"]%s}%s' \
    "$2" "$2" "$1" "$2" "$2" "$2"
}

new_repo() { # sets R to a fresh tree at version 0.3.4 with no fragments
  N=$((N+1)); R="$TMP/r$N"
  mkdir -p "$R/plugins/agent-team/.claude-plugin" "$R/changes"
  manifest 0.3.4 $'\n' > "$R/$MANIFEST_PATH"
  echo "how to write a fragment" > "$R/changes/README.md"
}

frag() { printf 'bump: %s\n\n%s\n' "$2" "summary of $1" > "$R/changes/$1.md"; } # slug, level
snapshot() { (cd "$1" && find . -type f ! -path './.git/*' | sort | while read -r f; do printf '%s ' "$f"; cksum < "$f"; done); }
release() { OUT="$(bash "$RELEASE" --repo "$R" "$@" 2>&1)"; RC=$?; }
bumped_to() { manifest "$1" $'\n' | cmp -s - "$R/$MANIFEST_PATH"; }

echo "release.sh"
t="no fragments: exit 0, says so, changes nothing"
new_repo; BEFORE="$(snapshot "$R")"; release
[ $RC -eq 0 ] && printf '%s' "$OUT" | grep -q 'nothing to release' && [ "$BEFORE" = "$(snapshot "$R")" ] && ok "$t" || nope "$t" "rc=$RC $OUT"

t="one patch: bumps patch only, deletes the fragment, keeps README, prints the summary"
new_repo; frag one patch; release
[ $RC -eq 0 ] && bumped_to 0.3.5 && [ ! -e "$R/changes/one.md" ] && [ -f "$R/changes/README.md" ] \
  && printf '%s' "$OUT" | grep -q '0\.3\.5' && printf '%s' "$OUT" | grep -q 'summary of one' && ok "$t" || nope "$t" "rc=$RC $OUT"

t="minor beats patch and resets patch"
new_repo; frag a patch; frag b minor; frag c patch; release
[ $RC -eq 0 ] && bumped_to 0.4.0 && [ "$(ls "$R/changes")" = "README.md" ] && ok "$t" || nope "$t" "rc=$RC $OUT"

t="major beats minor and resets minor and patch"
new_repo; frag a minor; frag b major; release
[ $RC -eq 0 ] && bumped_to 1.0.0 && ok "$t" || nope "$t" "rc=$RC $OUT"

t="bad first line: exit 1, file named, nothing changed"
new_repo; frag good patch; printf 'bump: huge\n\nx\n' > "$R/changes/wrong.md"; BEFORE="$(snapshot "$R")"; release
[ $RC -eq 1 ] && printf '%s' "$OUT" | grep -q 'changes/wrong.md' && [ "$BEFORE" = "$(snapshot "$R")" ] && ok "$t" || nope "$t" "rc=$RC $OUT"

t="no summary: exit 1, file named, nothing changed"
new_repo; frag good patch; printf 'bump: minor\n\n   \n' > "$R/changes/empty.md"; BEFORE="$(snapshot "$R")"; release
[ $RC -eq 1 ] && printf '%s' "$OUT" | grep -q 'changes/empty.md' && [ "$BEFORE" = "$(snapshot "$R")" ] && ok "$t" || nope "$t" "rc=$RC $OUT"

t="CRLF manifest and CRLF fragment: only the version changes, byte for byte"
new_repo; manifest 0.3.4 $'\r\n' > "$R/$MANIFEST_PATH"; printf 'bump: patch\r\n\r\ncrlf\r\n' > "$R/changes/w.md"; release
[ $RC -eq 0 ] && manifest 0.3.5 $'\r\n' | cmp -s - "$R/$MANIFEST_PATH" && ok "$t" || nope "$t" "rc=$RC $OUT $(od -c "$R/$MANIFEST_PATH")"

t="a manifest without a final newline stays without one"
new_repo; printf '{\n  "version": "0.3.4"\n}' > "$R/$MANIFEST_PATH"; frag a patch; release
[ $RC -eq 0 ] && printf '{\n  "version": "0.3.5"\n}' | cmp -s - "$R/$MANIFEST_PATH" && ok "$t" || nope "$t" "rc=$RC $OUT"

t="--dry-run prints the next version and changes nothing"
new_repo; frag a minor; BEFORE="$(snapshot "$R")"; release --dry-run
[ $RC -eq 0 ] && printf '%s' "$OUT" | grep -q '0\.4\.0' && printf '%s' "$OUT" | grep -q 'summary of a' && [ "$BEFORE" = "$(snapshot "$R")" ] && ok "$t" || nope "$t" "rc=$RC $OUT"

t="without --repo it releases the repository the script sits in"
new_repo; frag a patch; mkdir -p "$R/tools"; cp "$RELEASE" "$R/tools/release.sh" 2>/dev/null
OUT="$(cd "$TMP" && bash "$R/tools/release.sh" 2>&1)"; RC=$?
[ $RC -eq 0 ] && bumped_to 0.3.5 && ok "$t" || nope "$t" "rc=$RC $OUT"

t="a --repo without a manifest is an error, not 'nothing to release'"
new_repo; rm "$R/$MANIFEST_PATH"; release
[ $RC -eq 1 ] && ! printf '%s' "$OUT" | grep -q 'nothing to release' && ok "$t" || nope "$t" "rc=$RC $OUT"

t="a version that is not MAJOR.MINOR.PATCH is refused, nothing changed"
new_repo; manifest 1.0.0-beta $'\n' > "$R/$MANIFEST_PATH"; frag a patch; BEFORE="$(snapshot "$R")"; release
[ $RC -eq 1 ] && [ "$BEFORE" = "$(snapshot "$R")" ] && ok "$t" || nope "$t" "rc=$RC $OUT"

t="unknown argument: exit 2, nothing changed"
new_repo; frag a patch; BEFORE="$(snapshot "$R")"; release --publish
[ $RC -eq 2 ] && [ "$BEFORE" = "$(snapshot "$R")" ] && ok "$t" || nope "$t" "rc=$RC $OUT"

echo "plugin-shipping.test.sh, check 3"
git_r() { git -C "$R" "$@"; }
commit() { git_r add -A && git_r commit -qm "$1"; }

# The smallest tree in which every other check of the shipping test passes, so
# that its exit code speaks for check 3 alone.
new_tree() { # sets R to a committed repo on branch feat, level with origin/main
  new_repo
  local p="$R/plugins/agent-team"
  mkdir -p "$p/scripts/tests" "$p/tui" "$p/agents" "$p/commands" "$p/skills/handoff-contract" "$R/tools"
  cp "$SHIPPING" "$p/scripts/tests/"
  cp "$RELEASE" "$R/tools/release.sh" 2>/dev/null
  echo 'exit 0' > "$p/tui/check-binaries.sh"
  echo 'handoff-contract' > "$p/commands/go.md"
  echo 'short' > "$p/skills/handoff-contract/SKILL.md"
  git init -q "$R"; git_r config user.email t@t; git_r config user.name t; git_r config core.autocrlf false
  git_r checkout -q -b main; commit init
  git_r update-ref refs/remotes/origin/main HEAD
  git_r checkout -q -b feat
}
change_content() { echo more >> "$R/plugins/agent-team/commands/go.md"; }
land_on_main() { commit "$1"; git_r update-ref refs/remotes/origin/main HEAD; }
shipping() { OUT="$(bash "$R/plugins/agent-team/scripts/tests/plugin-shipping.test.sh" 2>&1)"; RC=$?; }
passes() { [ $RC -eq 0 ] && ok "$1" || nope "$1" "rc=$RC $OUT"; } # title
fails_with() { # title, expected text
  [ $RC -ne 0 ] && printf '%s' "$OUT" | grep -qF -- "$2" && ok "$1" || nope "$1" "rc=$RC $OUT"
}

new_tree; shipping; passes "no content change passes"

new_tree; change_content; commit change; shipping
fails_with "content change and no fragment fails, and says to add one" 'changes/<slug>.md'

new_tree; change_content; commit change; frag mine patch; shipping
passes "content change with an untracked fragment passes"
t="and reports the unreleased count"; printf '%s' "$OUT" | grep -q '1 unreleased change(s)' && ok "$t" || nope "$t" "$OUT"

new_tree; change_content; frag mine minor; commit change; shipping
passes "content change with a committed fragment passes"

new_tree; change_content; frag mine patch; git_r add -A; shipping
passes "uncommitted content with a staged fragment passes"

new_tree; printf 'patch\n\nx\n' > "$R/changes/broken.md"; shipping
fails_with "an invalid fragment fails and is named" 'changes/broken.md'

new_tree; change_content; manifest 0.4.0 $'\n' > "$R/$MANIFEST_PATH"; frag mine minor; commit change; shipping
fails_with "a version change together with a new fragment fails" 'pick one'

new_tree; change_content; manifest 0.4.0 $'\n' > "$R/$MANIFEST_PATH"; shipping
passes "a version change alone still passes"

new_tree; change_content; frag one minor; land_on_main merged
bash "$R/tools/release.sh" >/dev/null 2>&1; commit "chore(release): 0.4.0"; shipping
passes "the release commit (fragments deleted, version bumped) passes"
t="and that release commit really bumped and deleted"; bumped_to 0.4.0 && [ ! -e "$R/changes/one.md" ] && ok "$t" || nope "$t" "$(ls "$R/changes")"

new_tree; change_content; frag theirs patch; land_on_main merged; shipping
passes "merged but not yet released content passes on a branch that adds none"

new_tree; change_content; frag theirs patch; land_on_main merged; change_content; commit mine; shipping
fails_with "a branch cannot ride on a fragment that is already on main" 'changes/<slug>.md'

new_tree; rm "$R/changes/README.md"; land_on_main no-readme
change_content; echo "bump: patch" > "$R/changes/README.md"; commit change; shipping
fails_with "changes/README.md is not a fragment" 'changes/<slug>.md'

new_tree; git_r update-ref -d refs/remotes/origin/main; change_content; frag some patch; commit change; shipping
passes "without origin/main a present fragment counts"
t="and says the base was not checked"; printf '%s' "$OUT" | grep -q 'base not checked' && ok "$t" || nope "$t" "$OUT"

new_tree; git_r update-ref -d refs/remotes/origin/main; change_content; commit change; shipping
fails_with "without origin/main, no fragment still fails" 'changes/<slug>.md'

echo; echo "passed: $PASS  failed: $FAIL"; [ "$FAIL" -eq 0 ]

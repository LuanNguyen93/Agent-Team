#!/usr/bin/env bash
# Tests for upgrade.sh. It runs from a fake plugin tree with a temporary HOME,
# a stub `claude` and stub build scripts, so nothing real is ever touched.

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UPGRADE="$SCRIPT_DIR/../upgrade.sh"

PASS=0
FAIL=0
ok()   { PASS=$((PASS+1)); printf '  ok   %s\n' "$1"; }
nope() { FAIL=$((FAIL+1)); printf '  FAIL %s\n     %s\n' "$1" "$2"; }

TMP="$(mktemp -d 2>/dev/null || mktemp -d -t agentteam)"
TMP="$(cd "$TMP" && pwd -P)"
trap 'rm -rf "$TMP"' EXIT

# --- fixtures -----------------------------------------------------------------

make_plugin() { # dir version
  mkdir -p "$1/scripts" "$1/.claude-plugin"
  cp "$UPGRADE" "$1/scripts/upgrade.sh"
  printf '{\n  "name": "agent-team",\n  "version": "%s"\n}\n' "$2" > "$1/.claude-plugin/plugin.json"
  for p in antigravity codex; do
    cat > "$1/scripts/build-$p.sh" <<'EOF'
p="$(basename "$0" .sh)"; p="${p#build-}"
echo "$p from $(cd "$(dirname "$0")/.." && pwd) args=$*" >> "$STUB/log"
if [ -f "$STUB/fail-$p" ]; then cat "$STUB/fail-$p" >&2; exit 1; fi
EOF
  done
}

# entry scope version installPath [projectPath]
entry() {
  printf '  {\n    "id": "agent-team@agent-team",\n    "version": "%s",\n    "scope": "%s",\n' "$2" "$1"
  printf '    "enabled": true,\n    "installPath": "%s"' "$3"
  [ -n "${4:-}" ] && printf ',\n    "projectPath": "%s"' "$4"
  printf '\n  },\n'
}

setup() { # fresh case: sets STUB, HOME_DIR, PLUGIN, WS
  CASE="$TMP/case$((PASS+FAIL))"
  STUB="$CASE/stub"; HOME_DIR="$CASE/home"; WS="$CASE/ws"
  PLUGIN="$CASE/repo/plugins/agent-team"
  mkdir -p "$STUB/bin" "$HOME_DIR" "$WS"
  : > "$STUB/log"
  make_plugin "$PLUGIN" 9.9.9
  cat > "$STUB/bin/claude" <<'EOF'
#!/usr/bin/env bash
# list.json is what is installed now; list.json.<scope> replaces it on update.
echo "claude $* cwd=$PWD" >> "$STUB/log"
case "$*" in
  "plugin list --json") cat "$STUB/list.json" 2>/dev/null || echo "[]" ;;
  "plugin marketplace update agent-team") [ ! -f "$STUB/fail-marketplace" ] ;;
  "plugin update "*)
    scope="${5:-user}"
    [ -f "$STUB/fail-update" ] && { echo "boom: update failed" >&2; exit 1; }
    [ -f "$STUB/list.json.$scope" ] && cp "$STUB/list.json.$scope" "$STUB/list.json"
    exit 0 ;;
  "plugin validate "*) exit 0 ;;
esac
EOF
  chmod +x "$STUB/bin/claude"
}

run() { # args; sets OUT and RC
  OUT="$(cd "$WS" && HOME="$HOME_DIR" STUB="$STUB" PATH="$STUB/bin:/usr/bin:/bin" \
    bash "$PLUGIN/scripts/upgrade.sh" "$@" 2>&1)"
  RC=$?
}

has()   { case "$OUT" in *"$1"*) return 0 ;; *) return 1 ;; esac; }
called() { grep -q -- "$1" "$STUB/log"; }
check() { # name, condition already evaluated through $?
  if [ "$?" -eq 0 ]; then ok "$1"; else nope "$1" "rc=$RC out='$OUT' log='$(cat "$STUB/log")'"; fi
}

# --- cases --------------------------------------------------------------------

echo "upgrade.sh"

setup; rm -rf "$PLUGIN/.claude-plugin"; run --skip-tests
[ "$RC" -ne 0 ] && has "Agent-Team repository" && [ "$(printf '%s\n' "$OUT" | wc -l | tr -d ' ')" = 1 ] && ! called .
check "the Antigravity edition says in one line where to run it"

setup; run --skip-tests
[ "$RC" -eq 0 ] && has "Antigravity: skipped - not installed here" && ! called "^antigravity"
check "without ~/.gemini, Antigravity is skipped"

setup; mkdir "$HOME_DIR/.gemini"; run --skip-tests
[ "$RC" -eq 0 ] && has "Antigravity: updated to 9.9.9" && called "^antigravity .* args=$" && has "Codex: updated to 9.9.9"
check "with ~/.gemini, Antigravity is built without --force"

setup; mkdir "$HOME_DIR/.gemini"; run --skip-tests --force
[ "$RC" -eq 0 ] && called "^antigravity .* args=--force$"
check "--force reaches the Antigravity build"

setup; mkdir "$HOME_DIR/.gemini"
echo "refusing to replace X: it was not built by this script." > "$STUB/fail-antigravity"
run --skip-tests
[ "$RC" -ne 0 ] && has "Antigravity: failed - refusing to replace X" && has "--force" && has "Codex: updated"
check "a refused build is reported as failed and the rest still runs"

setup; echo "disk full" > "$STUB/fail-codex"; run --skip-tests
[ "$RC" -ne 0 ] && has "Codex: failed - disk full"
check "a failed Codex export is reported"

setup
entry user 0.1.0 /nowhere > "$STUB/list.json"
entry user 0.2.0 /nowhere > "$STUB/list.json.user"
run --skip-tests
[ "$RC" -eq 0 ] && has "Claude Code (user scope): updated 0.1.0 -> 0.2.0" &&
  [ "$(grep -n 'marketplace update agent-team' "$STUB/log" | cut -d: -f1)" -lt \
    "$(grep -n 'plugin update' "$STUB/log" | grep -v marketplace | cut -d: -f1)" ]
check "the marketplace is refreshed first and the new version reported"
! called "-s project"
check "no project update when there is no project install"

setup; entry user 0.2.0 /nowhere > "$STUB/list.json"; run --skip-tests
[ "$RC" -eq 0 ] && has "Claude Code (user scope): already at 0.2.0"
check "an unchanged version is not called an update"

setup
{ entry user 0.1.0 /nowhere; entry project 0.1.0 /nowhere "$WS"; } > "$STUB/list.json"
{ entry user 0.2.0 /nowhere; entry project 0.1.0 /nowhere "$WS"; } > "$STUB/list.json.user"
{ entry user 0.2.0 /nowhere; entry project 0.2.0 /nowhere "$WS"; } > "$STUB/list.json.project"
run --skip-tests
[ "$RC" -eq 0 ] && called "plugin update agent-team@agent-team -s project cwd=$WS" &&
  has "Claude Code (project scope): updated 0.1.0 -> 0.2.0"
check "a project install here is updated too"

setup; entry project 0.1.0 /nowhere /some/other/project > "$STUB/list.json"; run --skip-tests
[ "$RC" -eq 0 ] && has "Claude Code (project scope): skipped - installed for /some/other/project" &&
  ! called "plugin update agent-team@agent-team"
check "a project install elsewhere is named, not touched"

setup; entry user 0.1.0 /nowhere > "$STUB/list.json"; : > "$STUB/fail-update"; run --skip-tests
[ "$RC" -ne 0 ] && has "Claude Code (user scope): failed" && has "boom" && ! has "updated 0.1.0"
check "a failed plugin update is reported"

setup; entry user 0.1.0 /nowhere > "$STUB/list.json"; : > "$STUB/fail-marketplace"; run --skip-tests
[ "$RC" -ne 0 ] && has "Claude Code: failed - could not refresh the marketplace" &&
  ! called "plugin update agent-team@agent-team"
check "a failed marketplace refresh is reported"

setup; run --skip-tests
[ "$RC" -eq 0 ] && has "Claude Code: skipped - agent-team is not installed"
check "a plugin that is not installed is skipped"

setup; rm "$STUB/bin/claude"; run --skip-tests
[ "$RC" -eq 0 ] && has "Claude Code: skipped - claude CLI not found"
check "no claude CLI is a skip"

setup; mkdir "$HOME_DIR/.gemini" "$PLUGIN/tests" "$CASE/repo/.claude-plugin"
: > "$CASE/repo/.claude-plugin/marketplace.json"
printf 'import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        self.fail("no")\n' > "$PLUGIN/tests/test_x.py"
run
[ "$RC" -ne 0 ] && has "Quality gates: failed" && has "Antigravity: skipped - quality gates failed" && ! called .
check "failing gates still print a summary and change nothing"

# The plugin cache has no repository around it, and the gates read repo files.
setup; mkdir "$PLUGIN/tests"; printf 'raise SystemExit(1)\n' > "$PLUGIN/tests/test_broken.py"; run
[ "$RC" -eq 0 ] && has "Quality gates: skipped - not run outside the Agent-Team repository"
check "outside the repository the gates are reported as skipped"

setup; run --skip-tests --check-only
[ "$RC" -eq 0 ] && ! called .
check "--check-only changes nothing"

# /upgrade runs the copy in Claude Code's plugin cache: the other editions must
# be built from the version Claude Code has just fetched, not from that copy.
setup; mkdir "$HOME_DIR/.gemini"
make_plugin "$CASE/cache/10.0.0" 10.0.0
entry user 9.9.9 "$PLUGIN" > "$STUB/list.json"
entry user 10.0.0 "$CASE/cache/10.0.0" > "$STUB/list.json.user"
run --skip-tests
[ "$RC" -eq 0 ] && has "Antigravity: updated to 10.0.0" && called "^antigravity from $CASE/cache/10.0.0 "
check "from the plugin cache, the new version is what gets built"

# Windows lists the install as C:/..., which Git Bash calls /c/...
setup; mkdir "$HOME_DIR/.gemini"
make_plugin "$CASE/cache/10.0.0" 10.0.0
other="$(cd "$PLUGIN" && pwd -W 2>/dev/null)" || { other="$CASE/spelling"; ln -s "$PLUGIN" "$other"; }
entry user 9.9.9 "$other" > "$STUB/list.json"
entry user 10.0.0 "$CASE/cache/10.0.0" > "$STUB/list.json.user"
run --skip-tests
[ "$RC" -eq 0 ] && has "Antigravity: updated to 10.0.0" && called "^antigravity from $CASE/cache/10.0.0 "
check "another spelling of the same folder is still the plugin cache"

echo
echo "passed $PASS, failed $FAIL"
[ "$FAIL" -eq 0 ]

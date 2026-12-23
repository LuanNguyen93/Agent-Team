#!/usr/bin/env bash
# Self-Upgrade and Synchronization utility for Agent Team across platforms:
# Claude Code, Antigravity (Gemini), and Codex.
#
#   bash scripts/upgrade.sh [--pull] [--skip-tests] [--check-only] [--force]
#
# --force lets the Antigravity build replace a folder it did not build.
# Steps:
# 1. Inspect git upstream & current version.
# 2. Run verification quality gates (unit tests & platform tests).
# 3. Refresh the marketplace and update the Claude Code plugin.
# 4. Build the Antigravity edition, if ~/.gemini exists.
# 5. Export the skills to Codex (~/.agents/skills).
# 6. Report what happened on each platform; exit 1 if any step failed.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PLUGIN_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
REPO_ROOT="$(cd "$PLUGIN_ROOT/../.." && pwd)"

PULL=0
SKIP_TESTS=0
FORCE=0
CHECK_ONLY=0

for arg in "$@"; do
  case "$arg" in
    --pull) PULL=1 ;;
    --skip-tests) SKIP_TESTS=1 ;;
    --check-only) CHECK_ONLY=1 ;;
    --force) FORCE=1 ;;
    -h|--help)
      sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      echo "Unknown option: $arg" >&2
      exit 1
      ;;
  esac
done

MANIFEST="$PLUGIN_ROOT/.claude-plugin/plugin.json"
if [ ! -f "$MANIFEST" ]; then
  echo "upgrade.sh: run this from the Agent-Team repository or the Claude Code plugin, not the Antigravity edition." >&2
  exit 1
fi

manifest_version() { # plugin root
  sed -n -E 's/^[[:space:]]*"version"[[:space:]]*:[[:space:]]*"([^"]*)".*/\1/p' "$1/.claude-plugin/plugin.json" | head -n 1
}

# One "scope|version|projectPath|installPath" line per install of this plugin,
# read from the pretty-printed `claude plugin list --json`.
installs() {
  local json
  json="$(claude plugin list --json 2>/dev/null)" || return 1
  printf '%s\n' "$json" | tr -d '\r' | awk '
    function val(s) { sub(/^[^:]*:[[:space:]]*"/, "", s); sub(/",?[[:space:]]*$/, "", s); gsub(/\\\\/, "/", s); return s }
    function emit() { if (id == "agent-team@agent-team") print scope "|" ver "|" proj "|" path; id = scope = ver = proj = path = "" }
    /^[[:space:]]*"id":/ { emit(); id = val($0) }
    /^[[:space:]]*"version":/ { ver = val($0) }
    /^[[:space:]]*"scope":/ { scope = val($0) }
    /^[[:space:]]*"projectPath":/ { proj = val($0) }
    /^[[:space:]]*"installPath":/ { path = val($0) }
    END { emit() }'
}

field_of() { # install lines, scope, projectPath, field number
  printf '%s\n' "$1" | awk -F'|' -v s="$2" -v p="$3" -v n="$4" '$1 == s && $3 == p { print $n; exit }'
}

is_here() { # projectPath: is it the folder or repository we were run from?
  local want have
  want="$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]')"
  for have in "$PWD" "$(pwd -P)" "$(pwd -W 2>/dev/null || true)" "$(git rev-parse --show-toplevel 2>/dev/null || true)"; do
    [ "$(printf '%s' "$have" | tr '[:upper:]' '[:lower:]')" = "$want" ] && return 0
  done
  return 1
}

SUMMARY=""
FAILED=0
report() { SUMMARY="$SUMMARY$1
"; }
fail() { FAILED=1; report "$1"; }

finish() {
  echo ""
  echo "=================================================="
  if [ "$FAILED" = "0" ]; then
    echo "       Upgrade finished"
  else
    echo "       Upgrade finished with failures"
  fi
  echo "=================================================="
  printf '%s' "$SUMMARY"
  echo ""
  echo "Restart Claude Code or Antigravity to load what changed."
  exit "$FAILED"
}

# First line of a failed step's output that is not just a warning.
reason() { printf '%s\n' "$1" | grep -v '^warning' | head -n 1; }

echo "=================================================="
echo "    Agent Team Universal Self-Upgrade Engine      "
echo "=================================================="

# 1. Upstream & Version Check
VERSION="$(manifest_version "$PLUGIN_ROOT")"
echo "Current Version: $VERSION"

if command -v git >/dev/null 2>&1 && git -C "$REPO_ROOT" rev-parse --git-dir >/dev/null 2>&1; then
  BRANCH="$(git -C "$REPO_ROOT" branch --show-current 2>/dev/null || echo "detached")"
  COMMIT="$(git -C "$REPO_ROOT" rev-parse --short HEAD 2>/dev/null || echo "unknown")"
  echo "Git Branch: $BRANCH ($COMMIT)"

  if [ "$PULL" = "1" ]; then
    echo "Pulling latest updates from git upstream..."
    git -C "$REPO_ROOT" pull --rebase origin "$BRANCH" || {
      echo "Failed to pull from upstream. Aborting." >&2
      exit 1
    }
  fi
fi

# 2. Quality Gates & Regression Verification
run_gates() { # chained by hand: set -e is off inside a condition
  echo "1. Unit & Integrity Tests:" &&
  python3 -m unittest discover -s "$PLUGIN_ROOT/tests" &&
  echo "2. Plugin Shipping & Manifest Gates:" &&
  bash "$PLUGIN_ROOT/scripts/tests/plugin-shipping.test.sh" &&
  echo "3. Antigravity Platform Gates:" &&
  bash "$PLUGIN_ROOT/scripts/tests/antigravity.test.sh" &&
  echo "4. Agent Quantitative Benchmark & Eval Invariants:" &&
  python3 "$PLUGIN_ROOT/scripts/eval.py" --strict
}

if [ "$SKIP_TESTS" = "1" ]; then
  report "Quality gates: skipped - --skip-tests"
elif [ ! -f "$REPO_ROOT/.claude-plugin/marketplace.json" ]; then
  # The gates read repository files the plugin cache does not have.
  report "Quality gates: skipped - not run outside the Agent-Team repository"
else
  echo ""
  echo "--- Running Quality Gates & Invariant Verification ---"
  if run_gates; then
    echo "All Quality Gates passed successfully!"
  else
    fail "Quality gates: failed - see the output above"
    report "Claude Code: skipped - quality gates failed"
    report "Antigravity: skipped - quality gates failed"
    report "Codex: skipped - quality gates failed"
    finish
  fi
fi

if [ "$CHECK_ONLY" = "1" ]; then
  echo "Check-only mode completed. No files modified."
  exit 0
fi

# 3. Claude Code first: when this script runs from the plugin cache, the other
# editions must be built from the version fetched here, not from this copy.
SOURCE="$PLUGIN_ROOT"

update_scope() { # scope, projectPath ("" for user), version before
  local scope="$1" proj="$2" old="$3" out after new
  local label="Claude Code ($scope scope)"
  if ! out="$(cd "${proj:-.}" && claude plugin update agent-team@agent-team -s "$scope" 2>&1)"; then
    printf '%s\n' "$out"
    fail "$label: failed - $(reason "$out")"
    return
  fi
  printf '%s\n' "$out"
  after="$(installs)" || after=""
  new="$(field_of "$after" "$scope" "$proj" 2)"
  if [ -z "$new" ]; then
    fail "$label: failed - could not read the installed version after the update"
  elif [ "$new" = "$old" ]; then
    report "$label: already at $new"
  else
    report "$label: updated $old -> $new"
  fi
}

update_claude() {
  local out before scope ver proj path new_root
  if ! command -v claude >/dev/null 2>&1; then
    report "Claude Code: skipped - claude CLI not found on PATH"
    return
  fi
  if ! claude plugin validate "$PLUGIN_ROOT"; then
    fail "Claude Code: manifest validation failed"
  fi
  if ! before="$(installs)"; then
    fail "Claude Code: failed - could not list installed plugins"
    return
  fi
  if [ -z "$before" ]; then
    report "Claude Code: skipped - agent-team is not installed (claude plugin install agent-team@agent-team)"
    return
  fi
  if ! out="$(claude plugin marketplace update agent-team 2>&1)"; then
    printf '%s\n' "$out"
    fail "Claude Code: failed - could not refresh the marketplace"
    return
  fi
  while IFS='|' read -r scope ver proj path <&3; do
    if [ "$scope" = "user" ]; then
      update_scope user "" "$ver"
    elif is_here "$proj"; then
      update_scope "$scope" "$proj" "$ver"
    else
      report "Claude Code ($scope scope): skipped - installed for $proj, run the upgrade from there"
      continue
    fi
    # Running from the plugin cache: build from what this install became.
    # -ef, because Git Bash and Claude Code spell one folder differently.
    if [ "$path" -ef "$PLUGIN_ROOT" ] && [ "$SOURCE" = "$PLUGIN_ROOT" ]; then
      new_root="$(field_of "$(installs || true)" "$scope" "$proj" 4)"
      [ -f "$new_root/.claude-plugin/plugin.json" ] && SOURCE="$new_root"
    fi
  done 3<<EOF
$before
EOF
}

echo ""
echo "--- Synchronizing Claude Code Platform ---"
update_claude
VERSION="$(manifest_version "$SOURCE")"

# 4. Antigravity, only for someone who has it.
echo ""
echo "--- Synchronizing Antigravity Platform ---"
if [ ! -d "$HOME/.gemini" ]; then
  report "Antigravity: skipped - not installed here (no ~/.gemini)"
else
  build_args=""
  [ "$FORCE" = "1" ] && build_args="--force"
  # shellcheck disable=SC2086 # empty means no argument at all
  if out="$(bash "$SOURCE/scripts/build-antigravity.sh" $build_args 2>&1)"; then
    printf '%s\n' "$out"
    report "Antigravity: updated to $VERSION (~/.gemini/config/plugins/agent-team)"
  else
    printf '%s\n' "$out"
    hint=""
    case "$out" in *"refusing to replace"*) hint=" (--force replaces it)" ;; esac
    fail "Antigravity: failed - $(reason "$out")$hint"
  fi
fi

# 5. Codex
echo ""
echo "--- Synchronizing Codex Platform ---"
if out="$(bash "$SOURCE/scripts/build-codex.sh" --force 2>&1)"; then
  printf '%s\n' "$out"
  report "Codex: updated to $VERSION (~/.agents/skills)"
else
  printf '%s\n' "$out"
  fail "Codex: failed - $(reason "$out")"
fi

finish

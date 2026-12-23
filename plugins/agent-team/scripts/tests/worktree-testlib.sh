# shellcheck shell=bash
# What the worktree.sh tests share: throwaway repositories with a local bare
# remote, and the checks. Sourced by worktree*.test.sh, which run apart so that
# they can run at the same time.
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WT="$SCRIPT_DIR/../worktree.sh"
PASS=0; FAIL=0
ok()   { PASS=$((PASS+1)); printf '  ok   %s\n' "$1"; }
nope() { FAIL=$((FAIL+1)); printf '  FAIL %s\n     %s\n' "$1" "$2"; }

TMP="$(mktemp -d 2>/dev/null || mktemp -d -t agentteam)"; TMP="$(cd "$TMP" && pwd -P)"
trap 'rm -rf "$TMP"' EXIT
unset CLAUDE_CODE_SESSION_ID ANTIGRAVITY_CONVERSATION_ID
export GIT_CONFIG_GLOBAL="$TMP/gitconfig" GIT_CONFIG_NOSYSTEM=1
printf '[user]\n\temail = t@t\n\tname = t\n[init]\n\tdefaultBranch = main\n' > "$GIT_CONFIG_GLOBAL"
# Git for Windows answers `-h` only inside a repository.
git init -q "$TMP/probe"
RELATIVE=false; git -C "$TMP/probe" worktree add -h 2>&1 | grep -q 'relative-paths' && RELATIVE=true

commit() { # <repo> <file> <content> <message>
  printf '%s\n' "$3" > "$1/$2"; git -C "$1" add "$2"; git -C "$1" commit -qm "$4"
}
# A repo with a space in its path, a bare remote, and main + uat.
fresh() {
  N=$((${N:-0}+1)); ROOT="$TMP/case $N"; REMOTE="$ROOT/remote.git"; REPO="$ROOT/my repo"
  mkdir -p "$ROOT"; git init -q --bare "$REMOTE"; git init -q "$REPO"
  git -C "$REPO" checkout -q -b main
  commit "$REPO" a.txt a "chore: init"
  git -C "$REPO" remote add origin "$REMOTE"; git -C "$REPO" push -q -u origin main 2>/dev/null
  git -C "$REPO" remote set-head origin main
  git -C "$REPO" push -q origin main:uat 2>/dev/null
  printf '{ "integrationBranch": "uat" }\n' > "$REPO/.agent-team.json"
  printf '/.agent-team.json\n.env*\nnode_modules/\n' >> "$REPO/.git/info/exclude"
  WTS="$REPO/.claude/worktrees"
}
# Git for Windows prints C:/... where Git Bash says /tmp/...
WINTMP="$(cygpath -m "$TMP" 2>/dev/null)" || WINTMP=""
run() {
  OUT="$(cd "${CWD:-$REPO}" && bash "$WT" "$@" 2>&1)"; RC=$?
  [ -z "$WINTMP" ] || OUT="${OUT//"$WINTMP"/$TMP}"
}
has() { printf '%s' "$OUT" | grep -qF -- "$1"; }
check() { if eval "$2"; then ok "$1"; else nope "$1" "rc=$RC out='$OUT'"; fi; }

# A worktree on a new branch from the integration branch.
mkwt() { git -C "$REPO" worktree add -q --no-track -b "$1" "$WTS/$1" origin/uat; }
# Commit in it, push the branch, and merge it into uat.
ship() { commit "$WTS/$1" "$1.txt" x "feat: $1"; git -C "$WTS/$1" push -q origin "$1" "$1:uat" 2>/dev/null; }
old() { touch -t 202001010000 "$WTS/$1/.git"; }
row() { printf '%s\n' "$OUT" | LC_ALL=C grep -aF -- "$1"; }
is() { row "$WTS/$1 " | grep -qE -- "^$2 "; }
why() { row "$WTS/$1 " | grep -qF -- "$2"; }

# A finished worktree, a week old so it is past the new-worktree grace.
donewt() { mkwt "$1"; ship "$1"; old "$1"; }
there() { [ -f "$WTS/$1/$1.txt" ]; }
# kept <label> <name> <reason>: preview says why, --yes leaves every file.
kept() {
  local label="$1" name="$2" reason="$3" before
  run clean
  check "$label: preview gives the reason" 'row "$WTS/$name " | grep -qE "^keep " && why "$name" "$reason"'
  before="$(cd "$WTS/$name" && find . | sort | cksum)"
  run clean --yes
  check "$label: --yes leaves the folder and its files" 'there "$name" && [ "$before" = "$(cd "$WTS/$name" && find . | sort | cksum)" ]'
}

# session <name> <cwd as JSON text> <age in seconds>
session() {
  mkdir -p "$REPO/.git/agent-team/handoff"
  printf '{"branch":"x","cwd":"%s","first":"say \\"cwd\\":\\"/x\\"","requests":[],"updated":%s}' \
    "$2" "$(($(date +%s)-$3))" > "$REPO/.git/agent-team/handoff/$1.json"
}

finish() { echo; echo "passed: $PASS  failed: $FAIL"; [ "$FAIL" -eq 0 ]; }

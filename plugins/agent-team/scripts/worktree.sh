#!/usr/bin/env bash
# One worktree per task, for sessions working on the same repository at once.
#
#   worktree.sh new <branch> [--base <ref>]   create from the latest integration branch
#
# Worktrees live in <main checkout>/.claude/worktrees. Runs in Git Bash, on
# macOS (bash 3.2) and on Linux. It never runs `git worktree prune`: a worktree
# made on the other side of a Windows/WSL folder looks missing from this one.

set -uo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=./pr-lib.sh
. "$DIR/pr-lib.sh"

die() { echo "Error: $*" >&2; exit 1; }
usage() { sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; }

# supports_relative <add|repair> - read the help into a variable: `-h` exits 129,
# which pipefail would report instead of the match.
supports_relative() {
  local help; help="$(git worktree "$1" -h 2>&1)"
  case "$help" in *relative-paths*) return 0 ;; *) return 1 ;; esac
}

# load_worktrees - W_PATH / W_BRANCH / W_LOCKED, the main checkout first.
load_worktrees() {
  W_PATH=(); W_BRANCH=(); W_LOCKED=()
  local key value i=-1
  while read -r key value; do
    case "$key" in
      worktree) i=$((i+1)); W_PATH[i]="$value"; W_BRANCH[i]=""; W_LOCKED[i]="" ;;
      branch) W_BRANCH[i]="${value#refs/heads/}" ;;
      locked) W_LOCKED[i]="locked${value:+: $value}" ;;
    esac
  done < <(git worktree list --porcelain)
}

# set_base <requested> - BASE is the name shown, START the ref it resolves to.
set_base() {
  local want="${1:-}"
  [ -n "$want" ] || want="$(pr_resolve_base "$TOP")"
  if git show-ref --verify --quiet "refs/remotes/origin/$want"; then
    BASE="origin/$want"
  elif git rev-parse --verify --quiet "$want^{commit}" >/dev/null; then
    BASE="$want"
  else
    die "base '$want' is neither on origin nor a local ref."
  fi
  START="$(git rev-parse "$BASE^{commit}")"
}

default_ref() {
  local d; d="$(pr_default_branch "$TOP")"
  for d in $d main master; do
    git show-ref --verify --quiet "refs/remotes/origin/$d" && { printf 'origin/%s' "$d"; return; }
  done
}

# Excluded in the repository's own info/exclude, not the project's .gitignore.
exclude_worktrees() {
  git -C "$MAIN" check-ignore -q .claude/worktrees/x && return
  mkdir -p "$COMMON/info"
  printf '\n/.claude/worktrees/\n' >> "$COMMON/info/exclude"
}

cmd_new() {
  local branch="" base="" name path i relative="" def missing
  while [ $# -gt 0 ]; do
    case "$1" in
      --base) [ $# -ge 2 ] || die "--base needs a ref."; base="$2"; shift 2 ;;
      -*) die "unknown option: $1" ;;
      *) [ -z "$branch" ] || die "one branch at a time."; branch="$1"; shift ;;
    esac
  done
  [ -n "$branch" ] || die "usage: worktree.sh new <branch> [--base <ref>]"
  git check-ref-format --branch "$branch" >/dev/null 2>&1 || die "'$branch' is not a valid branch name."

  git fetch -q origin 2>/dev/null || echo "Note: fetch failed; using the last known state of origin."

  name="${branch//\//-}"; path="$MAIN/.claude/worktrees/$name"
  load_worktrees
  for ((i = 0; i < ${#W_PATH[@]}; i++)); do
    [ "${W_BRANCH[i]}" != "$branch" ] || die "branch '$branch' is already checked out at ${W_PATH[i]}"
  done
  ! git show-ref --verify --quiet "refs/heads/$branch" \
    || die "branch '$branch' already exists (not checked out in any worktree)."
  ! git show-ref --verify --quiet "refs/remotes/origin/$branch" \
    || die "branch '$branch' already exists on origin."
  [ ! -e "$path" ] || die "folder already exists: $path"

  set_base "$base"
  exclude_worktrees
  if supports_relative add; then
    relative="--relative-paths"
  else
    echo "Note: this git has no --relative-paths (2.48+), so the worktree uses absolute paths: the other side of a Windows/WSL folder will see it as missing."
  fi
  git worktree add -q ${relative:+"$relative"} --no-track -b "$branch" "$path" "$START" || die "git worktree add failed."

  echo "Worktree: $path"
  echo "Base:     $BASE at $(git rev-parse --short "$START")"
  def="$(default_ref)"
  [ -n "$def" ] || return 0
  missing="$(git rev-list --count "$START..$def")"
  [ "$missing" -gt 0 ] || return 0
  echo "Warning: $def has $missing commit(s) that $BASE lacks. Search there before building this feature:"
  git log -5 --format='  %h %s' "$START..$def"
}

case "${1:-}" in
  -h|--help|help) usage; exit 0 ;;
  new) CMD="$1"; shift ;;
  *) usage >&2; exit 1 ;;
esac

TOP="$(git rev-parse --show-toplevel 2>/dev/null)" || die "not inside a git work tree."
COMMON="$(cd "$(git rev-parse --git-common-dir)" && pwd -P)"
load_worktrees
MAIN="${W_PATH[0]}"

"cmd_$CMD" "$@"

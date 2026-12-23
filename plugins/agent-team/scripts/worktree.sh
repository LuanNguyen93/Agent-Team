#!/usr/bin/env bash
# One worktree per task, for sessions working on the same repository at once.
#
#   worktree.sh new <branch> [--base <ref>]   create from the latest integration branch
#   worktree.sh list [--json]                 every linked worktree and its class
#   worktree.sh clean [<path>...] [--yes]     remove finished ones; without --yes
#                                             only say what would happen
#   worktree.sh repair                        make existing links relative, so that
#                                             Windows and WSL can both read them
#
# Worktrees live in <main checkout>/.claude/worktrees. Runs in Git Bash, on
# macOS (bash 3.2) and on Linux. It never runs `git worktree prune`: a worktree
# made on the other side of a Windows/WSL folder looks missing from this one.

# No `grep -q` at the end of a pipe: it leaves at the first match, the writer
# dies of it, and pipefail reports the match as a failure.
set -uo pipefail
# Inherited from a hook, these would point every `git -C` at one repository.
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE
# Status must not rewrite another session's index (`git --no-optional-locks`).
export GIT_OPTIONAL_LOCKS=0
# Where the other side of a Windows/WSL machine mounts drive letters.
MOUNT="${WT_MOUNT_ROOT:-/mnt}"

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=./pr-lib.sh
. "$DIR/pr-lib.sh"

die() { echo "Error: $*" >&2; exit 1; }
usage() { sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; }

# supports_relative <add|repair> - read the help into a variable: `-h` exits 129,
# which pipefail would report instead of the match.
supports_relative() {
  local help; help="$(git worktree "$1" -h 2>&1)"
  case "$help" in *relative-paths*) return 0 ;; *) return 1 ;; esac
}

# recorded <path> - git on Linux reads a drive-letter link as relative and
# prints it under <common>/worktrees/<id>/; give back what the link says.
recorded() {
  local p="$1"
  case "$p" in
    */worktrees/*/[A-Za-z]:*)
      p="$(printf '%s' "$p" | tr '\\' '/' | sed -E 's#^.*/worktrees/[^/]+/([A-Za-z]:)#\1#')"
      p="${p%/.git}" ;;
  esac
  printf '%s' "$p"
}

lower() { printf '%s' "$1" | LC_ALL=C tr 'A-Z' 'a-z'; }

# translate <path> - the same folder as the other side spells it, or fail.
translate() {
  local p="${1//\\//}" drive rest
  case "$p" in [A-Za-z]:"$MOUNT"/[A-Za-z]/*) p="${p#??}" ;; esac
  case "$p" in
    [A-Za-z]:/*) printf '%s/%s%s' "$MOUNT" "$(lower "${p:0:1}")" "${p:2}" ;;
    "$MOUNT"/[A-Za-z]/*)
      rest="${p#"$MOUNT"/}"
      printf '%s:%s' "$(printf '%s' "${rest:0:1}" | LC_ALL=C tr 'a-z' 'A-Z')" "${rest:1}" ;;
    *) return 1 ;;
  esac
}

# load_worktrees - W_PATH / W_HEAD / W_BRANCH / W_LOCKED, the main checkout first.
load_worktrees() {
  W_PATH=(); W_HEAD=(); W_BRANCH=(); W_LOCKED=()
  local key value i=-1
  while read -r key value; do
    case "$key" in
      worktree) i=$((i+1)); W_PATH[i]="$(recorded "$value")"; W_HEAD[i]=""; W_BRANCH[i]=""; W_LOCKED[i]="" ;;
      HEAD) W_HEAD[i]="$value" ;;
      branch) W_BRANCH[i]="${value#refs/heads/}" ;;
      locked) W_LOCKED[i]="locked${value:+: $value}" ;;
    esac
  done < <(git worktree list --porcelain)
}

# set_base <requested> - BASE is the name shown, START the ref it resolves to.
set_base() {
  local want="${1:-}"
  [ -n "$want" ] || want="$(pr_resolve_base "$TOP")"
  BASE="$(resolve_base "$want")" || die "base '$want' is neither on origin nor a local ref."
  START="$(git rev-parse "$BASE^{commit}")"
}

# resolve_base <name> - the ref a base name stands for, or fail.
resolve_base() {
  if git show-ref --verify --quiet "refs/remotes/origin/$1"; then printf 'origin/%s' "$1"
  elif git rev-parse --verify --quiet "$1^{commit}" >/dev/null; then printf '%s' "$1"
  else return 1; fi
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

# merge-tree --write-tree arrived in git 2.38.
supports_merge_tree() {
  local v major minor
  v="$(git --version)"; v="${v#git version }"
  major="${v%%.*}"; v="${v#*.}"; minor="${v%%.*}"
  [ "$major" -gt 2 ] 2>/dev/null || { [ "$major" -eq 2 ] && [ "$minor" -ge 38 ]; } 2>/dev/null
}

# merged <head> <base> - reachable from the base, or merging it would add
# nothing to the base's tree (a squash merge).
merged() {
  local tree
  git merge-base --is-ancestor "$1" "$2" 2>/dev/null && return 0
  $MERGE_TREE || return 1
  tree="$(git merge-tree --write-tree "$2" "$1" 2>/dev/null)" || return 1
  [ "$tree" = "$(git rev-parse "$2^{tree}")" ]
}

# own_commits <i> - did anyone commit on this branch? Without that, "merged"
# only means nothing has happened yet.
own_commits() {
  local ref=HEAD
  [ -z "${W_BRANCH[$1]}" ] || ref="refs/heads/${W_BRANCH[$1]}"
  git -C "${W_PATH[$1]}" log -g --format=%gs "$ref" -- 2>/dev/null \
    | grep -E '^(commit|cherry-pick|revert)' >/dev/null
}

# set_bases - what `list` and `clean` compare against.
set_bases() {
  INTEGRATION="$(resolve_base "$(pr_resolve_base "$TOP")")" || INTEGRATION=""
  DEFAULT="$(default_ref)"
  MERGE_TREE=false; supports_merge_tree && MERGE_TREE=true
}

# classify <i> - CLASS is finished, active, other-side or missing; REASON why.
classify() {
  local path="${W_PATH[$1]}" head="${W_HEAD[$1]}" there gitdir changes count base
  CLASS=active; REASON=""
  if [ ! -e "$path" ]; then
    there="$(translate "$path")" && [ -e "$there" ] && { CLASS=other-side; REASON="it is at $there here"; return; }
    CLASS=missing; REASON="the folder is not here"; return
  fi
  # Without its own link, git -C would answer for the repository around it.
  gitdir="$(cd "$path" 2>/dev/null && [ -f .git ] && git rev-parse --git-dir 2>/dev/null)"
  case "$gitdir" in */worktrees/*) ;; *) REASON="git cannot read it as a worktree"; return ;; esac
  changes="$(git -C "$path" status --porcelain --untracked-files=all --ignore-submodules=none 2>/dev/null)" \
    || { REASON="git status failed"; return; }
  [ -z "$changes" ] || { REASON="uncommitted or untracked files"; return; }
  count="$(git rev-list --count "$head" --not --remotes 2>/dev/null)" || { REASON="cannot read its commits"; return; }
  if [ "$count" != 0 ]; then
    # A squash merge whose remote branch was deleted: the content is in the
    # base, and the local branch, which is never deleted, keeps the commits.
    for base in $INTEGRATION $DEFAULT; do
      [ -n "${W_BRANCH[$1]}" ] && merged "$head" "$base" || continue
      CLASS=finished; REASON="its content is in $base"; return
    done
    REASON="$count commit(s) on no remote"; return
  fi
  for base in $INTEGRATION $DEFAULT; do
    merged "$head" "$base" || continue
    # The .git file is written when the worktree is made.
    if ! own_commits "$1" && [ -n "$(find "$path/.git" -mtime -7 2>/dev/null)" ]; then
      REASON="no commits of its own yet and under 7 days old"; return
    fi
    CLASS=finished; REASON="merged into $base"; return
  done
  REASON="not merged into ${INTEGRATION:-the integration branch}"
}

json_string() {
  printf '"'; printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g' | tr '\t\r\n' '   '; printf '"'
}

cmd_list() {
  local json=false i behind branch sep=""
  case "${1:-}" in
    "") ;;
    --json) json=true ;;
    *) die "usage: worktree.sh list [--json]" ;;
  esac
  set_bases
  $json && printf '['
  for ((i = 1; i < ${#W_PATH[@]}; i++)); do
    classify "$i"
    behind=""
    [ -z "$INTEGRATION" ] || behind="$(git rev-list --count "${W_HEAD[i]}..$INTEGRATION" 2>/dev/null)"
    branch="${W_BRANCH[i]:-(detached)}"
    if $json; then
      printf '%s\n{"path":%s,"branch":%s,"behind":%s,"class":"%s","reason":%s}' "$sep" \
        "$(json_string "${W_PATH[i]}")" "$(json_string "$branch")" "${behind:-null}" "$CLASS" "$(json_string "$REASON")"
      sep=","
    else
      printf '%-10s  %s  [%s]  behind %s  (%s)\n' "$CLASS" "${W_PATH[i]}" "$branch" "${behind:-?}" "$REASON"
    fi
  done
  ! $json || printf '\n]\n'
}

# pkey <path> - one spelling per folder, to compare paths written by Windows,
# Git Bash, WSL and Linux.
pkey() {
  local p="${1//\\//}" mount="$MOUNT"
  case "$p" in //wsl.localhost/*/*|//wsl\$/*/*) p="${p#//*/}"; p="/${p#*/}" ;; esac
  case "$p" in /*) [ ! -d "$p" ] || p="$(cd "$p" && pwd -P)" ;; esac
  if command -v cygpath >/dev/null 2>&1; then
    p="$(cygpath -m "$p")"; mount="$(cygpath -m "$MOUNT")"
    case "$p" in "$mount"/[A-Za-z]/*) p="$MOUNT${p#"$mount"}" ;; esac
  fi
  case "$p" in [A-Za-z]:/*) p="$(translate "$p")" ;; esac
  p="${p%/}"
  # Drive mounts ignore case.
  case "$p" in "$MOUNT"/[A-Za-z]|"$MOUNT"/[A-Za-z]/*) p="$(lower "$p")" ;; esac
  printf '%s' "$p"
}

# inside <key> <folder key> - the folder itself or anything under it.
inside() { case "$1/" in "$2"/*) return 0 ;; *) return 1 ;; esac; }

# session_reason <folder key> - a session worked there in the last 24 hours, by
# the records the handoff hook leaves (docs/adr/0011). Fails when none did.
session_reason() {
  local f text updated cwd now
  now="$(date +%s)"
  while IFS= read -r f; do
    # The session that did the work is the one that cleans up after it.
    [ "${f##*/}" != "${CLAUDE_CODE_SESSION_ID:-}.json" ] || continue
    text="$(tr -d '\r\n' < "$f" 2>/dev/null)"
    updated="$(printf '%s' "$text" | sed -nE 's/.*"updated"[[:space:]]*:[[:space:]]*([0-9]+).*/\1/p')"
    [ -z "$updated" ] || [ $((now - updated)) -lt 86400 ] || continue
    cwd="$(printf '%s' "$text" | sed -nE 's/.*"cwd"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)".*/x\1/p')"
    # \u escapes are not decoded here, so such a path cannot be ruled out. An
    # escaped backslash before a u (D:\\uat) is not one.
    case "$updated:$(printf '%s' "$cwd" | sed 's/\\\\//g')" in
      :*|*:|*'\u'[0-9a-fA-F]*) printf 'a recent session record cannot be read: %s' "$f"; return 0 ;;
    esac
    cwd="$(printf '%s' "${cwd#x}" | sed 's/\\\(.\)/\1/g')"
    [ -n "$cwd" ] || continue
    inside "$(pkey "$cwd")" "$1" && { printf 'a session used it in the last 24 hours'; return 0; }
  done < <(find "$COMMON/agent-team/handoff" -name '*.json' -mtime -2 2>/dev/null)
  return 1
}

# ignored_reason <path> - `git worktree remove` deletes ignored files without a
# word; name the first one that exists nowhere else. Fails when there is none.
ignored_reason() {
  local path="$1" all f
  all="$(git -C "$path" -c core.quotePath=false ls-files --others --ignored --exclude-standard 2>/dev/null)" \
    || { printf 'cannot list its ignored files'; return 0; }
  while IFS= read -r f; do
    case "$(lower "$f")" in
      "") continue ;;
      \"*) printf 'an ignored file with an unusual name: %s' "$f" ;;
      */) printf 'another repository is inside it: %s' "$f" ;;
      *.db|*.sqlite|*.sqlite[!/]*) printf 'ignored database: %s' "$f" ;;
      # A link from the main checkout into this folder is not a second copy.
      *) [ ! -L "$MAIN/$f" ] && ! inside "$(pkey "$(dirname "$MAIN/$f")")" "$(pkey "$path")" && cmp -s "$path/$f" "$MAIN/$f" && continue
         printf 'ignored %s differs from the main checkout or is not there' "$f" ;;
    esac
    return 0
  done < <(printf '%s\n' "$all" | LC_ALL=C grep -avE '(^|/)node_modules/' \
    | LC_ALL=C grep -aiE '(^|/)\.env[^/]*(/|$)|\.db$|\.sqlite[^/]*$|/$|^"')
  return 1
}

# submodule_reason <path> - git reports nothing about files in the folder of a
# submodule that was never set up.
submodule_reason() {
  local sub
  while IFS= read -r sub; do
    [ -n "$sub" ] && [ ! -e "$1/$sub/.git" ] && [ -n "$(ls -A "$1/$sub" 2>/dev/null)" ] || continue
    printf 'files in the folder of a submodule that is not set up: %s' "$sub"; return 0
  done < <(git -C "$1" -c core.quotePath=false ls-files -s 2>/dev/null | awk -F'\t' '/^160000 / { print $2 }')
  return 1
}

# loose_reason <i> - a commit that only this worktree's HEAD log remembers,
# which goes with it: one made here, or a detached HEAD that was left. The
# branches and their logs stay, so commits amended on a branch do not count.
loose_reason() {
  local path="${W_PATH[$1]}" made kept c
  made="$(git -C "$path" log -g --format='%H %gs' HEAD -- 2>/dev/null | sed -nE \
    -e 's/^([0-9a-f]+) (commit|cherry-pick|revert|am).*/\1/p' \
    -e 's/^[0-9a-f]+ checkout: moving from ([0-9a-f]{40,64}) to .*/\1/p' | sort -u)"
  kept="$(git log -g --branches --format=%H 2>/dev/null)"
  for c in $made; do
    case "$kept" in *"$c"*) continue ;; esac
    [ -z "$(git for-each-ref --count=1 --contains "$c" 2>/dev/null)" ] || continue
    printf 'a commit that no branch holds: %s' "$(git log -1 --format='%h %s' "$c")"; return 0
  done
  return 1
}

# keep_reason <i> - why a finished worktree stays all the same, or nothing.
keep_reason() {
  local path="${W_PATH[$1]}" me j gitdir state flags
  [ "$1" -ne 0 ] || { printf 'the main checkout'; return; }
  me="$(pkey "$path")"
  inside "$(pkey "$(pwd -P)")" "$me" && { printf 'it holds the current directory'; return; }
  [ -z "${W_LOCKED[$1]}" ] || { printf '%s' "${W_LOCKED[$1]}"; return; }
  for ((j = 0; j < ${#W_PATH[@]}; j++)); do
    [ "$j" -eq "$1" ] || ! inside "$(pkey "${W_PATH[j]}")" "$me" \
      || { printf 'it contains another worktree: %s' "${W_PATH[j]}"; return; }
  done
  gitdir="$(cd "$path" && cd "$(git rev-parse --git-dir)" && pwd)" || { printf 'cannot read its git directory'; return; }
  for state in rebase-merge rebase-apply MERGE_HEAD CHERRY_PICK_HEAD REVERT_HEAD BISECT_LOG sequencer; do
    [ ! -e "$gitdir/$state" ] || { printf 'in the middle of an operation (%s, such as a rebase or bisect)' "$state"; return; }
  done
  # `ls-files -v` marks these with a lower-case letter or S; status hides them.
  flags="$(git -C "$path" ls-files -v 2>/dev/null)" || { printf 'cannot read its index'; return; }
  ! printf '%s\n' "$flags" | LC_ALL=C grep -E '^([a-z]|S) ' >/dev/null \
    || { printf 'it has assume-unchanged or skip-worktree files'; return; }
  submodule_reason "$path" || loose_reason "$1" || ignored_reason "$path" || session_reason "$me" || true
}

# find_worktree <path> - sets FOUND to its index, by either side's spelling.
find_worktree() {
  local want there i
  want="$(pkey "$1")"
  for ((i = 0; i < ${#W_PATH[@]}; i++)); do
    there="$(translate "${W_PATH[i]}")" || there="${W_PATH[i]}"
    if [ "$(pkey "${W_PATH[i]}")" = "$want" ] || [ "$(pkey "$there")" = "$want" ]; then
      FOUND=$i; return 0
    fi
  done
  return 1
}

# sweep <path> - Git for Windows leaves the folders that lead to a junction,
# such as a linked node_modules. Remove those links, never what they lead to,
# and only when nothing else is there. Fails when something is.
sweep() {
  [ -d "$1" ] || return 0
  [ -z "$(find "$1" ! -type d ! -type l 2>/dev/null | head -1)" ] || return 1
  find "$1" -type l -exec rm -f {} \;
  find "$1" -depth -type d -exec rmdir {} \; 2>/dev/null
  [ ! -e "$1" ]
}

cmd_repair() {
  local i p paths; paths=()
  supports_relative repair \
    || die "this git cannot make links relative (needs 2.48+). Note that git older than 2.48 cannot open a repository with relative links."
  for ((i = 1; i < ${#W_PATH[@]}; i++)); do
    p="${W_PATH[i]}"
    [ -e "$p" ] || p="$(translate "$p")" || p=""
    if [ -n "$p" ] && [ -f "$p/.git" ]; then paths[${#paths[@]}]="$p"
    else echo "skipped  ${W_PATH[i]}  (not found here)"; fi
  done
  [ ${#paths[@]} -gt 0 ] || { echo "No worktree to repair."; return 0; }
  git worktree repair --relative-paths "${paths[@]}" || die "git worktree repair failed."
  echo "Done: ${#paths[@]} worktree link(s) are relative. Git older than 2.48 cannot open this repository any more."
}

cmd_clean() {
  local yes=false named=false arg path reason out rc=0 pending=false
  local targets; targets=()
  while [ $# -gt 0 ]; do
    case "$1" in
      --yes) yes=true ;;
      -*) die "unknown option: $1" ;;
      *) named=true; arg="$1"
         case "$arg" in /*|[A-Za-z]:*) ;; *) arg="$PWD/$arg" ;; esac
         if find_worktree "$arg"; then targets[${#targets[@]}]="${W_PATH[FOUND]}"
         else echo "refused  $1  (not a worktree of this repository)"; rc=1; fi ;;
    esac
    shift
  done
  $named || for ((FOUND = 1; FOUND < ${#W_PATH[@]}; FOUND++)); do targets[${#targets[@]}]="${W_PATH[FOUND]}"; done
  set_bases
  for path in ${targets[@]+"${targets[@]}"}; do
    # Read again for each one: sessions keep working while this runs.
    load_worktrees
    find_worktree "$path" || continue
    reason=""
    if [ "$FOUND" -ne 0 ]; then
      classify "$FOUND"
      [ "$CLASS" = finished ] || reason="$CLASS: $REASON"
    fi
    [ -n "$reason" ] || reason="$(keep_reason "$FOUND")"
    if [ -n "$reason" ]; then
      echo "keep  $path  ($reason)"
      ! $named || rc=1
    elif ! $yes; then
      echo "would remove  $path  ($REASON)"; pending=true
    elif out="$(git worktree remove "$path" 2>&1)"; then
      echo "removed  $path"
      sweep "$path" || { echo "left behind  $path  (git removed the worktree but not everything in the folder)"; rc=1; }
    else
      echo "failed  $path  ($out)"; rc=1
    fi
  done
  [ -d "$COMMON/agent-team/handoff" ] \
    || echo "Note: No session records in this repository, so a session still using one of these would not be noticed."
  ! $pending || echo "Nothing was removed. Pass --yes to remove."
  return "$rc"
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

  [ -e "$MAIN/.git" ] || die "cannot tell where the main checkout is (a submodule, a bare or a separate git directory). Create the worktree with git."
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
  new|list|clean|repair) CMD="$1"; shift ;;
  *) usage >&2; exit 1 ;;
esac

TOP="$(git rev-parse --show-toplevel 2>/dev/null)" || die "not inside a git work tree."
COMMON="$(cd "$(git rev-parse --git-common-dir)" && pwd -P)"
load_worktrees
MAIN="${W_PATH[0]}"

"cmd_$CMD" "$@"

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

# Starting a process is what costs in Git Bash: what runs once per worktree or
# per path answers in REPLY or KEYS instead of through $( ).
#
# No `grep -q` at the end of a pipe: it leaves at the first match, the writer
# dies of it, and pipefail reports the match as a failure.
set -uo pipefail
# Inherited from a hook, these would point every `git -C` at one repository.
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE
# Status must not rewrite another session's index (`git --no-optional-locks`).
export GIT_OPTIONAL_LOCKS=0
# Where the other side of a Windows/WSL machine mounts drive letters.
MOUNT="${WT_MOUNT_ROOT:-/mnt}"

UPPER=ABCDEFGHIJKLMNOPQRSTUVWXYZ
LOWER=abcdefghijklmnopqrstuvwxyz
BS='\'
NL=$'\n'
CYGPATH=false
command -v cygpath >/dev/null 2>&1 && CYGPATH=true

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
# prints it under <common>/worktrees/<id>/; REPLY is what the link says.
recorded() {
  REPLY="$1"
  case "$REPLY" in
    */worktrees/*/[A-Za-z]:*)
      REPLY="$(printf '%s' "$REPLY" | tr '\\' '/' | sed -E 's#^.*/worktrees/[^/]+/([A-Za-z]:)#\1#')"
      REPLY="${REPLY%/.git}" ;;
  esac
}

# lower <text> - REPLY is the text with A-Z in lower case.
lower() {
  local i
  REPLY="$1"
  case "$REPLY" in *[$UPPER]*) ;; *) return 0 ;; esac
  for ((i = 0; i < 26; i++)); do REPLY="${REPLY//${UPPER:i:1}/${LOWER:i:1}}"; done
}

# translate <path> - REPLY is the same folder as the other side spells it, or fail.
translate() {
  local p="${1//\\//}" drive before
  case "$p" in [A-Za-z]:"$MOUNT"/[A-Za-z]/*) p="${p#??}" ;; esac
  case "$p" in
    [A-Za-z]:/*) lower "${p:0:1}"; REPLY="$MOUNT/$REPLY${p:2}" ;;
    "$MOUNT"/[A-Za-z]/*)
      p="${p#"$MOUNT"/}"; drive="${p:0:1}"; before="${LOWER%%"$drive"*}"
      [ ${#before} -eq 26 ] || drive="${UPPER:${#before}:1}"
      REPLY="$drive:${p:1}" ;;
    *) return 1 ;;
  esac
}

# load_worktrees - W_PATH / W_HEAD / W_BRANCH / W_LOCKED, the main checkout first.
load_worktrees() {
  W_PATH=(); W_HEAD=(); W_BRANCH=(); W_LOCKED=()
  local key value i=-1
  while read -r key value; do
    case "$key" in
      worktree) i=$((i+1)); recorded "$value"; W_PATH[i]="$REPLY"; W_HEAD[i]=""; W_BRANCH[i]=""; W_LOCKED[i]="" ;;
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
    translate "$path" && there="$REPLY" && [ -e "$there" ] && { CLASS=other-side; REASON="it is at $there here"; return; }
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

# pkeys <path>... - KEYS[n] is the one spelling of the n-th folder, to compare
# paths written by Windows, Git Bash, WSL and Linux. However many there are, they
# cost one process.
pkeys() {
  local p i=0 here="$PWD" out
  KEYS=()
  for p in "$@"; do
    p="${p//\\//}"
    case "$p" in //wsl.localhost/*/*|//wsl\$/*/*) p="${p#//*/}"; p="/${p#*/}" ;; esac
    # The physical path, by going there and back: `$(pwd -P)` would fork.
    case "$p" in
      /*)
        if [ -d "$p" ] && cd "$p" 2>/dev/null; then
          cd -P . && p="$PWD"
          cd "$here" || die "cannot return to $here"
        fi ;;
    esac
    KEYS[${#KEYS[@]}]="$p"
  done
  if $CYGPATH; then
    out="$(IFS=$'\n'; cygpath -m -f - <<< "${KEYS[*]}")" || die "cygpath failed."
    while IFS= read -r p; do KEYS[i]="$p"; i=$((i+1)); done <<< "$out"
    # A key that is missing or out of place would hide a folder that is in use.
    [ "$i" -eq $# ] || die "cygpath answered for $i of $# paths."
  fi
  for ((i = 0; i < ${#KEYS[@]}; i++)); do
    p="${KEYS[i]}"
    if $CYGPATH; then
      case "$p" in "$CYG_MOUNT"/[A-Za-z]/*) p="$MOUNT${p#"$CYG_MOUNT"}" ;; esac
    fi
    case "$p" in [A-Za-z]:/*) translate "$p"; p="$REPLY" ;; esac
    p="${p%/}"
    # Drive mounts ignore case.
    case "$p" in "$MOUNT"/[A-Za-z]|"$MOUNT"/[A-Za-z]/*) lower "$p"; p="$REPLY" ;; esac
    KEYS[i]="$p"
  done
}

# load_keys - W_KEY for each loaded worktree, HERE_KEY for the current directory.
load_keys() {
  pkeys "${W_PATH[@]}" "$PWD"
  W_KEY=("${KEYS[@]}")
  HERE_KEY="${KEYS[${#W_PATH[@]}]}"
}

# inside <key> <folder key> - the folder itself or anything under it.
inside() { case "$1/" in "$2"/*) return 0 ;; *) return 1 ;; esac; }

# read_record <file> - R_UPDATED and R_CWD of a handoff record; R_CWD is as
# written, escapes and all, behind an x. Either is empty when it cannot be read.
read_record() {
  local LC_ALL=C line="" text="" re
  while IFS= read -r line || [ -n "$line" ]; do text="$text${line//$'\r'/}"; done 2>/dev/null < "$1"
  R_UPDATED=""; R_CWD=""
  re='.*"updated"[[:space:]]*:[[:space:]]*([0-9]+).*'
  [[ $text =~ $re ]] && R_UPDATED="${BASH_REMATCH[1]}"
  re='.*"cwd"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)".*'
  [[ $text =~ $re ]] && R_CWD="x${BASH_REMATCH[1]}"
}

# unescape <JSON string> - REPLY without the backslash of each escape.
unescape() {
  local s="$1"
  REPLY=""
  while [[ $s == *"$BS"* ]]; do
    REPLY="$REPLY${s%%"$BS"*}"; s="${s#*"$BS"}"
    REPLY="$REPLY${s:0:1}"; s="${s:1}"
  done
  REPLY="$REPLY$s"
}

# session_reason <folder key> - a session worked there in the last 24 hours, by
# the records the handoff hook leaves (docs/adr/0011). Fails when none did.
session_reason() {
  local f key now="" cwds own="${CLAUDE_CODE_SESSION_ID:-}" agy="${ANTIGRAVITY_CONVERSATION_ID:-}"
  cwds=()
  # With both set, one tool was started from the other and inherited its id. The
  # other session may be at work, so then no record is skipped.
  if [ -n "$own" ] && [ -n "$agy" ]; then own=""; else own="$own$agy"; fi
  [ -d "$COMMON/agent-team/handoff" ] || return 1
  while IFS= read -r f; do
    # The session that did the work is the one that cleans up after it.
    [ "${f##*/}" != "$own.json" ] || continue
    read_record "$f"
    [ -n "$now" ] || now="$(date +%s)"
    [ -z "$R_UPDATED" ] || [ $((now - R_UPDATED)) -lt 86400 ] || continue
    # \u escapes are not decoded here, so such a path cannot be ruled out. An
    # escaped backslash before a u (D:\\uat) is not one.
    case "$R_UPDATED:${R_CWD//"$BS$BS"/}" in
      :*|*:|*'\u'[0-9a-fA-F]*) printf 'a recent session record cannot be read: %s' "$f"; return 0 ;;
    esac
    unescape "${R_CWD#x}"
    [ -z "$REPLY" ] || cwds[${#cwds[@]}]="$REPLY"
  done < <(find "$COMMON/agent-team/handoff" -name '*.json' -mtime -2 2>/dev/null)
  [ ${#cwds[@]} -gt 0 ] || return 1
  pkeys "${cwds[@]}"
  for key in "${KEYS[@]}"; do
    inside "$key" "$1" && { printf 'a session used it in the last 24 hours'; return 0; }
  done
  return 1
}

# ignored_files <path> - every ignored file outside node_modules, one per line,
# quoted by git when the name is unusual. `status` names an ignored folder
# without opening it, so node_modules, seconds to walk, is not read. Whatever
# that cannot answer for is settled by walking everything.
ignored_files() {
  local listed found f read_any=false dirs
  dirs=()
  listed="$(GIT_OPTIONAL_LOCKS=0 git -C "$1" -c core.quotePath=false status --porcelain=v1 \
    --untracked-files=all --ignored=matching --ignore-submodules=all 2>/dev/null)" || return 1
  while IFS= read -r f; do
    read_any=true
    case "$f" in '!! '*) f="${f#???}" ;; *) continue ;; esac
    # status also quotes a name for a space alone; only a backslash is unusual.
    case "$f" in \"*"$BS"*) ;; \"*) f="${f#?}"; f="${f%?}" ;; esac
    case "$f" in
      node_modules/|*/node_modules/|node_modules/*|*/node_modules/*) ;;
      \"*) printf '%s\n' "$f" ;;
      */) dirs[${#dirs[@]}]="$f" ;;
      *) printf '%s\n' "$f" ;;
    esac
  done < <(printf '%s\n' "$listed")
  $read_any || return 1
  # In batches, for the length limit of a Windows command line.
  while [ ${#dirs[@]} -gt 0 ]; do
    found="$(git --literal-pathspecs -C "$1" -c core.quotePath=false ls-files --others --ignored \
      --exclude-standard -- "${dirs[@]:0:50}" 2>/dev/null)" || { all_ignored "$1"; return; }
    # Below another .git, git answers with nothing, or not at all.
    for f in "${dirs[@]:0:50}"; do
      case "$NL$found" in *"$NL$f"*|*"$NL\"$f"*) ;; *) all_ignored "$1"; return ;; esac
    done
    printf '%s\n' "$found"
    if [ ${#dirs[@]} -gt 50 ]; then dirs=("${dirs[@]:50}"); else dirs=(); fi
  done
}
all_ignored() {
  git -C "$1" -c core.quotePath=false ls-files --others --ignored --exclude-standard 2>/dev/null
}

# ignored_reason <path> <its key> - `git worktree remove` deletes ignored files
# without a word; name the first one that exists nowhere else. Fails when there is none.
ignored_reason() {
  local path="$1" all f
  all="$(ignored_files "$path")" || { printf 'cannot list its ignored files'; return 0; }
  while IFS= read -r f; do
    lower "$f"
    case "$REPLY" in
      "") continue ;;
      \"*) printf 'an ignored file with an unusual name: %s' "$f" ;;
      */) printf 'another repository is inside it: %s' "$f" ;;
      *.db|*.sqlite|*.sqlite[!/]*) printf 'ignored database: %s' "$f" ;;
      # A link from the main checkout into this folder is not a second copy.
      *) case "$f" in
           */*) pkeys "$MAIN/${f%/*}"; REPLY="${KEYS[0]}" ;;
           *) REPLY="${W_KEY[0]}" ;;
         esac
         [ ! -L "$MAIN/$f" ] && ! inside "$REPLY" "$2" && cmp -s "$path/$f" "$MAIN/$f" && continue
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
  me="${W_KEY[$1]}"
  inside "$HERE_KEY" "$me" && { printf 'it holds the current directory'; return; }
  [ -z "${W_LOCKED[$1]}" ] || { printf '%s' "${W_LOCKED[$1]}"; return; }
  for ((j = 0; j < ${#W_PATH[@]}; j++)); do
    [ "$j" -eq "$1" ] || ! inside "${W_KEY[j]}" "$me" \
      || { printf 'it contains another worktree: %s' "${W_PATH[j]}"; return; }
  done
  gitdir="$(git -C "$path" rev-parse --absolute-git-dir 2>/dev/null)" && [ -d "$gitdir" ] \
    || { printf 'cannot read its git directory'; return; }
  for state in rebase-merge rebase-apply MERGE_HEAD CHERRY_PICK_HEAD REVERT_HEAD BISECT_LOG sequencer; do
    [ ! -e "$gitdir/$state" ] || { printf 'in the middle of an operation (%s, such as a rebase or bisect)' "$state"; return; }
  done
  # `ls-files -v` marks these with a lower-case letter or S; status hides them.
  flags="$(git -C "$path" ls-files -v 2>/dev/null)" || { printf 'cannot read its index'; return; }
  ! printf '%s\n' "$flags" | LC_ALL=C grep -E '^([a-z]|S) ' >/dev/null \
    || { printf 'it has assume-unchanged or skip-worktree files'; return; }
  submodule_reason "$path" || loose_reason "$1" || ignored_reason "$path" "$me" || session_reason "$me" || true
}

# find_worktree <path> - sets FOUND to its index, by either side's spelling.
# Needs load_keys.
find_worktree() {
  local i there
  there=()
  for ((i = 0; i < ${#W_PATH[@]}; i++)); do
    translate "${W_PATH[i]}" || REPLY="${W_PATH[i]}"
    there[i]="$REPLY"
  done
  pkeys "$1" "${there[@]}"
  for ((i = 0; i < ${#W_PATH[@]}; i++)); do
    if [ "${W_KEY[i]}" = "${KEYS[0]}" ] || [ "${KEYS[i+1]}" = "${KEYS[0]}" ]; then
      FOUND=$i; return 0
    fi
  done
  return 1
}

# index_of <listed path> - sets FOUND to its index in the list as last read.
index_of() {
  for ((FOUND = 0; FOUND < ${#W_PATH[@]}; FOUND++)); do
    [ "${W_PATH[FOUND]}" != "$1" ] || return 0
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
    if [ ! -e "$p" ]; then
      if translate "$p"; then p="$REPLY"; else p=""; fi
    fi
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
  load_keys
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
    # Sessions keep working while this runs, so before a removal the list is read
    # again. A preview removes nothing and reads it once.
    if $yes; then load_worktrees; load_keys; fi
    index_of "$path" || continue
    reason=""
    if [ "$FOUND" -ne 0 ]; then
      classify "$FOUND"
      [ "$CLASS" = finished ] || reason="$CLASS: $REASON"
    fi
    # A check that dies says nothing, which must not read as "nothing to keep".
    [ -n "$reason" ] || reason="$(keep_reason "$FOUND")" || reason="cannot check it"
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
# Where Git Bash has the drive mounts, as cygpath spells it.
if $CYGPATH; then CYG_MOUNT="$(cygpath -m "$MOUNT")" || die "cygpath failed."; fi
load_worktrees
MAIN="${W_PATH[0]}"

"cmd_$CMD" "$@"

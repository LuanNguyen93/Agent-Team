#!/usr/bin/env bash
# Bring this machine's open pull request branches up to date after a merge.
#
#   pr-sync.sh [--repo <path>] [--apply] [--branch <name> [--base <target>]]
#              [--accept-removed] [--no-fetch]
#
# --base measures --branch against <target> as it stands: for a branch that has
# no pull request yet.
# --accept-removed goes on with a "parent-reverted" --branch: what the target no
# longer has goes from the branch too. The user's decision, never a default.
#
# Without --apply it only reports. With it, it merges into the local branches,
# parents first. It never pushes, force-pushes, retargets or merges a pull
# request, and has no flag for that: it prints those commands. It never deletes
# a worktree, and leaves a dirty or diverged branch alone.
#
# Exit: 0 nothing to do or applied; 1 usage or environment error; 2 a conflict
# needs resolving; 3 something could not be checked or was left alone for
# safety; 4 (read-only) clean updates are waiting. 2 wins over 3, 3 over 4.
set -uo pipefail
# Inherited from a hook, these would point every `git -C` at one repository.
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=./pr-conflicts.sh
. "$DIR/pr-conflicts.sh"

die() { echo "Error: $*" >&2; exit 1; }
usage() { sed -n '2,19p' "$0" | sed 's/^# \{0,1\}//'; }

REPO=.; APPLY=false; ONLY=""; BASE=""; ACCEPT=false
while [ $# -gt 0 ]; do
  case "$1" in
    --repo) [ $# -ge 2 ] || die "--repo needs a path."; REPO="$2"; shift 2 ;;
    --branch) [ $# -ge 2 ] || die "--branch needs a name."; ONLY="$2"; shift 2 ;;
    --base) [ $# -ge 2 ] || die "--base needs a branch name."; BASE="${2#origin/}"; shift 2 ;;
    --apply) APPLY=true; shift ;;
    --accept-removed) ACCEPT=true; shift ;;
    --no-fetch) export PR_NO_FETCH=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; die "unknown option: $1" ;;
  esac
done

[ -z "$BASE" ] || [ -n "$ONLY" ] || die "--base needs --branch."
! $ACCEPT || [ -n "$ONLY" ] || die "--accept-removed needs --branch: it is decided per branch."
command -v node >/dev/null 2>&1 || die "node is needed to read the pull request list."
TOP="$(git -C "$REPO" rev-parse --show-toplevel 2>/dev/null)" || die "not inside a git work tree: $REPO"
git -C "$TOP" remote get-url origin >/dev/null 2>&1 || die "there is no 'origin' remote."
EMAIL="$(git -C "$TOP" config user.email)" || die "git user.email is not set, so your branches cannot be told apart."
COMMON="$(cd "$TOP" && cd "$(git rev-parse --git-common-dir)" && pwd)" || die "cannot find the git directory."
MAIN="$(git -C "$TOP" worktree list --porcelain | sed -n '1s/^worktree //p')"

TMP="$(mktemp -d 2>/dev/null || mktemp -d -t agentteam)" || die "cannot make a temporary folder."
trap 'rm -rf "${TMP:?}"' EXIT

CONFLICT=false; UNCHECKED=false; UPDATES=false; STALE=false
not_checked() { echo "NOT checked: $*"; UNCHECKED=true; }

finish() {
  $CONFLICT && exit 2
  $UNCHECKED && exit 3
  $UPDATES && exit 4
  exit 0
}

if ! pr_fetch "$TOP"; then
  STALE=true
  not_checked "the fetch failed, so the refs on disk may be old. Nothing is applied."
fi
[ "${PR_NO_FETCH:-}" != 1 ] || echo "Not fetched: this is measured against the refs on disk."

for state in open merged; do
  pr_list_prs "$TOP" "$state" "$TMP/$state"
  case $? in
    0) ;;
    3) case "$PR_PROVIDER" in github) cli=gh ;; gitlab) cli=glab ;; *) cli=az ;; esac
       not_checked "$cli is not installed, so open PRs could not be listed."; finish ;;
    4) not_checked "$state PRs could not be listed: $PR_LIST_ERROR"; finish ;;
    *) not_checked "the provider of origin is not GitHub, GitLab or Azure DevOps."; finish ;;
  esac
done

TAB="$(printf '\t')"
P_NUM=(); P_HEAD=(); P_BASE=(); P_CROSS=()
while IFS="$TAB" read -r number head base oid merge cross; do
  P_NUM+=("$number"); P_HEAD+=("$head"); P_BASE+=("$base"); P_CROSS+=("$cross")
done < "$TMP/open"
M_NUM=(); M_HEAD=(); M_BASE=(); M_OID=(); M_MERGE=(); M_CROSS=()
while IFS="$TAB" read -r number head base oid merge cross; do
  M_NUM+=("$number"); M_HEAD+=("$head"); M_BASE+=("$base"); M_OID+=("$oid"); M_MERGE+=("$merge"); M_CROSS+=("$cross")
done < "$TMP/merged"
COUNT=${#P_NUM[@]}
[ "$COUNT" -lt "$PR_OPEN_LIMIT" ] || not_checked "only the first $PR_OPEN_LIMIT open PRs were listed; there may be more."
no_pr() { die "no open PR for branch '$ONLY'. For a branch that has no PR yet, add --base <target>."; }
if [ "$COUNT" -eq 0 ] && [ -z "$BASE" ]; then
  [ -z "$ONLY" ] || no_pr
  echo "No open PRs."; finish
fi

has_commit() { git -C "$TOP" rev-parse --verify --quiet "$1^{commit}" >/dev/null 2>&1; }
is_ancestor() { git -C "$TOP" merge-base --is-ancestor "$1" "$2" 2>/dev/null; }
# quoted <name> - for a command we print: branch names may hold shell syntax.
quoted() { printf '%q' "$1"; }

# Read once, for pr_is_long_lived over many names.
KEPT="$(pr_kept_branches "$TOP")"

# What origin has now. A plain fetch keeps the tracking ref of a deleted branch,
# so ask origin, and fall back on the tracking refs only when it cannot be asked.
ORIGIN_HEADS=" $({ [ "${PR_NO_FETCH:-}" != 1 ] \
    && pr_timeout 60 env GIT_TERMINAL_PROMPT=0 git -C "$TOP" ls-remote --heads origin </dev/null 2>/dev/null \
  || git -C "$TOP" for-each-ref --format='- refs/heads/%(refname:lstrip=3)' refs/remotes/origin; } \
  | sed -n 's/^[^[:space:]]*[[:space:]]*refs\/heads\///p' | tr '\n' ' ') "
on_origin() { case "$ORIGIN_HEADS" in *" $1 "*) return 0 ;; *) return 1 ;; esac; }

# open_index <branch> - sets FOUND to the open PR with this head.
open_index() {
  for ((FOUND = 0; FOUND < COUNT; FOUND++)); do
    [ "${P_HEAD[FOUND]}" = "$1" ] && [ "${P_CROSS[FOUND]}" = 0 ] && return 0
  done
  return 1
}

# merged_head_oid <merged index> - have its head commit here, fetching it by the
# provider's ref when the branch is gone.
merged_head_oid() {
  local oid="${M_OID[$1]}" ref
  [ "$oid" != - ] || return 1
  has_commit "$oid" && return 0
  [ "${PR_NO_FETCH:-}" != 1 ] || return 1
  case "$PR_PROVIDER" in
    github) ref="refs/pull/${M_NUM[$1]}/head" ;;
    gitlab) ref="refs/merge-requests/${M_NUM[$1]}/head" ;;
    *) ref="$oid" ;;
  esac
  pr_timeout 60 env GIT_TERMINAL_PROMPT=0 git -C "$TOP" fetch -q origin "$ref" </dev/null >/dev/null 2>&1
  has_commit "$oid"
}

# merged_index <branch> - sets FOUND to the merged PR whose head this was,
# unless the branch has had new commits since.
merged_index() {
  local i remote="refs/remotes/origin/$1"
  for ((i = 0; i < ${#M_NUM[@]}; i++)); do
    [ "${M_HEAD[i]}" = "$1" ] && [ "${M_CROSS[i]}" = 0 ] || continue
    if has_commit "$remote"; then
      merged_head_oid "$i"
      is_ancestor "$remote" "${M_OID[i]}" || return 1
    fi
    FOUND=$i; return 0
  done
  return 1
}

# judge_parent <branch> <merged index> <open index> <merged PRs already followed>
# Was the merged branch a stacked parent, or a branch that lives on?
#   0 a parent: gone from origin, or merged the way only a work branch is.
#   1 cannot tell: WHY says what was seen; the user has to confirm.
#   2 long-lived: WHY says why.
judge_parent() {
  local name="$1" at="$2" self="$3" followed="$4" k others="" releases=0 squashed=false seen merge
  WHY=""
  on_origin "$name" || return 0
  for ((k = 0; k < COUNT; k++)); do
    [ "$k" -eq "$self" ] || [ "${P_BASE[k]}" != "$name" ] || others="$others #${P_NUM[k]}"
  done
  for ((k = 0; k < ${#M_NUM[@]}; k++)); do
    [ "${M_HEAD[k]}" != "$name" ] || [ "${M_CROSS[k]}" != 0 ] || releases=$((releases+1))
    case "$followed" in *" ${M_NUM[k]} "*) continue ;; esac
    [ "${M_BASE[k]}" != "$name" ] || others="$others #${M_NUM[k]}"
  done
  # A squash or rebase leaves the head behind, which no branch that lives on can
  # afford: it would differ from its target for good.
  merge="${M_MERGE[at]}"
  if [ "$merge" != - ] && has_commit "$merge" && merged_head_oid "$at" \
    && ! is_ancestor "${M_OID[at]}" "$merge"; then
    squashed=true
  fi
  seen="$name was merged into ${M_BASE[at]} by #${M_NUM[at]} and is still on origin"
  if [ -n "$others" ]; then
    WHY="$seen;$others also target it"
    $squashed || { WHY="$WHY, so it is taken for a long-lived branch"; return 2; }
    WHY="$WHY, yet #${M_NUM[at]} was squashed or rebased"
    return 1
  fi
  if [ "$releases" -gt 1 ]; then WHY="$seen; $releases merged PRs came from it"; return 1; fi
  ! $squashed || return 0
  case "$name" in feat/*|feature/*|fix/*|bugfix/*|chore/*|refactor/*|docs/*|perf/*) return 0 ;; esac
  WHY="$seen; it was merged with a merge commit and no other PR targets it"
  return 1
}

# A branch given with --base has no PR to read: it joins the list as it is.
ASKED=-1
if [ -n "$BASE" ]; then
  git -C "$TOP" show-ref --verify --quiet "refs/heads/$ONLY" || die "there is no local branch '$ONLY'."
  [ "$BASE" != "$ONLY" ] || die "--base is the branch itself."
  ASKED=$COUNT; P_NUM+=("-"); P_HEAD+=("$ONLY"); P_BASE+=("$BASE"); P_CROSS+=(0); COUNT=$((COUNT+1))
fi

# Where each PR should be heading: its base, or where its merged parents went.
T_NAME=(); T_VIA=(); T_PARENT=(); T_ASK=(); T_NOTE=()
for ((i = 0; i < COUNT; i++)); do
  name="${P_BASE[i]}"; via=""; ask=""; note=""; followed=" "
  for ((hop = 0; hop < 10; hop++)); do
    [ "$i" -ne "$ASKED" ] || break
    open_index "$name" && break
    # A release PR from a long-lived branch (uat into main) does not make it a
    # "merged parent" of the PRs aimed at it.
    pr_is_long_lived "$TOP" "$name" "$KEPT" && break
    merged_index "$name" || break
    at=$FOUND
    judge_parent "$name" "$at" "$i" "$followed"
    case $? in
      1) ask="$WHY"; break ;;
      2) note="$WHY"; break ;;
    esac
    followed="$followed${M_NUM[at]} "; via="${via:-${M_NUM[at]}}"; name="${M_BASE[at]}"
  done
  T_NAME+=("$name"); T_VIA+=("$via"); T_ASK+=("$ask"); T_NOTE+=("$note")
  if open_index "$name" && [ "$FOUND" -ne "$i" ]; then T_PARENT+=("$FOUND"); else T_PARENT+=(-1); fi
done

# Parents before children.
DEPTH=(); ORDER=()
for ((i = 0; i < COUNT; i++)); do
  depth=0; j=$i
  while [ "${T_PARENT[j]}" -ge 0 ] && [ "$depth" -lt "$COUNT" ]; do j=${T_PARENT[j]}; depth=$((depth+1)); done
  DEPTH+=("$depth")
done
for ((depth = 0; depth <= COUNT; depth++)); do
  for ((i = 0; i < COUNT; i++)); do [ "${DEPTH[i]}" -ne "$depth" ] || ORDER+=("$i"); done
done

# find_cut <sync commit> <target ref> - sets CUT and CUT_PR when a parent of this
# branch was merged into the target under another commit (squash, rebase): the
# merge must then start from where the parent ends, not from where it began.
find_cut() {
  local sync="$1" target="$2" i merge base ahead best=0
  CUT=""; CUT_PR=""
  for ((i = 0; i < ${#M_NUM[@]}; i++)); do
    merge="${M_MERGE[i]}"
    [ "${M_CROSS[i]}" = 0 ] && [ "$merge" != - ] && has_commit "$merge" || continue
    # The parent's content must be in the target, or cutting it away deletes it;
    # and not yet in the branch, or a second sync invents conflicts.
    is_ancestor "$merge" "$target" || continue
    ! is_ancestor "$merge" "$sync" || continue
    if ! merged_head_oid "$i"; then
      not_checked "the head of merged PR #${M_NUM[i]} could not be fetched, so it was not considered as a parent."
      continue
    fi
    base="$(git -C "$TOP" merge-base "$sync" "${M_OID[i]}" 2>/dev/null)" || continue
    ! is_ancestor "$base" "$target" || continue
    ahead="$(git -C "$TOP" rev-list --count "$target..$base")"
    if [ "$ahead" -gt "$best" ]; then best=$ahead; CUT="$base"; CUT_PR="${M_NUM[i]}"; fi
  done
}

# object_ids <commit> <path...> - sets IDS to the object each path names in that
# commit, empty where it is absent. One git process whatever the count.
object_ids() {
  local commit="$1" line; shift
  IDS=()
  while IFS= read -r line; do
    case "$line" in *" missing") IDS+=("") ;; *) IDS+=("${line%% *}") ;; esac
  done < <(printf "$commit:%s\n" "$@" | git -C "$TOP" cat-file --batch-check)
}

# still_holds <fork> <carried> <now> - object ids of one file, empty where absent:
# before the parent, with the parent's work, and in the commit being asked. True
# unless some of the parent's change to it is gone. A later edit keeps it: where
# both changed the same lines, the newer text wins the three-way merge below.
still_holds() {
  [ "$3" != "$2" ] || return 0
  [ "$3" != "$1" ] || return 1
  [ -n "$1" ] && [ -n "$2" ] && [ -n "$3" ] || return 0
  git -C "$TOP" cat-file blob "$1" > "$TMP/fork" 2>/dev/null \
    && git -C "$TOP" cat-file blob "$2" > "$TMP/carried" 2>/dev/null \
    && git -C "$TOP" cat-file blob "$3" > "$TMP/now" 2>/dev/null || return 0
  # Binary files cannot be merged: only the exact old content counts, above.
  git merge-file -p --ours "$TMP/now" "$TMP/fork" "$TMP/carried" > "$TMP/both" 2>/dev/null || return 0
  cmp -s "$TMP/now" "$TMP/both"
}

# moved_away <merge> <target> <fork> <path> - the target renamed it to a new name.
moved_away() {
  local status old new
  while IFS= read -r -d '' status; do
    IFS= read -r -d '' old
    case "$status" in
      R*|C*)
        IFS= read -r -d '' new
        [ "$old" != "$4" ] || has_object "$3:$new" || return 0 ;;
    esac
  done < <(git -C "$TOP" diff -z -M --name-status "$1" "$2" 2>/dev/null)
  return 1
}
# is_fragment <path> - a change note that a release deletes once it is published.
is_fragment() {
  case "$1" in
    changes/README.md|.changeset/README.md) return 1 ;;
    changes/*.md|.changeset/*.md) return 0 ;;
  esac
  return 1
}
has_object() { git -C "$TOP" rev-parse --verify --quiet "$1" >/dev/null 2>&1; }

# lost_paths <fork> <carried> <merge> <target> - sets LOST to the files whose
# change from <fork> to <carried> was in <merge> and is no longer in <target>.
lost_paths() {
  local fork="$1" carried="$2" merge="$3" target="$4"
  local paths=() before=() after=() merged=() now=() meta path old new k
  LOST=""
  while IFS= read -r -d '' meta && IFS= read -r -d '' path; do
    read -r _ _ old new _ <<< "$meta"
    case "$old" in *[!0]*) ;; *) old="" ;; esac
    case "$new" in *[!0]*) ;; *) new="" ;; esac
    paths+=("$path"); before+=("$old"); after+=("$new")
  done < <(git -C "$TOP" diff -z --raw --no-abbrev --no-renames "$fork" "$carried" 2>/dev/null)
  [ "${#paths[@]}" -gt 0 ] || return 0
  object_ids "$merge" "${paths[@]}"; merged=("${IDS[@]}")
  object_ids "$target" "${paths[@]}"; now=("${IDS[@]}")
  for ((k = 0; k < ${#paths[@]}; k++)); do
    still_holds "${before[k]}" "${after[k]}" "${now[k]}" && continue
    ! is_fragment "${paths[k]}" || [ -n "${before[k]}${now[k]}" ] || continue
    # Dropped while merging is not "taken out since".
    still_holds "${before[k]}" "${after[k]}" "${merged[k]}" || continue
    [ -n "${before[k]}" ] || [ -n "${now[k]}" ] \
      || ! moved_away "$merge" "$target" "$fork" "${paths[k]}" || continue
    LOST="$LOST${LOST:+, }${paths[k]}"
  done
}

# taken_back <sync commit> <target ref> - sets GONE_PR and GONE when work this
# branch carries from a merged PR has since been taken out of the target. Merging
# the target would then delete it here: through the cut after a squash, and
# through the ordinary merge base after a merge commit.
taken_back() {
  local sync="$1" target="$2" i merge base fork
  GONE_PR=""; GONE=""
  for ((i = 0; i < ${#M_NUM[@]}; i++)); do
    merge="${M_MERGE[i]}"
    [ "${M_CROSS[i]}" = 0 ] && [ "$merge" != - ] && has_commit "$merge" && has_commit "$merge^1" || continue
    is_ancestor "$merge" "$target" || continue
    ! is_ancestor "$merge" "$sync" || continue
    # find_cut has said so when a head cannot be had.
    merged_head_oid "$i" || continue
    base="$(git -C "$TOP" merge-base "$sync" "${M_OID[i]}" 2>/dev/null)" || continue
    ! is_ancestor "$base" "$merge^1" || continue
    fork="$(git -C "$TOP" merge-base "$merge^1" "$base" 2>/dev/null)" || continue
    lost_paths "$fork" "$base" "$merge" "$target"
    [ -n "$LOST" ] || continue
    GONE_PR="$GONE_PR${GONE_PR:+, }#${M_NUM[i]}"; GONE="$GONE${GONE:+, }$LOST"
  done
}

# unpushed_of <parent branch> - its own commits that origin does not have. A sync
# is a merge commit of published work, so it is not counted.
unpushed_of() {
  local n
  n="$(git -C "$TOP" rev-list --count --no-merges "refs/heads/$1" --not --remotes=origin 2>/dev/null)" || return 0
  [ "${n:-0}" -eq 0 ] || echo "  includes $n unpushed commit(s) of $1, the parent: push it first, or this PR shows them as its own."
}

# worktree_of <branch> - sets WT to where it is checked out, or empty.
worktree_of() {
  local key value path=""
  WT=""
  while read -r key value; do
    case "$key" in
      worktree) path="$value" ;;
      branch) [ "$value" != "refs/heads/$1" ] || WT="$path" ;;
    esac
  done < <(git -C "$TOP" worktree list --porcelain)
}

# would_overwrite <worktree> <ref> - a file the merge adds where an ignored file
# sits. git replaces ignored files without a word, and nothing else holds them.
would_overwrite() {
  local file
  while IFS= read -r -d '' file; do
    if [ -f "$1/$file" ] || [ -L "$1/$file" ]; then printf '%s' "$file"; return 0; fi
  done < <(git -C "$1" diff -z --no-renames --name-only --diff-filter=A HEAD "$2" 2>/dev/null)
  return 1
}

unmerged_files() { git -C "$1" -c core.quotePath=false diff --name-only --diff-filter=U 2>/dev/null; }

# report_conflict <worktree> <headline>
report_conflict() {
  local files
  files="$(unmerged_files "$1" | tr '\n' ' ')"
  echo "  $2"
  [ -z "$files" ] || echo "  conflicting: ${files% }"
  echo "  resolve, then git -C \"$1\" commit --no-edit (git -C \"$1\" merge --abort undoes it), and run this again."
}

left_alone() { echo "  skipped: $*"; return 3; }

# sync_branch <branch> <sync commit> <target ref> <target name> <cut>
# 0 merged; 2 a conflict is left in progress; 3 left alone.
sync_branch() {
  local branch="$1" sync="$2" target="$3" name="$4" cut="$5"
  local wt made=false gitdir state slug relative="" file out rc message
  worktree_of "$branch"; wt="$WT"
  if [ -n "$wt" ]; then
    [ -e "$wt/.git" ] || { left_alone "its worktree is not here: $wt"; return; }
    gitdir="$(git -C "$wt" rev-parse --absolute-git-dir 2>/dev/null)" || { left_alone "git cannot read $wt"; return; }
    if [ -e "$gitdir/MERGE_HEAD" ]; then
      report_conflict "$wt" "a merge is in progress in $wt"; return 2
    fi
    for state in rebase-merge rebase-apply CHERRY_PICK_HEAD REVERT_HEAD BISECT_LOG; do
      [ ! -e "$gitdir/$state" ] || { left_alone "an operation is in progress ($state) in $wt"; return; }
    done
    out="$(git -C "$wt" status --porcelain --untracked-files=normal 2>/dev/null)" \
      || { left_alone "git status failed in $wt"; return; }
    [ -z "$out" ] || { left_alone "dirty: uncommitted or untracked files in $wt"; return; }
  else
    slug="${branch//[!A-Za-z0-9._-]/-}"; wt="$MAIN/.claude/worktrees/sync-$slug"; made=true
    [ ! -e "$wt" ] || { left_alone "the folder already exists: $wt"; return; }
    exclude_worktrees
    ! supports_relative add || relative="--relative-paths"
    out="$(git -C "$TOP" worktree add -q ${relative:+"$relative"} "$wt" "$branch" 2>&1)" \
      || { left_alone "cannot add a worktree: $out"; return; }
  fi

  # Local only behind origin: fast-forward first.
  if [ "$(git -C "$wt" rev-parse HEAD)" != "$(git -C "$TOP" rev-parse "$sync^{commit}")" ]; then
    ! file="$(would_overwrite "$wt" "$sync")" || { left_alone "the merge would overwrite $file, an ignored file"; return; }
    out="$(git -C "$wt" merge -q --ff-only "$sync" </dev/null 2>&1)" || { left_alone "cannot fast-forward: $out"; return; }
  fi
  ! file="$(would_overwrite "$wt" "$target")" || { left_alone "the merge would overwrite $file, an ignored file"; return; }

  message="chore: sync $branch with $name"
  if [ -z "$cut" ]; then
    out="$(git -C "$wt" merge -q --no-ff --no-edit "$target" </dev/null 2>&1)"; rc=$?
  else
    # Start the merge, then redo its content with the cut as the merge base.
    out="$(git -C "$wt" merge --no-ff --no-commit -s ours -m "$message" "$target" </dev/null 2>&1)"; rc=$?
    if [ "$rc" -eq 0 ]; then
      out="$(git -C "$wt" merge-recursive "$cut" -- HEAD "$target" </dev/null 2>&1)"; rc=$?
      if [ "$rc" -eq 0 ]; then
        out="$(git -C "$wt" commit -q -m "$message" </dev/null 2>&1)"; rc=$?
      elif [ -z "$(unmerged_files "$wt")" ]; then
        # Failed without a conflict: the worktree was clean, so abort loses nothing.
        git -C "$wt" merge --abort >/dev/null 2>&1
      fi
    fi
  fi
  if [ "$rc" -ne 0 ]; then
    if [ -n "$(unmerged_files "$wt")" ]; then
      report_conflict "$wt" "conflict left in $wt"; return 2
    fi
    if git -C "$wt" rev-parse --verify --quiet MERGE_HEAD >/dev/null 2>&1; then
      report_conflict "$wt" "the merge is not committed (a hook may have refused it) in $wt: $out"; return 2
    fi
    left_alone "git could not merge in $wt: $out"; return
  fi

  echo "  synced: merged $name into $branch"
  echo "  next: run gates in $wt (run-gates.sh), then git -C \"$wt\" push origin $(quoted "$branch")"
  ! $made || echo "  then: git worktree remove \"$wt\""
}

files_line() { # <base> <head>
  local list n
  list="$(pr_changed_files "$TOP" "$1" "$2")" && [ -n "$list" ] || return 0
  n="$(printf '%s\n' "$list" | wc -l)"; n=$((n))
  printf '  files: %s' "$(printf '%s\n' "$list" | head -n 10 | tr '\n' ',' | sed 's/,$//; s/,/, /g')"
  [ "$n" -le 10 ] || printf ' (+%s more)' "$((n - 10))"
  echo
}

retarget_line() { # <pr> <target name>
  case "$PR_PROVIDER" in
    github) echo "  retarget: gh pr edit $1 --base $(quoted "$2")" ;;
    gitlab) echo "  retarget: glab mr update $1 --target-branch $(quoted "$2")" ;;
    *) echo "  retarget: set the target branch of PR $1 to $(quoted "$2") in Azure DevOps (no az command for it known)" ;;
  esac
}

# What each PR leaves to the ones stacked on it: settled, pending or conflict.
STATE=()
for ((i = 0; i < COUNT; i++)); do STATE+=(settled); done

# process <index> <apply: true|false>
process() {
  local i="$1" apply="$2"
  local number="${P_NUM[$1]}" head="${P_HEAD[$1]}" name="${T_NAME[$1]}" via="${T_VIA[$1]}" parent="${T_PARENT[$1]}"
  local title="PR #${P_NUM[$1]} ${P_HEAD[$1]} -> ${T_NAME[$1]} " predicted=false
  [ "$number" != - ] || title="branch $head -> $name "
  local local_ref="refs/heads/${P_HEAD[$1]}" remote_ref="refs/remotes/origin/${P_HEAD[$1]}"
  local target="refs/remotes/origin/${T_NAME[$1]}" sync="" behind status merged_pr inherited=settled rc

  if [ "${P_CROSS[i]}" != 0 ]; then echo "$title skipped: from a fork"; return; fi
  if [ "$parent" -ge 0 ]; then
    inherited="${STATE[parent]}"
    # The parent's local branch when it is ahead: it may hold an unpushed sync.
    if has_commit "refs/heads/$name" \
      && { ! has_commit "$target" || is_ancestor "$target" "refs/heads/$name"; }; then
      target="refs/heads/$name"
    fi
  fi
  if ! has_commit "$local_ref"; then
    echo "$title skipped: no local branch"
    ! has_commit "$remote_ref" || ! has_commit "$target" || files_line "$target" "$remote_ref"
    return
  fi
  # A branch without a PR may not be pushed yet.
  if ! has_commit "$remote_ref" && [ "$number" != - ]; then
    echo "$title skipped: it is not on origin"; UNCHECKED=true; STATE[i]=pending; return
  fi
  if ! has_commit "$remote_ref" || is_ancestor "$remote_ref" "$local_ref"; then sync="$local_ref"
  elif is_ancestor "$local_ref" "$remote_ref"; then sync="$remote_ref"
  else
    echo "$title skipped: diverged (the local branch and origin each have commits the other lacks)"
    UNCHECKED=true; STATE[i]=pending; return
  fi
  if ! has_commit "$target"; then
    echo "$title unknown (the target $name is not on origin)"; UNCHECKED=true; STATE[i]=pending; return
  fi
  if ! grep -Fixq -- "$EMAIL" <<< "$(git -C "$TOP" log --no-merges --format=%ae "$target..$sync")"; then
    echo "$title skipped: no commit of yours on it"
    files_line "$target" "$sync"
    return
  fi

  CUT=""; CUT_PR=""
  if [ -n "${T_ASK[i]}" ]; then UNCHECKED=true; fi
  behind="$(git -C "$TOP" rev-list --count "$sync..$target")"
  if [ "$behind" -eq 0 ]; then
    if $STALE; then echo "$title unknown (fetch failed)"; else echo "$title current"; fi
    STATE[i]="$inherited"
  else
    # A parent that is still open is merged as it is, never cut.
    [ "$parent" -ge 0 ] || find_cut "$sync" "$target"
    taken_back "$sync" "$target"
    merged_pr="${CUT_PR:-$via}"
    if [ -n "$GONE" ] && ! $ACCEPT; then
      echo "$title parent-reverted ($GONE_PR)  behind $behind"
      echo "  no longer in $name since $GONE_PR was merged: $GONE"
      echo "  It was reverted, removed or moved there. Nothing merged: merging $name would take that work out of this branch too. Ask the user to choose one:"
      echo "    $name is right (moved, or removed on purpose): \"$DIR/pr-sync.sh\" --repo $(quoted "$TOP") --branch $(quoted "$head")${BASE:+ --base $(quoted "$BASE")} --accept-removed --apply"
      echo "    keep it: merge $name by hand, restore those files from before that merge, commit."
      echo "    reland it on $name first, then run this again."
      STATE[i]=pending; UNCHECKED=true; return
    elif [ "$inherited" = conflict ]; then
      echo "$title blocked (#${P_NUM[parent]})  behind $behind"
      STATE[i]=conflict; CONFLICT=true; apply=false
    elif [ "$inherited" = pending ]; then
      echo "$title after-parent (#${P_NUM[parent]})  behind $behind"
      STATE[i]=pending; UPDATES=true; apply=false
    else
      pr_trial_merge "$TOP" "$sync" "$target" "$CUT" >/dev/null; rc=$?
      status=""; [ -z "$merged_pr" ] || status="parent-merged (#$merged_pr)  "
      STATE[i]=pending
      case $rc in
        0) echo "$title ${status}behind $behind  clean"; $apply || UPDATES=true ;;
        1) echo "$title conflict  behind $behind"; STATE[i]=conflict; predicted=true; $apply || CONFLICT=true ;;
        *) echo "$title unknown  behind $behind  conflicts not checked"; $apply || UNCHECKED=true ;;
      esac
    fi
  fi
  files_line "${CUT:-$target}" "$sync"
  [ "$behind" -eq 0 ] || [ -z "$GONE" ] || echo "  accepted: these leave this branch too, as in $name: $GONE"
  [ -z "$via" ] || retarget_line "$number" "$name"
  [ -z "${T_NOTE[i]}" ] || echo "  note: ${T_NOTE[i]}. Not retargeted."
  [ -z "${T_ASK[i]}" ] || echo "  confirm: ${T_ASK[i]}. If it was only a stacked parent, the PR belongs on another base: ask the user before retargeting #$number."
  [ "$parent" -lt 0 ] || [ "$behind" -eq 0 ] || [ "$target" != "refs/heads/$name" ] || unpushed_of "$name"

  if [ "$behind" -eq 0 ]; then
    if ! $STALE && ! is_ancestor "$local_ref" "$remote_ref"; then
      worktree_of "$head"
      echo "  not pushed: git -C \"${WT:-$TOP}\" push origin $(quoted "$head")"
      # A sync worktree from an earlier run, such as one left with a conflict.
      case "$WT" in */.claude/worktrees/sync-*) echo "  then: git worktree remove \"$WT\"" ;; esac
    fi
    return
  fi
  $apply || return 0
  sync_branch "$head" "$sync" "$target" "$name" "$CUT"
  case $? in
    0) STATE[i]=settled ;;
    2) STATE[i]=conflict; CONFLICT=true; APPLY=false ;;
    *) STATE[i]=pending; UNCHECKED=true
       ! $predicted || { STATE[i]=conflict; CONFLICT=true; } ;;
  esac
}

# With --branch: that PR and, silently, the parents its status depends on.
WANTED=-1; CHAIN=" "
if [ -n "$ONLY" ]; then
  if [ "$ASKED" -ge 0 ]; then FOUND=$ASKED; else open_index "$ONLY" || no_pr; fi
  WANTED=$FOUND; j=$FOUND
  for ((hop = 0; hop < COUNT; hop++)); do
    j=${T_PARENT[j]}; [ "$j" -ge 0 ] || break
    CHAIN="$CHAIN$j "
  done
fi

$STALE && APPLY=false
for i in "${ORDER[@]}"; do
  if [ "$WANTED" -lt 0 ] || [ "$i" -eq "$WANTED" ]; then
    process "$i" "$APPLY"
  else
    case "$CHAIN" in *" $i "*)
      was="$CONFLICT $UNCHECKED $UPDATES"
      process "$i" false >/dev/null
      read -r CONFLICT UNCHECKED UPDATES <<< "$was" ;;
    esac
  fi
done
finish

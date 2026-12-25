#!/usr/bin/env bash
# Would this branch conflict, and with what? Source it; do not run it.
#
# Every answer has three values: yes, no, and "not checked". A function that
# cannot check says so in its return code; it never reports that as clean.
# Nothing here touches a working tree or an index.

# shellcheck source=./pr-lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/pr-lib.sh"

PR_OPEN_LIMIT=50
PR_MERGED_LIMIT=30
PR_LIST_ERROR=""

# pr_fetch <repo> - refresh origin's refs. PR_NO_FETCH=1 skips it (returns 0);
# non-zero means the fetch failed and the refs may be stale.
pr_fetch() {
  [ "${PR_NO_FETCH:-}" != 1 ] || return 0
  pr_timeout 60 env GIT_TERMINAL_PROMPT=0 git -C "$1" fetch -q origin </dev/null >/dev/null 2>&1
}

# pr_trial_merge <repo> <ours> <theirs> [cut]
#   0 merges clean; 1 conflicts, file names on stdout one per line;
#   2 cannot check (git older than 2.38, or a ref that does not resolve).
# With <cut>, the merge base is <cut>: what a child of a squash-merged parent
# needs, so the parent's commits are not merged a second time.
pr_trial_merge() {
  local repo="$1" ours="$2" theirs="$3" cut="${4:-}" ref out rc
  supports_merge_tree || return 2
  # merge-tree also exits 1 on a bad ref, so every ref is checked first.
  for ref in "$ours" "$theirs" ${cut:+"$cut"}; do
    git -C "$repo" rev-parse --verify --quiet "$ref^{commit}" >/dev/null 2>&1 || return 2
  done
  if [ -n "$cut" ]; then
    # A throwaway commit with their tree on top of <cut>. Its own identity, so
    # a machine without user.email can still answer.
    theirs="$(GIT_AUTHOR_NAME=trial GIT_AUTHOR_EMAIL=trial@localhost \
      GIT_COMMITTER_NAME=trial GIT_COMMITTER_EMAIL=trial@localhost \
      git -C "$repo" commit-tree "$theirs^{tree}" -p "$cut" -m base 2>/dev/null)" || return 2
  fi
  out="$(git -C "$repo" merge-tree --write-tree --name-only --no-messages -z "$ours" "$theirs" 2>/dev/null \
    | tr '\0' '\n'; exit "${PIPESTATUS[0]}")"
  rc=$?
  case "$rc" in
    0) return 0 ;;
    1) printf '%s\n' "$out" | sed 1d; return 1 ;;  # line 1 is the tree
    *) return 2 ;;
  esac
}

# pr_changed_files <repo> <base> <head> - what <head> changed since it left
# <base>, one name per line. A rename counts under both names.
pr_changed_files() {
  git -C "$1" diff -z --no-renames --name-only "$2...$3" -- 2>/dev/null | tr '\0' '\n'
  return "${PIPESTATUS[0]}"
}

# The provider's JSON on stdin -> "number head base headOid mergeOid cross",
# tab separated, '-' for empty (bash `read` collapses consecutive tabs).
PR_NORMALISE_JS='
let s = ""; process.stdin.on("data", d => s += d).on("end", () => {
  const list = JSON.parse(s);
  if (!Array.isArray(list)) throw new Error("not a list");
  const branch = (r) => String(r || "").replace(/^refs\/heads\//, "");
  const row = {
    github: (p) => [p.number, p.headRefName, p.baseRefName, p.headRefOid, p.mergeCommit && p.mergeCommit.oid,
      p.isCrossRepository],
    gitlab: (p) => [p.iid, p.source_branch, p.target_branch, p.sha, p.merge_commit_sha || p.squash_commit_sha,
      p.source_project_id !== p.target_project_id],
    azure: (p) => [p.pullRequestId, branch(p.sourceRefName), branch(p.targetRefName),
      p.lastMergeSourceCommit && p.lastMergeSourceCommit.commitId,
      p.lastMergeCommit && p.lastMergeCommit.commitId, p.forkSource],
  }[process.argv[1]];
  for (const p of list) {
    const [number, head, base, oid, merge, cross] = row(p);
    process.stdout.write([number, head, base, oid || "-", merge || "-", cross ? 1 : 0].join("\t") + "\n");
  }
});'

# pr_list_prs <repo> open|merged <outfile> - one TSV line per PR.
#   0 ok; 3 the provider CLI is missing; 4 the call failed (PR_LIST_ERROR holds
#   the first error line); 5 unknown provider.
pr_list_prs() {
  local repo="$1" state="$2" out="$3" cli limit rc err
  local cmd
  PR_LIST_ERROR=""; : > "$out"
  pr_parse_remote "$(git -C "$repo" remote get-url origin 2>/dev/null || true)" || return 5
  limit=$PR_OPEN_LIMIT; [ "$state" = open ] || limit=$PR_MERGED_LIMIT
  case "$PR_PROVIDER" in
    github)
      cli=gh
      cmd=(gh pr list --state "$state" --limit "$limit"
           --json number,headRefName,baseRefName,headRefOid,mergeCommit,isCrossRepository) ;;
    gitlab)
      # Flags checked against glab 1.133. JSON field names: unverified against a real CLI.
      cli=glab
      cmd=(glab mr list -F json --per-page "$limit")
      [ "$state" = open ] || cmd+=(--merged) ;;
    azure)
      # unverified against a real CLI (flags and JSON field names).
      cli=az; [ "$state" = open ] && state=active || state=completed
      cmd=(az repos pr list --organization "$PR_ORG" --project "$PR_PROJECT" --repository "$PR_REPO"
           --status "$state" --top "$limit" --detect false -o json) ;;
  esac
  command -v "$cli" >/dev/null 2>&1 || return 3
  err="$out.err"
  ( cd "$repo" && pr_timeout 30 env GIT_TERMINAL_PROMPT=0 GH_PROMPT_DISABLED=1 "${cmd[@]}" ) \
    </dev/null >"$out.json" 2>"$err"
  rc=$?
  if [ "$rc" -ne 0 ]; then
    PR_LIST_ERROR="$(head -n 1 "$err" | tr -d '\r')"
    [ -n "$PR_LIST_ERROR" ] || PR_LIST_ERROR="$cli exited $rc"
    rc=4
  elif ! node -e "$PR_NORMALISE_JS" "$PR_PROVIDER" <"$out.json" >"$out" 2>/dev/null; then
    PR_LIST_ERROR="unreadable output from $cli"; : > "$out"; rc=4
  fi
  rm -f "$out.json" "$err"
  return "$rc"
}

# pr_compare_prs <repo> <list.tsv> <base-ref> <outdir> [own-branch...]
# Compare HEAD with every open PR in the list, except those whose head branch is
# one of the given names. Writes into <outdir>:
#   stacked    "number<TAB>branch" of the nearest open PR that HEAD is built on;
#              always empty on a long-lived branch, which only collects work
#   overlaps   "number<TAB>branch<TAB>true|false|null<TAB>its base" (does it
#              conflict)
#   files.<n>  the files that PR and this branch both changed
#   unchecked  numbers that could not be compared
# Non-zero when this branch's own changes cannot be read.
pr_compare_prs() {
  local repo="$1" list="$2" base="$3" out="$4"; shift 4
  local number head target oid merge cross theirs name own dist nearest="" conflicts trunk=false
  ! pr_is_long_lived "$repo" "$(git -C "$repo" branch --show-current)" || trunk=true
  : > "$out/stacked"; : > "$out/overlaps"; : > "$out/unchecked"
  pr_changed_files "$repo" "$base" HEAD > "$out/own" || return 1
  while IFS="$(printf '\t')" read -r number head target oid merge cross; do
    if [ "$cross" = 1 ]; then echo "$number" >> "$out/unchecked"; continue; fi
    own=false
    for name in "$@"; do [ "$head" != "$name" ] || own=true; done
    ! $own || continue
    # The commit the provider names, so a stale origin ref is never compared.
    theirs="$oid"; [ "$oid" != - ] || theirs="refs/remotes/origin/$head"
    if ! git -C "$repo" rev-parse --verify --quiet "$theirs^{commit}" >/dev/null 2>&1; then
      echo "$number" >> "$out/unchecked"; continue
    fi
    if git -C "$repo" merge-base --is-ancestor "$theirs" HEAD 2>/dev/null; then
      # HEAD already holds it: no conflict possible, and a parent if the base
      # does not hold it too.
      git -C "$repo" merge-base --is-ancestor "$theirs" "$base" 2>/dev/null && continue
      ! $trunk || continue
      dist="$(git -C "$repo" rev-list --count "$theirs..HEAD")"
      if [ -z "$nearest" ] || [ "$dist" -lt "$nearest" ]; then
        nearest="$dist"; printf '%s\t%s\n' "$number" "$head" > "$out/stacked"
      fi
      continue
    fi
    if ! pr_changed_files "$repo" "refs/remotes/origin/$target" "$theirs" > "$out/theirs"; then
      echo "$number" >> "$out/unchecked"; continue
    fi
    grep -Fxf "$out/own" "$out/theirs" > "$out/files.$number" || continue
    pr_trial_merge "$repo" HEAD "$theirs" >/dev/null
    case $? in 0) conflicts=false ;; 1) conflicts=true ;; *) conflicts=null ;; esac
    printf '%s\t%s\t%s\t%s\n' "$number" "$head" "$conflicts" "$target" >> "$out/overlaps"
  done < "$list"
}

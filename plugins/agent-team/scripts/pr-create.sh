#!/usr/bin/env bash
# Open one pull request from the current branch, on whichever host `origin`
# points at: GitHub (gh), GitLab (glab), or Azure DevOps (az, with explicit
# --organization/--project/--repository so a wrong `az devops configure`
# default can never land the PR in the wrong project).
#
# It does NOT push, commit, or rebase. It refuses when the branch has no
# upstream, is ahead of or behind it, or is the repo's default branch - a PR
# built from a stale remote reviews code nobody can see, and a PR from main
# proposes everything that ever landed there.
#
# It also refuses, on --dry-run too, when the branch conflicts with
# origin/<target> (--draft only warns), is stacked on an open PR that is neither
# the target nor named in --after, or conflicts with an open PR into the same
# target not named in --after. A long-lived branch (pr_is_long_lived) is never
# stacked. A check that could not run prints "NOT checked: <reason>" and is
# never reported as clean.
#
# Usage: pr-create.sh --title <t> --description-file <path>
#          [--repo <path>] [--target-branch <b>] [--reviewers a,b]
#          [--issues 1,2] [--after 3,4] [--draft] [--dry-run]
#
# --after: open PRs this one is to merge after; adds "Merge after #n." to the body.
# --issues: GitHub/GitLab get "Closes #n" appended to the body (the host links
# it); Azure gets --work-items (plain "AB#n" text does not link in a native
# ADO PR). --dry-run prints the exact command and exits 0.

set -uo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=./pr-conflicts.sh
. "$DIR/pr-conflicts.sh"

usage() { sed -n '/^# Usage:/,/^set /{/^set /!p;}' "$0" >&2; exit 1; }
warn() { echo "Warning: $*" >&2; }
not_checked() { echo "NOT checked: $*" >&2; }

# The first 20 names in a file, on one line.
shared_files() {
  local name out="" n=0
  while IFS= read -r name; do
    n=$((n + 1)); [ "$n" -gt 20 ] || out="$out${out:+, }$name"
  done < "$1"
  [ "$n" -le 20 ] || out="$out and $((n - 20)) more"
  printf '%s' "$out"
}

# why_no_trial <ref> - why pr_trial_merge could not answer.
why_no_trial() {
  if ! supports_merge_tree; then echo "git older than 2.38 cannot do a trial merge"
  elif ! git -C "$REPO" rev-parse --verify --quiet "$1^{commit}" >/dev/null 2>&1; then echo "$1 is not in this clone"
  else echo "git could not run the trial merge"
  fi
}

# sync_command - the pr-sync.sh call for this branch, ready to paste.
sync_command() {
  printf '"%s/pr-sync.sh" --branch %q --base %q' "$DIR" "$BRANCH" "$TARGET"
  [ "$(git rev-parse --show-toplevel 2>/dev/null)" = "$REPO" ] || printf ' --repo %q' "$REPO"
}

check_base() {
  local ref="origin/$TARGET" files rc
  files="$(pr_trial_merge "$REPO" HEAD "refs/remotes/$ref")"; rc=$?
  [ "$rc" -ne 0 ] || return 0
  if [ "$rc" -ne 1 ]; then not_checked "conflicts with $ref - $(why_no_trial "$ref")"; return 0; fi
  if [ "$DRAFT" = true ]; then
    warn "'$BRANCH' conflicts with $ref in:"
    printf '%s\n' "$files" | sed 's/^/  /' >&2
    echo "Continuing because this is a draft. It cannot merge before 'git merge $ref'." >&2
    return 0
  fi
  echo "Error: '$BRANCH' conflicts with $ref in:" >&2
  printf '%s\n' "$files" | sed 's/^/  /' >&2
  echo "Run 'git merge $ref', resolve, commit and push, then re-run (or pass --draft)." >&2
  echo "Built on a PR that has since been squash-merged? This only reports what a sync would do; add --apply to merge:" >&2
  echo "  $(sync_command)" >&2
  exit 1
}

# $T/stacked never names the target: its own PR is left out of the comparison.
refuse_wrong_stack_target() {
  local number branch
  [ -s "$T/stacked" ] || return 0
  IFS="$TAB" read -r number branch < "$T/stacked"
  case ",$AFTER," in
    *",$number,"*)
      warn "this branch holds the commits of open PR #$number ($branch), so this PR into '$TARGET' carries them. Accepted by --after; merge #$number first."
      return 0 ;;
  esac
  echo "Error: this branch is stacked on open PR #$number ($branch), but the target is '$TARGET'." >&2
  echo "Either pass --target-branch $branch, to propose only what is on top of it," >&2
  echo "or pass --after ${AFTER:+$AFTER,}$number to keep '$TARGET' (the PR then carries #$number's commits too)." >&2
  exit 1
}

judge_overlaps() {
  local number branch conflicts base files blocked="" numbers=""
  while IFS="$TAB" read -r number branch conflicts base; do
    files="$(shared_files "$T/files.$number")"
    case "$conflicts" in
      false) warn "PR #$number ($branch) changes the same files, no conflict today: $files" ;;
      true)
        if [ "$base" != "$TARGET" ]; then
          # Its work reaches this base some other way, if ever: merging that
          # branch in here would only bring unrelated history.
          warn "conflicts with PR #$number ($branch), which goes into '$base', not '$TARGET': $files. Whichever of the two reaches the other's base later has to resolve it."
          continue
        fi
        case ",$AFTER," in
          *",$number,"*) warn "conflicts with PR #$number ($branch): $files. Accepted by --after; merge #$number first." ;;
          *)
            blocked="$blocked  #$number ($branch), both change: $files"$'\n'
            numbers="$numbers${numbers:+,}$number" ;;
        esac ;;
      *) not_checked "whether PR #$number ($branch) conflicts (both change: $files) - $(why_no_trial HEAD)" ;;
    esac
  done < "$T/overlaps"
  [ -n "$numbers" ] || return 0
  echo "Error: '$BRANCH' conflicts with open pull request(s):" >&2
  printf '%s' "$blocked" >&2
  echo "Either stack on one: git merge origin/<its branch>, resolve, push, and pass --target-branch <its branch>" >&2
  echo "(also when this branch is already built on it and it has gained commits since)." >&2
  echo "Or pass --after ${AFTER:+$AFTER,}$numbers to open it anyway, to be merged after them." >&2
  exit 1
}

check_open_prs() {
  local base="refs/remotes/origin/$TARGET" cli number
  case "$PR_PROVIDER" in github) cli=gh ;; gitlab) cli=glab ;; *) cli=az ;; esac
  pr_list_prs "$REPO" open "$T/prs"
  case $? in
    0) ;;
    3) not_checked "open pull requests - $cli is not on PATH"; return 0 ;;
    *) not_checked "open pull requests - ${PR_LIST_ERROR:-they could not be listed}"; return 0 ;;
  esac
  [ "$(grep -c . "$T/prs")" -lt "$PR_OPEN_LIMIT" ] || not_checked "any open PR beyond the first $PR_OPEN_LIMIT listed"
  if ! git -C "$REPO" rev-parse --verify --quiet "$base^{commit}" >/dev/null 2>&1; then
    not_checked "open pull requests - origin/$TARGET is not in this clone"; return 0
  fi
  if ! pr_compare_prs "$REPO" "$T/prs" "$base" "$T" "$BRANCH" "${UP#origin/}" "$TARGET"; then
    not_checked "open pull requests - this branch's changes since origin/$TARGET cannot be read"; return 0
  fi
  while IFS= read -r number; do
    not_checked "PR #$number - its commit is not in this clone, or it comes from a fork"
  done < "$T/unchecked"
  refuse_wrong_stack_target
  judge_overlaps
}

REPO="."; TARGET=""; TITLE=""; DESC=""; REVIEWERS=""; ISSUES=""; AFTER=""; DRAFT=false; DRY=false
TAB="$(printf '\t')"
while [ $# -gt 0 ]; do
  case "$1" in
    --repo) REPO="$2"; shift 2 ;;
    --target-branch) TARGET="$2"; shift 2 ;;
    --title) TITLE="$2"; shift 2 ;;
    --description-file) DESC="$2"; shift 2 ;;
    --reviewers) REVIEWERS="$2"; shift 2 ;;
    --issues|--work-items) ISSUES="$2"; shift 2 ;;
    --after)
      AFTER="${2:-}"
      [[ "$AFTER" =~ ^[0-9]+(,[0-9]+)*$ ]] \
        || { echo "Error: --after takes PR numbers, digits and commas only (e.g. 3,4); got '$AFTER'." >&2; exit 1; }
      shift 2 ;;
    --draft) DRAFT=true; shift ;;
    --dry-run) DRY=true; shift ;;
    *) usage ;;
  esac
done
[ -n "$TITLE" ] && [ -n "$DESC" ] || usage
[ -f "$DESC" ] || { echo "Error: description file not found: $DESC" >&2; exit 1; }

git -C "$REPO" rev-parse --git-dir >/dev/null 2>&1 || { echo "Error: $REPO is not a git repository." >&2; exit 1; }
REPO="$(git -C "$REPO" rev-parse --show-toplevel)"

BRANCH="$(git -C "$REPO" branch --show-current)"
[ -n "$BRANCH" ] || { echo "Error: detached HEAD; check out a branch first." >&2; exit 1; }
[ -n "$TARGET" ] || TARGET="$(pr_resolve_base "$REPO")"
[ "$BRANCH" != "$TARGET" ] || { echo "Error: source and target are both '$BRANCH'." >&2; exit 1; }

DEFAULT="$(pr_default_branch "$REPO")"
if [ -n "$DEFAULT" ] && [ "$BRANCH" = "$DEFAULT" ]; then
  echo "Error: '$BRANCH' is this repo's default branch - a PR from it into '$TARGET'" >&2
  echo "would propose everything that ever landed on it. Check out the feature branch." >&2
  exit 1
fi

if ! git -C "$REPO" rev-parse --abbrev-ref --symbolic-full-name '@{u}' >/dev/null 2>&1; then
  echo "Error: '$BRANCH' has no upstream. Push first:  git -C $REPO push -u origin $BRANCH" >&2
  exit 1
fi
UP="$(git -C "$REPO" rev-parse --abbrev-ref --symbolic-full-name '@{u}')"
AHEAD="$(git -C "$REPO" rev-list --count '@{u}..HEAD')"; BEHIND="$(git -C "$REPO" rev-list --count 'HEAD..@{u}')"
[ "$BEHIND" -eq 0 ] || { echo "Error: '$BRANCH' is $BEHIND commit(s) behind '$UP'. git pull --rebase, then re-run." >&2; exit 1; }
[ "$AHEAD" -eq 0 ]  || { echo "Error: '$BRANCH' is $AHEAD commit(s) ahead of '$UP'. Push first, then re-run." >&2; exit 1; }

REMOTE="$(git -C "$REPO" remote get-url origin 2>/dev/null || true)"
[ -n "$REMOTE" ] || { echo "Error: no 'origin' remote." >&2; exit 1; }
if ! pr_parse_remote "$REMOTE"; then
  echo "Error: cannot tell the hosting provider from origin: $REMOTE" >&2
  echo "Supported: github.com, gitlab, dev.azure.com / visualstudio.com." >&2
  exit 1
fi

T="$(mktemp -d 2>/dev/null || mktemp -d -t agentteam)"; trap 'rm -rf "$T"' EXIT
if [ "${PR_NO_FETCH:-}" = 1 ]; then
  not_checked "origin was not fetched (PR_NO_FETCH=1), so the results use refs that may be stale"
elif ! pr_fetch "$REPO"; then
  not_checked "git fetch failed, so the results use refs that may be stale"
fi
check_base
check_open_prs

BODY="$DESC"
MARK="!"; [ "$PR_PROVIDER" = "github" ] && MARK="#"   # elsewhere #n is an issue
CLOSES=""; [ "$PR_PROVIDER" = "azure" ] || CLOSES="$ISSUES"
if [ -n "$CLOSES$AFTER" ]; then
  BODY="$T/body"
  cat "$DESC" > "$BODY"; printf '\n' >> "$BODY"
  for i in $(printf '%s' "$CLOSES" | tr ',' ' '); do printf 'Closes #%s\n' "${i#\#}" >> "$BODY"; done
  for i in $(printf '%s' "$AFTER" | tr ',' ' '); do printf 'Merge after %s%s.\n' "$MARK" "$i" >> "$BODY"; done
fi

CMD=()
case "$PR_PROVIDER" in
  github)
    [ "$DRY" = true ] || command -v gh >/dev/null 2>&1 || { echo "Error: gh (GitHub CLI) not on PATH." >&2; exit 1; }
    CMD=(gh pr create --base "$TARGET" --head "$BRANCH" --title "$TITLE" --body-file "$BODY")
    [ -n "$REVIEWERS" ] && CMD+=(--reviewer "$REVIEWERS")
    [ "$DRAFT" = true ] && CMD+=(--draft) ;;
  gitlab)
    [ "$DRY" = true ] || command -v glab >/dev/null 2>&1 || { echo "Error: glab (GitLab CLI) not on PATH." >&2; exit 1; }
    CMD=(glab mr create --target-branch "$TARGET" --source-branch "$BRANCH" --title "$TITLE" --description "$(cat "$BODY")" --yes)
    [ -n "$REVIEWERS" ] && CMD+=(--reviewer "$REVIEWERS")
    [ "$DRAFT" = true ] && CMD+=(--draft) ;;
  azure)
    [ "$DRY" = true ] || command -v az >/dev/null 2>&1 || { echo "Error: az (Azure CLI) not on PATH." >&2; exit 1; }
    CMD=(az repos pr create --organization "$PR_ORG" --project "$PR_PROJECT" --repository "$PR_REPO"
         --source-branch "$BRANCH" --target-branch "$TARGET" --title "$TITLE"
         --description "$(cat "$BODY")" --detect false --output json)
    if [ -n "$REVIEWERS" ]; then CMD+=(--reviewers); for r in $(printf '%s' "$REVIEWERS" | tr ',' ' '); do CMD+=("$r"); done; fi
    if [ -n "$ISSUES" ]; then CMD+=(--work-items); for i in $(printf '%s' "$ISSUES" | tr ',' ' '); do CMD+=("${i#\#}"); done; fi
    [ "$DRAFT" = true ] && CMD+=(--draft true) ;;
esac

echo "Provider: $PR_PROVIDER  ${PR_ORG:+($PR_ORG${PR_PROJECT:+ / $PR_PROJECT})}"
echo "Branch:   $BRANCH -> $TARGET  (in sync with $UP)"
[ -z "$AFTER" ] || echo "Order:    Merge after $MARK$(printf '%s' "$AFTER" | sed "s/,/, $MARK/g")"
if [ "$DRY" = true ]; then
  printf 'DRY RUN - would run:\n '
  for a in "${CMD[@]}"; do
    if [ "$a" = "$(cat "$BODY")" ]; then printf ' <contents of %s>' "$DESC"; else printf ' %q' "$a"; fi
  done
  printf '\n'; exit 0
fi

echo "Creating PR..."
OUT="$(cd "$REPO" && "${CMD[@]}")" || { printf '%s\n' "$OUT"; exit 1; }
if [ "$PR_PROVIDER" = "azure" ] && command -v node >/dev/null 2>&1; then
  ID="$(printf '%s' "$OUT" | node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>{try{console.log(JSON.parse(s).pullRequestId||"")}catch(e){}})')"
  [ -n "$ID" ] && { echo "PR !$ID created: $PR_ORG/$(printf '%s' "$PR_PROJECT" | sed 's/ /%20/g')/_git/$PR_REPO/pullrequest/$ID"; exit 0; }
fi
printf '%s\n' "$OUT"

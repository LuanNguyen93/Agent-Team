#!/usr/bin/env bash
# Shared helpers for pr-gather.sh, pr-create.sh, pr-conflicts.sh and
# worktree.sh. Source it; do not run it.

# pr_urldecode <s> - "My%20Project" -> "My Project". `%` escaped for bash 3.2.
pr_urldecode() { printf '%b' "${1//\%/\\x}"; }

# pr_timeout <seconds> <cmd...> - the command's exit code, or non-zero when it
# was stopped. macOS has no `timeout`, so a watchdog stands in.
pr_timeout() {
  local secs="$1" pid dog rc; shift
  if timeout 1 true >/dev/null 2>&1; then timeout "$secs" "$@"; return; fi
  "$@" &
  pid=$!
  # The watchdog takes its own sleep with it, and holds none of our pipes.
  ( sleep "$secs" & nap=$!; trap 'kill "$nap" 2>/dev/null; exit' TERM
    wait "$nap" && kill "$pid" 2>/dev/null ) </dev/null >/dev/null 2>&1 &
  dog=$!
  wait "$pid"; rc=$?
  kill "$dog" 2>/dev/null; wait "$dog" 2>/dev/null
  return "$rc"
}

# pr_gitlab_host - the GitLab host this user configured, bare name, or empty.
pr_gitlab_host() {
  local h="${GITLAB_HOST:-}"
  [ -n "$h" ] || ! command -v glab >/dev/null 2>&1 || h="$(pr_timeout 5 glab config get host 2>/dev/null </dev/null | tr -d '\r')"
  h="${h#*://}"; h="${h%%/*}"; printf '%s' "${h%%:*}"
}

# pr_parse_remote <url> -> PR_PROVIDER (github|gitlab|azure|unknown), and for
# azure PR_ORG (org URL) / PR_PROJECT / PR_REPO; for github/gitlab PR_ORG is the
# owner/group and PR_REPO the repo. Never guesses: an unparseable URL is
# "unknown", and the caller decides what that means.
pr_parse_remote() {
  local url="$1" rest host
  PR_PROVIDER="unknown"; PR_ORG=""; PR_PROJECT=""; PR_REPO=""
  url="${url%.git}"; url="${url%/}"
  case "$url" in
    *github.com[:/]*)
      PR_PROVIDER="github"; rest="${url#*github.com}"; rest="${rest#[:/]}"
      PR_ORG="${rest%%/*}"; PR_REPO="${rest#*/}" ;;
    *gitlab.com[:/]*|*gitlab.*[:/]*)
      PR_PROVIDER="gitlab"; rest="${url#*gitlab*}"; rest="${rest#[:/]}"; rest="${rest#*[:/]}"
      PR_ORG="${rest%/*}"; PR_REPO="${rest##*/}" ;;
    git@ssh.dev.azure.com:v3/*)
      PR_PROVIDER="azure"; rest="${url#git@ssh.dev.azure.com:v3/}"
      PR_ORG="https://dev.azure.com/${rest%%/*}"; rest="${rest#*/}"
      PR_PROJECT="${rest%%/*}"; PR_REPO="${rest#*/}" ;;
    *dev.azure.com/*)
      PR_PROVIDER="azure"; rest="${url#*dev.azure.com/}"
      PR_ORG="https://dev.azure.com/${rest%%/*}"; rest="${rest#*/}"
      case "$rest" in
        _git/*) PR_REPO="${rest#_git/}"; PR_PROJECT="$PR_REPO" ;;
        *) PR_PROJECT="${rest%%/_git/*}"; PR_REPO="${rest##*/_git/}" ;;
      esac ;;
    *.visualstudio.com/*)
      PR_PROVIDER="azure"; host="${url#*://}"; host="${host%%/*}"; host="${host#*@}"
      PR_ORG="https://${host}"; rest="${url#*"${host}"/}"
      case "$rest" in
        _git/*) PR_REPO="${rest#_git/}"; PR_PROJECT="$PR_REPO" ;;
        *) PR_PROJECT="${rest%%/_git/*}"; PR_REPO="${rest##*/_git/}" ;;
      esac ;;
  esac
  # A self-hosted GitLab rarely has "gitlab" in its name. Ask what the user
  # configured (GITLAB_HOST, or glab's default host) instead of guessing.
  if [ "$PR_PROVIDER" = "unknown" ]; then
    case "$url" in
      *://*) rest="${url#*://}"; host="${rest%%/*}"; rest="${rest#*/}" ;;
      *@*:*) host="${url%%:*}"; rest="${url#*:}" ;;
      *) host=""; rest="" ;;
    esac
    host="${host##*@}"; host="${host%%:*}"
    if [ -n "$host" ] && [ "$host" = "$(pr_gitlab_host)" ]; then
      PR_PROVIDER="gitlab"; PR_ORG="${rest%/*}"; PR_REPO="${rest##*/}"
    fi
  fi
  PR_PROJECT="$(pr_urldecode "$PR_PROJECT")"; PR_REPO="$(pr_urldecode "$PR_REPO")"
  [ "$PR_PROVIDER" != "unknown" ]
}

# pr_default_branch <repo> - the remote default from origin/HEAD, or empty.
pr_default_branch() {
  local head
  head="$(git -C "$1" symbolic-ref --short refs/remotes/origin/HEAD 2>/dev/null)" || { printf ''; return; }
  printf '%s' "${head#origin/}"
}

# pr_integration_branch <repo> - "integrationBranch" from .agent-team.json, or
# empty. A linked worktree without the file (it is often untracked) reads the
# main checkout's.
pr_integration_branch() {
  local f="$1/.agent-team.json" common
  if [ ! -f "$f" ]; then
    common="$(git -C "$1" rev-parse --git-common-dir 2>/dev/null)" || return 0
    f="$(cd "$1" && cd "$common/.." 2>/dev/null && pwd)/.agent-team.json"
  fi
  [ -f "$f" ] || return 0
  tr -d '\r\n' < "$f" | sed -n 's/.*"integrationBranch"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p'
}

# pr_kept_branches <repo> - the remote default and the configured integration
# branch, space delimited: what a caller asking about many names keeps.
pr_kept_branches() { printf ' %s %s ' "$(pr_default_branch "$1")" "$(pr_integration_branch "$1")"; }

# pr_is_long_lived <repo> <branch> [pr_kept_branches output] - a branch other
# work lands on: a common long-lived name in any case, the remote default, or the
# configured integration branch.
pr_is_long_lived() {
  local common=1 kept
  [ -n "$2" ] || return 1
  shopt -s nocasematch
  case "$2" in
    main|master|trunk|develop|development|dev|next|integration|uat|staging|stage) common=0 ;;
    test|testing|qa|sit|preprod|pre-prod|prod|production|live) common=0 ;;
    release|releases|release/*|releases/*|env/*|environment/*) common=0 ;;
  esac
  shopt -u nocasematch
  [ "$common" -ne 0 ] || return 0
  kept="${3:-$(pr_kept_branches "$1")}"
  case "$kept" in *" $2 "*) return 0 ;; *) return 1 ;; esac
}

# pr_resolve_base <repo> - the declared integration branch, else develop if
# origin has it, else the remote default, else main. A hardcoded default is the
# most common way a PR gets the wrong base.
pr_resolve_base() {
  local d
  d="$(pr_integration_branch "$1")"
  if [ -n "$d" ]; then printf '%s' "$d"; return; fi
  if git -C "$1" show-ref --verify --quiet refs/remotes/origin/develop; then printf 'develop'; return; fi
  d="$(pr_default_branch "$1")"
  printf '%s' "${d:-main}"
}

# supports_relative <add|repair> - read the help into a variable: `-h` exits 129,
# which pipefail would report instead of the match.
supports_relative() {
  local help; help="$(git worktree "$1" -h 2>&1)"
  case "$help" in *relative-paths*) return 0 ;; *) return 1 ;; esac
}

# Excluded in the repository's own info/exclude, not the project's .gitignore.
# Reads MAIN (main checkout) and COMMON (git common dir) from the caller.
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

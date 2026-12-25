#!/usr/bin/env bash
# Tests for pr-conflicts.sh and the conflict facts pr-gather.sh reports.
#
# Nothing here reaches a network or a real provider CLI: origin is a bare repo
# on disk under a folder named github.com, so the provider reads as GitHub while
# every fetch stays local, and fake gh/glab/az come first on PATH.
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GATHER="$SCRIPT_DIR/../pr-gather.sh"; LIB="$SCRIPT_DIR/../pr-conflicts.sh"
PASS=0; FAIL=0
ok()   { PASS=$((PASS+1)); printf '  ok   %s\n' "$1"; }
nope() { FAIL=$((FAIL+1)); printf '  FAIL %s\n     %s\n' "$1" "$2"; }
is()   { [ "$2" = "$3" ] && ok "$1" || nope "$1" "expected '$3', got '$2'"; }
command -v node >/dev/null 2>&1 || { echo "node not available - skipping"; exit 0; }

TMP="$(mktemp -d 2>/dev/null || mktemp -d -t agentteam)"; trap 'rm -rf "$TMP"' EXIT
unset PR_NO_FETCH
export FX="$TMP/fx" BIN="$TMP/bin"; mkdir -p "$FX" "$BIN"
for cli in gh glab az; do
  cat > "$BIN/$cli" <<'EOS'
#!/usr/bin/env bash
cli="${0##*/}"
printf '%s\n' "$*" >> "$FX/$cli-calls"
[ -f "$FX/$cli-fail" ] && { cat "$FX/$cli-fail" >&2; exit 1; }
case "$*" in
  *"--state merged"*|*"--merged"*|*"--status completed"*) f="$FX/$cli-merged.json" ;;
  *) f="$FX/$cli-open.json" ;;
esac
if [ -f "$f" ]; then cat "$f"; else echo '[]'; fi
EOS
  chmod +x "$BIN/$cli"
done
export PATH="$BIN:$PATH"
if [ ! -f "$LIB" ]; then nope "pr-conflicts.sh exists" "$LIB is missing"; else
  # shellcheck source=../pr-conflicts.sh
  . "$LIB"
fi

field() { node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>{let j;try{j=JSON.parse(s)}catch(e){console.log("NOT-JSON");return}const v=process.argv[1].split(".").reduce((a,k)=>a==null?a:a[k],j);console.log(v===undefined?"MISSING":typeof v==="object"?JSON.stringify(v):v)})' "$1"; }

# mkrepo <name> - REMOTE (bare) and REPO (clone-like) with one commit on main.
mkrepo() {
  REMOTE="$TMP/$1/github.com/o/r.git"; REPO="$TMP/$1/repo"
  mkdir -p "$TMP/$1/github.com/o"
  git init -q --bare "$REMOTE"
  git init -q "$REPO"; git -C "$REPO" config user.email t@t; git -C "$REPO" config user.name t
  git -C "$REPO" config core.autocrlf false
  git -C "$REPO" checkout -q -b main
  printf 'one\ntwo\nthree\n' > "$REPO/a.txt"; echo keep > "$REPO/keep.txt"
  git -C "$REPO" add .; git -C "$REPO" commit -qm "chore: init"
  git -C "$REPO" remote add origin "$REMOTE"; git -C "$REPO" push -q -u origin main
  git -C "$REPO" remote set-head origin main
  rm -f "$FX"/*
}
# commit <file> <content> - on the current branch of $REPO.
commit() { printf '%s\n' "$2" > "$REPO/$1"; git -C "$REPO" add -- "$1"; git -C "$REPO" commit -qm "edit $1"; }
# branch <name> <from> <file> <content> - a pushed branch with one commit.
branch() {
  git -C "$REPO" checkout -q -b "$1" "$2"; commit "$3" "$4"
  git -C "$REPO" push -q -u origin "$1" 2>/dev/null
}
sha() { git -C "$REPO" rev-parse "$1"; }
# gh_pr <number> <head> <base> [oid] [cross]
gh_pr() {
  local oid="${4:-}"; [ -n "$oid" ] || oid="$(sha "origin/$2")"
  printf '{"number":%s,"headRefName":"%s","baseRefName":"%s","headRefOid":"%s","mergeCommit":null,"isCrossRepository":%s}' \
    "$1" "$2" "$3" "$oid" "${5:-false}"
}
open_prs() { local IFS=,; printf '[%s]' "$*" > "$FX/gh-open.json"; }
gather() { OUT="$(bash "$GATHER" --repo "$REPO" "$@" 2>"$TMP/err")"; RC=$?; }
get() { printf '%s' "$OUT" | field "$1"; }

echo "pr_trial_merge"
mkrepo trial
branch side main b.txt side
branch clash main a.txt clash
git -C "$REPO" checkout -q -b mine main; commit a.txt mine
OUT="$(pr_trial_merge "$REPO" HEAD side)"; is "clean merge is rc 0" "$?" 0
is "clean merge prints nothing" "$OUT" ""
HEAD_BEFORE="$(sha HEAD)"; echo dirty >> "$REPO/keep.txt"
OUT="$(pr_trial_merge "$REPO" HEAD clash)"; is "conflict is rc 1" "$?" 1
is "conflict names the file" "$OUT" "a.txt"
is "HEAD untouched" "$(sha HEAD)" "$HEAD_BEFORE"
is "working tree and index untouched" "$(git -C "$REPO" status --porcelain)" " M keep.txt"
[ ! -e "$REPO/.git/MERGE_HEAD" ] && ok "no merge left in progress" || nope "no merge left in progress" "MERGE_HEAD exists"
git -C "$REPO" checkout -q -- keep.txt
OUT="$(pr_trial_merge "$REPO" HEAD no-such-ref)"; is "a bad ref is rc 2, not a conflict" "$?" 2
is "a bad ref prints no file" "$OUT" ""
OUT="$(pr_trial_merge "$REPO" no-such-ref side)"; is "a bad 'ours' ref is rc 2" "$?" 2
OUT="$(pr_trial_merge "$REPO" HEAD side no-such-cut)"; is "a bad cut ref is rc 2" "$?" 2
OUT="$(supports_merge_tree() { return 1; }; pr_trial_merge "$REPO" HEAD side)"; is "git without merge-tree --write-tree is rc 2" "$?" 2

# A squash-merged parent: main carries the parent's content in a new commit.
mkrepo squash
branch parent main a.txt parent-change
branch child parent a.txt child-change
git -C "$REPO" checkout -q main
git -C "$REPO" merge -q --squash parent >/dev/null 2>&1; git -C "$REPO" commit -qm "parent (#1)"
OUT="$(pr_trial_merge "$REPO" child main)"; is "after a squash merge the plain trial conflicts" "$?" 1
is "the conflict is in the parent's file" "$OUT" "a.txt"
git -C "$REPO" config --unset user.email; git -C "$REPO" config --unset user.name
git -C "$REPO" config user.useConfigOnly true
OUT="$(HOME="$TMP/nohome" GIT_CONFIG_NOSYSTEM=1 XDG_CONFIG_HOME="$TMP/nohome" pr_trial_merge "$REPO" child main parent)"
is "with the parent as cut it is clean, even without a git identity" "$?" 0

# Names git would quote in line output must come back as they are.
mkrepo quoted
ODD='sp ace "q".txt'
odd_commit() { # <content> <parent> - a commit holding only $ODD, built without a working tree
  local blob tree
  blob="$(printf '%s\n' "$1" | git -C "$REPO" hash-object -w --stdin)"
  tree="$(printf '100644 blob %s\t%s\0' "$blob" "$ODD" | git -C "$REPO" mktree -z)"
  git -C "$REPO" commit-tree "$tree" ${2:+-p "$2"} -m odd
}
ROOT="$(odd_commit base)"; L="$(odd_commit left "$ROOT")"; R="$(odd_commit right "$ROOT")"
OUT="$(pr_trial_merge "$REPO" "$L" "$R")"; is "a conflict with spaces and quotes is rc 1" "$?" 1
is "the file name is not quoted or split" "$OUT" "$ODD"

echo "pr_timeout and pr_fetch"
pr_timeout 5 bash -c 'exit 7'; is "pr_timeout passes the exit code through" "$?" 7
START=$SECONDS; pr_timeout 1 sleep 20; RC=$?
[ $RC -ne 0 ] && [ $((SECONDS-START)) -lt 10 ] && ok "pr_timeout stops a slow command" || nope "pr_timeout stops a slow command" "rc=$RC after $((SECONDS-START))s"
( timeout() { return 127; }; pr_timeout 5 bash -c 'exit 7' ); is "watchdog passes the exit code through" "$?" 7
START=$SECONDS; ( timeout() { return 127; }; pr_timeout 1 sleep 20 ); RC=$?
[ $RC -ne 0 ] && [ $((SECONDS-START)) -lt 10 ] && ok "watchdog stops a slow command" || nope "watchdog stops a slow command" "rc=$RC after $((SECONDS-START))s"
mkrepo fetch
git clone -q -b main "$REMOTE" "$TMP/fetch/other" 2>/dev/null
git -C "$TMP/fetch/other" -c user.email=o@o -c user.name=o commit -q --allow-empty -m moved
git -C "$TMP/fetch/other" push -q origin HEAD:main
BEFORE="$(sha origin/main)"
( PR_NO_FETCH=1; pr_fetch "$REPO" ); is "PR_NO_FETCH=1 fetches nothing" "$(sha origin/main)" "$BEFORE"
pr_fetch "$REPO"; is "pr_fetch succeeds" "$?" 0
[ "$(sha origin/main)" != "$BEFORE" ] && ok "pr_fetch updates origin refs" || nope "pr_fetch updates origin refs" "unchanged"
git -C "$REPO" remote set-url origin "$TMP/fetch/gone.git"
pr_fetch "$REPO" 2>/dev/null; [ $? -ne 0 ] && ok "pr_fetch reports a failed fetch" || nope "pr_fetch reports a failed fetch" "rc=0"

echo "pr_list_prs"
mkrepo list
T="$(printf '\t')"
printf '%s' '[{"number":3,"headRefName":"f","baseRefName":"main","headRefOid":"abc","mergeCommit":{"oid":"def"},"isCrossRepository":true},{"number":4,"headRefName":"g","baseRefName":"f","headRefOid":"","mergeCommit":null,"isCrossRepository":false}]' > "$FX/gh-open.json"
pr_list_prs "$REPO" open "$TMP/l"; is "github: rc 0" "$?" 0
is "github: one TSV line per PR, '-' for empty" "$(cat "$TMP/l")" "3${T}f${T}main${T}abc${T}def${T}1
4${T}g${T}f${T}-${T}-${T}0"
grep -q -- '--state open' "$FX/gh-calls" && grep -q -- '--limit 50' "$FX/gh-calls" && ok "github: open list is limited to 50" || nope "github: open list" "$(cat "$FX/gh-calls")"
printf '%s' '[{"number":1,"headRefName":"old","baseRefName":"main","headRefOid":"aaa","mergeCommit":{"oid":"bbb"},"isCrossRepository":false}]' > "$FX/gh-merged.json"
pr_list_prs "$REPO" merged "$TMP/l"; is "github: merged list" "$(cat "$TMP/l")" "1${T}old${T}main${T}aaa${T}bbb${T}0"
grep -q -- '--state merged' "$FX/gh-calls" && grep -q -- '--limit 30' "$FX/gh-calls" && ok "github: merged list is limited to 30" || nope "github: merged list" "$(cat "$FX/gh-calls")"
printf 'HTTP 401: Bad credentials\nsecond line\n' > "$FX/gh-fail"
pr_list_prs "$REPO" open "$TMP/l"; is "a failing CLI is rc 4" "$?" 4
is "the first stderr line is kept" "$PR_LIST_ERROR" "HTTP 401: Bad credentials"
rm "$FX/gh-fail"; echo 'not json' > "$FX/gh-open.json"
pr_list_prs "$REPO" open "$TMP/l"; is "unreadable output is rc 4, not an empty list" "$?" 4
git -C "$REPO" remote set-url origin git@gitlab.com:g/r.git
printf '%s' '[{"iid":5,"source_branch":"f","target_branch":"main","sha":"abc","merge_commit_sha":null,"squash_commit_sha":"sq","source_project_id":1,"target_project_id":2}]' > "$FX/glab-merged.json"
pr_list_prs "$REPO" merged "$TMP/l"; is "gitlab fixture: normalised, squash sha stands in" "$(cat "$TMP/l")" "5${T}f${T}main${T}abc${T}sq${T}1"
git -C "$REPO" remote set-url origin https://dev.azure.com/o/p/_git/r
printf '%s' '[{"pullRequestId":6,"sourceRefName":"refs/heads/f","targetRefName":"refs/heads/main","lastMergeSourceCommit":{"commitId":"abc"},"lastMergeCommit":{"commitId":"m"},"forkSource":null}]' > "$FX/az-open.json"
pr_list_prs "$REPO" open "$TMP/l"; is "azure fixture: normalised" "$(cat "$TMP/l")" "6${T}f${T}main${T}abc${T}m${T}0"
git -C "$REPO" remote set-url origin "$TMP/list/plain.git"
pr_list_prs "$REPO" open "$TMP/l"; is "an unknown provider is rc 5" "$?" 5

echo "pr-gather.sh: base"
mkrepo base
branch feat/x main b.txt mine
gather; is "exit 0" "$RC" 0
is "fetched the base" "$(get baseFetched)" true
is "not behind" "$(get behindBase)" 0
is "no conflict with base" "$(get conflictsWithBase)" false
is "conflictFiles is [] when checked and clean" "$(get conflictFiles)" "[]"
is "list status ok" "$(get prListStatus)" ok
is "no list error" "$(get prListError)" null
is "not stacked" "$(get stackedOn)" null
is "no overlaps is []" "$(get openPrOverlaps)" "[]"
is "nothing unchecked is []" "$(get openPrUnchecked)" "[]"
is "existing fields keep their meaning" "$(get baseBranch) $(get aheadCount) $(get prReady)" "main 1 true"
git clone -q -b main "$REMOTE" "$TMP/base/other" 2>/dev/null
git -C "$TMP/base/other" config user.email o@o; git -C "$TMP/base/other" config user.name o
for n in 1 2; do echo "$n" > "$TMP/base/other/b.txt"; git -C "$TMP/base/other" add .; git -C "$TMP/base/other" commit -qm "base $n"; done
git -C "$TMP/base/other" push -q origin HEAD:main
gather --no-fetch
is "--no-fetch: baseFetched false" "$(get baseFetched)" false
is "--no-fetch: behindBase from the refs on disk" "$(get behindBase)" 0
gather
is "behindBase counts the base commits" "$(get behindBase)" 2
is "conflictsWithBase true" "$(get conflictsWithBase)" true
is "conflictFiles names the file" "$(get conflictFiles)" '["b.txt"]'
gather --base-branch nope
is "missing base: behindBase null" "$(get behindBase)" null
is "missing base: conflictsWithBase null" "$(get conflictsWithBase)" null
is "missing base: conflictFiles null" "$(get conflictFiles)" null
is "missing base: overlaps null, not []" "$(get openPrOverlaps)" null

echo "pr-gather.sh: open PRs"
mkrepo prs
git -C "$REPO" checkout -q main; printf '1\n2\n3\n4\n5\n6\n7\n8\n9\n' > "$REPO/long.txt"
git -C "$REPO" add .; git -C "$REPO" commit -qm long; git -C "$REPO" push -q
branch parent main p.txt parent
branch other-clash main a.txt theirs
branch other-clean main long.txt "$(printf 'one\n2\n3\n4\n5\n6\n7\n8\n9')"
branch unrelated main u.txt u
branch feat/mine parent a.txt mine
commit long.txt "$(printf '1\n2\n3\n4\n5\n6\n7\n8\nnine')"; git -C "$REPO" push -q
open_prs "$(gh_pr 1 parent main)" "$(gh_pr 2 feat/mine parent)" "$(gh_pr 3 other-clash main)" \
  "$(gh_pr 4 other-clean main)" "$(gh_pr 5 unrelated main)" \
  "$(gh_pr 6 other-clash main deadbeefdeadbeefdeadbeefdeadbeefdeadbeef)" \
  "$(gh_pr 7 forked main 0000000000000000000000000000000000000001 true)" \
  "$(gh_pr 8 gone nowhere "$(sha origin/unrelated)")" \
  "$(gh_pr 9 main release "$(sha origin/main)")"
gather
is "stackedOn is the open PR whose head is an ancestor" "$(get stackedOn)" '{"number":1,"branch":"parent"}'
is "overlaps leave out own branch, stack and unrelated PRs" \
  "$(printf '%s' "$OUT" | node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>console.log((JSON.parse(s).openPrOverlaps||[]).map(o=>o.number).join(",")))')" "3,4"
is "a clashing PR" "$(get openPrOverlaps.0)" '{"number":3,"branch":"other-clash","base":"main","files":["a.txt"],"conflicts":true}'
is "an overlapping PR that merges clean" "$(get openPrOverlaps.1)" '{"number":4,"branch":"other-clean","base":"main","files":["long.txt"],"conflicts":false}'
is "PRs that could not be compared are listed" "$(get openPrUnchecked)" "[6,7,8]"

# Two ancestors: the nearest one is the parent.
branch level2 parent p2.txt two
branch feat/top level2 p.txt top
open_prs "$(gh_pr 1 parent main)" "$(gh_pr 2 level2 parent)"
gather
is "the nearest ancestor PR is the parent" "$(get stackedOn)" '{"number":2,"branch":"level2"}'
is "no stack ancestor is an overlap" "$(get openPrOverlaps)" "[]"

# At most 20 files per PR, and names with spaces survive.
git -C "$REPO" checkout -q -b many main
for n in $(seq 1 25); do echo many > "$REPO/f $n.txt"; done
git -C "$REPO" add .; git -C "$REPO" commit -qm many; git -C "$REPO" push -q -u origin many
git -C "$REPO" checkout -q -b feat/many main
for n in $(seq 1 25); do echo mine > "$REPO/f $n.txt"; done
git -C "$REPO" add .; git -C "$REPO" commit -qm mine
open_prs "$(gh_pr 11 many main)"
gather
is "files are capped at 20" "$(printf '%s' "$OUT" | node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>console.log(JSON.parse(s).openPrOverlaps[0].files.length))')" 20
is "a file name with a space is one entry" "$(get openPrOverlaps.0.files.0)" "f 1.txt"
is "conflicting files with spaces" "$(get openPrOverlaps.0.conflicts)" true

# A list as long as the limit may be incomplete, and says so.
LIST=""; for n in $(seq 1 50); do LIST="$LIST${LIST:+,}$(gh_pr "$n" unrelated main)"; done
open_prs "$LIST"
gather
is "a full list is still ok" "$(get prListStatus)" ok
printf '%s' "$(get prListError)" | grep -q '50' && ok "a list at the limit says it may be incomplete" || nope "capped list" "$(get prListError)"

echo "pr-gather.sh: not checked is never clean"
mkrepo nocli
branch feat/x main b.txt mine
printf 'gh: not logged in\n' > "$FX/gh-fail"
gather
is "failing CLI: exit 0" "$RC" 0
is "failing CLI: status failed" "$(get prListStatus)" failed
is "failing CLI: the error is reported" "$(get prListError)" "gh: not logged in"
is "failing CLI: overlaps null" "$(get openPrOverlaps)" null
is "failing CLI: stackedOn null" "$(get stackedOn)" null
is "failing CLI: unchecked null" "$(get openPrUnchecked)" null
is "failing CLI: the base is still checked" "$(get conflictsWithBase)" false
# A PATH holding only the tools the script needs, so no gh anywhere on it.
TOOLS="$TMP/tools"; mkdir -p "$TOOLS"
for tool in bash git node sed grep head cat tr mktemp rm cp dirname timeout sleep env; do
  real="$(command -v "$tool")" || continue
  printf '#!%s\nexec "%s" "$@"\n' "$BASH" "$real" > "$TOOLS/$tool"; chmod +x "$TOOLS/$tool"
done
OUT="$(PATH="$TOOLS" "$BASH" "$GATHER" --repo "$REPO" 2>"$TMP/err")"; RC=$?
is "no CLI: exit 0" "$RC" 0
is "no CLI: status cli-missing" "$(get prListStatus)" cli-missing
is "no CLI: overlaps null, not []" "$(get openPrOverlaps)" null
( PATH="$TOOLS"; pr_list_prs "$REPO" open "$TMP/l" ); is "no CLI: pr_list_prs rc 3" "$?" 3
git -C "$REPO" remote set-url origin "$TMP/nocli/plain.git"
gather
is "unknown provider: status" "$(get prListStatus)" unsupported-provider
is "a fetch that fails: baseFetched false" "$(get baseFetched)" false
git -C "$REPO" remote remove origin
gather
is "no origin: status" "$(get prListStatus)" no-origin
is "no origin: overlaps null" "$(get openPrOverlaps)" null

echo; echo "passed: $PASS  failed: $FAIL"; [ "$FAIL" -eq 0 ]

#!/usr/bin/env bash
# Tests for pr-gather.sh and pr-create.sh (the pr-create skill's scripts).
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GATHER="$SCRIPT_DIR/../pr-gather.sh"; CREATE="$SCRIPT_DIR/../pr-create.sh"
PASS=0; FAIL=0
ok()   { PASS=$((PASS+1)); printf '  ok   %s\n' "$1"; }
nope() { FAIL=$((FAIL+1)); printf '  FAIL %s\n     %s\n' "$1" "$2"; }
command -v node >/dev/null 2>&1 || { echo "node not available - skipping"; exit 0; }

TMP="$(mktemp -d 2>/dev/null || mktemp -d -t agentteam)"; trap 'rm -rf "$TMP"' EXIT
REMOTE="$TMP/remote.git"; REPO="$TMP/repo"
git init -q --bare "$REMOTE"
git init -q "$REPO"; git -C "$REPO" config user.email t@t; git -C "$REPO" config user.name t
git -C "$REPO" checkout -q -b main
echo a > "$REPO/a.txt"; git -C "$REPO" add .; git -C "$REPO" commit -qm "chore: init"
git -C "$REPO" remote add origin "$REMOTE"; git -C "$REPO" push -q -u origin main
git -C "$REPO" remote set-head origin main
git -C "$REPO" checkout -q -b feat/42-thing
printf 'b\n' > "$REPO/b.txt"; git -C "$REPO" add .; git -C "$REPO" commit -qm "feat(core): add b (#42)"
# Nothing here reaches a network or a real provider CLI: fetching is off, and
# fake gh/glab/az come first on PATH. The fake gh lists $FX/gh-open.json (or
# fails with a non-empty $FX/gh-fail) and records argv and body only for
# `pr create`.
export FX="$TMP/fx" BIN="$TMP/bin"; mkdir -p "$FX" "$BIN"
cat > "$BIN/gh" <<EOS
#!/usr/bin/env bash
if [ "\${1-} \${2-}" = "pr list" ]; then
  [ -s "$FX/gh-fail" ] && { cat "$FX/gh-fail" >&2; exit 1; }
  case "\$*" in *"--state merged"*) f="$FX/gh-merged.json" ;; *) f="$FX/gh-open.json" ;; esac
  if [ -f "\$f" ]; then cat "\$f"; else echo '[]'; fi; exit 0
fi
[ "\${1-} \${2-}" = "pr create" ] || exit 1
printf '%s\n' "\$@" > "$TMP/gh-args"
while [ \$# -gt 0 ]; do [ "\$1" != --body-file ] || cp "\$2" "$TMP/gh-body"; shift; done
echo "https://github.com/o/r/pull/7"
EOS
for cli in glab az; do
  printf '#!/usr/bin/env bash\ncase "$*" in *" list"*) echo "[]" ;; *) exit 1 ;; esac\n' > "$BIN/$cli"
done
chmod +x "$BIN/gh" "$BIN/glab" "$BIN/az"
export PATH="$BIN:$PATH" PR_NO_FETCH=1
field() { node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>{const j=JSON.parse(s);const v=process.argv[1].split(".").reduce((a,k)=>a==null?a:a[k],j);console.log(typeof v==="object"?JSON.stringify(v):v)})' "$1"; }

echo "pr-gather.sh"
OUT="$(bash "$GATHER" --repo "$REPO" 2>/dev/null)"; RC=$?
t="emits JSON, exit 0"; [ $RC -eq 0 ] && printf '%s' "$OUT" | node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>JSON.parse(s))' 2>/dev/null && ok "$t" || nope "$t" "rc=$RC out='$OUT'"
t="base resolves to origin/HEAD (main) when no develop"; [ "$(printf '%s' "$OUT" | field baseBranch)" = "main" ] && ok "$t" || nope "$t" "$(printf '%s' "$OUT" | field baseBranch)"
t="aheadCount=1, commit subject present"; [ "$(printf '%s' "$OUT" | field aheadCount)" = "1" ] && printf '%s' "$OUT" | grep -q 'add b' && ok "$t" || nope "$t" "$OUT"
t="issueIds picked from branch name"; [ "$(printf '%s' "$OUT" | field issueIds)" = '["42"]' ] && ok "$t" || nope "$t" "$(printf '%s' "$OUT" | field issueIds)"
t="hasUpstream=false before push, onDefaultBranch=false"; [ "$(printf '%s' "$OUT" | field hasUpstream)" = "false" ] && [ "$(printf '%s' "$OUT" | field onDefaultBranch)" = "false" ] && ok "$t" || nope "$t" "$OUT"
t="numstat lists b.txt with 1 addition"; printf '%s' "$OUT" | grep -q '"file": *"b.txt"' && ok "$t" || nope "$t" "$OUT"
t="template falls back to the plugin pr-description template"; printf '%s' "$OUT" | field template | grep -q '## What' && ok "$t" || nope "$t" "$(printf '%s' "$OUT" | field templatePath)"
mkdir -p "$REPO/.github"; echo "## Custom" > "$REPO/.github/PULL_REQUEST_TEMPLATE.md"
t="repo .github template wins"; bash "$GATHER" --repo "$REPO" 2>/dev/null | field template | grep -q '## Custom' && ok "$t" || nope "$t" ""
rm -rf "$REPO/.github"
git -C "$REPO" checkout -q -b develop main; git -C "$REPO" push -q -u origin develop; git -C "$REPO" checkout -q feat/42-thing
t="develop wins over origin/HEAD when present"; [ "$(bash "$GATHER" --repo "$REPO" 2>/dev/null | field baseBranch)" = "develop" ] && ok "$t" || nope "$t" ""
git -C "$REPO" push -q origin main:uat; printf '{\n  "integrationBranch": "uat",\n  "shared": [\n    { "path": "src/common/", "holds": "shared helpers" }\n  ]\n}\n' > "$REPO/.agent-team.json"
t="integrationBranch in .agent-team.json wins over develop"; [ "$(bash "$GATHER" --repo "$REPO" 2>/dev/null | field baseBranch)" = "uat" ] && ok "$t" || nope "$t" "$(bash "$GATHER" --repo "$REPO" 2>&1 | field baseBranch)"
rm "$REPO/.agent-team.json"
t="--base-branch overrides"; [ "$(bash "$GATHER" --repo "$REPO" --base-branch main 2>/dev/null | field baseBranch)" = "main" ] && ok "$t" || nope "$t" ""
t="diff capped + diffTruncated flag"; OUT2="$(bash "$GATHER" --repo "$REPO" --max-diff-bytes 10 2>/dev/null)"; [ "$(printf '%s' "$OUT2" | field diffTruncated)" = "true" ] && ok "$t" || nope "$t" "$OUT2"
t="provider detected from origin (github)"; git -C "$REPO" remote set-url origin git@github.com:o/r.git; [ "$(bash "$GATHER" --repo "$REPO" --base-branch main 2>/dev/null | field provider)" = "github" ] && ok "$t" || nope "$t" ""
git -C "$REPO" remote set-url origin "$REMOTE"

echo "pr-create.sh"
DESC="$TMP/d.md"; echo "body" > "$DESC"
t="refuses when no upstream"; ERR="$(bash "$CREATE" --repo "$REPO" --title t --description-file "$DESC" 2>&1)"; RC=$?; [ $RC -ne 0 ] && printf '%s' "$ERR" | grep -qi 'upstream' && ok "$t" || nope "$t" "rc=$RC $ERR"
git -C "$REPO" push -q -u origin feat/42-thing
echo c > "$REPO/c.txt"; git -C "$REPO" add .; git -C "$REPO" commit -qm "feat: c"
t="refuses when ahead of upstream"; ERR="$(bash "$CREATE" --repo "$REPO" --title t --description-file "$DESC" 2>&1)"; RC=$?; [ $RC -ne 0 ] && printf '%s' "$ERR" | grep -qi 'ahead' && ok "$t" || nope "$t" "rc=$RC $ERR"
git -C "$REPO" push -q
t="refuses from the default branch"; git -C "$REPO" checkout -q main; ERR="$(bash "$CREATE" --repo "$REPO" --title t --description-file "$DESC" --target-branch develop 2>&1)"; RC=$?; [ $RC -ne 0 ] && printf '%s' "$ERR" | grep -qi 'default branch' && ok "$t" || nope "$t" "rc=$RC $ERR"; git -C "$REPO" checkout -q feat/42-thing
t="unknown provider -> clear error"; ERR="$(bash "$CREATE" --repo "$REPO" --title t --description-file "$DESC" 2>&1)"; RC=$?; [ $RC -ne 0 ] && printf '%s' "$ERR" | grep -qi 'provider' && ok "$t" || nope "$t" "rc=$RC $ERR"
git -C "$REPO" remote set-url origin git@github.com:o/r.git
git -C "$REPO" config branch.feat/42-thing.remote origin
t="github dry-run prints gh pr create with base/head/title"; OUT="$(bash "$CREATE" --repo "$REPO" --title "feat(core): add b (#42)" --description-file "$DESC" --dry-run 2>&1)"; RC=$?; [ $RC -eq 0 ] && printf '%s' "$OUT" | grep -q 'gh pr create' && printf '%s' "$OUT" | grep -q -- '--base develop' && printf '%s' "$OUT" | grep -q -- '--head feat/42-thing' && ok "$t" || nope "$t" "rc=$RC $OUT"
t="github real run calls gh with --body-file and --draft, prints URL"; OUT="$(bash "$CREATE" --repo "$REPO" --title t --description-file "$DESC" --draft 2>&1)"; RC=$?; [ $RC -eq 0 ] && grep -q -- '--body-file' "$TMP/gh-args" && grep -q -- '--draft' "$TMP/gh-args" && printf '%s' "$OUT" | grep -q 'pull/7' && ok "$t" || nope "$t" "rc=$RC $OUT $(cat "$TMP/gh-args")"
t="azure dry-run passes explicit --organization/--project/--repository"; git -C "$REPO" remote set-url origin https://dev.azure.com/MyOrg/My%20Project/_git/my-repo; OUT="$(bash "$CREATE" --repo "$REPO" --title t --description-file "$DESC" --dry-run 2>&1)"; printf '%s' "$OUT" | grep -q 'az repos pr create' && printf '%s' "$OUT" | grep -q 'dev.azure.com/MyOrg' && printf '%s' "$OUT" | grep -q 'My Project' && printf '%s' "$OUT" | grep -q -- '--detect false' && ok "$t" || nope "$t" "$OUT"
t="gitlab dry-run uses glab mr create"; git -C "$REPO" remote set-url origin git@gitlab.com:g/r.git; OUT="$(bash "$CREATE" --repo "$REPO" --title t --description-file "$DESC" --dry-run 2>&1)"; printf '%s' "$OUT" | grep -q 'glab mr create' && ok "$t" || nope "$t" "$OUT"
t="gitlab names a merge request !n, since #n is an issue there"; OUT="$(bash "$CREATE" --repo "$REPO" --title t --description-file "$DESC" --after 3 --dry-run 2>&1)"; printf '%s' "$OUT" | grep -q 'Merge after !3' && ! printf '%s' "$OUT" | grep -q 'Merge after #3' && ok "$t" || nope "$t" "$OUT"
for u in https://git.example.com/grp/sub/app.git https://me@git.example.com:8443/grp/sub/app.git git@git.example.com:grp/sub/app.git ssh://git@git.example.com:2222/grp/sub/app.git; do
  t="self-hosted GitLab named by GITLAB_HOST: $u"; OUT="$(. "$(dirname "$CREATE")/pr-lib.sh"; GITLAB_HOST=https://git.example.com pr_parse_remote "$u"; echo "$PR_PROVIDER|$PR_ORG|$PR_REPO")"; [ "$OUT" = "gitlab|grp/sub|app" ] && ok "$t" || nope "$t" "$OUT"
done
t="an unconfigured host stays unknown"; OUT="$(. "$(dirname "$CREATE")/pr-lib.sh"; GITLAB_HOST=git.example.com pr_parse_remote https://git.other.org/g/r.git; echo "$PR_PROVIDER")"; [ "$OUT" = "unknown" ] && ok "$t" || nope "$t" "$OUT"
cat > "$TMP/glab-list" < "$BIN/glab"
printf '#!/usr/bin/env bash\n[ "$*" = "config get host" ] && echo git.example.com\n' > "$BIN/glab"
t="glab's configured host is used when GITLAB_HOST is unset"; OUT="$(. "$(dirname "$CREATE")/pr-lib.sh"; unset GITLAB_HOST; pr_parse_remote git@git.example.com:g/r.git; echo "$PR_PROVIDER")"; [ "$OUT" = "gitlab" ] && ok "$t" || nope "$t" "$OUT"
printf '#!/usr/bin/env bash\nexec sleep 30\n' > "$BIN/glab"
for how in timeout watchdog; do
  t="a hanging glab is given up on ($how)"; SECONDS=0
  OUT="$(. "$(dirname "$CREATE")/pr-lib.sh"; unset GITLAB_HOST; [ "$how" = timeout ] || timeout() { return 127; }; pr_parse_remote git@git.example.com:g/r.git; echo "$PR_PROVIDER")"
  [ "$OUT" = unknown ] && [ "$SECONDS" -lt 20 ] && ok "$t" || nope "$t" "$OUT after ${SECONDS}s"
done
cat > "$BIN/glab" < "$TMP/glab-list"

# --- conflicts ---------------------------------------------------------------
# Each case gets its own origin: a bare repo on disk under a folder named
# github.com, so the provider reads as GitHub while git stays local.

# mkrepo <name> - REMOTE and REPO with one commit on main.
mkrepo() {
  REMOTE="$TMP/$1/github.com/o/r.git"; REPO="$TMP/$1/repo"
  mkdir -p "$TMP/$1/github.com/o"
  git init -q --bare "$REMOTE"
  git init -q "$REPO"; git -C "$REPO" config user.email t@t; git -C "$REPO" config user.name t
  git -C "$REPO" config core.autocrlf false
  git -C "$REPO" checkout -q -b main
  printf 'one\ntwo\nthree\n' > "$REPO/a.txt"; echo keep > "$REPO/keep.txt"
  printf '1\n2\n3\n4\n5\n6\n7\n8\n9\n' > "$REPO/long.txt"
  git -C "$REPO" add .; git -C "$REPO" commit -qm "chore: init"
  git -C "$REPO" remote add origin "$REMOTE"; git -C "$REPO" push -q -u origin main
  git -C "$REPO" remote set-head origin main
  open_prs; : > "$FX/gh-fail"
}
# commit <file> <content> - on the current branch of $REPO, and push it.
commit() {
  printf '%s\n' "$2" > "$REPO/$1"; git -C "$REPO" add -- "$1"; git -C "$REPO" commit -qm "edit $1"
  git -C "$REPO" push -q -u origin HEAD 2>/dev/null
}
# branch <name> <from> <file> <content> - a pushed branch with one commit.
branch() { git -C "$REPO" checkout -q -b "$1" "$2"; commit "$3" "$4"; }
# gh_pr <number> <head> <base> [oid]
gh_pr() {
  local oid="${4:-}"; [ -n "$oid" ] || oid="$(git -C "$REPO" rev-parse "origin/$2")"
  printf '{"number":%s,"headRefName":"%s","baseRefName":"%s","headRefOid":"%s","mergeCommit":null,"isCrossRepository":false}' \
    "$1" "$2" "$3" "$oid"
}
open_prs() { local IFS=,; printf '[%s]' "$*" > "$FX/gh-open.json"; }
# create [pr-create args...] - OUT is stdout and stderr, RC the exit code.
create() {
  : > "$TMP/gh-args"; : > "$TMP/gh-body"
  OUT="$(bash "$CREATE" --repo "$REPO" --title t --description-file "$DESC" "$@" 2>&1 </dev/null)"; RC=$?
}
# expect <title> <rc> [text that must be printed...]
expect() {
  local t="$1" rc="$2" s; shift 2
  [ "$RC" -eq "$rc" ] || { nope "$t" "rc=$RC, expected $rc: $OUT"; return; }
  for s in "$@"; do
    printf '%s' "$OUT" | grep -qF -- "$s" || { nope "$t" "missing '$s' in: $OUT"; return; }
  done
  ok "$t"
}
silent_about() { printf '%s' "$OUT" | grep -qF -- "$2" && nope "$1" "'$2' in: $OUT" || ok "$1"; }
created()     { [ -s "$TMP/gh-args" ] && ok "$1" || nope "$1" "gh pr create was not called: $OUT"; }
not_created() { [ ! -s "$TMP/gh-args" ] && ok "$1" || nope "$1" "gh pr create was called"; }
body_has()    { grep -qxF -- "$2" "$TMP/gh-body" && ok "$1" || nope "$1" "body: $(cat "$TMP/gh-body")"; }

echo "pr-create.sh: conflict with the base"
mkrepo base
branch feat/clash main a.txt mine
git -C "$REPO" checkout -q main; commit a.txt theirs; git -C "$REPO" checkout -q feat/clash
create
expect "refuses, naming the file and the fix" 1 "conflicts with origin/main" "  a.txt" "git merge origin/main" \
  "/pr-sync.sh\" --branch feat/clash --base main --repo " "only reports" "--apply"
silent_about "the slash command, which an agent cannot run, is not offered" "/agent-team:sync-prs"
OUT="$(cd "$REPO" && bash "$CREATE" --title t --description-file "$DESC" 2>&1 </dev/null)"; RC=$?
expect "run inside the repository, the sync command is printed" 1 "--branch feat/clash --base main"
silent_about "and needs no --repo there" "--base main --repo"
not_created "no PR after a base conflict"
create --dry-run
expect "--dry-run refuses too" 1 "conflicts with origin/main"
create --draft
expect "--draft warns and continues" 0 "Warning:" "conflicts with origin/main" "  a.txt"
created "the draft is opened"

echo "pr-create.sh: the printed sync command runs"
mkrepo squashed
branch parent main a.txt parent
PARENT="$(git -C "$REPO" rev-parse HEAD)"
branch child parent a.txt child
git -C "$REPO" checkout -q main; commit a.txt parent
printf '[{"number":1,"headRefName":"parent","baseRefName":"main","headRefOid":"%s","mergeCommit":{"oid":"%s"},"isCrossRepository":false}]' \
  "$PARENT" "$(git -C "$REPO" rev-parse HEAD)" > "$FX/gh-merged.json"
git -C "$REPO" push -q origin --delete parent; git -C "$REPO" checkout -q child
create --target-branch main
t="a branch on a squash-merged parent: the printed command gets past 'no open PR'"
CMD="$(printf '%s\n' "$OUT" | grep -F 'pr-sync.sh' | sed 's/^[[:space:]]*//')"
OUT="$(cd "$TMP" && bash -c "$CMD" 2>&1 </dev/null)"; RC=$?
if [ -n "$CMD" ] && [ $RC -eq 4 ] && ! printf '%s' "$OUT" | grep -q 'no open PR'; then ok "$t"; else nope "$t" "rc=$RC cmd='$CMD' out: $OUT"; fi
rm "$FX/gh-merged.json"

echo "pr-create.sh: stacked branch"
mkrepo stack
branch parent main p.txt parent
branch child parent c.txt child
open_prs "$(gh_pr 1 parent main)"
create --target-branch main
expect "refuses a stacked branch aimed past its parent, offering both ways" 1 \
  "stacked on open PR #1" "--target-branch parent" "--after 1"
not_created "no PR with the wrong target"
create --target-branch main --after 2
expect "stack: --after naming another PR does not let it through" 1 "stacked on open PR #1" "--after 2,1"
t="stack: pr-gather reports the same PR"; OUT="$(bash "$GATHER" --repo "$REPO" 2>/dev/null | field stackedOn)"
[ "$OUT" = '{"number":1,"branch":"parent"}' ] && ok "$t" || nope "$t" "$OUT"
create --target-branch main --after 1
expect "stack: --after naming the parent lets it through" 0 "Warning:" "#1 (parent)" "pull/7"
body_has "stack: the merge order is recorded" "Merge after #1."
create --target-branch main --dry-run
expect "stack: --dry-run refuses too" 1 "--target-branch parent"
create --target-branch main --draft
expect "stack: --draft does not override" 1 "--target-branch parent"
create --target-branch parent
expect "the parent as target is accepted" 0 "pull/7"
silent_about "no stack refusal then" "stacked on"
branch top child t.txt top
open_prs "$(gh_pr 1 parent main)" "$(gh_pr 2 child parent)"
create --target-branch child
expect "three deep: the parent as target is accepted" 0 "pull/7"
silent_about "three deep: the grandparent is not mistaken for the parent" "stacked on"

echo "pr-create.sh: a long-lived branch is never stacked"
mkrepo release
branch hotfix main h.txt fix
git -C "$REPO" checkout -q -b uat main; git -C "$REPO" merge -q --no-ff --no-edit hotfix
git -C "$REPO" push -q -u origin uat 2>/dev/null
open_prs "$(gh_pr 7 hotfix main)"
create --target-branch main
expect "the release PR from uat opens although it holds an open hotfix PR" 0 "pull/7"
silent_about "no stack advice for uat" "stacked on"
t="pr-gather agrees: uat is not stacked"; OUT="$(bash "$GATHER" --repo "$REPO" 2>/dev/null | field stackedOn)"
[ "$OUT" = null ] && ok "$t" || nope "$t" "$OUT"
git -C "$REPO" checkout -q -b trainline uat; git -C "$REPO" push -q -u origin trainline 2>/dev/null
create --target-branch main
expect "a branch with an unknown name is still refused" 1 "stacked on open PR #7"
printf '{"integrationBranch":"trainline"}\n' > "$REPO/.agent-team.json"
create --target-branch main
expect "the configured integration branch is not stacked" 0 "pull/7"
rm "$REPO/.agent-team.json"
t="long-lived names, and the default branch, are recognised; feature names are not"
git -C "$REPO" push -q origin main:stable 2>/dev/null; git -C "$REPO" remote set-head origin stable
OUT="$(. "$(dirname "$CREATE")/pr-lib.sh"
  for b in main master trunk develop development dev next integration test testing qa sit uat staging stage preprod pre-prod \
      production prod live release releases release/1.2 releases/1.2 env/blue environment/blue stable Main UAT Staging Release/1.2 ENV/blue; do
    pr_is_long_lived "$REPO" "$b" || printf 'missed:%s ' "$b"
  done
  for b in trainline hotfix feat/uat uat-fix release-notes feat/release env devops ''; do
    ! pr_is_long_lived "$REPO" "$b" || printf 'wrongly:%s ' "$b"
  done 2>&1)"
[ -z "$OUT" ] && ok "$t" || nope "$t" "$OUT"

echo "pr-create.sh: the same commits for a second base"
mkrepo twin
git -C "$REPO" push -q origin main:uat 2>/dev/null
branch fix main h.txt fix
git -C "$REPO" checkout -q -b fix-uat fix; git -C "$REPO" push -q -u origin fix-uat 2>/dev/null
open_prs "$(gh_pr 1 fix main)"
create --target-branch uat
expect "a second base is refused until the order is named" 1 "stacked on open PR #1" "--after 1"
create --target-branch uat --after 1
expect "--after opens the same commits against another base" 0 "pull/7"

echo "pr-create.sh: conflict with an open PR"
mkrepo clash
branch other main a.txt theirs
branch third main keep.txt theirs
branch feat/mine main a.txt mine
commit keep.txt mine
open_prs "$(gh_pr 3 other main)" "$(gh_pr 4 third main)"
create
expect "refuses, listing numbers, files and both ways out" 1 \
  "conflicts with open pull request" "#3 (other)" "a.txt" "#4 (third)" "keep.txt" "--after 3,4" "--target-branch <its branch>"
not_created "no PR while it conflicts with open PRs"
create --dry-run
expect "open PR: --dry-run refuses too" 1 "conflicts with open pull request"
create --draft
expect "open PR: --draft does not override" 1 "conflicts with open pull request"
create --after 3
expect "--after must name every conflicting PR" 1 "#4 (third)" "--after 3,4"
silent_about "an accepted PR is not listed as blocking" "  #3 (other)"
create --after 3,4
expect "--after accepted" 0 "pull/7" "--after"
body_has "--after adds its line for #3" "Merge after #3."
body_has "--after adds its line for #4" "Merge after #4."
body_has "the description is kept" "body"
t="--after does not edit the description file"; [ "$(cat "$DESC")" = "body" ] && ok "$t" || nope "$t" "$(cat "$DESC")"
create --after 3,4 --issues 9
expect "--after with --issues" 0 "pull/7"
body_has "Closes line kept" "Closes #9"
body_has "Merge after line kept" "Merge after #3."
for bad in x '#3' '3;4' '3 4' '-1' '3,' ',3' '3,,4' ''; do
  create --after "$bad"
  expect "--after '$bad' is rejected" 1 "digits"
done
not_created "no PR after a rejected --after"
OUT="$(timeout 30 bash "$CREATE" --repo "$REPO" --title t --description-file "$DESC" --after 2>&1 </dev/null)"; RC=$?
expect "--after without a value is rejected" 1 "digits"

echo "pr-create.sh: conflict with an open PR into another base"
mkrepo crossbase
git -C "$REPO" push -q origin main:uat 2>/dev/null
branch other main a.txt theirs
branch feat/mine main a.txt mine
open_prs "$(gh_pr 3 other main)"
create --target-branch uat
expect "another base only warns, naming PR, base and files" 0 "Warning:" "PR #3 (other)" "into 'main', not 'uat'" "a.txt" "pull/7"
silent_about "no advice to merge a branch bound elsewhere" "git merge origin/"
silent_about "no advice to order after it" "--after"
open_prs "$(gh_pr 3 other uat)"
create --target-branch uat
expect "the same base still refuses" 1 "conflicts with open pull request" "#3 (other)"

echo "pr-create.sh: parent that gained commits"
mkrepo moved
branch parent main a.txt parent
branch child parent a.txt child
git -C "$REPO" checkout -q parent; commit a.txt parent-more; git -C "$REPO" checkout -q child
open_prs "$(gh_pr 1 parent main)"
create --target-branch main
expect "says how to stack on a parent that moved on" 1 "#1 (parent)" "git merge origin/<its branch>" "gained commits"

echo "pr-create.sh: overlap without conflict"
mkrepo overlap
branch other main long.txt "$(printf 'one\n2\n3\n4\n5\n6\n7\n8\n9')"
branch feat/mine main long.txt "$(printf '1\n2\n3\n4\n5\n6\n7\n8\nnine')"
open_prs "$(gh_pr 4 other main)"
create
expect "only warns" 0 "Warning:" "#4 (other)" "long.txt" "pull/7"
created "the PR is opened"

echo "pr-create.sh: not checked is never clean"
mkrepo unchecked
branch feat/x main b.txt mine
PR_NO_FETCH='' create
expect "a clean run succeeds" 0 "pull/7"
silent_about "a clean run reports nothing unchecked" "NOT checked"
silent_about "a clean run warns about nothing" "Warning:"
create
expect "a skipped fetch is said" 0 "NOT checked: origin was not fetched"
printf 'HTTP 401: Bad credentials\n' > "$FX/gh-fail"
create
expect "a failing CLI: NOT checked, exit 0" 0 "NOT checked: open pull requests" "HTTP 401: Bad credentials" "pull/7"
: > "$FX/gh-fail"
open_prs "$(gh_pr 7 gone main 0000000000000000000000000000000000000001)"
create
expect "a PR whose commit is not here is named" 0 "NOT checked: PR #7"
LIST=""; for n in $(seq 1 50); do LIST="$LIST${LIST:+,}$(gh_pr "$n" main main)"; done
open_prs "$LIST"
create
expect "a list at its limit may be incomplete, not a failure" 0 "NOT checked: any open PR beyond the first 50" "pull/7"
open_prs
create --target-branch nope
expect "a target that is not here is NOT checked" 0 "NOT checked: conflicts with origin/nope" "NOT checked: open pull requests"
# git that reports itself too old for merge-tree --write-tree
mkdir -p "$TMP/oldgit"
printf '#!%s\nif [ "${1-}" = --version ]; then echo "git version 2.30.0"; else exec "%s" "$@"; fi\n' \
  "$BASH" "$(command -v git)" > "$TMP/oldgit/git"; chmod +x "$TMP/oldgit/git"
PATH="$TMP/oldgit:$PATH" create
expect "an old git is NOT checked" 0 "NOT checked: conflicts with origin/main" "2.38"
# A PATH holding only the tools the script needs, so no gh anywhere on it.
TOOLS="$TMP/tools"; mkdir -p "$TOOLS"
for tool in bash git node sed grep head cat tr mktemp rm cp dirname wc timeout sleep env; do
  real="$(command -v "$tool")" || continue
  printf '#!%s\nexec "%s" "$@"\n' "$BASH" "$real" > "$TOOLS/$tool"; chmod +x "$TOOLS/$tool"
done
OUT="$(PATH="$TOOLS" "$BASH" "$CREATE" --repo "$REPO" --title t --description-file "$DESC" --dry-run 2>&1)"; RC=$?
expect "no CLI: NOT checked, exit 0" 0 "NOT checked: open pull requests" "gh is not on PATH" "gh pr create"
git -C "$REPO" remote set-url origin "$TMP/unchecked/gone/github.com/o/r.git"
PR_NO_FETCH='' create
expect "a failed fetch is said" 0 "NOT checked: git fetch failed"
git -C "$REPO" remote set-url origin "$REMOTE"
git clone -q -b main "$REMOTE" "$TMP/unchecked/elsewhere" 2>/dev/null
git -C "$TMP/unchecked/elsewhere" config user.email o@o; git -C "$TMP/unchecked/elsewhere" config user.name o
echo other > "$TMP/unchecked/elsewhere/b.txt"; git -C "$TMP/unchecked/elsewhere" add .
git -C "$TMP/unchecked/elsewhere" commit -qm other; git -C "$TMP/unchecked/elsewhere" push -q origin HEAD:main
PR_NO_FETCH='' create
expect "pr-create fetches before it judges" 1 "conflicts with origin/main" "  b.txt"

echo; echo "passed: $PASS  failed: $FAIL"; [ "$FAIL" -eq 0 ]

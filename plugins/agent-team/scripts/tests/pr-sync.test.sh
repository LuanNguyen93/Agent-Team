#!/usr/bin/env bash
# Tests for pr-sync.sh.
#
# Nothing here reaches a network or a real provider CLI: origin is a bare repo
# on disk under a folder named github.com, so the provider reads as GitHub while
# every fetch stays local, and a fake gh comes first on PATH.
#
# PR_SYNC_ONLY="squash clash" runs only those cases.
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SYNC="$SCRIPT_DIR/../pr-sync.sh"
PASS=0; FAIL=0
ok()   { PASS=$((PASS+1)); printf '  ok   %s\n' "$1"; }
nope() { FAIL=$((FAIL+1)); printf '  FAIL %s\n     %s\n' "$1" "$2"; }
is()   { [ "$2" = "$3" ] && ok "$1" || nope "$1" "expected '$3', got '$2'"; }
says()   { case "$OUT" in *"$2"*) ok "$1" ;; *) nope "$1" "no '$2' in: $OUT" ;; esac; }
silent() { case "$OUT" in *"$2"*) nope "$1" "'$2' in: $OUT" ;; *) ok "$1" ;; esac; }
command -v node >/dev/null 2>&1 || { echo "node not available - skipping"; exit 0; }

TMP="$(mktemp -d 2>/dev/null || mktemp -d -t agentteam)" || exit 1
trap 'rm -rf "${TMP:?}"' EXIT
command -v cygpath >/dev/null 2>&1 && TMP="$(cygpath -m "${TMP:?}")"
unset PR_NO_FETCH GIT_AUTHOR_NAME GIT_COMMITTER_NAME GIT_AUTHOR_EMAIL GIT_COMMITTER_EMAIL
export BIN="$TMP/bin"; mkdir -p "$BIN"
cat > "$BIN/gh" <<'EOS'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$FX/gh-calls"
[ -f "$FX/gh-fail" ] && { cat "$FX/gh-fail" >&2; exit 1; }
case "$*" in *"--state merged"*) f="$FX/gh-merged.json" ;; *) f="$FX/gh-open.json" ;; esac
if [ -f "$f" ]; then cat "$f"; else echo '[]'; fi
EOS
chmod +x "$BIN/gh"
posix() { if command -v cygpath >/dev/null 2>&1; then cygpath -u "$1"; else printf %s "$1"; fi; }
export PATH="$(posix "$BIN"):$PATH"

# One prepared repository, copied for every case.
TPL="$TMP/tpl"; mkdir -p "$TPL/github.com/o"
git init -q --bare "$TPL/github.com/o/r.git"
git init -q "$TPL/repo"
git -C "$TPL/repo" config user.email t@t; git -C "$TPL/repo" config user.name t
git -C "$TPL/repo" config core.autocrlf false
git -C "$TPL/repo" checkout -q -b main
printf 'one\ntwo\nthree\n' > "$TPL/repo/a.txt"; echo keep > "$TPL/repo/keep.txt"
git -C "$TPL/repo" add .; git -C "$TPL/repo" commit -qm "chore: init"
git -C "$TPL/repo" remote add origin "$TPL/github.com/o/r.git"
git -C "$TPL/repo" push -q -u origin main
git -C "$TPL/repo" remote set-head origin main

mkrepo() {
  cp -R "$TPL" "$TMP/$1"; REMOTE="$TMP/$1/github.com/o/r.git"; REPO="$TMP/$1/repo"
  git -C "$REPO" remote set-url origin "$REMOTE"
  rm -f "${FX:?}"/*
}
# commit <file> <content> - on the checked-out branch.
commit() { printf '%s\n' "$2" > "$REPO/$1"; git -C "$REPO" add -- "$1"; git -C "$REPO" commit -qm "edit $1"; }
# branch <name> <from> <file> <content> - a pushed branch with one commit; ends on main.
branch() {
  git -C "$REPO" checkout -q -b "$1" "$2"; commit "$3" "$4"
  git -C "$REPO" push -q -u origin "$1" 2>/dev/null; git -C "$REPO" checkout -q main
}
# more <branch> <file> <content> - one more pushed commit.
more() { git -C "$REPO" checkout -q "$1"; commit "$2" "$3"; git -C "$REPO" push -q origin "$1" 2>/dev/null; git -C "$REPO" checkout -q main; }
# moved <file> <content> - main moves on the remote.
moved() { commit "$1" "$2"; git -C "$REPO" push -q origin main 2>/dev/null; }
# squash <branch> <target> - merge it as a provider would; MERGE_OID is the commit.
squash() {
  git -C "$REPO" checkout -q "$2"; git -C "$REPO" merge -q --squash "$1" >/dev/null 2>&1
  git -C "$REPO" commit -qm "$1 (squash)"; git -C "$REPO" push -q origin "$2" 2>/dev/null
  MERGE_OID="$(sha HEAD)"; git -C "$REPO" checkout -q main
}
sha() { git -C "$REPO" rev-parse "$1"; }
# mergec <branch> <target> - merge it with a merge commit; MERGE_OID is that commit.
mergec() {
  git -C "$REPO" checkout -q "$2"; git -C "$REPO" merge -q --no-ff --no-edit "$1" >/dev/null 2>&1
  git -C "$REPO" push -q origin "$2" 2>/dev/null
  MERGE_OID="$(sha HEAD)"; git -C "$REPO" checkout -q main
}
# revert <commit> [git-revert option...] - on main, pushed.
revert() {
  git -C "$REPO" revert --no-edit "${@:2}" "$1" >/dev/null 2>&1; git -C "$REPO" push -q origin main 2>/dev/null
}
# push_main - whatever the case staged or committed on main goes to origin.
push_main() { git -C "$REPO" push -q origin main 2>/dev/null; }
# drop_on_origin <branch> - deleted there; the tracking ref here stays behind.
drop_on_origin() { git -C "$REMOTE" update-ref -d "refs/heads/$1"; }
# ahead_on_origin <branch> - origin gets a commit the local branch lacks.
ahead_on_origin() {
  git -C "$REPO" push -q origin "$(git -C "$REPO" commit-tree "$1^{tree}" -p "$1" -m ci):refs/heads/$1" 2>/dev/null
}
holds() { git -C "$REPO" merge-base --is-ancestor "$2" "$3" 2>/dev/null && ok "$1" || nope "$1" "$3 lacks $2"; }
# pr <number> <head> <base> [mergeOid] [cross] [headOid]
pr() {
  local oid="${6:-}" merge=null
  [ -n "$oid" ] || oid="$(git -C "$REPO" rev-parse --verify --quiet "origin/$2")"
  [ -z "${4:-}" ] || merge="{\"oid\":\"$4\"}"
  printf '{"number":%s,"headRefName":"%s","baseRefName":"%s","headRefOid":"%s","mergeCommit":%s,"isCrossRepository":%s}' \
    "$1" "$2" "$3" "$oid" "$merge" "${5:-false}"
}
open_prs()   { local IFS=,; printf '[%s]' "$*" > "$FX/gh-open.json"; }
merged_prs() { local IFS=,; printf '[%s]' "$*" > "$FX/gh-merged.json"; }
sync() { OUT="$(bash "$SYNC" --repo "$REPO" "$@" 2>&1)"; RC=$?; }
remote_refs() { git -C "$REMOTE" for-each-ref --format='%(refname) %(objectname)'; }
wt() { printf '%s/.claude/worktrees/sync-%s' "$REPO" "$1"; }
merging() { [ -e "$(git -C "$1" rev-parse --absolute-git-dir 2>/dev/null)/MERGE_HEAD" ]; }
worktrees() { git -C "$REPO" worktree list | grep -c .; }
t_behind() {
mkrepo behind
branch feat/x main b.txt mine
moved keep.txt v1
open_prs "$(pr 1 feat/x main)"
# A release PR whose head is the trunk must never make the trunk a "merged parent".
merged_prs "$(pr 9 main release "$(sha main)")"
REFS="$(remote_refs)"; TIP="$(sha feat/x)"
sync
is "read-only with a clean update is exit 4" "$RC" 4
says "the block names the PR, target and status" "PR #1 feat/x -> main  behind 1  clean"
says "the files in flight are listed" "files: b.txt"
case "$OUT" in *retarget:*) nope "a merged PR from the trunk retargets nothing" "$OUT" ;; *) ok "a merged PR from the trunk retargets nothing" ;; esac
is "read-only moves no branch" "$(sha feat/x)" "$TIP"
is "read-only adds no worktree" "$(worktrees)" 1
sync --apply
is "--apply is exit 0" "$RC" 0
holds "the branch now holds main" main feat/x
is "a sync worktree was made" "$(git -C "$(wt feat-x)" branch --show-current 2>/dev/null)" feat/x
says "the gates and push step is printed" "next: run gates in $(wt feat-x) (run-gates.sh), then git -C \"$(wt feat-x)\" push origin feat/x"
says "the removal command is printed" "git worktree remove \"$(wt feat-x)\""
is "the remote refs are identical after --apply" "$(remote_refs)" "$REFS"
is "the provider was only asked to list" "$(grep -cv '^pr list ' "$FX/gh-calls")" 0
sync --apply
is "a second run is exit 0" "$RC" 0
says "it is current" "PR #1 feat/x -> main  current"
says "and still says it is not pushed" "not pushed:"
for flag in --push --force --merge --retarget; do
  sync "$flag"; is "there is no $flag" "$RC" 1
done
is "still nothing pushed" "$(remote_refs)" "$REFS"
}

t_squash() {
mkrepo squash
branch parent main a.txt parent-change
branch child parent a.txt child-change
squash parent main; M1="$MERGE_OID"
moved keep.txt v1
# The parent got one more commit this clone never saw, then its branch was deleted.
HEAD1="$(GIT_AUTHOR_NAME=o GIT_AUTHOR_EMAIL=o@o GIT_COMMITTER_NAME=o GIT_COMMITTER_EMAIL=o@o \
  git -C "$REMOTE" commit-tree "parent^{tree}" -p "$(sha parent)" -m late)"
git -C "$REMOTE" update-ref refs/pull/1/head "$HEAD1"
git -C "$REMOTE" update-ref -d refs/heads/parent
git -C "$REPO" branch -qD parent
merged_prs "$(pr 1 parent main "$M1" false "$HEAD1")"
open_prs "$(pr 2 child parent)"
REFS="$(remote_refs)"
sync
is "a squash-merged parent is a clean update" "$RC" 4
says "status names the merged parent" "PR #2 child -> main  parent-merged (#1)  behind 2  clean"
says "the retarget command is printed" "retarget: gh pr edit 2 --base main"
says "files are the child's, against the cut" "files: a.txt"
sync --apply
is "--apply is exit 0" "$RC" 0
is "the diff against main is only the child's" "$(git -C "$REPO" diff --name-only main child)" a.txt
is "with the child's content" "$(git -C "$REPO" show child:a.txt)" child-change
is "the sync commit says what it did" "$(git -C "$REPO" log -1 --format=%s child)" "chore: sync child with main"
holds "and holds main" main child
is "the remote refs are identical" "$(remote_refs)" "$REFS"
# main moves again, in a file it had already changed before the first sync.
moved keep.txt v2
open_prs "$(pr 2 child main)"
sync --apply
is "a second run after main moved is not a false conflict" "$RC" 0
says "it is a plain update" "PR #2 child -> main  behind 1  clean"
is "main's new content arrived" "$(git -C "$REPO" show child:keep.txt)" v2
is "the diff is still only the child's" "$(git -C "$REPO" diff --name-only main child)" a.txt
}

t_elsewhere() {
mkrepo elsewhere
git -C "$REPO" branch -q release main; git -C "$REPO" push -q origin release 2>/dev/null
branch parent main p.txt parent-work
branch child parent b.txt child-work
squash parent release; M1="$MERGE_OID"
moved keep.txt v1
merged_prs "$(pr 1 parent release "$M1")"
open_prs "$(pr 2 child parent)"
sync
says "the target is where the parent went" "PR #2 child -> release"
says "with its retarget command" "retarget: gh pr edit 2 --base release"
merged_prs "$(pr 1 parent release "$M1")" "$(pr 3 release main "$(sha main)")"
sync
says "a release branch is never followed as a merged parent" "retarget: gh pr edit 2 --base release"
git -C "$REPO" push -q origin release:epic 2>/dev/null; git -C "$REPO" fetch -q origin
merged_prs "$(pr 1 parent epic "$M1")" "$(pr 3 epic main "$(sha main)")"
sync
says "the chain of merged parents is followed" "retarget: gh pr edit 2 --base main"
merged_prs "$(pr 1 parent release "$M1")"
open_prs "$(pr 2 child main)"
sync --apply
is "--apply is exit 0" "$RC" 0
says "a plain update, no cut" "PR #2 child -> main  behind 1  clean"
is "the parent's content is not lost" "$(git -C "$REPO" show child:p.txt 2>&1)" parent-work
}

t_three() {
mkrepo three
branch l1 main one.txt 1
branch l2 l1 two.txt 2
branch l3 l2 three.txt 3
more l1 extra.txt extra
moved keep.txt v1
open_prs "$(pr 3 l3 l2)" "$(pr 2 l2 l1)" "$(pr 1 l1 main)"
REFS="$(remote_refs)"
sync
is "read-only is exit 4" "$RC" 4
is "parents come first" "$(printf '%s\n' "$OUT" | sed -n 's/^PR #\([0-9]*\) .*/\1/p' | tr '\n' ' ')" "1 2 3 "
says "a child of a parent that needs a sync waits" "PR #2 l2 -> l1  after-parent (#1)  behind 1"
says "a child that holds its parent is current" "PR #3 l3 -> l2  current"
sync --apply
is "--apply is exit 0" "$RC" 0
for b in l1 l2 l3; do holds "$b holds main" main "$b"; holds "$b holds the parent's new commit" origin/l1 "$b"; done
holds "l3 holds the synced l2" l2 l3
silent "a parent's own sync commit is not reported as unpushed work" "unpushed commit"
is "the remote refs are identical" "$(remote_refs)" "$REFS"
}

t_clash() {
mkrepo clash
branch top main a.txt mine
branch kid top k.txt kid
more top t.txt more
branch other main o.txt other
moved a.txt theirs
open_prs "$(pr 1 top main)" "$(pr 2 kid top)" "$(pr 3 other main)"
REFS="$(remote_refs)"; KID="$(sha kid)"; OTHER="$(sha other)"
sync
is "read-only with a conflict is exit 2" "$RC" 2
says "the parent conflicts" "PR #1 top -> main  conflict  behind 1"
says "the descendant is blocked" "PR #2 kid -> top  blocked (#1)  behind 1"
sync --apply
is "--apply with a conflict is exit 2" "$RC" 2
merging "$(wt top)" && ok "the merge is left in progress" || nope "merge in progress" "no MERGE_HEAD: $OUT"
says "the worktree is named" "conflict left in $(wt top)"
says "and the files" "conflicting: a.txt"
says "with the way out" "merge --abort"
says "the descendant stays blocked" "blocked (#1)"
is "nothing after the conflict is merged" "$(sha kid) $(sha other)" "$KID $OTHER"
is "nor given a worktree" "$(worktrees)" 2
sync --apply
is "a rerun before the commit is still exit 2" "$RC" 2
says "and says the merge is in progress" "in progress"
merging "$(wt top)" && ok "the merge is still there" || nope "merge still there" "gone"
printf 'both\n' > "$(wt top)/a.txt"; git -C "$(wt top)" add a.txt; git -C "$(wt top)" commit -q --no-edit
sync --apply
is "a rerun after the commit continues" "$RC" 0
says "the resolved sync worktree gets its removal command" "git worktree remove \"$(wt top)\""
holds "kid holds main" main kid
holds "other holds main" main other
is "the remote refs are identical" "$(remote_refs)" "$REFS"
}

t_cutclash() {
mkrepo cutclash
branch parent main a.txt parent-change
branch child parent a.txt child-change
squash parent main; M1="$MERGE_OID"
moved a.txt main-change
merged_prs "$(pr 1 parent main "$M1")"
open_prs "$(pr 2 child main)"
sync --apply
is "a real conflict in a cut merge is exit 2" "$RC" 2
merging "$(wt child)" && ok "left in progress" || nope "left in progress" "$OUT"
is "the file is unmerged" "$(git -C "$(wt child)" diff --name-only --diff-filter=U 2>/dev/null)" a.txt
printf 'resolved\n' > "$(wt child)/a.txt"; git -C "$(wt child)" add a.txt; git -C "$(wt child)" commit -q --no-edit
is "the resolved commit carries the sync message" "$(git -C "$REPO" log -1 --format=%s child)" "chore: sync child with main"
sync --apply
is "then there is nothing to do" "$RC" 0
says "current" "PR #2 child -> main  current"
}

t_unsafe() {
mkrepo unsafe
branch feat/dirty main d.txt d
branch feat/apart main v.txt v
branch feat/ignored main i.txt i
git -C "$REPO" worktree add -q "$TMP/unsafe/wt-dirty" feat/dirty
echo uncommitted >> "$TMP/unsafe/wt-dirty/d.txt"
git -C "$REPO" worktree add -q "$TMP/unsafe/wt-ignored" feat/ignored
echo local.env >> "$REPO/.git/info/exclude"; echo secret > "$TMP/unsafe/wt-ignored/local.env"
ahead_on_origin feat/apart
git -C "$REPO" checkout -q feat/apart; commit v.txt local; git -C "$REPO" checkout -q main
printf 'tracked\n' > "$REPO/local.env"; git -C "$REPO" add -f local.env; git -C "$REPO" commit -qm env
git -C "$REPO" push -q origin main 2>/dev/null
open_prs "$(pr 1 feat/dirty main)" "$(pr 2 feat/apart main)" "$(pr 3 feat/ignored main)"
BEFORE="$(sha feat/dirty) $(sha feat/apart) $(sha feat/ignored)"
sync --apply
is "skips for safety are exit 3" "$RC" 3
says "dirty is skipped" "skipped: dirty"
says "diverged is skipped" "PR #2 feat/apart -> main  skipped: diverged"
says "an ignored file in the way is skipped" "skipped: the merge would overwrite local.env"
is "no branch moved" "$(sha feat/dirty) $(sha feat/apart) $(sha feat/ignored)" "$BEFORE"
is "uncommitted work is kept" "$(tail -n 1 "$TMP/unsafe/wt-dirty/d.txt")" uncommitted
is "the ignored file is kept" "$(cat "$TMP/unsafe/wt-ignored/local.env")" secret
}

t_others() {
mkrepo others
git -C "$REPO" config user.email o@o; branch theirs main t.txt t; git -C "$REPO" config user.email t@t
branch feat/here main h.txt h
branch feat/behind main c.txt c
branch feat/gone main g.txt g
ahead_on_origin feat/behind
git -C "$REPO" branch -qD feat/gone
git -C "$REPO" worktree add -q "$TMP/others/wt-here" feat/here
moved keep.txt v1
open_prs "$(pr 1 theirs main)" "$(pr 2 feat/gone main)" "$(pr 3 forked main "" true 0000000000000000000000000000000000000001)" \
  "$(pr 4 feat/here main)" "$(pr 5 feat/behind main)"
THEIRS="$(sha theirs)"
sync --apply
is "deliberate skips do not fail the run" "$RC" 0
says "someone else's branch" "PR #1 theirs -> main  skipped: no commit of yours"
says "what is in flight is still listed" "files: t.txt"
says "no local branch" "PR #2 feat/gone -> main  skipped: no local branch"
says "a fork" "PR #3 forked -> main  skipped: from a fork"
is "their branch is untouched" "$(sha theirs)" "$THEIRS"
holds "a checked-out branch is synced where it is" main feat/here
case "$OUT" in *"worktree remove \"$TMP/others/wt-here\""*) nope "its worktree is not offered for removal" "$OUT" ;; *) ok "its worktree is not offered for removal" ;; esac
holds "a local branch only behind is fast-forwarded first" origin/feat/behind feat/behind
holds "then synced" main feat/behind
branch feat/pick main k.txt k
branch feat/left main l.txt l
moved keep.txt v2
open_prs "$(pr 6 feat/pick main)" "$(pr 7 feat/left main)"
LEFT="$(sha feat/left)"
sync --apply --branch feat/pick
is "--branch is exit 0" "$RC" 0
holds "--branch syncs that branch" main feat/pick
is "and no other" "$(sha feat/left)" "$LEFT"
case "$OUT" in *"PR #7"*) nope "and reports no other" "$OUT" ;; *) ok "and reports no other" ;; esac
sync --branch nope; is "--branch without an open PR is exit 1" "$RC" 1
}

t_unchecked() {
mkrepo unchecked
branch feat/x main b.txt mine
moved keep.txt v1
open_prs "$(pr 1 feat/x main)"
# git older than 2.38: no trial merge.
mkdir -p "$TMP/oldgit"; REAL="$(command -v git)"
printf '#!%s\n[ "$1" = --version ] && { echo "git version 2.34.1"; exit 0; }\nexec "%s" "$@"\n' "$BASH" "$REAL" > "$TMP/oldgit/git"
chmod +x "$TMP/oldgit/git"
OUT="$(PATH="$(posix "$TMP/oldgit"):$PATH" bash "$SYNC" --repo "$REPO" 2>&1)"; RC=$?
is "no trial merge is exit 3" "$RC" 3
says "and says unknown" "unknown  behind 1  conflicts not checked"
git -C "$REPO" remote set-url origin "$TMP/unchecked/github.com/o/gone.git"
sync --apply
is "a failed fetch is exit 3" "$RC" 3
says "and is said" "NOT checked: the fetch failed"
case "$OUT" in *next:*) nope "nothing is applied on stale refs" "$OUT" ;; *) ok "nothing is applied on stale refs" ;; esac
git -C "$REPO" checkout -q feat/x; git -C "$REPO" merge -q --no-edit main; git -C "$REPO" checkout -q main
sync
case "$OUT" in *"  current"*) nope "after a failed fetch nothing is called current" "$OUT" ;; *) ok "after a failed fetch nothing is called current" ;; esac
says "it is unknown instead" "PR #1 feat/x -> main  unknown"
git -C "$REPO" remote set-url origin "$REMOTE"
printf 'gh: not logged in\n' > "$FX/gh-fail"
sync
is "a failing CLI is exit 3" "$RC" 3
says "with its error" "NOT checked: open PRs could not be listed: gh: not logged in"
rm "${FX:?}/gh-fail"
# A PATH holding only the tools the script needs, so no gh anywhere on it.
TOOLS="$TMP/tools"; mkdir -p "$TOOLS"
for tool in bash git node sed grep head tail cat tr mktemp rm cp mkdir dirname timeout sleep env wc; do
  real="$(command -v "$tool")" || continue
  printf '#!%s\nexec "%s" "$@"\n' "$BASH" "$real" > "$TOOLS/$tool"; chmod +x "$TOOLS/$tool"
done
OUT="$(PATH="$(posix "$TOOLS")" "$BASH" "$SYNC" --repo "$REPO" 2>&1)"; RC=$?
is "no CLI is exit 3" "$RC" 3
says "and says so" "NOT checked: gh is not installed"
# Old git cannot try a merge first, but the merge itself still answers.
moved keep.txt v2
OUT="$(PATH="$(posix "$TMP/oldgit"):$PATH" bash "$SYNC" --repo "$REPO" --apply 2>&1)"; RC=$?
is "old git: --apply is exit 0" "$RC" 0
holds "old git: the branch is synced" main feat/x
}

t_reverted() {
mkrepo reverted
branch parent main p.txt parent-work
branch child parent c.txt child-work
squash parent main; M1="$MERGE_OID"
revert "$M1"
merged_prs "$(pr 1 parent main "$M1")"
open_prs "$(pr 2 child parent)"
TIP="$(sha child)"
sync --apply
is "a reverted parent is exit 3" "$RC" 3
says "it has its own status" "PR #2 child -> main  parent-reverted (#1)  behind 2"
says "the paths are named" "no longer in main since #1 was merged: p.txt"
says "the user is told the choices" "choose one"
silent "nothing is merged" "synced:"
silent "no retarget is offered" "retarget:"
is "the branch is where it was" "$(sha child)" "$TIP"
is "with the parent's file" "$(git -C "$REPO" show child:p.txt 2>&1)" parent-work
is "no worktree was made" "$(worktrees)" 1
sync; is "read-only says the same" "$RC" 3
# The revert is reverted: the parent's work is on main again.
revert "$(sha main)"
sync --apply
is "a relanded parent syncs" "$RC" 0
is "and only the child's file differs" "$(git -C "$REPO" diff --name-only main child)" c.txt
}

# parent_with_hunks - main has a nine-line file; the parent changes its first and
# last line and adds q.txt; the child adds its own file.
parent_with_hunks() {
  moved long.txt "$(printf '%s\n' 1 2 3 4 5 6 7 8 9)"
  branch parent main long.txt "$(printf '%s\n' P1 2 3 4 5 6 7 8 P9)"
  more parent q.txt "$(printf '%s\n' qa qb qc qd qe)"
  branch child parent c.txt child-work
  squash parent main; M1="$MERGE_OID"
  merged_prs "$(pr 1 parent main "$M1")"
  open_prs "$(pr 2 child main)"
}

t_partial() {
mkrepo partial
parent_with_hunks
git -C "$REPO" rm -q q.txt; git -C "$REPO" commit -qm "revert q"; push_main
TIP="$(sha child)"
sync --apply
is "one reverted file is exit 3" "$RC" 3
says "only that file is named" "no longer in main since #1 was merged: q.txt"
is "nothing moved" "$(sha child)" "$TIP"
git -C "$REPO" checkout -q "$M1" -- q.txt
printf '%s\n' 1 2 3 4 5 6 7 8 P9 > "$REPO/long.txt"
git -C "$REPO" commit -qam "revert the first hunk"; push_main
sync --apply
is "one reverted hunk is exit 3" "$RC" 3
says "the file is named" "no longer in main since #1 was merged: long.txt"
is "nothing moved again" "$(sha child)" "$TIP"
}

t_edited() {
mkrepo edited
parent_with_hunks
# Later, legitimate work on main: another line, the parent's own line, more in
# the parent's new file.
moved long.txt "$(printf '%s\n' P1 2 3 4 five 6 7 8 newer)"
moved q.txt "$(printf '%s\n' qa qb qc qd qe qf)"
sync --apply
silent "a later edit is not a revert" "parent-reverted"
is "and syncs" "$RC" 0
is "with main's newer content" "$(git -C "$REPO" show child:long.txt | tr '\n' ' ')" "P1 2 3 4 five 6 7 8 newer "
is "only the child's file differs" "$(git -C "$REPO" diff --name-only main child)" c.txt
mkrepo moved
parent_with_hunks
git -C "$REPO" mv q.txt renamed.txt; git -C "$REPO" commit -qm "move q"; push_main
sync --apply
silent "a file main moved is not a revert" "parent-reverted"
is "it syncs" "$RC" 0
}

# A release consumes the parent's change fragment: that is not a revert.
t_released() {
local how dir
for how in squash merge; do for dir in changes .changeset; do
  mkrepo "released-$how-$dir"
  mkdir -p "$REPO/$dir"; commit "$dir/README.md" notes; push_main
  git -C "$REPO" checkout -q -b feat/parent main
  commit "$dir/p.md" "bump: patch"; commit p.txt parent; git -C "$REPO" push -q -u origin feat/parent 2>/dev/null
  branch child feat/parent c.txt child
  if [ "$how" = squash ]; then squash feat/parent main; else mergec feat/parent main; fi
  M1="$MERGE_OID"; git -C "$REPO" checkout -q main
  git -C "$REPO" rm -q "$dir/p.md"; git -C "$REPO" commit -qm release; push_main
  open_prs "$(pr 2 child feat/parent)"; merged_prs "$(pr 1 feat/parent main "$M1")"
  sync --apply
  is "$how, $dir: a released fragment does not stop the sync" "$RC" 0
  silent "$how, $dir: and is not called reverted" "parent-reverted"
  is "$how, $dir: the child has only its own file against main" "$(git -C "$REPO" diff --name-only main child)" c.txt
done; done
mkrepo releasedrevert; mkdir -p "$REPO/changes"
git -C "$REPO" checkout -q -b parent main
commit changes/p.md "bump: patch"; commit p.txt parent; git -C "$REPO" push -q -u origin parent 2>/dev/null
branch child parent c.txt child
squash parent main; M1="$MERGE_OID"; git -C "$REPO" checkout -q main
git -C "$REPO" rm -q changes/p.md; git -C "$REPO" commit -qm release
git -C "$REPO" rm -q p.txt; git -C "$REPO" commit -qm "take p out"; push_main
open_prs "$(pr 2 child parent)"; merged_prs "$(pr 1 parent main "$M1")"
sync --apply
is "a real revert next to a released fragment is still exit 3" "$RC" 3
says "and names only the reverted file" "no longer in main since #1 was merged: p.txt"
silent "not the fragment" "changes/p.md"
}

# main is right: the user says so with --accept-removed.
t_accepted() {
mkrepo accepted
branch parent main p.txt parent; branch child parent c.txt child
squash parent main; M1="$MERGE_OID"; git -C "$REPO" checkout -q main; revert "$M1"
open_prs "$(pr 2 child parent)"; merged_prs "$(pr 1 parent main "$M1")"
sync
says "the way through is printed" "--branch child --accept-removed --apply"
CMD="$(printf '%s\n' "$OUT" | sed -n 's/^.*removed on purpose): //p') --no-fetch"
OUT="$(cd "$TMP" && eval "${CMD/--apply/}" 2>&1)"; RC=$?
is "it runs from another directory" "$RC" 4
says "the files that will go are named before applying" "accepted: these leave this branch too, as in main: p.txt"
sync --accept-removed --apply
is "--accept-removed needs a named branch" "$RC" 1
sync --branch child --accept-removed --apply
is "--accept-removed goes on" "$RC" 0
says "naming what it removed" "these leave this branch too, as in main: p.txt"
is "and main's version stands" "$(git -C "$REPO" diff --name-only main child)" c.txt
}

t_mergedrevert() {
mkrepo mergedrevert
branch parent main p.txt parent-work
branch child parent c.txt child-work
mergec parent main; M1="$MERGE_OID"
merged_prs "$(pr 1 parent main "$M1")"
open_prs "$(pr 2 child main)"
revert "$M1" -m 1
TIP="$(sha child)"
sync --apply
is "a reverted merge commit is exit 3" "$RC" 3
says "and named" "parent-reverted (#1)"
says "with its path" "no longer in main since #1 was merged: p.txt"
is "nothing moved" "$(sha child)" "$TIP"
# A rebase merge: two commits replayed, the first one reverted afterwards.
mkrepo rebased
branch parent main p.txt first
more parent q.txt second
branch child parent c.txt child-work
moved keep.txt v1
git -C "$REPO" cherry-pick "main..parent" >/dev/null 2>&1; push_main
M1="$(sha main)"
merged_prs "$(pr 1 parent main "$M1")"
open_prs "$(pr 2 child main)"
revert "$M1~1"
sync --apply
is "a partly reverted rebase merge is exit 3" "$RC" 3
says "with the reverted path" "no longer in main since #1 was merged: p.txt"
}

# released <name> <mergec|squash> - a feature PR #5 aimed at <name>, then <name>
# is released into main as PR #4.
released() {
  branch "$1" main u.txt "$1-work"
  branch feat/y "$1" y.txt mine
  "$2" "$1" main
  M4="$(pr 4 "$1" main "$MERGE_OID")"
  open_prs "$(pr 5 feat/y "$1")"
  merged_prs "$M4"
}
# stays <label> <base> - PR #5 still aims at <base> and nothing moved it.
stays() {
  says "$1: the PR keeps its base" "PR #5 feat/y -> $2  "
  silent "$1: no retarget command" "gh pr edit"
  is "$1: main is not merged in" "$(sha feat/y)" "$TIP"
}

t_named() {
for name in uat release/1.0 Staging; do
  mkrepo "named-${name//\//-}"
  released "$name" mergec
  TIP="$(sha feat/y)"
  sync --apply
  is "$name: exit 0" "$RC" 0
  stays "$name" "$name"
done
}

t_lasting() {
# Another PR was merged into it: an integration branch, whatever its name.
mkrepo lasting
released sandbox mergec
merged_prs "$M4" "$(pr 3 feat/z sandbox "" false "$(sha main)")"
TIP="$(sha feat/y)"
sync --apply
is "integration branch: exit 0" "$RC" 0
stays "integration branch" sandbox
says "and why is said" "long-lived branch"
says "naming the other PR" "#3"
# The same evidence against a squash: it cannot be told, so it is asked.
mkrepo mixed
released sandbox squash
merged_prs "$M4" "$(pr 3 feat/z sandbox "" false "$(sha main)")"
TIP="$(sha feat/y)"
sync --apply
is "mixed evidence: exit 3" "$RC" 3
stays "mixed evidence" sandbox
says "the user is asked" "confirm:"
# Released twice.
mkrepo twice
released sandbox squash
merged_prs "$M4" "$(pr 2 sandbox main "$(sha main)")"
TIP="$(sha feat/y)"
sync --apply
is "released twice: exit 3" "$RC" 3
stays "released twice" sandbox
}

t_thin() {
mkrepo thin
released sandbox mergec
TIP="$(sha feat/y)"
sync --apply
is "thin evidence is exit 3" "$RC" 3
stays "thin evidence" sandbox
says "what was seen is printed" "confirm: sandbox was merged into main by #4"
says "and the user is asked" "ask the user"
# Gone from origin (the tracking ref here remains): it was a parent.
drop_on_origin sandbox
sync
says "a deleted base is followed" "retarget: gh pr edit 5 --base main"
silent "without asking" "confirm:"
}

t_stacked() {
# The usual case: the parent stays on origin after its merge.
mkrepo stacked
branch parent main p.txt parent-work
branch child parent c.txt child-work
squash parent main
merged_prs "$(pr 1 parent main "$MERGE_OID")"
open_prs "$(pr 2 child parent)"
sync --apply
is "a squashed parent left on origin: exit 0" "$RC" 0
says "it is retargeted" "retarget: gh pr edit 2 --base main"
silent "without asking" "confirm:"
mkrepo stackedmc
branch feat/a main p.txt parent-work
branch child feat/a c.txt child-work
mergec feat/a main
merged_prs "$(pr 1 feat/a main "$MERGE_OID")"
open_prs "$(pr 2 child feat/a)"
sync --apply
is "a merged work branch left on origin: exit 0" "$RC" 0
says "it is retargeted too" "retarget: gh pr edit 2 --base main"
is "and only the child's file differs" "$(git -C "$REPO" diff --name-only main child)" c.txt
}

t_nopr() {
mkrepo nopr
branch parent main a.txt "$(printf 'one\nP1\nthree')"
branch child parent a.txt "$(printf 'one\nP2\nthree')"
squash parent main; M1="$MERGE_OID"
merged_prs "$(pr 1 parent main "$M1")"
open_prs
TIP="$(sha child)"
sync --branch child
is "no PR and no --base is exit 1" "$RC" 1
says "and the error names --base" "--base"
sync --branch child --base main
is "read-only without a PR is exit 4" "$RC" 4
says "the parent is found" "branch child -> main  parent-merged (#1)  behind 1  clean"
is "read-only moves nothing" "$(sha child)" "$TIP"
sync --branch child --base main --apply
is "--apply is exit 0" "$RC" 0
holds "the branch holds main" main child
is "with its own line" "$(git -C "$REPO" show child:a.txt | tr '\n' ' ')" "one P2 three "
says "the push is printed" "push origin child"
silent "there is nothing to retarget" "retarget:"
sync --base main; is "--base without --branch is exit 1" "$RC" 1
sync --branch nope --base main; is "an unknown branch is exit 1" "$RC" 1
says "and says which" "nope"
# Not pushed yet.
git -C "$REPO" branch -q feat/local main~1
git -C "$REPO" checkout -q feat/local; commit l.txt l; git -C "$REPO" checkout -q main
sync --branch feat/local --base main --apply
is "an unpushed branch is synced too" "$RC" 0
holds "it holds main" main feat/local
# The parent's content is gone from main again: the same guard applies.
revert "$M1"
git -C "$REPO" branch -q feat/again parent
git -C "$REPO" checkout -q feat/again; commit n.txt n; git -C "$REPO" checkout -q main
sync --branch feat/again --base main --apply
is "a reverted parent is refused here as well" "$RC" 3
says "with the same status" "parent-reverted (#1)"
}

t_smaller() {
mkrepo smaller
branch feat/x main a.txt mine
moved a.txt theirs
git -C "$REPO" worktree add -q "$TMP/smaller/wt" feat/x
echo more >> "$TMP/smaller/wt/a.txt"
open_prs "$(pr 1 feat/x main)"
sync --apply
says "the dirty branch is skipped" "skipped: dirty"
is "a predicted conflict still wins the exit code" "$RC" 2
mkrepo unpushed
branch top main a.txt top
branch kid top k.txt kid
git -C "$REPO" checkout -q top; commit t.txt not-pushed; git -C "$REPO" checkout -q main
open_prs "$(pr 1 top main)" "$(pr 2 kid top)"
sync --apply
is "a parent ahead locally is exit 0" "$RC" 0
says "and it is said that its unpushed commits come along" "includes 1 unpushed commit(s) of top"
}

# The cases share nothing but the template, so they run side by side; each has its
# own fixtures. One that stops early never writes its last line and counts as failed.
CASES="${PR_SYNC_ONLY:-behind squash elsewhere three clash cutclash unsafe others unchecked
  reverted released accepted partial edited mergedrevert named lasting thin stacked nopr smaller}"
for c in $CASES; do
  ( export FX="$TMP/fx-$c"; mkdir -p "$FX"; "t_$c"; echo "  end $c" ) > "$TMP/$c.log" 2>&1 &
done
wait
for c in $CASES; do
  echo "$c"; grep -v '^  end ' "$TMP/$c.log"
  grep -qx "  end $c" "$TMP/$c.log" || printf '  FAIL %s stopped early\n' "$c"
done | tee "$TMP/all.log"
PASS=$(grep -c '^  ok   ' "$TMP/all.log"); FAIL=$(grep -c '^  FAIL ' "$TMP/all.log")
echo; echo "passed: $PASS  failed: $FAIL"; [ "$FAIL" -eq 0 ] && [ "$PASS" -gt 0 ]

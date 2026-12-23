#!/usr/bin/env bash
# Tests for worktree.sh (the parallel-work skill's script), on throwaway
# repositories with a local bare remote.
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WT="$SCRIPT_DIR/../worktree.sh"
PASS=0; FAIL=0
ok()   { PASS=$((PASS+1)); printf '  ok   %s\n' "$1"; }
nope() { FAIL=$((FAIL+1)); printf '  FAIL %s\n     %s\n' "$1" "$2"; }

TMP="$(mktemp -d 2>/dev/null || mktemp -d -t agentteam)"; TMP="$(cd "$TMP" && pwd -P)"
trap 'rm -rf "$TMP"' EXIT
export GIT_CONFIG_GLOBAL="$TMP/gitconfig" GIT_CONFIG_NOSYSTEM=1
printf '[user]\n\temail = t@t\n\tname = t\n[init]\n\tdefaultBranch = main\n' > "$GIT_CONFIG_GLOBAL"
RELATIVE=false; git worktree add -h 2>&1 | grep -q 'relative-paths' && RELATIVE=true

commit() { # <repo> <file> <content> <message>
  printf '%s\n' "$3" > "$1/$2"; git -C "$1" add "$2"; git -C "$1" commit -qm "$4"
}
# A repo with a space in its path, a bare remote, and main + uat.
fresh() {
  N=$((${N:-0}+1)); ROOT="$TMP/case $N"; REMOTE="$ROOT/remote.git"; REPO="$ROOT/my repo"
  mkdir -p "$ROOT"; git init -q --bare "$REMOTE"; git init -q "$REPO"
  git -C "$REPO" checkout -q -b main
  commit "$REPO" a.txt a "chore: init"
  git -C "$REPO" remote add origin "$REMOTE"; git -C "$REPO" push -q -u origin main 2>/dev/null
  git -C "$REPO" remote set-head origin main
  git -C "$REPO" push -q origin main:uat 2>/dev/null
  printf '{ "integrationBranch": "uat" }\n' > "$REPO/.agent-team.json"
  printf '/.agent-team.json\n.env*\nnode_modules/\n' >> "$REPO/.git/info/exclude"
  WTS="$REPO/.claude/worktrees"
}
# Git for Windows prints C:/... where Git Bash says /tmp/...
WINTMP="$(cygpath -m "$TMP" 2>/dev/null)" || WINTMP=""
run() {
  OUT="$(cd "${CWD:-$REPO}" && bash "$WT" "$@" 2>&1)"; RC=$?
  [ -z "$WINTMP" ] || OUT="${OUT//"$WINTMP"/$TMP}"
}
has() { printf '%s' "$OUT" | grep -qF -- "$1"; }
check() { if eval "$2"; then ok "$1"; else nope "$1" "rc=$RC out='$OUT'"; fi; }

echo "worktree.sh new"
fresh
git -C "$REPO" push -q origin main 2>/dev/null
# main moves ahead of uat after this clone last looked
git clone -q "$REMOTE" "$ROOT/other" 2>/dev/null
commit "$ROOT/other" big.txt big "feat: the feature uat lacks"; git -C "$ROOT/other" push -q origin main 2>/dev/null
git -C "$ROOT/other" checkout -q uat
commit "$ROOT/other" u.txt u "feat: newest on uat"; git -C "$ROOT/other" push -q origin uat 2>/dev/null
run new feat/one
check "creates .claude/worktrees/<name> from the fetched integration branch" '[ $RC -eq 0 ] && [ -f "$WTS/feat-one/u.txt" ] && [ "$(git -C "$WTS/feat-one" branch --show-current)" = feat/one ]'
check "prints path, base and base commit" 'has "$WTS/feat-one" && has "origin/uat" && has "$(git -C "$REPO" rev-parse --short origin/uat)"'
check "warns that the default branch has commits the base lacks" 'has "1 commit" && has "feat: the feature uat lacks"'
check "the branch has no upstream yet" '[ -d "$WTS/feat-one" ] && ! git -C "$WTS/feat-one" rev-parse --abbrev-ref "@{u}" >/dev/null 2>&1'
check "worktrees folder does not show as untracked, .gitignore untouched" '[ -d "$WTS/feat-one" ] && [ -z "$(git -C "$REPO" status --porcelain)" ] && [ ! -f "$REPO/.gitignore" ]'
if $RELATIVE; then
  check "links are relative" 'grep -q "^gitdir: \.\./" "$WTS/feat-one/.git"'
fi
run new feat/one
check "refuses an existing branch and says where it is" '[ $RC -ne 0 ] && has "$WTS/feat-one"'
git -C "$REPO" branch lonely
run new lonely
check "refuses an existing branch that is not checked out" '[ $RC -ne 0 ] && has "already exists" && [ ! -d "$WTS/lonely" ]'
mkdir -p "$WTS/taken"
run new taken
check "refuses an existing folder" '[ $RC -ne 0 ] && has "$WTS/taken"'
CWD="$WTS/feat-one" run new feat/two --base main
check "run inside a worktree, creates under the main checkout; --base is honoured" '[ $RC -eq 0 ] && [ -f "$WTS/feat-two/big.txt" ] && ! has "feature uat lacks"'
git -C "$REPO" remote set-url origin "$ROOT/gone.git"
run new feat/offline
check "offline: says so and continues from the last known ref" '[ $RC -eq 0 ] && has "fetch failed" && [ -f "$WTS/feat-offline/u.txt" ]'
run new feat/nobase --base nope
check "unknown base is an error" '[ $RC -ne 0 ] && has "nope" && [ ! -d "$WTS/feat-nobase" ]'

fresh
mkdir -p "$ROOT/shim"; REAL_GIT="$(command -v git)"
cat > "$ROOT/shim/git" <<EOS
#!/usr/bin/env bash
case "\$*" in
  *"worktree add -h"*|*"worktree repair -h"*) echo "usage: git worktree"; exit 129 ;;
esac
exec "$REAL_GIT" "\$@"
EOS
chmod +x "$ROOT/shim/git"
PATH="$ROOT/shim:$PATH" run new feat/old
check "old git: absolute paths, and says so" '[ $RC -eq 0 ] && has "absolute paths" && grep -q "^gitdir: /" "$WTS/feat-old/.git"'

# A worktree on a new branch from the integration branch.
mkwt() { git -C "$REPO" worktree add -q --no-track -b "$1" "$WTS/$1" origin/uat; }
# Commit in it, push the branch, and merge it into uat.
ship() { commit "$WTS/$1" "$1.txt" x "feat: $1"; git -C "$WTS/$1" push -q origin "$1" "$1:uat" 2>/dev/null; }
old() { touch -t 202001010000 "$WTS/$1/.git"; }
row() { printf '%s\n' "$OUT" | grep -F -- "$1"; }
is() { row "$WTS/$1 " | grep -qE -- "^$2 "; }
why() { row "$WTS/$1 " | grep -qF -- "$2"; }

echo "worktree.sh list"
fresh
mkwt done; ship done
mkwt fresh
mkwt stale; old stale
mkwt dirty; ship dirty; echo more >> "$WTS/dirty/a.txt"
mkwt untracked; ship untracked; echo n > "$WTS/untracked/n.txt"
mkwt unpushed; commit "$WTS/unpushed" p.txt p "feat: local only"
mkwt open; commit "$WTS/open" o.txt o "feat: open"; git -C "$WTS/open" push -q origin open 2>/dev/null
mkwt squash; commit "$WTS/squash" s.txt s "feat: s1"; commit "$WTS/squash" s2.txt s "feat: s2"; git -C "$WTS/squash" push -q origin squash 2>/dev/null
git clone -q "$REMOTE" "$ROOT/other" 2>/dev/null; git -C "$ROOT/other" checkout -q uat
git -C "$ROOT/other" merge -q --squash origin/squash >/dev/null; git -C "$ROOT/other" commit -qm "squash"
git -C "$ROOT/other" push -q origin uat 2>/dev/null; git -C "$REPO" fetch -q
index_before="$(cksum "$(git -C "$WTS/done" rev-parse --git-dir)/index")"; touch "$WTS/done/a.txt"
run list
check "pushed and merged is finished" '[ $RC -eq 0 ] && is done finished'
check "a new worktree without commits is active" 'is fresh active && why fresh "no commits of its own"'
check "one without commits, a week old, is finished" 'is stale finished'
check "a modified file is active" 'is dirty active && why dirty "uncommitted"'
check "an untracked file is active" 'is untracked active && why untracked "uncommitted"'
check "a commit on no remote is active" 'is unpushed active && why unpushed "1 commit(s) on no remote"'
check "pushed but unmerged is active" 'is open active && why open "not merged"'
check "a squash merge is finished" 'is squash finished'
check "shows branch and commits behind the integration branch" 'row "$WTS/done " | grep -qF "[done]" && row "$WTS/stale " | grep -qE "behind [1-9]"'
check "does not list the main checkout" '! row "$REPO " | grep -qE "^(finished|active) "'
check "list does not rewrite the index" '[ "$index_before" = "$(cksum "$(git -C "$WTS/done" rev-parse --git-dir)/index")" ]'
run list --json
check "--json has path, branch, behind, class and reason" 'row "\"$WTS/dirty\"" | grep -qF "\"branch\":\"dirty\",\"behind\":" && row "\"$WTS/dirty\"" | grep -qF "\"class\":\"active\",\"reason\":\"uncommitted" && [ "${OUT:0:1}" = "[" ]'
PATH="$ROOT/oldshim:$PATH"
mkdir -p "$ROOT/oldshim"; cat > "$ROOT/oldshim/git" <<EOS
#!/usr/bin/env bash
[ "\$*" != "--version" ] || { echo "git version 2.37.1"; exit 0; }
exec "$(command -v git)" "\$@"
EOS
chmod +x "$ROOT/oldshim/git"; hash -r
run list
check "git older than 2.38: a squash merge is not detected" 'is squash active && is done finished'
PATH="${PATH#"$ROOT/oldshim:"}"; hash -r

fresh
export WT_MOUNT_ROOT="$ROOT/mnt"
mkdir -p "$ROOT/mnt/d"; D="$ROOT/mnt/d"
git -C "$REPO" worktree add -q -b win "$D/my win" origin/uat
git -C "$REPO" worktree add -q -b gone "$D/gone" origin/uat
# the links a Windows git would have written
printf 'D:/my win/.git\n' > "$REPO/.git/worktrees/my-win/gitdir" 2>/dev/null || printf 'D:/my win/.git\n' > "$REPO/.git/worktrees/my win/gitdir"
printf 'D:/nowhere/.git\n' > "$REPO/.git/worktrees/gone/gitdir"
printf 'gitdir: D:/repo/.git/worktrees/my win\n' > "$D/my win/.git"
run list
check "a worktree linked from the other side is other-side" 'row "D:/my win " | grep -qE "^other-side "'
check "one that exists on neither side is missing" 'row "D:/nowhere " | grep -qE "^missing "'
unset WT_MOUNT_ROOT

echo "worktree.sh clean"
# A finished worktree, a week old so it is past the new-worktree grace.
donewt() { mkwt "$1"; ship "$1"; old "$1"; }
there() { [ -f "$WTS/$1/$1.txt" ]; }
# kept <label> <name> <reason>: preview says why, --yes leaves every file.
kept() {
  local label="$1" name="$2" reason="$3" before
  run clean
  check "$label: preview gives the reason" 'row "$WTS/$name " | grep -qE "^keep " && why "$name" "$reason"'
  before="$(cd "$WTS/$name" && find . | sort | cksum)"
  run clean --yes
  check "$label: --yes leaves the folder and its files" 'there "$name" && [ "$before" = "$(cd "$WTS/$name" && find . | sort | cksum)" ]'
}

fresh
donewt one; mkwt open; commit "$WTS/open" o.txt o "feat: open"
run clean
check "without --yes only prints" '[ $RC -eq 0 ] && there one && row "$WTS/one " | grep -qE "^would remove " && has "--yes"'
run clean --yes
check "--yes removes finished ones only" '[ $RC -eq 0 ] && [ ! -e "$WTS/one" ] && [ -f "$WTS/open/o.txt" ]'
check "the branch is never deleted" 'git -C "$REPO" show-ref --verify --quiet refs/heads/one'
run clean --yes "$WTS/open"
check "an explicit path that is not finished is refused" '[ $RC -ne 0 ] && has "on no remote" && [ -f "$WTS/open/o.txt" ]'
run clean --yes "$REPO"
check "the main checkout is kept" '[ $RC -ne 0 ] && has "main checkout" && [ -f "$REPO/a.txt" ]'
run clean --yes "$ROOT/nope"
check "an unknown path is refused" '[ $RC -ne 0 ] && has "not a worktree"'
donewt two; donewt three
run clean --yes "$WTS/two"
check "an explicit path removes that one only" '[ $RC -eq 0 ] && [ ! -e "$WTS/two" ] && there three'
CWD="$WTS" run clean three --yes
check "a relative explicit path works" '[ $RC -eq 0 ] && [ ! -e "$WTS/three" ]'

fresh; donewt cwd; mkdir -p "$WTS/cwd/sub"
CWD="$WTS/cwd/sub" kept "current directory" cwd "current directory"
fresh; donewt lk; git -C "$REPO" worktree lock --reason "on a stick" "$WTS/lk"
kept "locked" lk "locked: on a stick"
fresh; donewt outer
git -C "$REPO" worktree add -q -b inner "$WTS/outer/node_modules/inner" origin/uat 2>/dev/null
kept "contains another worktree" outer "contains another worktree"
fresh; donewt bis; git -C "$WTS/bis" bisect start >/dev/null 2>&1
kept "bisect" bis "bisect"
for state in rebase-merge rebase-apply MERGE_HEAD CHERRY_PICK_HEAD REVERT_HEAD sequencer; do
  fresh; donewt op; g="$(git -C "$WTS/op" rev-parse --git-dir)"
  case "$state" in *HEAD) git -C "$WTS/op" rev-parse HEAD > "$g/$state" ;; *) mkdir "$g/$state" ;; esac
  kept "$state" op "in the middle of"
done
fresh; donewt au; git -C "$WTS/au" update-index --assume-unchanged a.txt; echo mine >> "$WTS/au/a.txt"
kept "assume-unchanged" au "assume-unchanged"
fresh; donewt sw; git -C "$WTS/sw" update-index --skip-worktree a.txt; echo mine >> "$WTS/sw/a.txt"
kept "skip-worktree" sw "skip-worktree"
fresh; donewt env; echo SECRET=1 > "$WTS/env/.env.local"
kept ".env absent in main" env ".env.local"
echo SECRET=2 > "$REPO/.env.local"
kept ".env differs from main" env ".env.local"
cp "$WTS/env/.env.local" "$REPO/.env.local"
mkdir -p "$WTS/env/node_modules/p"; echo x > "$WTS/env/node_modules/p/.env"; echo x > "$WTS/env/node_modules/p/t.db"
run clean --yes
check "same .env as main, and node_modules, do not keep it" '[ ! -e "$WTS/env" ]'
for db in data.db "my data.sqlite3" deep/x.sqlite; do
  fresh; donewt db; printf '*.db\n*.sqlite*\ndeep/\n' >> "$REPO/.git/info/exclude"
  mkdir -p "$WTS/db/deep"; echo rows > "$WTS/db/$db"; cp "$WTS/db/$db" "$REPO/" 2>/dev/null
  kept "ignored database $db" db "database"
done
fresh; donewt nest; printf 'vendor/\n' >> "$REPO/.git/info/exclude"; git init -q "$WTS/nest/vendor/repo"
kept "ignored nested repository" nest "another repository"

# session <name> <cwd as JSON text> <age in seconds>
session() {
  mkdir -p "$REPO/.git/agent-team/handoff"
  printf '{"branch":"x","cwd":"%s","first":"say \\"cwd\\":\\"/x\\"","requests":[],"updated":%s}' \
    "$2" "$(($(date +%s)-$3))" > "$REPO/.git/agent-team/handoff/$1.json"
}
fresh; donewt used; session s1 "$WTS/used" 3600
kept "a session an hour ago" used "session"
session s1 "$WTS/used" 90000
run clean --yes
check "a session older than 24 hours does not keep it" '[ ! -e "$WTS/used" ]'
fresh; donewt used; session s1 "$WTS/used-not" 60
run clean --yes
check "a session in a folder with a longer name does not keep it" '[ ! -e "$WTS/used" ]'

export WT_MOUNT_ROOT="$TMP/case $((N+1))/mnt"
fresh; mkdir -p "$ROOT/mnt/d"
git -C "$REPO" worktree add -q --no-track -b win "$ROOT/mnt/d/My Win" origin/uat; touch -t 202001010000 "$ROOT/mnt/d/My Win/.git"
session s1 'D:\\my win\\Sub' 60
run clean --yes
check "a Windows session (backslashes, any case) keeps a drive-mount worktree" '[ -f "$ROOT/mnt/d/My Win/a.txt" ] && has "session"'
rm "$REPO/.git/agent-team/handoff/s1.json"
run clean --yes
check "without the session it is removed" '[ ! -e "$ROOT/mnt/d/My Win" ]'
unset WT_MOUNT_ROOT

fresh; donewt wsl; session s1 '\\\\wsl.localhost\\Ubuntu'"$(printf '%s' "$WTS/wsl" | sed 's#/#\\\\#g')" 60
kept "a Windows session on a WSL folder" wsl "session"

fresh
export WT_MOUNT_ROOT="$ROOT/mnt"
mkdir -p "$ROOT/mnt/d"
git -C "$REPO" worktree add -q -b win "$ROOT/mnt/d/win" origin/uat
git -C "$REPO" worktree add -q -b gone "$ROOT/mnt/d/gone" origin/uat
printf 'D:/win/.git\n' > "$REPO/.git/worktrees/win/gitdir"; printf 'D:/nowhere/.git\n' > "$REPO/.git/worktrees/gone/gitdir"
run clean --yes
check "other-side and missing are left registered and on disk" '[ -f "$ROOT/mnt/d/win/a.txt" ] && [ -d "$REPO/.git/worktrees/win" ] && [ -d "$REPO/.git/worktrees/gone" ]'
run clean --yes D:/win
check "asked for by path, other-side is refused" '[ $RC -ne 0 ] && has "other-side" && [ -f "$ROOT/mnt/d/win/a.txt" ]'
unset WT_MOUNT_ROOT

fresh; donewt sub; donewt ok
cat > "$ROOT/failshim" <<EOS
#!/usr/bin/env bash
case "\$*" in *"worktree remove"*/sub) echo "fatal: cannot remove" >&2; exit 128 ;; *--force*) exit 99 ;; esac
exec "$(command -v git)" "\$@"
EOS
mkdir "$ROOT/shim2"; mv "$ROOT/failshim" "$ROOT/shim2/git"; chmod +x "$ROOT/shim2/git"
PATH="$ROOT/shim2:$PATH"; hash -r
run clean --yes
check "a failed removal is reported and the next one still happens" '[ $RC -ne 0 ] && has "cannot remove" && there sub && [ ! -e "$WTS/ok" ]'
PATH="${PATH#"$ROOT/shim2:"}"; hash -r

fresh; donewt genv; donewt gok; echo dirty >> "$WTS/genv/a.txt"
GIT_DIR="$REPO/.git" GIT_WORK_TREE="$REPO" run clean --yes
check "an inherited GIT_DIR is ignored" '[ -f "$WTS/genv/genv.txt" ] && [ ! -e "$WTS/gok" ]'

# Git for Windows takes a worktree away but leaves the folders that lead to a
# junction, such as a node_modules linked to the main checkout.
fresh; donewt left; donewt more
mkdir -p "$REPO/node_modules/pkg"; echo precious > "$REPO/node_modules/pkg/f"
mkdir "$ROOT/shim3"; cat > "$ROOT/shim3/git" <<EOS
#!/usr/bin/env bash
"$(command -v git)" "\$@"; rc=\$?
case "\$*" in "worktree remove "*)
  mkdir -p "\$3/mobile"; ln -s "$REPO/node_modules" "\$3/mobile/node_modules"
  case "\$3" in *more) echo mine > "\$3/mobile/file" ;; esac ;;
esac
exit \$rc
EOS
chmod +x "$ROOT/shim3/git"; PATH="$ROOT/shim3:$PATH"; hash -r
run clean --yes
PATH="${PATH#"$ROOT/shim3:"}"; hash -r
check "a leftover folder that only holds links goes too, not what they lead to" '[ ! -e "$WTS/left" ] && [ "$(cat "$REPO/node_modules/pkg/f")" = precious ]'
check "a leftover folder with a file in it stays and is reported" '[ -f "$WTS/more/mobile/file" ] && has "left behind"'

# GitHub deletes the branch after a squash merge, so its commits are on no
# remote, but the base holds the content and the local branch stays.
fresh; mkwt gonebranch; commit "$WTS/gonebranch" g.txt g "feat: g"; old gonebranch
mkwt nobranch; commit "$WTS/nobranch" g.txt g "feat: g again"; git -C "$WTS/nobranch" checkout -q --detach; old nobranch
git clone -q -b uat "$REMOTE" "$ROOT/other" 2>/dev/null; commit "$ROOT/other" g.txt g "squash of g"
git -C "$ROOT/other" push -q origin uat 2>/dev/null; git -C "$REPO" fetch -q
run list
if git merge-tree --write-tree HEAD HEAD >/dev/null 2>&1 || git -C "$REPO" merge-tree --write-tree HEAD HEAD >/dev/null 2>&1; then
  check "a squash merge whose remote branch is gone is finished" 'is gonebranch finished'
fi
check "the same commits without a branch to keep them are active" 'is nobranch active && why nobranch "on no remote"'

echo "worktree.sh repair"
fresh
export WT_MOUNT_ROOT="$ROOT/mnt"
mkdir -p "$ROOT/mnt/d"
git -C "$REPO" worktree add -q -b win "$ROOT/mnt/d/my win" origin/uat
git -C "$REPO" worktree add -q -b abs "$WTS/abs" origin/uat
git -C "$REPO" worktree add -q -b gone "$ROOT/mnt/d/gone" origin/uat
admin() { git -C "$1" rev-parse --git-dir; }
win_admin="$(admin "$ROOT/mnt/d/my win")"; gone_admin="$(admin "$ROOT/mnt/d/gone")"
printf 'D:/my win/.git\n' > "$win_admin/gitdir"; printf 'gitdir: D:/repo/.git/worktrees/%s\n' "${win_admin##*/}" > "$ROOT/mnt/d/my win/.git"
printf 'D:/nowhere/.git\n' > "$gone_admin/gitdir"; rm -rf "$ROOT/mnt/d/gone"
if $RELATIVE; then
  mkdir -p "$ROOT/shim"; cat > "$ROOT/shim/git" <<EOS
#!/usr/bin/env bash
case "\$*" in *"worktree repair -h"*) echo "usage: git worktree repair"; exit 129 ;; esac
exec "$(command -v git)" "\$@"
EOS
  chmod +x "$ROOT/shim/git"; PATH="$ROOT/shim:$PATH"; hash -r
  run repair
  check "old git: refuses, changes nothing, says what relative links cost" '[ $RC -ne 0 ] && printf "%s" "$OUT" | grep -qi "older than 2.48" && grep -q "^gitdir: D:/" "$ROOT/mnt/d/my win/.git"'
  PATH="${PATH#"$ROOT/shim:"}"; hash -r
  run repair
  check "converts links written by the other side to relative ones" '[ $RC -eq 0 ] && grep -q "^gitdir: \.\./" "$ROOT/mnt/d/my win/.git" && grep -q "^\.\./" "$win_admin/gitdir" && git -C "$ROOT/mnt/d/my win" status >/dev/null 2>&1'
  check "converts absolute links of this side too" 'grep -q "^gitdir: \.\./" "$WTS/abs/.git"'
  check "says older git cannot open the repository afterwards" 'printf "%s" "$OUT" | grep -qi "older than 2.48"'
  check "keeps the registration of a missing one" '[ -f "$gone_admin/gitdir" ] && grep -q "D:/nowhere" "$gone_admin/gitdir"'
fi
unset WT_MOUNT_ROOT

# `grep -q` leaves at the first match; with a lot still to come, the writer dies
# and pipefail turns the match into a failure.
fresh
for ((n = 0; n < 6000; n++)); do echo "$n" > "$REPO/z-a-file-with-quite-a-long-name-$n.txt"; done
git -C "$REPO" add .; git -C "$REPO" commit -qm "many files"; git -C "$REPO" push -q origin HEAD:uat 2>/dev/null
donewt big; git -C "$WTS/big" update-index --assume-unchanged a.txt; echo hidden > "$WTS/big/a.txt"
run clean --yes
check "a hidden change is seen in a repository with many files" '[ "$(cat "$WTS/big/a.txt" 2>/dev/null)" = hidden ] && has assume-unchanged'
fresh; mkwt busy; ship busy
log="$REPO/.git/logs/refs/heads/busy"; last="$(tail -1 "$log")"
for ((n = 0; n < 3000; n++)); do printf '%s\n' "$last"; done >> "$log"
run list
check "a merged branch with a long history of its own is finished" 'is busy finished'

echo; echo "passed: $PASS  failed: $FAIL"; [ "$FAIL" -eq 0 ]

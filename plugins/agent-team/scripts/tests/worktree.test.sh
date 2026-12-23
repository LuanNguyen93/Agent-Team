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
run() { OUT="$(cd "${CWD:-$REPO}" && bash "$WT" "$@" 2>&1)"; RC=$?; }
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

echo; echo "passed: $PASS  failed: $FAIL"; [ "$FAIL" -eq 0 ]

#!/usr/bin/env bash
# Tests for worktree.sh: new, list and repair.
set -u
. "$(dirname "${BASH_SOURCE[0]}")/worktree-testlib.sh"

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
check "old git: absolute paths, and says so" '[ $RC -eq 0 ] && has "absolute paths" && grep -qE "^gitdir: (/|[A-Za-z]:/)" "$WTS/feat-old/.git"'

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

# A layout whose main checkout git does not name.
fresh; git clone -q --separate-git-dir "$ROOT/meta.git" "$REMOTE" "$ROOT/apart" 2>/dev/null
CWD="$ROOT/apart" run new t1
check "refuses to create a worktree inside a git directory" '[ $RC -ne 0 ] && [ ! -e "$ROOT/meta.git/.claude" ]'

finish

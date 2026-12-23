#!/usr/bin/env bash
# Tests for worktree.sh clean: what it keeps, and why.
set -u
. "$(dirname "${BASH_SOURCE[0]}")/worktree-testlib.sh"

echo "worktree.sh clean"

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

finish

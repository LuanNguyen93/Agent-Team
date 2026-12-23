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

# Sessions keep working while clean runs: what decides a removal is read again
# after the one before it.
fresh; donewt a1; donewt b2; donewt c3; donewt d4; session s0 /elsewhere 60
record="$(sed "s#/elsewhere#$WTS/c3#" "$REPO/.git/agent-team/handoff/s0.json")"
mkdir "$ROOT/shim4"; cat > "$ROOT/shim4/git" <<EOS
#!/usr/bin/env bash
case "\$*" in "worktree remove "*/a1)
  "$(command -v git)" worktree lock "$WTS/b2"
  printf '%s' '$record' > "$REPO/.git/agent-team/handoff/s1.json"
  "$(command -v git)" worktree add -q -b late "$WTS/d4/node_modules/late" origin/uat 2>/dev/null ;;
esac
exec "$(command -v git)" "\$@"
EOS
chmod +x "$ROOT/shim4/git"; PATH="$ROOT/shim4:$PATH"; hash -r
run clean --yes
PATH="${PATH#"$ROOT/shim4:"}"; hash -r
check "a lock, a session and a worktree that appear between removals are seen" \
  '[ ! -e "$WTS/a1" ] && there b2 && why b2 locked && there c3 && why c3 session && there d4 && why d4 "contains another worktree"'

# Starting a process is what costs on Windows, so count them, not seconds. A
# stand-in cygpath makes Linux and macOS take the Git Bash path too.
SHIM="$TMP/count"; LOG="$TMP/launches"; mkdir "$SHIM"
for tool in git tr sed grep awk find date sort dirname cmp cat ls head cygpath; do
  real="$(command -v "$tool")" || real=""
  [ -n "$real" ] || continue
  printf '#!/bin/sh\necho %s >> "%s"\nexec "%s" "$@"\n' "$tool" "$LOG" "$real" > "$SHIM/$tool"
done
[ -e "$SHIM/cygpath" ] || cat > "$SHIM/cygpath" <<EOS
#!/bin/sh
echo cygpath >> "$LOG"
[ "\$1" != -m ] || shift
[ "\$1" != -f ] || exec "$(command -v cat)"
printf '%s\\n' "\$@"
EOS
chmod +x "$SHIM"/*
# counted - preview and print "<all launches> <cygpath launches>".
counted() {
  : > "$LOG"; PATH="$SHIM:$PATH"; hash -r; run clean; PATH="${PATH#"$SHIM:"}"; hash -r
  printf '%s %s' "$(grep -c . "$LOG")" "$(grep -c '^cygpath$' "$LOG")"
}
more() { for ((n = $1; n <= $2; n++)); do donewt "n$n"; echo A=1 > "$WTS/n$n/.env"; done; }
fresh; echo A=1 > "$REPO/.env"; session s1 /elsewhere/one 60; session s2 'D:\\\\elsewhere' 60
more 1 4; read -r all4 _ <<< "$(counted)"
more 5 8; read -r all8 cyg8 <<< "$(counted)"
more 9 16; read -r all16 cyg16 <<< "$(counted)"
OUT="launches: 4 worktrees $all4, 8 $all8, 16 $all16; cygpath: 8 $cyg8, 16 $cyg16"; RC=0
check "launches grow in step with the number of worktrees" '[ $(( (all16 - all8) / 8 )) -le $(( (all8 - all4) / 4 + 2 )) ]'
check "each worktree costs a bounded number of launches" '[ $(( (all16 - all8) / 8 )) -le 32 ]'
check "paths are converted in batches, not two at a time" '[ $(( (cyg16 - cyg8) / 8 )) -le 3 ]'
echo "  ($OUT)"

finish

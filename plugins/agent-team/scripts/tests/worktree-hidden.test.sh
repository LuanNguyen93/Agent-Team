#!/usr/bin/env bash
# Tests for worktree.sh clean: work that git status and the branches do not show.
set -u
. "$(dirname "${BASH_SOURCE[0]}")/worktree-testlib.sh"

echo "worktree.sh clean, hidden work"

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
# Git Bash copies instead of linking unless told otherwise.
[ -f "$WTS/left/mobile/node_modules/pkg/f" ] && [ ! -L "$WTS/left/mobile/node_modules" ] \
  || check "a leftover folder that only holds links goes too, not what they lead to" '[ ! -e "$WTS/left" ] && [ "$(cat "$REPO/node_modules/pkg/f")" = precious ]'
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

# Work that git status and the branches do not show.
fresh; git init -q "$ROOT/subsrc"; commit "$ROOT/subsrc" s s s
git -C "$REPO" -c protocol.file.allow=always submodule add -q "$ROOT/subsrc" sub 2>/dev/null
git -C "$REPO" commit -qm "add sub"; git -C "$REPO" push -q origin HEAD:uat 2>/dev/null
donewt sm; echo notes > "$WTS/sm/sub/notes.txt"
kept "files in a submodule folder that was never set up" sm "submodule"
rm "$WTS/sm/sub/notes.txt"; run clean --yes
check "an empty submodule folder does not keep it" '[ ! -e "$WTS/sm" ]'

fresh; donewt loose; git -C "$WTS/loose" checkout -q --detach; commit "$WTS/loose" lost.txt x "only here"
git -C "$WTS/loose" checkout -q loose
kept "a commit that only its HEAD log remembers" loose "no branch holds"
fresh; donewt mail; commit "$REPO" p.txt p "from a patch"
git -C "$REPO" format-patch -q -1 -o "$ROOT/patch"; git -C "$REPO" reset -q --hard HEAD~1
git -C "$WTS/mail" checkout -q --detach; git -C "$WTS/mail" am -q "$ROOT"/patch/*.patch 2>/dev/null
git -C "$WTS/mail" checkout -q mail
kept "a commit applied from a patch and then left" mail "no branch holds"
fresh; donewt two; git -C "$WTS/two" checkout -q -b second; commit "$WTS/two" t t "feat: t"
git -C "$WTS/two" commit -q --amend -m "feat: t, better"; git -C "$WTS/two" checkout -q two
run clean --yes
check "a commit amended on another branch, whose log keeps it, does not keep it" '[ ! -e "$WTS/two" ]'
fresh; mkwt amended; commit "$WTS/amended" a1 1 "feat: one"; git -C "$WTS/amended" commit -q --amend -m "feat: one, better"
ship amended; old amended
run clean --yes
check "an amended commit, which the branch's own log keeps, does not keep it" '[ ! -e "$WTS/amended" ]'

fresh; donewt link; echo KEY=1 > "$WTS/link/.env"
if ln -s "$WTS/link/.env" "$REPO/.env" 2>/dev/null && [ -L "$REPO/.env" ]; then
  kept "a main .env that is a link into the worktree" link ".env"
fi
fresh; donewt linkdir; mkdir "$WTS/linkdir/cfg"; echo KEY=1 > "$WTS/linkdir/cfg/.env"
if ln -s "$WTS/linkdir/cfg" "$REPO/cfg" 2>/dev/null && [ -L "$REPO/cfg" ]; then
  kept "a main folder that is a link into the worktree" linkdir ".env"
fi
if fresh && donewt bytes && printf x > "$WTS/bytes/$(printf 'caf\351.db')" 2>/dev/null \
  && printf '*.db\n' >> "$REPO/.git/info/exclude" && [ -z "$(git -C "$WTS/bytes" status --porcelain)" ]; then
  kept "an ignored database with a name in another encoding" bytes "ignored"
fi

# The session that finished the work is the one that cleans up.
fresh; donewt own; session me "$WTS/own" 60
CLAUDE_CODE_SESSION_ID=someone-else; export CLAUDE_CODE_SESSION_ID
kept "another session's worktree" own "session"
CLAUDE_CODE_SESSION_ID=me run clean "$WTS/own" --yes
check "a session may remove the worktree it worked in itself" '[ $RC -eq 0 ] && [ ! -e "$WTS/own" ]'
unset CLAUDE_CODE_SESSION_ID
# Antigravity names its session in another variable.
fresh; donewt agy; session conv-1 "$WTS/agy" 60
ANTIGRAVITY_CONVERSATION_ID=conv-2 run clean "$WTS/agy" --yes
check "another Antigravity conversation's worktree is kept" '[ $RC -ne 0 ] && there agy && has "session"'
ANTIGRAVITY_CONVERSATION_ID=conv-1 run clean "$WTS/agy" --yes
check "an Antigravity conversation may remove the worktree it worked in itself" '[ $RC -eq 0 ] && [ ! -e "$WTS/agy" ]'
fresh; donewt esc; session s1 'D:\\work\\uat' 60
run clean --yes
check "a folder called uat is not read as an escape" '[ ! -e "$WTS/esc" ]'
fresh; donewt esc; session s1 '/w/\u00e9' 60
kept "a session path that cannot be decoded" esc "cannot be read"
fresh; donewt norec; run clean
check "says so when there are no session records to go by" 'has "No session records"'

finish

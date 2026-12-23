---
name: parallel-work
description: Keep sessions that work on one repository at the same time out of each other's way - one worktree per task, current with the integration branch, separate ports and compose projects, and cleanup after the merge.
when_to_use: Starting a task in a repository where other sessions or worktrees may be active, and before testing or merging there. Do NOT use for a small fix in a repository only one session uses.
---

# Parallel work

Other sessions change this repository while you work. `<base>` below is the
integration branch as `worktree.sh new` prints it after `Base:`, for example
`origin/develop`.

## Before building

**One task, one worktree, one branch.** A shared folder mixes uncommitted
changes, so a test run or a commit picks up another session's half-done work.

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/worktree.sh" new <branch>
```

Leave the main checkout alone: other sessions read it and may be working in it.
Already in a worktree made for this task, as a dispatched subagent usually is?
Stay there.

**See what the other sessions are doing**, so you do not redo or undo it:

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/hook.sh" handoff
```

Work listed there as unfinished belongs to a session that was cut off. Take it
over only when the person asks, with the `takeover` skill.

**Search the default branch as well as `<base>` for the feature** before
building it. The default branch can hold work that the integration branch
lacks, and a search of your own checkout will not find it.

## While working

**Keep branches short.** Every commit that lands elsewhere is a conflict you have not met yet.

**Files everyone edits** - string tables, route lists, startup files, numbered
migrations - are where branches collide. Keep the edit there small and land it
early. Take the next migration number from the updated `<base>`, or two
branches claim the same one.

**Running the app beside another session:** give each worktree its own ports
and its own compose project name (`docker compose -p <name>`), or one session
ends up testing the other's build. Do not stop containers you did not start.
A fixed `container_name` in the compose file defeats the project name: report
it rather than work around it.

## Before testing and before the PR

**Merge `<base>` into your branch, then run the final tests.** A green run on a
stale branch says nothing about what will exist after the merge.

```bash
git fetch origin
git merge <base>
```

## After the merge

**Remove your own worktree**, or finished folders pile up until nobody knows
which still hold work. Run it from outside that worktree:

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/worktree.sh" clean <path> --yes
```

It says why when it refuses: settle that, do not reach for `git worktree
remove`. Ignored files such as build output go with the folder.

Leave other worktrees alone unless the user asks. `worktree.sh list` shows them.

**Never run `git worktree prune` where Windows and WSL share the folder.** Each
side records paths in its own form (`D:/...`, `/mnt/d/...`), so pruning on one
drops the worktrees made on the other.

## Setup to recommend, never to do silently

It is the user's git configuration, so suggest it and let them run it, on each
side:

```bash
git config --global worktree.useRelativePaths true
```

Worktrees that the harness creates are then safe across both sides too. It
needs git 2.48 or newer, and older git cannot open a repository that has such a
worktree.

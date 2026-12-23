# ADR-0012: One worktree per task, taught by a skill and backed by a script

- **Status**: accepted
- **Date**: 2026-12-23
- **Deciders**: user (runs many sessions at once and could no longer manage the result)
- **Builds on**: ADR-0009, ADR-0011

## Context

The owner runs many Claude sessions at once, on Windows (Git Bash) and in WSL,
on the same folders. Measured in one of their projects:

- About 440 `git worktree add` commands against about 75 removals: 56 of 65
  worktree folders were finished or empty.
- Branches were up to 894 commits behind the integration branch, and all of
  them conflicted on return.
- The default branch held a 42-commit feature that the integration branch
  lacked, so an agent branching from the integration branch built a second
  version of it.
- 18 worktrees had lost their links. Windows stores `D:/...` and WSL stores
  `/mnt/d/...`, so `git worktree prune` on one side drops the other's.

`git worktree add --relative-paths` (git 2.48+) was verified to work on both
sides.

## Decision

- **A `parallel-work` skill** holds the rules: one task, one worktree, one
  branch; look at the other sessions and the default branch before building;
  merge the integration branch before the final tests; own ports and compose
  project; remove your own worktree after the merge. The implementers, the
  workflow router and `/ship` point to it.
- **A script, `scripts/worktree.sh`,** does the mechanical part (`new`, `list`,
  `clean`, `repair`). It branches from the latest integration branch, named by
  `integrationBranch` in `.agent-team.json`, uses relative paths where git can,
  warns about commits the default branch has and the base lacks, and never
  prunes.
- **Changing git configuration is left to the user.** The skill recommends
  `worktree.useRelativePaths` so that worktrees the harness creates are safe on
  both sides too.

**The hook kernel half** is built on a separate branch. It blocks a
`git worktree prune` that would drop the other side's worktrees, warns when two
sessions edit the same file, and notes at session start when the checkout is 50
or more commits behind. `AGENT_TEAM_ALLOW_PRUNE=1` lifts the block;
`AGENT_TEAM_SKIP_PARALLEL=1` silences the warnings and the note.

## Alternatives rejected

- **Blocking or rewriting every `git worktree add`.** The harness and other
  tools create worktrees for their own reasons. Refusing or altering those
  commands would break work that does no harm, to prevent damage that happens
  later, at pruning.
- **Setting `worktree.useRelativePaths` automatically.** It is the user's own
  configuration, and git older than 2.48 cannot open a repository that has a
  relative worktree. Only the user knows which tools read their repositories.

## Consequences

- A skill is advice. A session that does not load it, or ignores it, still
  leaves folders behind and branches stale.
- A worktree made with relative paths cannot be opened by git older than 2.48.
- On older git the script falls back to absolute paths and says so: the other
  side then sees that worktree as missing.
- Cleanup stays a deliberate step. Existing leftovers go only when the user
  asks for it.
- The kernel block applies to commands a session runs. A prune typed in a
  terminal is not seen by it.

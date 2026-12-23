# ADR-0011: Sessions hand off through the project's git directory

- **Status**: accepted
- **Date**: 2026-12-23
- **Deciders**: user (asked not to re-explain the work after every switch)
- **Builds on**: ADR-0009

## Context

The owner runs Claude Code on Windows and in WSL on one PC, on the same folders
(`D:\...` and `/mnt/d/...`). Each side keeps its own history, so every switch
starts with explaining the work again. Both see the project's `.git` directory.

## Decision

- **`Stop` writes one record per session** to
  `<common git dir>/agent-team/handoff/<session>.json`: environment, directory,
  branch, the first and last three typed requests, the closing reply (clipped)
  and the transcript path. One file per session means no locking.
- **The common git directory**, so linked worktrees hear each other. A worktree
  records the path to it in the form of the side that created it, so `D:\x` and
  `/mnt/d/x` are translated into each other.
- **Other sessions are told by hooks.** `SessionStart` lists the three latest of
  the last seven days. `UserPromptSubmit` passes on changes, at most once in
  five minutes. Both frame it as background, not instructions.
  `hook.sh handoff` prints the week's records in full.
- **Headless runs are not recorded**, or they would crowd out the person's own.
- **Records are deleted after 30 days.**

## Trade-offs

- Whatever the user types, including a secret, is copied into
  `.git/agent-team/handoff`. It is local and never pushed.
- A record is what a session said, not what is true now. Readers are told to
  check the current code.
- A turn that ends without a `Stop` (interrupted, or the process is killed)
  is recorded only with the next one that does.
- Antigravity sessions are not recorded.
- Another machine, such as a Mac, is not covered.

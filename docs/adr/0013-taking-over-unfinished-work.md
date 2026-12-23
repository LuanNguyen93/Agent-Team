# ADR-0013: A session that is cut off leaves its work to be taken over

- **Status**: accepted
- **Date**: 2026-12-23
- **Deciders**: user (asked whether one service can go on when another runs out of quota)
- **Builds on**: ADR-0011

## Context

Claude Code on Windows, Claude Code in WSL and Antigravity have separate quotas
and work on the same folders. When a limit ends a turn, Claude Code runs
`StopFailure` instead of `Stop` (observed on 2.1.302), so ADR-0011 recorded
nothing of that turn: the request being worked on was exactly what was lost.

## Decision

- **The request is recorded when the turn starts**, as `open` in the session's
  record, and dropped when the turn ends. A harness that dies without running
  any hook therefore still leaves it.
- **`StopFailure` adds** why it stopped, what the harness said (the time the limit
  resets is in it) and the last thing the model said. Antigravity's `Stop` does
  the same when its reason is an error or a limit.
- **Taking over is asked for, never automatic.** Other sessions are told that
  the work exists; `/takeover` picks it up. A note that started work would have
  two tools edit one folder on a wrong guess.
- **One taker.** `handoff --take` creates `<session>.taken` exclusively. The first
  session is told once when it comes back, so it does not do the work again.
- **Cut-off work is carried forward.** A person types "continue" while the limit
  still holds, and a taker can run out too. So a turn that starts over cut-off
  work, or takes it, keeps what came before it (`open.before`, at most three).
- **The state of the code is not recorded.** Both see the same folder, so the
  taker reads `git status` and `git diff`, which cannot be out of date.
- **Approvals are not carried over.** The taker asks again before a merge or
  anything else that needed one.

## Trade-offs

- With no end recorded, a session may be running or dead. It is listed as such,
  with its last activity, and the taker has to ask.
- Whether the person stopped a turn is read from its transcript. Windows cannot
  read one under a WSL home, so there it shows as possibly still running.
- A longer copy of the request (up to 4,000 characters) sits in `.git`.
- Whether Antigravity runs `Stop` when its own quota ends is not observed. The
  record from the start of the turn covers the case where it does not.
- It needs one disk. Another machine sees nothing.

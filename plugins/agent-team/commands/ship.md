---
description: Run quality gates, review on fresh context, verify against the running app, commit atomically, then push, open the PR and merge as far as the user's instructions say.
argument-hint: [optional scope note]
disable-model-invocation: true
---

Take the current change through to a commit, and on to the PR and merge when the
user's own instructions ask for them. Scope note: **$ARGUMENTS**

**First check:** if this work, or anything else on this branch, was built in
`VIBE` mode and not hardened, stop.
Say it must be hardened first, with `/agent-team:build`.

Run these in order. **A failure stops the line** — report it and stop rather than
working around it.

1. **`qa-verifier`** — run the project's own gates in order (typecheck, lint,
   test, build) and drive the running app if it has a UI. Absent gates are
   reported as absent, never substituted with an invented command.
2. **`reviewer`** — on fresh context, against both axes: the stated acceptance
   criteria, and engineering soundness.
3. **Resolve blocking findings.** Route defects to `debugger` for root cause.
   Do not weaken assertions or add suppressions to clear a gate.
4. **Commit** — on a new branch if the current one is the default branch. One logical change per commit, with every gate green. Say what
   changed and why; the diff already shows how. No tool attribution in the
   message: no `Co-Authored-By` naming an AI or its vendor, no "generated with"
   line, no emoji badge. `quality-gates` → Atomic commits has the reasoning.

5. **Push, PR, merge** - as far as the user's own instructions say. Finishing
   steps in `CLAUDE.md` are a standing request: follow them without asking
   again, and stop where they stop. With no such instruction, do not push
   unless the user asks. Before opening a PR, read `conflictsWithBase` from the
   `pr-create` skill's gather step: `true` means merge the base in and re-run
   the gates first; `null` means not checked, not clean. After a merge, run
   `"${CLAUDE_PLUGIN_ROOT}/scripts/pr-sync.sh"` to see which of your other PRs
   it left behind or in conflict, then clean up the worktree per `parallel-work`.
   Its exit code reports what it found (4: clean updates are waiting, 2: a
   conflict, 3: something not checked), not a failed gate.

6. **Production launch / cutover (when requested)** — if the user is preparing a
   public launch, store submission, rebrand, or production domain cutover, load
   `product-launch` and run its preflight checklist (`references/preflight.md`),
   `${CLAUDE_PLUGIN_ROOT}/scripts/sweep.py`, `${CLAUDE_PLUGIN_ROOT}/scripts/parity.py --require-must-haves`, and
   `${CLAUDE_PLUGIN_ROOT}/skills/product-launch/scripts/listing.py`.

Report the gate table, the review outcome, the commit, and the PR and whether it
is merged, when there is one.

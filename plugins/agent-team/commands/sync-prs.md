---
description: Bring your open pull request branches up to date after a merge - a read-only report first, then local merge commits, parents before children. The script never pushes, retargets or merges a pull request.
argument-hint: [--branch <name> [--base <target>]] [--accept-removed] [--apply]
disable-model-invocation: true
---

Sync the open PR branches in this repository. Arguments: **$ARGUMENTS**

1. **Report first.** Run `"${CLAUDE_PLUGIN_ROOT}/scripts/pr-sync.sh"` without
   `--apply`, passing `--branch` if one was given, and show the result as it is.
   Exit codes: 0 nothing to do, 4 clean updates waiting, 2 a conflict, 3
   something could not be checked or was left alone, 1 usage or environment.
   Anything reported as not checked, `unknown` or `skipped` is not current: say
   so.
   A branch with no PR yet is not in the list: check it with
   `--branch <name> --base <target>`. The same report and `--apply` then cover
   that one branch.
2. **Apply** only when the user asks (`--apply` is in the arguments, or they say
   so now) or their standing instructions allow it:
   `"${CLAUDE_PLUGIN_ROOT}/scripts/pr-sync.sh" --apply`. It merges into local
   branches only. It leaves a dirty or diverged branch alone: report it, and do
   not stash, reset or discard anything to get past it.
3. **Two statuses are the user's call** (exit 3). Show the lines as printed.
   - `parent-reverted`: work this branch carries from a merged parent is no
     longer in the target (reverted, removed or moved), so nothing was merged.
     Offer the choices the report lists and act only on the one the user picks;
     `--accept-removed` is one of them, never a default.
   - `confirm:`: the base was merged and is still on origin, and it cannot be
     told whether it was a stacked parent or a long-lived branch. Never retarget
     on a `confirm:` line without the user's answer.
   A `note:` line says a base was taken for a long-lived branch and the PR was
   left on it.
4. **A conflict** (exit 2) is left in progress in the worktree it names. Resolve
   it by `parallel-work` -> `references/merge-repair.md`. Where the same logic
   was changed two ways, stop and ask. Commit, then run the script again; it
   continues with the branches after it.
5. **Gates.** In each synced worktree run the project's gates
   (`"${CLAUDE_PLUGIN_ROOT}/scripts/run-gates.sh"`). A merge without a conflict
   can still break. A red gate means no push.
6. **Push and retarget** your own branch and PR, as far as the user's standing
   instructions allow: an ordinary `git push`, with the printed command. Then
   run the printed `retarget:` command, only once the parent is confirmed merged.
   Never force-push and never merge a PR from here.
7. Remove a sync worktree with the printed `git worktree remove` after its push.

Report per PR: its status, whether the gates ran and passed, and what was pushed
or is still waiting.

# Repairing a PR after something else merged

Start with `pr-sync.sh`: an agent runs it by the path the `parallel-work` skill
names, a user types `/agent-team:sync-prs`. It only reads unless given
`--apply`; with it, the script makes local merge commits, parents first, and
never pushes. On a conflict it exits 2 with the merge in progress: resolve and
commit it, then run it again, or undo it with `git merge --abort`. A plain
`git merge <base>` is not enough for a child of a squash-merged parent.

A branch with no PR yet is given as `--branch <branch> --base <target>`: the
report and `--apply` then cover that one branch. `pr-create.sh` prints this
command when it refuses a conflict with the base.

## Two lines are the user's call

Both exit 3. Show them as printed, ask, and do nothing to that PR until the user
answers.

- `parent-reverted`: work the branch carries from a merged parent is no longer in
  the target. Nothing was merged. The report lists the choices; `--accept-removed`
  is one of them, never yours to add.
- `confirm:`: the base was merged but may be a long-lived branch. This line is not
  the confirmation that lets you retarget.

## Resolve by kind

Read both sides and what each change was for before editing.

| Case | Action |
|---|---|
| Both added list items | keep both, keep the sort order, check duplicates and separators |
| Count or other derived value | recompute it from the source |
| Lockfile or generated file | take the base's, then rerun the generator |
| Migration number | renumber yours; never edit a merged one |
| Version | set it above the base's; with change fragments, leave it alone and keep every fragment |
| Same logic changed two ways | stop and ask; do not pick a side or blend them |

The last row is asked in the question shape of `handoff-contract` →
`references/decisions.md`, "Ask or decide". A subagent returns that block to its
dispatcher.

## A clean merge can still be wrong

Git takes identical edits without a word: two PRs that write the same version
number, or the same hand-written count, merge cleanly and the value is now one
step short. So after every merge, conflicted or not, recompute the derived
values from their sources and compare the version with the base's. A renamed
function with a new caller merges cleanly too, which is what the gates are for.

## Finish

1. Search the tree for `^<<<<<<< `; nothing may match.
2. Run the project's gates on the merged result.
3. Push.

## Who does what

- Scripts fetch and create local commits; `pr-sync.sh` never pushes, retargets
  or merges a PR.
- An agent may push its own sync commit with an ordinary push.
- An agent may retarget its own PR once the parent is confirmed merged: a printed
  `retarget:` line, and no `confirm:` line for that PR.
- It never merges a PR or force-pushes under this rule. Merging follows the
  user's own merge rule.

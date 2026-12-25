# Cutting work into pull requests

Decide this while planning, before any branch exists. A conflict found after two
PRs are open costs a sync, a re-run of the gates and often a second review.

## Cut the work

Take the pieces two at a time, using the paths the plan names. Assign the hot
files first (below), then ask in order; the first yes wins.

1. Are they the backend and frontend halves of one contract? **One PR**.
2. Does B need A's code? **Stack** B on A, or open B after A has merged.
3. Do both edit the same file? **One PR**, or a **stack** if together they are
   too big to review.
4. Otherwise: **Independent PRs**.

## Defaults

- One feature is one PR.
- A stack is at most 3 deep: each level costs one more sync per merge.
- Subagents do not open PRs; the dispatcher integrates their work and opens them.
- Each PR of a set says `Merge after #n` or `Independent`.
- Opening a PR that conflicts with an open one is blocked when both target the
  same base. Either stack on it, or declare the order with `pr-create.sh --after <n>`.

## How each is merged

- Independent PRs may be squash-merged.
- A PR in a stack is merged with a merge commit, bottom first. Squashing a
  stacked parent makes the child conflict until it is synced.
- Avoid "rebase and merge": it cannot take the sync merge commits.

These say how to merge, not who may: that follows the user's own merge rule.

## Hot files

A hot file is one that unrelated changes all have to edit. Find them in the
history of the base branch, then add any from the list below that the project
has:

```bash
git log -200 --no-merges --name-only --pretty=format: origin/<base> | sed '/^$/d' | sort | uniq -c | sort -rn | head -20
```

| Hot file | What to do |
|---|---|
| Lockfile or other generated file | regenerate with its tool, never hand-merge |
| Numbered migration | name by timestamp where the tool allows; else take the next number from the updated base |
| Route or dependency-injection registry | one piece owns the edit |
| Barrel index (a file that re-exports a folder) | one piece owns the edit |
| Translation catalogue | one piece owns the edit |
| Deploy list (services, jobs, environment variables) | one piece owns the edit |
| Version number | keep it out of feature PRs where releases allow: a change fragment, or a bump at release |
| Count or other derived value | derive it from the source instead of writing it |

Where one piece must edit a hot file, keep the edit small and land it early.

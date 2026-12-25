---
name: pr-create
description: Open a pull request from the current branch with one gather call and one create call, on GitHub (gh), GitLab (glab) or Azure DevOps (az) as detected from origin. Resolves the base branch, refuses unsafe states (default branch, unpushed or stale branch, suspicious commit range), and writes the description with pr-description.
when_to_use: The user says create a PR, open a PR, raise the MR, ship this, or my branch is ready. Do NOT use to commit, push, rebase, or tidy the branch first - it turns work that already exists into a PR.
---

# Creating a pull request

Two scripts, two calls. Everything else is reading their output and writing
prose. Do not pad the sequence with `git log` / `git diff` / `git status` -
the gather call already answered those, and every extra call is a turn that
re-reads this whole context.

Both scripts take `--repo <path>`, so the current directory never has to
change. Invoke them by absolute path under the plugin root:
`${CLAUDE_PLUGIN_ROOT}/scripts/`.

## 1. Gather - one read-only call

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/pr-gather.sh" --repo .
```

One JSON object: `provider`, `currentBranch`, `baseBranch`, `defaultBranch`,
`hasUpstream`, `aheadOfUpstream`, `behindUpstream`, `aheadCount`,
`issueIds`, `commits`, `diffStat`, `numstat`, `totals`, `diff` (capped,
`diffTruncated` says when), `template`, the conflict facts `baseFetched`,
`behindBase`, `conflictsWithBase`, `conflictFiles`, `prListStatus`,
`prListError`, `stackedOn`, `openPrOverlaps`, `openPrUnchecked`, and the four
flags at the top of the table below.

Show the user a one-line summary - branch → base, commits, files, provider -
and then **settle these before writing a word** - stop unless the row says to go on:

| flag | meaning | do |
|---|---|---|
| `onDefaultBranch` | there is no feature branch | tell the user; do not work around it |
| `largeRange` (> 30 commits) | almost always a wrong base, not a big story | confirm the base, or pass `--base-branch` |
| `dirty` | uncommitted work the PR would not contain | say so; the user decides |
| `baseMissing` | `origin/<base>` does not exist | `--base-branch` explicitly |
| `conflictsWithBase: true` | `conflictFiles` clash with `origin/<base>` | `git merge origin/<base>`, resolve, commit, push; or open it as `--draft`. A branch built on a squash-merged PR: run `"${CLAUDE_PLUGIN_ROOT}/scripts/pr-sync.sh" --repo . --branch <branch> --base <base>`, which only reports; adding `--apply` merges. The user's way is `/agent-team:sync-prs` |
| `behindBase` > 0, no conflict | the base moved | say by how much; go on |
| `stackedOn` | built on that open PR; never set on a long-lived branch | pass `--target-branch <its branch>`, and gather again with `--base-branch <its branch>`; or, to keep the base and with the user's say-so, `--after <n>` |
| `openPrOverlaps` with `conflicts: true`, its `base` other than yours | they meet only when one base reaches the other | name the PR, its base and files; go on; never merge that branch in |
| `openPrOverlaps` with `conflicts: true`, same `base` | merging both will clash | stack on it (`git merge origin/<its branch>`, target its branch) or, with the user's say-so, `--after <n>` |
| `openPrOverlaps` with `conflicts: false` | same files, merges clean today | name the PR and files; go on |
| `openPrUnchecked` not empty | those PRs could not be compared | say which; they are not known to be clean |
| `prListStatus` not `ok` | open PRs were not read (`prListError` says why) | say so; go on |

`null` means **not checked**, never clean; `[]` means checked, none. So
`stackedOn: null` is "none" only when `prListStatus` is `ok`. `prListError`
with `prListStatus: ok` means the list was cut off and may be incomplete.
`baseFetched: false` means the answers come from refs that may be stale.

`prReady: false` with none of those set means there is nothing to open. Say
so and stop; that is the normal state after a merge, not a failure.

Opening a PR is outward-facing and hard to take back. Confirm branch, base and
provider with the user once, here, before anything is created. When the user's
own instructions already ask for the PR as a finishing step, that is the
confirmation: state the three in one line and go on. The stops in the table
above still apply.

## 2. Title

`{type}({scope}): {description}` - Conventional Commits. Type from the
commits when they are conventional, inferred from the diff when they are not.
Scope is the area *inside* the repo, never the repo name. Under 72
characters, lowercase after the colon, no trailing period. Put the issue id
in the title when there is one (`feat(auth): add refresh flow (#42)`) so the
PR and the issue are visibly one unit of work.

## 3. Description

Fill the `template` the gather call returned - the repo's own when it has
one, otherwise the fixed template from `pr-description`. Load
`pr-description` for what goes in each section and the rules that do not
bend: every claim backed by the diff or this session's gate output, explicit
`n/a - reason` instead of a missing section, no checkbox ticked that was not
checked. Two rules that come from the gather output specifically:

- `diffTruncated: true` → say the description covers a truncated diff rather
  than guessing at the rest.
- File counts match `numstat`. Do not describe a test you cannot point at.

Keep it under ~2,000 characters; when trimming, cut prose summary first, then
change bullets, then file rows - never a heading. Show the user the title and
body, then write the body to a scratch `.md` file for the create call.

## 4. Push, if needed

The create script refuses to run from a branch that is ahead of, behind, or
without an upstream - a PR built from a stale remote reviews code nobody can
see. When `hasUpstream` is false or `aheadOfUpstream > 0`, push first
(`git push -u origin <branch>`), with the user's say-so. A push step in their
`CLAUDE.md` is that say-so.

## 5. Create

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/pr-create.sh" --repo . \
  --title "feat(auth): add refresh flow (#42)" \
  --description-file /path/to/body.md \
  --issues 42            # GitHub/GitLab: "Closes #42"; Azure: --work-items
  [--draft] [--reviewers a,b] [--target-branch x] [--after 3,4] [--dry-run]
```

Provider comes from `origin`: `github.com` → `gh pr create`, `gitlab` →
`glab mr create`, `dev.azure.com` / `visualstudio.com` → `az repos pr create`
with explicit `--organization/--project/--repository`, never `az`'s
auto-detection (a stale `az devops configure` default lands the PR in the
wrong project and reports success). Use `--dry-run` whenever anything about
the target looks uncertain; it prints the exact command and exits.

The create call checks again, `--dry-run` included, and exits 1 when the
branch conflicts with `origin/<target>` (`--draft` only warns), is stacked on
an open PR that is neither the target nor named in `--after`, or conflicts
with an open PR not named in `--after`. A long-lived branch (integration or
default branch, `main`, `uat`, `release/*` and the like) is never stacked. `--after <n[,n]>` adds `Merge after #n.` to the body: it records
a merge order, it resolves nothing. Relay every `Warning:` and `NOT checked:`
line it prints.

Merge advice to pass on: a PR in a stack is merged with a merge commit, an
independent one may be squashed; avoid "rebase and merge".

Report the PR URL. One repo, one PR; if the user has several repos to ship,
do them one at a time and report as you go so a failure halfway is obvious.

## When it fails

Name what is missing; do not retry blind.

- CLI not authenticated → `gh auth login` / `glab auth login` / `az login`
  or `AZURE_DEVOPS_EXT_PAT`.
- "behind upstream" → `git pull --rebase`, re-run. "ahead" → push, re-run.
- "cannot tell the hosting provider" → the remote is self-hosted or unusual;
  tell the user and offer the dry-run command to adapt by hand.
- "is this repo's default branch" → the work is not on a feature branch.
  Check out the right one; never pass `--target-branch` to get around it.
- "conflicts with" or "is stacked on" → do what the message and the table in
  step 1 say. Do not add `--after` just to get past it without the user's
  say-so.

## What this skill does not do

Commit, amend, merge, rebase, force-push, or edit code to make the PR look tidier.
Run the gates - that is `/ship` and `quality-gates`, before this. Track
sprint or story status in any tracker; that belongs to whatever owns the
tracker.

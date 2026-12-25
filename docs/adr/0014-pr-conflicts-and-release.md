# ADR-0014: Open pull requests must not conflict, so the version is bumped on main

- **Status**: accepted
- **Date**: 2026-12-25
- **Deciders**: user (reported that once one PR merges, the others conflict)
- **Builds on**: ADR-0012

## Context

Agents open several pull requests at once. When one merges, the others conflict.

Observed in this repository on 2026-12-25:

- Six PRs were open: #32 into `main`, and a stack of #33 into `main` with #34 to
  #37 each on the one before. #32 was squash-merged and #33 became conflicting.
- The conflict git reported was in `agents/ux-designer.md`: both PRs appended a
  skill to the end of the same list and edited the same sentence.
- One conflict git did not report: both PRs set the version to `0.17.0`. The
  same value on both sides merges cleanly, and two different contents would
  have shipped under one version.
- The plugin shipping test made every PR that changed the plugin edit that
  version line, so every pair of open PRs collided there.
- Other lines were edited by nearly every PR, such as the hand-written skill
  count in the README and its list with several names on a line.
- A squash-merged parent leaves its original commits in the child's history, so
  the child conflicts with `main` although nothing in it changed.
- The PR scripts reported nothing about the base branch or about other open
  PRs, and nothing updated the remaining PRs after a merge.

## Decision

- **A change adds a fragment, not a version.** It adds `changes/<slug>.md`.
  After it lands on `main`, `.github/workflows/release-plugin.yml` runs
  `tools/release.sh`, which makes one version bump from the pending fragments
  and commits it. A branch either adds a fragment or changes the version, never
  both. The owner chose this on 2026-12-25.
- **No line that every change edits.** The README lists one skill per line,
  sorted, with no total, and a test compares the list with the directories.
- **A PR that would conflict with an open PR is refused at creation.**
  `--after <n>` is the stated way through: it records the merge order in the
  PR body.
- **Open PRs are updated after a merge by merge commits**, parents before
  children. Nothing is rebased or force-pushed.
- **Independent PRs are squash-merged; stacked PRs are merged with merge
  commits.**

## Alternatives rejected

- **A version bump in every PR, plus a check that it is greater than the one on
  `main`.** It catches two PRs choosing the same number, but every open PR still
  edits the same line, and a stack is renumbered whenever anything lands under
  it.
- **Fragments with a release run by hand.** Merged work would reach nobody until
  someone remembered to release it.
- **`merge=union` in `.gitattributes`.** It can duplicate lines or break syntax
  without saying so, and the host's mergeability check is assumed to ignore it.
- **Rebasing open branches and force-pushing.** It rewrites history that has
  been reviewed and that other sessions and worktrees may hold, and every
  update would need the owner to allow a force-push.

## Consequences

- The release workflow has not been run on GitHub yet.
- `main` had no branch protection or ruleset on 2026-12-25. If one is added, it
  may reject the bot's push. The job then fails,
  the fragments stay on `main`, and `tools/release.sh` is run by hand. It only
  edits files, so its result still has to be committed and landed.
- Between a merge and its release, `main` holds content under a version that
  installations already have.
- A PR can no longer state which version will carry it.
- A repository that merges by rebasing cannot take the sync merge commits.
- A synced child PR still lists its merged parent's commits; its diff is right.
- A merge made on the web updates no other PR until someone runs
  `/agent-team:sync-prs`.
- Two sessions that have neither pushed nor opened a PR cannot see each other,
  and a clash that merges cleanly shows only when the gates run afterwards.

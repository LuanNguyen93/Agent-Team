# Unreleased changes

A pull request that changes anything under `plugins/agent-team/` (tests aside)
adds one file here, `changes/<slug>.md`, named after the change:

    bump: patch

    What a user of the plugin gets, in a sentence or two.

Line 1 is exactly `bump: patch`, `bump: minor` or `bump: major`; at least one
line of summary follows. Do not edit the version in `plugin.json` in a pull
request. On `main`, `tools/release.sh` turns these files into one version bump.
`bash tools/release.sh --dry-run` shows what that would be.

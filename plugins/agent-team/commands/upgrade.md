---
description: Verify quality gates, sync upstream changes, and self-upgrade Agent Team across Claude Code, Antigravity, and Codex.
argument-hint: [--pull] [--skip-tests] [--force]
---

Run self-upgrade and synchronization for Agent Team: **$ARGUMENTS**

Run `${CLAUDE_PLUGIN_ROOT}/scripts/upgrade.sh $ARGUMENTS`. It:

1. runs the quality gates when started from the Agent-Team repository, and
   changes nothing if they fail (the installed plugin cannot run them);
2. refreshes the `agent-team` marketplace and updates the Claude Code plugin at
   user scope, and at project scope when installed in the current project;
3. builds the Antigravity edition, only when `~/.gemini` exists;
4. exports the skills to Codex.

The Antigravity edition cannot run it: there, say to run it from the Agent-Team
repository or the Claude Code plugin.

Report the script's final summary as it is, per platform: the version, what was
skipped and why, and what failed. A non-zero exit is a failed upgrade. Pass
`--force` only when the user asks to replace an Antigravity folder that the
build did not create.

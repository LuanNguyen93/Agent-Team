# Harness notes

Constraints verified against the Claude Code documentation while building this
plugin. Recorded here so the same traps are not re-entered later.

## 1. Hooks enforce; skills only ask

The docs are explicit: an instruction in a skill or `CLAUDE.md` is a request,
not a guarantee. Only a hook is enforcement.

This is why the quality gates live in `hooks/hooks.json` and not only in the
`quality-gates` skill. The skill explains the discipline; the `TaskCompleted`
hook makes it mandatory by exiting 2 when a gate fails, which blocks completion
and returns the failure output to the agent as feedback.

Blocking hook events available for this kind of work:

| Event | Exit 2 effect |
|---|---|
| `TaskCompleted` | Task cannot be marked complete |
| `TaskCreated` | Task is not created |
| `TeammateIdle` | Teammate keeps working instead of going idle |
| `PreToolUse` | Tool call is blocked |
| `Stop` / `SubagentStop` | Turn does not end |

Exit 2 takes precedence over a JSON `permissionDecision: allow`.

## 2. Teammate skills: docs say dropped, observation says loaded

The agent teams documentation states that the `skills` and `mcpServers` fields
in a subagent definition are **not applied** when it runs as a teammate.

**Measured on v2.1.228, that did not reproduce.** A teammate spawned with the
`reviewer` agent type reported `quality-gates` fully present in its context,
arriving pre-injected in its first user message rather than through a Skill tool
call it made itself.

Do not rely on either behaviour. Every agent here declares `skills:` in
frontmatter *and* carries a "Step 0: load these skills via the Skill tool"
instruction in its body, so the doctrine arrives on whichever path holds.

## 2b. An explicit `tools:` allowlist starves a teammate of coordination tools

The documentation says team coordination tools such as `SendMessage` and the
task-management tools "are always available to a teammate even when `tools`
restricts other tools".

**Measured, that did not hold.** With `tools: Read, Grep, Glob, Bash, Skill` on
the `reviewer` agent, a teammate had exactly those five and no `SendMessage` —
it could not talk to its peers at all. In a separate run, teammates reported
`TaskList`/`TaskUpdate`/`TaskGet` missing and the lead had to drive the shared
task list itself.

Removing the allowlist restored `SendMessage`. The task-management tools were
still not observed on the teammate, so the lead remains the one driving tasks.

This is why no agent here declares `tools:`. The only tool constraint left is
`disallowedTools` on `planner` and `reviewer`, which removes Edit and Write
outright and was verified to hold in team mode.

## 3. Plugin subagents ignore three fields

`hooks`, `mcpServers`, and `permissionMode` are ignored in agent frontmatter
when the agent comes from a plugin, for security reasons. No agent here uses
them. Plugin-level `hooks/hooks.json` is a separate mechanism and does work.

## 4. `paths` auto-activates a skill

`react-performance` and `backend-discipline` set `paths` globs so each loads
only when matching files are in play — `.tsx`/`.jsx` for the first, server and
migration paths for the second — rather than costing context on every session.

## 5. `disable-model-invocation` also blocks preloading

Setting it hides the skill from Claude entirely, including preloading into
subagents. Correct for `/ship`, which should only run when the user says so.
Wrong for any doctrine skill.

## 6. Description length cap

`description` plus `when_to_use` is truncated at 1,536 characters in the skill
listing. Put the key use case first. All fifteen skills here are well under.

## 7. Directory layout is strict

Only `plugin.json` goes in `.claude-plugin/`. Everything else — `agents/`,
`skills/`, `commands/`, `hooks/`, `scripts/` — must sit at the plugin root.
`marketplace.json` goes in `.claude-plugin/` at the **repository** root.

## 8. Names cannot contain a colon

`:` is reserved for plugin-scoped identifiers. An agent file whose `name`
contains one is not loaded, and the error only appears in the debug log.

Agents in a plugin subfolder get the folder in their scoped id:
`agents/review/security.md` becomes `agent-team:review:security`.

## 9. Live reload is partial

Editing a `SKILL.md` takes effect immediately. Changes to `agents/`,
`hooks/`, or `.mcp.json` need `/reload-plugins` or a restart.

## 10. Validate rather than eyeball

`claude plugin validate ./plugins/agent-team` checks `plugin.json`, skill and
agent frontmatter, and `hooks/hooks.json`.

## 11. `TaskCompleted` does not cover inline work, and `Stop` is not a safe substitute

Verified against https://code.claude.com/docs/en/hooks.md while designing (and
then withdrawing) an inline tier below QUICK.

- `TaskCompleted` fires only when a task created through the `TaskCreate` tool
  is marked completed. It does **not** fire for plain main-context work that
  edits files and ends the turn without ever creating a Task. Any design that
  assumes "the `TaskCompleted` gate hook will catch it" is wrong for inline
  work — it covers task-based work only.
- A subagent raises `SubagentStop`, not the plugin's `Stop` hook, and the
  `Stop` payload has no `agent_id` (section 20). An earlier reading of the docs
  here said the opposite.
- `stop_hook_active` **is** on the `Stop` payload (section 20), although the
  page this section was checked against did not list it.
- The `Stop` hook's blocking contract has two distinct paths that are not
  interchangeable: stdout JSON `{"continue": false, "stopReason": ...}` stops
  the session for the **user**, and `stopReason` is explicitly not shown to
  Claude. Exit code 2 with output on stderr is what feeds text back to the
  model and continues the conversation. Picking the wrong one silently loses
  the feedback loop a gate hook depends on.

A MICRO/inline tier was designed against the wrong assumption (that
`TaskCompleted` already gated it) and was withdrawn on the belief that `Stop`
fires per subagent. Section 20 shows that it does not, which removes that
objection but not the first one.

## 12. A version that does not change is a plugin that never updates

`claude plugin validate` passes on a tree whose content has moved far ahead of
its `version`. The installer does not compare contents — it keys off the version
in `plugin.json`. Content added under an already-installed version is content no
installation ever receives.

**Measured on this repository.** `ai-engineering`, `context-discipline` and
`security-discipline` were added to `plugins/agent-team/skills/` without a
version bump. The installed cache stayed at `0.2.1` (commit `2c20144`) with
**15 skills**, while the tree had 18.

The failure is quieter than it first looks, and the shape of it matters:

- The installed copy is **internally consistent**. Its agents were frozen at the
  same commit, so none of them references the three missing skills. Nothing
  asked for a skill that was not there; nothing could have raised.
- What was lost is everything committed after `2c20144` — three skills and every
  agent revision that referenced them. Sessions kept running a plugin many
  commits behind the tree, with no signal anywhere that they were.
- That is the reason this is worth a note. A broken install announces itself. An
  install that is merely *old* behaves perfectly and silently withholds every
  improvement made since.

The check that catches it is `scripts/tests/plugin-shipping.test.sh`: if plugin
content changed since the commit that last touched `plugin.json`, the version
must differ or the branch must add a change fragment. It also asserts that frontmatter `skills:` and the Step 0 load list
name the same set, because section 2 means doctrine can arrive by either path
and a disagreement between them is invisible at runtime.

Two habits follow. First, a change adds `changes/<slug>.md` (format in
`changes/README.md`) and leaves `plugin.json` alone. The version is bumped once,
when the change lands on `main`, by `tools/release.sh` through
`.github/workflows/release-plugin.yml`. A branch either adds a fragment or
changes the version, never both. A bump in every branch made every pair of open
pull requests edit the same line, and two branches that picked the same number
merged without a conflict (ADR-0014). Until the release has run, `main` holds
content that no installation receives.

Second, confirm what is actually installed rather than what is in the tree —

```bash
ls ~/.claude/plugins/cache/agent-team/agent-team/*/skills
```

## 13. Context size is only recoverable from the transcript

Nothing in the hook environment reports how large the context has become. The
number exists only in the transcript the harness writes: each assistant record
carries a `usage` block, and the newest one describes the request that just went
out — `cache_read + cache_creation + input` is what that request had to carry.

`kernel/rust/src/transcript.rs` reads it back, and every context guard is built
on it. Three things it has to survive, and does:

- **`transcript_path` may be absent from the payload.** Size is then unknown and
  the context guards stay silent.
- **The file reaches tens of megabytes and is read on every tool call.** The
  size comes from a window at the end of the file, and the tier scan resumes
  from the byte offset it last reached.
- **On Git Bash, MSYS rewrites POSIX paths in `argv` but not in stdin.** A path
  that works as `--transcript /tmp/x` fails when the same string arrives inside
  a JSON payload. Tests must pass a native path (`cygpath -m`) or they test the
  rewrite instead of the code.

## 14. The non-blocking delivery contract differs per hook event

**Measured on this repository**, in the delegation nudge. Plain
`stdout` with `exit 0` on a `PreToolUse` hook is **not** delivered to Claude —
the hook can run, fire, and even burn a one-time state flag, while the agent
never sees a single character of it. `exit 2` does reach Claude (per section 1)
but takes the blocking path, denying the tool call — wrong for a hook whose
whole point is to never block.

The non-blocking channel that reaches Claude on `PreToolUse` is a JSON object
on stdout with `exit 0`:

```json
{"hookSpecificOutput":{"hookEventName":"PreToolUse","additionalContext":"..."}}
```

This is *not* a general rule for every hook event — it is specific to
`PreToolUse`. The context budget note on `UserPromptSubmit` reaches Claude as
plain stdout with no envelope, and that is correct for `UserPromptSubmit`, where plain stdout
*is* the documented delivery mechanism. Do not read it as an envelope
precedent — it is the counterexample that shows the contract is per-event, not
uniform: check `hooks/hooks.json` for which event a hook is registered under
before assuming which delivery shape applies.

The delegation nudge first used plain stdout on `PreToolUse` and shipped as a
silent no-op until this was caught by strengthening its test from "output is
non-empty" to actually parsing the JSON and checking
`hookSpecificOutput.additionalContext`. A test that only checks for non-empty
output cannot tell a delivered nudge from one shouted into a channel nobody
reads.

## 15. Inside a subagent, `transcript_path` is the PARENT's transcript, not its own

Measured on this repository by round-tripping a real subagent dispatch: a
`PreToolUse` payload delivered inside a subagent invocation carries
`session_id` for the top-level session and `agent_id` for the subagent, but
`transcript_path` still points at the PARENT session's own `<session>.jsonl`
- not at the subagent's own transcript.

The subagent's own records live at
`<project-dir>/<session_id>/subagents/agent-<agent_id>.jsonl`, sitting next to
the parent transcript's directory. Confirmed on disk after the probe: the
harness writes `agent-<agent_id>.jsonl` (plus an `agent-<agent_id>.meta.json`)
under that `subagents/` folder for every subagent dispatched, keyed by the
same `agent_id` the payload carries.

Method: temporarily instrumented the then-current nudge script in the
**installed plugin cache** (`~/.claude/plugins/cache/agent-team/agent-team/<version>/scripts/`)
to append any payload carrying `agent_id` to a scratch file, since the
running harness loads hooks from the installed cache, not from this working
tree (see section 12) - editing the working-tree script has no effect on a
live session's hook behaviour. Spawned a trivial subagent that made one tool
call, inspected the captured payload, confirmed the file layout on disk, then
reverted the cache copy exactly to its prior content.

This is why `Payload::own_transcript` (`kernel/rust/src/payload.rs`) resolves
the subagent's file from `session_id` and `agent_id`. Reading `transcript_path`
directly for a subagent-context check would silently measure the wrong context.
When the subagent's file is missing the answer is "unknown", never the parent's
size.

Confirmed again on 2026-12-23 with `claude -p` (2.1.357): an edit made by a
subagent was recorded under the parent's `session_id`, and the
`additionalContext` of its `PreToolUse` hook reached the subagent itself.

## 16. `PostToolUse` takes the same non-blocking JSON envelope as `PreToolUse`

The context budget guard runs on both `UserPromptSubmit` and `PostToolUse`. On `UserPromptSubmit`, plain stdout is the documented delivery
mechanism (section 14). On `PostToolUse`, plain stdout is not delivered any
more than it is on `PreToolUse` - the non-blocking channel is the same
`{"hookSpecificOutput":{"hookEventName":"PostToolUse","additionalContext":"..."}}`
envelope on stdout with exit 0, just with `hookEventName` set to
`"PostToolUse"` instead of `"PreToolUse"`. The kernel picks the shape from the
event name `hooks.json` passes it.

## 17. Antigravity reads the same folders with different contents

Antigravity (Google) loads plugins from `~/.gemini/config/plugins/<name>/` and
looks for `agents/`, `skills/` and `hooks.json` - the same names this plugin
uses, but it reads them differently. Installing the Claude Code tree as is gives
an Antigravity plugin whose agents and hooks fail without any visible error:

- **Agent `tools`.** An Antigravity agent gets exactly the tools listed in
  `tools:`, and none when the list is missing. The Claude Code agents have no
  list (they inherit everything), so every subagent came up with only
  `view_file` and `send_message`. It could read files but not write them or run
  commands. Tool names are Antigravity's own (`view_file`, `edit_file`,
  `write_file`, `run_command`, `search_web` in the CLI). Antigravity's docs say
  an unknown name can hang the subagent, so add a name only after you have seen
  it in a real tool call.
- **Agent `skills`.** Antigravity reads these entries as paths relative to the
  agent. Inside a plugin that resolution fails
  (`Cannot resolve agent-relative path handoff-contract: AgentBasePath is not
  set`), and there is no Skill tool either. The converted agent lists absolute
  `SKILL.md` paths for the agent to open with `view_file`.
- **Agent `model`.** Only `inherit`, `flash` and `pro` are valid tiers.
- **Hooks.** `hooks.json` sits at the plugin root and is keyed by hook name.
  Commands run through `sh -c`, with the plugin root as the working directory
  (on Windows 0.7.2 saw `cmd /c`, hence the `bash.cmd` the build writes).
  The payload is camelCase (`conversationId`, `toolCall.args.CommandLine`,
  `workspacePaths`). Every handler must print a JSON object. A `PreToolUse`
  handler blocks by printing `{"decision":"deny"}`, not by exiting 2, and
  passes by printing `{}`. Before 1.5.30 `{}` was read as deny (changelog), so
  that is the oldest usable version. Google documents `"allow"` as
  auto-approving the call, so a guard never prints it. Observed: agy 1.6.1 in
  print mode still asked for permission; do not rely on that.
- **The kernel.** `hook.sh agy <Event>` serves the guards and session memory
  through the same Rust kernel as Claude Code. `PreToolUse` and `PostToolUse`
  cannot add context, so a note raised at a tool event is queued and delivered
  at that conversation's next `PreInvocation`.
- **No node.** The shell Antigravity runs hooks in often has no node on PATH.
  `session-routing.sh` uses only sh, sed and awk (`scripts/agy-lib.sh`), and
  the other hooks are the kernel.
- **Exec bit.** A command that calls `./scripts/x.sh` directly fails with exit
  126 when the mode is lost on copy. Always call such scripts through `bash`.
  The same applies to Claude Code's `hooks/hooks.json`.

Observed on agy 1.6.1:

- Subagents fire their own `SessionStart` and `Stop`. In a subagent,
  `rootConversationId` differs from `conversationId`.
- A command that exits non-zero leaves `error` empty; the `result` text says
  `Command exited with code N.`
- `ANTIGRAVITY_CONVERSATION_ID` is set for the commands the agent runs.
- On Windows the terminal sandbox keeps Git Bash from starting: exit code 1 or
  `0xC0000142`, often with no output. In December 2026 all 9 sandboxed script
  calls on one machine failed and all 14 with `BypassSandbox` ran. The built
  `bash.cmd` detects this and tells the agent to repeat the call that way, which
  still goes through the normal approval. Hooks run outside the sandbox.
- Listing both `view_file` and `read_file` in an agent's `tools` stops the
  subagent from starting (tool name conflict).
- On Windows without `pwsh`, the agent's commands run in Windows PowerShell 5.1.
  There a quoted program path needs `&` in front, which a call to `worktree.sh`
  failed on, and `&&` does not parse. Hooks are different:
  they run through `cmd /c`.
- Skills, agents, workflows and MCP tools share one 20,000-token customization
  budget (documented by Google, not observed here). The skill frontmatter key
  `when_to_use` is not documented, so do not count on Antigravity reading it.

`scripts/build-antigravity.sh` derives the Antigravity edition from the Claude
Code sources and installs it, so the Claude Code files stay the single source.
Agents with `disallowedTools` that names Edit or Write get the read-only set;
the others also get `write_file` and `edit_file`. Rebuild after every change,
then restart Antigravity. `scripts/tests/antigravity.test.sh` covers the build
and the hooks without node.

## 18. A hook timeout is usually process creation, not the hook's own work

Measured on 2026-12-23 from the `hook_cancelled` records Claude Code writes to
its transcripts (`durationMs`, `timedOut`): 17 timeouts in about 7,900 tool
calls over five days, against a 10s limit. In the clearest case three guards on
one Bash call all took 16-17s. One of them never read a transcript at all, and
each finished in 0.3-1.5s when run by hand, so the time went to starting
processes on a busy machine. Every Bash call was starting six node processes.

- **Matching hooks run in parallel.** Three registrations on one event are three
  process trees competing at the same moment. Register one per event.
- **A timed-out `PreToolUse` hook does not block the call.** The guard is
  skipped, and the user sees "didn't answer in time, so it didn't check this
  action". Raising the timeout only makes the stall longer.
- **A guard that needs an absent runtime is off, not passing.** The node guards
  exited 0 when node was missing. In a WSL install with no node, subagents ran
  to 200-309k tokens past a 100k limit and nothing said so. `hook.sh --check`
  at session start exists for this.

See `docs/adr/0009-hook-guards-are-one-rust-process.md`.

## 19. A failing Bash call raises `PostToolUseFailure`, not `PostToolUse`

Probed on 2026-12-23 with a hook that dumped its stdin. `ls ./missing` raised
only `PostToolUseFailure`. Its text is in `error` ("Exit code 2\nls: cannot
access ..."), next to `is_interrupt`, and there is no `tool_response`. The same
`hookSpecificOutput.additionalContext` envelope reaches Claude. `PostToolUse`
carries `tool_response.stdout`.

- **A pipe hides the failure.** `cargo test | tail` exits 0, so it raises
  `PostToolUse` whatever the tests did.
- **`SubagentStart` does not carry the task.** Per the hooks reference it has
  `agent_id` and `agent_type` only. The task is the first user record of the
  subagent's own transcript (section 15).

See `docs/adr/0010-second-brain-recall-lives-in-the-hook-kernel.md`.

## 20. What `Stop` and `SessionStart` carry, and how typed messages are stored

Probed on 2026-12-23.

- `Stop` carries `last_assistant_message` and `stop_hook_active`, and has no
  `agent_id`. A subagent raises `SubagentStop` instead.
- `SessionStart` has `source`: `startup` and `resume` were seen, `clear` and
  `compact` were not probed. A resume keeps the session id and the transcript.
- In the transcript, a record the person typed has `origin.kind: "human"`. A
  message typed mid-turn appears only as a `queued_command` attachment.
- `promptSource: "sdk"` does not mean headless: the desktop app sets it on what a
  person types. `entrypoint` tells them apart, `claude-desktop` against
  `sdk-cli` for `claude -p`.

See `docs/adr/0011-session-handoff-through-the-git-directory.md`.

## 21. A usage limit ends a turn with `StopFailure`, not `Stop`

Observed on Claude Code 2.1.302 on 2026-12-23, on an account whose weekly limit
was used up: `claude -p` ran `StopFailure`, then `SessionEnd`, and never `Stop`.
The payload has `error: "rate_limit"`. Its `last_assistant_message` is the
harness's own text ("You've hit your weekly limit · resets Dec 26, 11pm"), not
what the model last said. The documentation says the same for every API error,
and that the hook's output and exit code are ignored. So `StopFailure` can only
leave a record (ADR-0013).

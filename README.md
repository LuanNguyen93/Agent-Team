# Agent Team

A Claude Code plugin: one coordinated set of agents for building software, at a
planning depth that matches the size of the work.

It distills nine well-regarded skill collections into a single non-overlapping
set — see [`docs/ATTRIBUTION.md`](docs/ATTRIBUTION.md). Installing those nine
together produces overlapping triggers, contradictory instructions, and a large
context cost. This is the reconciled version.

## What it does differently

**Planning depth scales with the work.** A bug fix does not get a PRD. A new
system does not get built straight from a one-line request.

**Gates are enforced, not requested.** An instruction in a skill is something a
model can ignore. A `TaskCompleted` hook that exits 2 is not. Quality gates here
run as a hook: while the suite is red, a task cannot be marked complete, and the
real failure output goes back to the agent as feedback.

**Review runs on fresh context.** The agent that wrote the code cannot see the
assumptions it made writing it. `reviewer` is always a separate context with
Edit and Write removed — it reports, and a human decides. It keeps Bash to run
gates, and is instructed not to write through it; see `docs/AGENTS.md` for how
airtight that is.

**Absent gates are reported, never invented.** A typecheck command made up for a
project with no TypeScript config would report a pass it has not earned.

**Commits carry no tool attribution.** No `Co-Authored-By` naming an AI, no
"generated with" line, no emoji badge. Authorship is a statement about who is
accountable for the change, and that is the person who reviewed it — not the
tool that typed it. Ask for the trailer and you get it; the default is off.

## Install

```
/plugin marketplace add LuanNguyen93/Agent-Team
/plugin install agent-team
```

Then, in a project:

```
/stack-init          # detect this project's real gate commands
/build "add a login form with validation"
```

### Antigravity

Needs `agy` 1.5.30 or later. Antigravity reads the same folder names with
different contents. Do not point it at this tree; build its own edition instead:

```bash
bash plugins/agent-team/scripts/build-antigravity.sh   # installs to ~/.gemini/config/plugins/agent-team
```

Restart Antigravity afterwards. Claude Code's plugin update does not update this
edition; `/upgrade` in Claude Code does (or run the build again).

What works there:

- the agents and skills, with the commands as skills
- the attribution and prune guards, which block the call
- file-length and touched-file notes, recall and capture of lessons, and
  handoff notes between sessions

What does not: the tier, delegation, context-budget and heavy-load guards, and
the task-completion gate, are Claude Code only.

On Windows the terminal sandbox stops Git Bash, which the plugin's scripts need.
The agent is told to repeat such a call outside the sandbox, so expect an
approval prompt for it.

`CLAUDE.md` is not read there. Put personal rules in
`~/.gemini/config/AGENTS.md` and project rules in `AGENTS.md`.

Tested on the CLI, not in the IDE. See
[`docs/HARNESS-NOTES.md`](docs/HARNESS-NOTES.md) section 17 for what differs.

## Commands

| Command | Does |
|---|---|
| `/build <request>` | Route through the team at the right depth |
| `/vibe <idea>` | Throwaway prototype built inline, labelled unreviewed and untested |
| `/spec <request>` | Planning artifacts only, no code |
| `/agent-team:research <question>` | Cited answer from the read-only `researcher` agent |
| `/ship` | Gates, review, verification, an atomic commit, then push, PR and merge as far as your `CLAUDE.md` says |
| `/stack-init` | Detect the stack and record its gate commands |
| `/pulse [daily\|weekly]` | Generate multi-job daily/weekly progress report & copy-paste standups |
| `/agent-team:sync-prs` | Show which open PRs a merge left behind, and update them parents first |
| `/takeover [session]` | Go on with work another session was cut off from, for example by a usage limit |
| `/upgrade` | Update Claude Code, Antigravity (if present) and Codex, and report each; run from the repository, it gates first |
| `/agent-team:review-panel` | Multi-lens review with adversarial verification (workflow) |

Commands also resolve under their namespaced form, `/agent-team:build`. Use that
form if a bare name collides with another plugin.

## The review workflow

`review-panel` is a [dynamic workflow](https://code.claude.com/docs/en/workflows)
rather than a skill, because the orchestration is worth codifying:

1. establish the scope of the change
2. four independent lenses review in parallel — correctness, security, tests,
   spec compliance
3. every finding is handed to a skeptic told to **refute** it, defaulting to
   refuted when the failure cannot be demonstrated
4. what survives is deduplicated and ranked

A single sequential reviewer anchors on one class of issue and stops. Splitting
the lenses covers more ground, and the refutation pass is what keeps
plausible-but-wrong findings out of the report — those are what train people to
ignore reviews.

The linear `brief → PRD → architecture` chain deliberately stays a skill, not a
workflow: workflows take no user input mid-run, and that chain needs your
sign-off after the PRD.

`/ship` is user-invocable only — Claude will not decide on its own that the code
looks ready to commit.

## Agents

`router` · `analyst` · `pm` · `architect` · `ux-designer` · `planner` · `implementer` ·
`backend-implementer` · `frontend-implementer` · `reviewer` · `qa-verifier` ·
`debugger` · `researcher`

`backend-implementer` and `frontend-implementer` are the parallel split: when a
change spans both surfaces **and** the plan carries a contract with its error
cases, they run at the same time, neither waiting for the other.

Each has a role boundary and an explicit list of what it does **not** do.
`planner`, `reviewer`, `researcher` and `router` have Edit and Write removed by
configuration rather than by instruction.

See [`docs/AGENTS.md`](docs/AGENTS.md) and [`docs/FLOW.md`](docs/FLOW.md).

## Skills

Doctrine lives in skills so it is defined once rather than duplicated across
the agents' system prompts.

A skill marked as activating on matching paths loads for the files it covers
rather than costing context every session.

- `ai-engineering` (activates on matching paths)
- `anti-patterns`
- `app-verify`
- `architecture-discipline`
- `artifact-templates`
- `awesome-design-md`
- `backend-discipline` (activates on matching paths)
- `brainstorm-grilling`
- `browser-verify`
- `code-navigation`
- `context-discipline`
- `database-architecture` (activates on matching paths)
- `debug-rca`
- `design-intelligence`
- `diagram-excalidraw`
- `handoff-contract`
- `kernel-tool-forge`
- `market-recon`
- `obsidian-second-brain`
- `parallel-work`
- `pr-create`
- `pr-description`
- `product-launch`
- `pulse-report`
- `quality-gates`
- `react-performance` (activates on matching paths)
- `research-discipline`
- `security-discipline`
- `tdd-discipline`
- `tool-discipline`
- `typescript-discipline` (activates on matching paths)
- `ui-layout` (activates on matching paths)
- `workflow-router`

## Parallel sessions

Several sessions on one repository work in one worktree per task. The
`parallel-work` skill holds the rules, and `scripts/worktree.sh` does the
mechanical part:

| Subcommand | Does |
|---|---|
| `new <branch> [--base <ref>]` | Create a worktree in `.claude/worktrees` on a new branch from the latest integration branch |
| `list` | Show the repository's worktrees |
| `clean [<path>...] [--yes]` | Remove finished worktrees; without `--yes` it only says what it would do. Keeps anything uncommitted, unpushed, in use or in doubt, and never deletes a branch. Ignored files such as build output go with the folder |
| `repair` | Convert existing worktree links to relative paths, which hold on both Windows and WSL |

Where Windows and WSL share a folder, never run `git worktree prune`: each side
records paths in its own form. With git 2.48 or newer, run
`git config --global worktree.useRelativePaths true` on each side so that other
worktrees are safe too. Git older than 2.48 cannot open a repository that has
such a worktree.

## Configuration

Gate commands come from `.agent-team.json` in your project when present,
otherwise discovered from `Cargo.toml`, `pubspec.yaml`, a `*.sln` / `*.csproj`,
`pyproject.toml`, `go.mod`, and `package.json` scripts — in that order, and a project can have more than one:

```json
{
  "scope": { "owns": ["backend/**"], "reads": ["web/src/api/**"], "excludes": ["web/**"] },
  "integrationBranch": "uat",
  "gates": ["cd backend && dotnet build --nologo", "cd backend && dotnet test --nologo --no-build"],
  "shared": [{ "path": "backend/src/Common/", "holds": "result type, request validation" }]
}
```

`scope` declares which part of the repository this team owns when you do not own
all of it. Outside it, files are read as evidence only — never changed, gated or
reviewed. Without it the team searches, gates and reviews the whole repo,
including the surface another team maintains.

`integrationBranch` is the branch that work starts from and pull requests
target. `worktree.sh` and `/pr` use it.

`shared` points at where the project keeps what it shares, one `path` and one
`holds` line each, so agents use that code instead of writing a parallel copy.
It is optional: when it is absent, agents treat the shared code as unknown,
search for it anyway, and never block on the missing key. `/stack-init` proposes
entries and writes only the ones you confirm.

Declare them explicitly for anything the discovery cannot know: a Cargo
workspace, a non-default feature set, `cargo nextest`, or a monorepo where the
commands run from subdirectories.

When a manifest is present but its toolchain is not on `PATH` — a `Cargo.toml`
with no `cargo`, a `.sln` with no `dotnet` — the run **fails** rather than reporting a pass it could not
earn.

| Variable | Effect |
|---|---|
| `AGENT_TEAM_SKIP_GATES=1` | Disable the enforcement hook |
| `AGENT_TEAM_SKIP_TESTS=1` | Skip the test gate (keep typecheck and lint) |
| `AGENT_TEAM_RUN_BUILD=1` | Include the build gate (`cargo build --release`, `flutter build`, `go build ./...`, `<pm> run build`; .NET always builds, since that is its typecheck) |
| `AGENT_TEAM_RUN_SONAR=1` | Include the static-analysis gate (`sonar` script, or `sonar-project.properties` + `sonar-scanner`) |
| `AGENT_TEAM_SKIP_AUDIT=1` | Skip the dependency-audit gate (`npm audit`, `pip-audit`, `govulncheck`, `cargo audit`, `dotnet list package --vulnerable`, `osv-scanner`) |
| `AGENT_TEAM_SKIP_SECRET_SCAN=1` | Skip the secret scan (`gitleaks`, or `trufflehog`) |
| `AGENT_TEAM_SCAN_HISTORY=1` | Scan the full git history for secrets instead of the working tree — slow |
| `AGENT_TEAM_FORCE_AUDIT=1` | Re-run the dependency audit even when no manifest or lockfile has changed since it last passed |
| `AGENT_TEAM_ALWAYS_GATE=1` | Run the gates even when every changed path is prose (`*.md`, `docs/**`, `LICENSE`) |
| `AGENT_TEAM_AUDIT_TTL_HOURS=<n>` | How long a cached audit pass stays valid (default 24) |
| `AGENT_TEAM_SKIP_CONTEXT_GUARD=1` | Disable the context-size, delegation, tier and subagent guards |
| `AGENT_TEAM_SKIP_BRAIN=1` | Do not recall lessons from `docs/brain` or ask for new ones |
| `AGENT_TEAM_SKIP_HANDOFF=1` | Do not record what a session did, or tell a session what others did. The records live in the project's `.git`, so a folder without one has none |
| `AGENT_TEAM_SKIP_PARALLEL=1` | No warning when another session edited the same file, and no note that the checkout is stale |
| `AGENT_TEAM_ALLOW_PRUNE=1` | Allow a `git worktree prune` that the hook would block because it drops worktrees made on the other side of Windows/WSL |
| `OBSIDIAN_VAULT_PATH=<dir>` | Second-brain vault shared by every project; only notes marked `status: approved` are recalled from it (default: the path in `~/.claude/agent-team-brain`, written by `obsidian_distill.py --init-shared`) |
| `AGENT_TEAM_CONTEXT_LIMIT=<n>` | Main-context size, in tokens, where the guards start speaking up (default 150000) |
| `AGENT_TEAM_SUBAGENT_GROWTH=<n>` | Tokens a subagent may add to its starting context before it is told to hand back (default 60000) |
| `AGENT_TEAM_SUBAGENT_LIMIT=<n>` | Total subagent context that triggers the same message regardless of growth (default 150000) |

Sessions on one project tell each other what they did, so switching between
Windows and WSL on the same folder needs no re-explaining. Each turn leaves a
record in `.git/agent-team/handoff`, which includes what you typed; a new
session and a later prompt get a short note about the others. To read the last
week's records in full, run `bash <plugin>/scripts/hook.sh handoff [--json]`.

When a session is cut off, for example by a usage limit, its record keeps the
request, how far it got and why it stopped. Open another tool that still has
quota (Claude Code on the other side, or Antigravity) in the same project and run
`/takeover`. It checks the code, says what is left and goes on; the first
session is told when it comes back. It needs the same disk: another machine or a
VM with its own disk sees none of this.

## Agent teams

The plugin works with ordinary subagents. Agent teams are opt-in and cost
significantly more tokens — worth it for parallel review and competing-hypothesis
debugging. Read [`docs/AGENT-TEAMS.md`](docs/AGENT-TEAMS.md) first; there is a
silent trap where teammates drop their skills.

## Adding a stack

Copy `plugins/agent-team/stacks/_template.md`. Keep it a lookup table, not a
tutorial.

## Notes on the harness

[`docs/HARNESS-NOTES.md`](docs/HARNESS-NOTES.md) records the Claude Code
constraints this plugin was built against — which fields plugins silently
ignore, where enforcement is actually possible, and what breaks in agent-team
mode.

## Licence

MIT

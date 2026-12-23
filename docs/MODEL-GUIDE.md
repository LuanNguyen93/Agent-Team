# Choosing models and effort

Sourced from Anthropic's own documentation. Links at the bottom.

## The pricing gap is smaller than it feels

Per 1M tokens, Anthropic first-party API rates:

| Model | Input | Output |
|---|---|---|
| Claude Fable 5 | $10 | $50 |
| **Claude Opus 5** | **$5** | **$25** |
| **Claude Sonnet 5** | **$3** ($2 intro through 2026-08-31) | **$15** ($10 intro) |
| Claude Haiku 4.5 | $1 | $5 |

**Opus 5 costs about 1.7x Sonnet 5** — 2.5x at the current introductory rate. Not
the 5x gap earlier model generations had. Before restructuring an agent roster
around model tier, check whether tier is actually where your spend is going.

## Anthropic's decision framework

From the model-and-effort blog post, and it is the sharpest heuristic here:

> **When Claude gets it wrong, ask: did it lack knowledge, or lack effort?**
> Knowledge deficit → larger model. Effort deficit → higher effort level.

Two separate dials. Reaching for a bigger model when the real problem was
shallow reasoning wastes money and doesn't fix the failure.

| Reach for a **smaller model** | Reach for a **larger model** |
|---|---|
| Routine, precisely-described edits | Subtle bugs, unfamiliar domains |
| Mechanical changes | Architecture decisions under ambiguity |
| Questions about code already in context | Multi-step work where smaller models hit a ceiling |

| Raise **effort** when Claude | |
|---|---|
| Skips files without reading them | |
| Neglects to run tests | |
| Abandons a multi-step refactor partway | |

Effort levels are `low`, `medium`, `high`, `xhigh`, `max`; the default is `high`
on every model that supports it. Thinking tokens bill as **output** tokens, so
effort is a direct cost lever — often a larger one than model tier.

## Where the spend actually goes

The costs page names the usual culprits, and model tier is only one of them:

> Unexpectedly high spend usually traces back to **long sessions that were never
> cleared**, or to **Opus left as the default model**.

Note the order. Token cost scales with context size, and Claude Code sends the
full conversation with every request. A one-line question in a session that has
been open all day still draws usage for the whole conversation.

Levers, roughly by size of effect:

1. **`/clear` between unrelated tasks.** Stale context is billed on every
   subsequent message.
2. **Effort level** (`/effort`) — thinking tokens are output tokens.
3. **Model tier** (`/model`) — the 1.7x lever.
4. **Keep CLAUDE.md under 200 lines**; move reference material to skills, which
   load on demand.
5. **Delegate verbose work to subagents** so logs and test output stay out of
   the main context.
6. **Prefer CLI tools over MCP servers** where one exists (`gh`, `aws`, `gcloud`)
   — no per-tool listing cost.

Measure with `/usage` (per-model token breakdown, and on a plan, an attribution
breakdown by skill / subagent / MCP server) and `/context`.

## What this plugin does, and why

Every agent pins a `model` and an `effort` — none inherits the session.

| Tier | Agents | Why |
|---|---|---|
| `haiku` | `router` | one three-way classification from a short rule list |
| `sonnet` | `analyst`, `pm`, `ux-designer`, `planner`, `implementer`, `backend-implementer`, `frontend-implementer`, `reviewer`, `qa-verifier`, `researcher` | precisely-specified work whose knowledge lives in skills |
| `opus` | `architect`, `debugger` | reasoning depth changes the result, and failure is silent |

Earlier versions let the sonnet roles inherit so the user's `/model` choice
governed the whole team. That was reversed deliberately: inheritance couples
every subagent's cost to whatever the session happens to be on, so one
forgotten `/model` after a Fable session bills the entire pipeline — and
`implementer`, the heaviest token consumer, is exactly where it lands. A hook
cannot catch this (hook input does not carry the session model), so the pin is
the only deterministic guard.

The cost of the reversal: `/model` now changes only the main conversation. To
raise the whole team's tier, edit the `model:` lines in
`plugins/agent-team/agents/` — one line each.

### Two roles where the tier is conditional

- **`reviewer` — `sonnet`, raised to `opus` by risk.** A missed defect looks
  exactly like a clean review, which argues for `opus`; most diffs are ordinary,
  which argues against paying for it every time. So the pin stays `sonnet` and
  `workflow-router` passes `model: opus` on the dispatch when the change touches
  money, auth, personal data, concurrency or a migration.
- **`qa-verifier` — `sonnet`.** It was on `haiku` while its job was described as
  running gates. That part is now a script (`run-gates.sh`, the `TaskCompleted`
  hook) costing nothing; what the agent still does — drive the app, tell a
  leftover stub from the real server, check each acceptance criterion — is the
  judgment a small model gets wrong quietly.

### Effort is pinned too

`architect` and `debugger` run at `xhigh`; `reviewer`, `planner`, `researcher` and the
three implementers at `high`; `analyst`, `pm`, `ux-designer` and `qa-verifier` at
`medium`. `router` takes the model default. The pin exists for the same reason
as the model pin, in the opposite direction: a session left at low effort would
otherwise hand a shallow pass to the reviewer. Skipped files, tests not run and
refactors abandoned halfway are effort failures — raise `effort:` before
raising `model:`.

### Measure before you move a pin

These allocations are reasoned, not yet proven. The behavioural eval answers
the question with data — pass rate and cost per agent per tier, against seeded
traps (a missing authorisation check, a gate that cannot run, a weak test
suite, a misleading symptom):

```bash
python3 plugins/agent-team/scripts/behavior_eval.py --list
python3 plugins/agent-team/scripts/behavior_eval.py --models haiku,sonnet,opus --runs 3
```

It spends real tokens, so it never runs on its own. Move a pin down when the
smaller tier's pass rate matches the larger one's over at least three runs;
move it up when it does not. One run per arm is an anecdote.

**The opus pins are a deliberate departure from Anthropic's subagent
guidance**, which is:

> Start with default settings. Adjust based on task complexity and observed
> failure patterns rather than preemptively increasing either setting.

The argument for them is that both roles fail *silently* — a confidently wrong
root cause looks like a diagnosis, and a bad structural decision surfaces
months later. "Adjust based on observed failure" assumes you observe the
failure. That argument is reasonable, not settled; the eval above is how to
settle it.

## Agent teams cost roughly 7x

Agent teams use approximately **7x more tokens** than a standard session when
teammates run in plan mode: each teammate is a separate Claude instance with its
own context window. If you enable them:

- Use Sonnet for teammates
- Keep teams to 3–5
- Keep spawn prompts focused — teammates load CLAUDE.md, MCP servers, and skills
  automatically, and everything in the spawn prompt adds on top
- Shut teammates down when their work is done; an idle teammate still consumes

Teammates do **not** inherit the lead's `/model` by default — there is a separate
**Default teammate model** setting in `/config`. If team costs come in above
expectation, check that first.

## Sources

- [Choosing a Claude model and effort level in Claude Code](https://claude.com/blog/claude-model-and-effort-level-in-claude-code) — the decision framework above
- [Model configuration](https://code.claude.com/docs/en/model-config) — effort levels, defaults, `/effort`, `/model`
- [Manage costs effectively](https://code.claude.com/docs/en/costs) — spend drivers, `/usage`, agent team costs
- [Pricing](https://platform.claude.com/docs/en/pricing) — current per-token rates
- [Subagents → Choose a model](https://code.claude.com/docs/en/sub-agents) — model resolution order for subagents
- [Agent teams](https://code.claude.com/docs/en/agent-teams) — teammate model setting, token scaling

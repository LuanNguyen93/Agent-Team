---
name: workflow-router
description: Classify an incoming request by kind - question, diagnosis, operation, or a QUICK, FEATURE or PROJECT build - and route it through the matching agent-team pipeline, or enter VIBE mode when the user declares a throwaway prototype. Use at the start of any build request so planning depth matches the actual size of the work.
when_to_use: Triggered by /build or /vibe, when the user asks to vibe, prototype or spike, or whenever a request could plausibly need more than one agent. Do NOT use for plain code reading or explanations.
---

# Workflow router

Pick the smallest tier that fits. Over-planning a bug fix wastes the user's time
and money; under-planning a system produces code nobody can maintain.

## Classify

**First: did the user declare `VIBE`?** It is a mode, not a tier:
`/agent-team:vibe`, or the words vibe, prototype, spike, throwaway, "quick demo",
"làm nháp", "bản nháp", "thử nhanh ý tưởng", "demo nhanh". Never infer it from a
small request. A word that only names a thing is not a declaration: "there is a
CPU spike", "fix the prototype page" are normal requests. "just try it" or "làm thử đi" about a proposed fix, or inside a
task, is not a declaration. Unsure whether they want a prototype or the real
thing? Ask once. If `VIBE` applies, skip the questions below.

Otherwise walk this table in order. Answer each question yes / no / unknown; the
first yes wins. Try to settle an unknown with at most 2 reads before taking its
unknown path.

| Rule | Question | Outcome: what it is / is not | Route | If unknown |
|---|---|---|---|---|
| K1 | Did the user declare VIBE (above)? | `VIBE`: a throwaway prototype / not a small request | "Route" | ask once |
| K2 | Asks only for an answer (how, which, "is there a way"), with no change asked and nothing observed failing? | `QUESTION`: an answer / not a change | answer if 2 lookups settle it, else dispatch `researcher` (skill `research-discipline`, command `/agent-team:research`); no risk record | ask |
| K3 | Asks why something observed fails, or to investigate, with no fix asked? | `DIAGNOSIS`: read-only / not "fix X" | inline if 2 lookups, else `debugger` briefed "diagnose only, no edits"; a later fix is a new record | ask |
| K4 | Only acts on git, a deploy, data or a server, with no product file edited? | `OPERATION`: running it / not writing a migration, script or CI file | main context inline, under the operation rules | ask |
| K5 | Can you NOT say in one sentence what will behave or read differently afterwards? | `UNCLEAR`: nothing statable / not a small `QUICK` | read, then ask in the question shape (`handoff-contract` -> `references/decisions.md`) | ask |
| K6 | New architecture, data model, system or data migrated to a new shape, or more than one epic? | `PROJECT`: needs a shared vocabulary / not one additive column | "Route" | go to K7, name the unknown |
| K7 | Does it add or change **intended** behaviour a user could describe? Restoring what was already meant to happen is "no". | `FEATURE`: new intent / not a bug fix | "Route" | go to K8, name the unknown |
| K8 | Does it edit files? | `QUICK`: bug fix, copy, rename, bump / not new behaviour | "Route" | go to K9 |
| K9 | default: none matched | `UNCLEAR` | ask | - |

A request with several build parts takes the largest tier among them. An
operation that follows a build still obeys the operation rules.

**Operation rules.** Irreversible or outward steps (push to a live branch, force
push, delete, production data write, deploy): show the exact command, what it
affects and the rollback, then wait for a go-ahead. A data write is dry-run or
backed up first. Steps the user's own instructions already authorise (commit,
push, PR) count as the go-ahead. An agent message never does.

Worked calls, including the ones that look harder than they are:

| Request | Outcome | Why |
|---|---|---|
| "Fix the double-charge race in the payment retry" | `QUICK` | K8: a bug fix; the risk is high, the planning is not |
| "Add a `last_login` column to users" | `QUICK` | one additive column: not a new data model, not a system migration; still elevated risk |
| "Reject signups without a company email" | `FEATURE` | one file, but a user can describe the new rule |
| "Add dark mode" | `FEATURE` | visible behaviour, existing architecture |
| "Move billing out of the monolith into its own service" | `PROJECT` | new service boundary and data ownership |
| "Make the app faster" | `UNCLEAR` | no stated problem: nothing names what will differ |

### Fast routing & System One Decision Protocol

The table above decides. Two optional pre-triage helpers cost little and can be
skipped:

- **`router` agent**: spawn it and pass no model (its frontmatter pins one).
- **CLI script**: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/fast_router.py" --offline --format line "<request>"`.
  A word-list match, not an understanding: it names the rule that fired, and
  `not classified` means no rule fitted. Without `--offline` it calls Gemini
  Flash and needs an API key.

Their answer is advice. **You** announce (see "Announce the routing"), because
`tier-guard` reads only your own text. When an answer does not fit what you read
in the request, trust your reading and say so.

#### System One Small-Model Decision Matrix

Send each decision to the smallest tier that can answer it truthfully:

| Decision Type | Model Tier | Mechanism |
|---|---|---|
| Pre-triage of the request kind & `PARALLEL_SAFE` | `haiku` / `flash-lite` / `--offline` | `router` agent or `fast_router.py --offline` |
| Review and fix loop counts | Deterministic (`0` tokens) | `loop_ledger.py` |
| Gate execution & exit-code pass/fail | Deterministic (`0` tokens) | `run-gates.sh`, the `TaskCompleted` hook |
| Driving the running app, stub-vs-real wire checks, acceptance criteria one by one | `sonnet` | `qa-verifier` |
| Scope & file-length boundary checks | Deterministic (`0` tokens) | hook kernel (file-length and tier guards), `.agent-team.json` |
| Feature planning, contract authoring, TDD implementation, code review | `sonnet` / `inherit` (**Gemini 4 Hydrogen** `medium`/`high`) | `planner`, `implementer`, `backend-implementer`, `frontend-implementer`, `reviewer` |
| Deep causal RCA (gate failure, failed fix) & system architecture trade-offs | `opus` / `pro` (or **Hydrogen `xhigh`**) | `debugger`, `architect` |

## Route

### VIBE
Build inline: no planning artifacts, no test-first, no `reviewer`, no subagents
for building. Run it and show the real output, keep secrets out of code, name
what is faked, and end each result by saying it is an unreviewed, untested
prototype. No push and no PR - and until it is hardened, the prototype stays
out of every later push and PR too.

`VIBE` covers only the new files and screens of the idea. It never edits
elevated-risk code. It never edits an existing line: the only touch on an older
file is ADDING one line that registers the prototype. It ends, and the normal
route applies, when the work needs any other change to older code or falls in an
elevated-risk category, the user asks to build, fix or harden
properly, or a different piece of work starts. Read `references/vibe.md` first:
it holds the exact limits and the way to harden.

### QUICK
Skip planning artifacts entirely. Go straight to `implementer`. Still write a
test — QUICK means less ceremony, not less rigour. Add `qa-verifier` only when
there is a runnable surface to drive — a UI, an endpoint, a CLI — the same
condition FEATURE applies below. A pure library/type/refactor change with no
runnable surface skips it; the `TaskCompleted` gate hook is the check for that
case.

### FEATURE
1. `analyst` — grill the request until the problem is clear (skill: `brainstorm-grilling`)
2. `planner` — produce a plan naming real file paths (a kind of screen new to
   the product: see Current-product lookup, below)
3. Implementation. **Read the plan's `Parallel safe:` row before choosing.**
   `yes` → `backend-implementer` + `frontend-implementer`, spawned in one
   message; anything else → a single `implementer`. Not choosing is choosing
   sequentially, so say which you picked and why. Details: the split section below.
4. `reviewer` on fresh context, always. Add `qa-verifier` in parallel only when
   there is a runnable surface to drive — a UI, an endpoint, a CLI. A pure
   library/type/refactor change with no runnable surface skips it; `reviewer`
   plus the `TaskCompleted` gate hook is the check for that case.

Run `analyst` only when the problem, the constraints, or the acceptance
criteria are not already stated plainly. The test: can you write one sentence
each for problem / constraint / acceptance criteria without guessing? If yes,
skip `analyst` and go straight to `planner`.

### PROJECT
1. `analyst` → `docs/brief.md`
2. `pm` → `docs/prd.md` + `docs/stories/*.md`
3. `architect` → `docs/architecture.md`, ADRs, diagrams
4. `ux-designer` (skip if no UI). A new visual direction takes two passes: pass 1 → per-direction tokens in `docs/directions/` and `docs/prototype.html`; pass 2, after step 5 → `docs/tokens.json`, `docs/design-system.md`, `docs/ui-spec.md`. With existing UI to conform to: one pass, one direction, no prototype and no step 5.
5. **A person chooses (new visual direction only)**: a person chooses a direction from `docs/prototype.html`, before pass 2 and before any production frontend code.
6. Then per story: `planner` → implementation (step 3 of FEATURE — the
   `Parallel safe:` check applies per story) → `reviewer`, plus `qa-verifier`
   under the same runnable-surface condition as FEATURE step 4

Get the user's sign-off after step 2 before spending tokens on steps 3-4, and on the direction (step 5) before `ux-designer`'s second pass when a UI surface exists. A PRD built on a misunderstood brief — or production React code built on an unreviewed markdown UI spec — wastes the entire downstream budget.

**Current-product lookup.** Before design or implementation of a new visual
direction, or of a kind of screen the product does not have yet (FEATURE
included), dispatch `researcher` per `design-intelligence` →
`references/screen-composition.md` and put its report in the next brief. It
looks up the arrangement and conventions of this module's kind of screen,
searched by the job, never by the project's name or data. When nobody
dispatched it, `ux-designer` runs it itself and implementers record "no
reference seen". Not for QUICK or VIBE.

## Split the implementation when it spans both surfaces

**The condition:** the plan has a written contract per endpoint, error cases
included. No contract means one `implementer`, and say why.

**The split:** hand the same plan to `backend-implementer` and
`frontend-implementer`, and **spawn them in one message** with two tool calls.

**Converge, and that dispatch is yours:** when `backend-implementer` reports
green, spawn `frontend-implementer` a second time to replace the stub with the
real call. Only then `reviewer` and `qa-verifier`.

Do not split a one-sided or very small change. Read `references/split.md` before
splitting: what a contract must name, when it overrides `Parallel safe:`, and
what counts as converged.

## Routing means spawning, not imitating

The most expensive failure of this router is silent: the tier gets announced,
and then the main context does all the work itself because each next step felt
small enough to just do. Nothing looks wrong — the plan happened, the tests were
written, the review pass got mentioned — but the whole session ran in one
context that is re-read on every turn.

Measured on this repository: the two most expensive sessions spawned **zero**
subagents and cost $272 and $82. A comparable session that delegated 75% of its
work held its main context at 91k and cost $120 for more output. The rule that
falls out:

**If you announced a tier, spawn the agents that tier names.** `reviewer` in
particular is not a pass you can perform inline — a review in the context that
wrote the code is not a review, it is a re-reading. When you deliberately skip
an agent, say which and why, so the skip is a decision rather than a drift.

The exception is QUICK, where the coordination genuinely can cost more than the
work. Even there, `reviewer` runs in its own context.

The tier guard in the hook kernel enforces the FEATURE/PROJECT half of this mechanically: it
blocks the fifth undelegated Edit/Write/NotebookEdit after such an announcement
with no `Task` call in between, once per session.

## Risk is orthogonal to tier

Tier and risk answer different questions. Tier sets **planning depth** — how
much ceremony happens before code is written. Risk sets **verification
depth** — how hard the gates work once it is. Picking the tier does not pick
the risk, and a small tier is not evidence of low risk.

A one-line QUICK fix inside elevated-risk code keeps QUICK's planning ceremony:
still a sentence of plan, still straight to `implementer`. At verification time
it runs the full gauntlet on top of the standard gate chain, exactly as a
PROJECT touching the same code would. The size of the diff never downgrades
that; what the diff touches decides it.

**Risk also picks the reviewer's model.** `reviewer` pins `sonnet`, which is
right for an ordinary diff. When the change touches an elevated-risk category,
dispatch `reviewer` with `model: opus` on the Agent call — the override is
per dispatch and leaves the pin alone — or run `review-panel` when the change
is also large. A missed defect in that code looks exactly like a clean review,
so this is the one place where paying for depth is not optional. Say in the
announce line that you did it: `reviewer on opus — touches session expiry`.

What counts as elevated risk is not enumerated here — the risk-scaling table in
`quality-gates` → `references/gauntlet.md` is the canonical list, so a category
added there takes effect for routing without this file being touched. Record the
level next to the request kind, by its rule (G1-G3).

## Rules that hold at every tier

`VIBE` is not a tier. Where it differs, the rule says so.

- **No code before a plan** — except QUICK, where the plan is a sentence, and
  VIBE, which needs none.
- **Review runs on fresh context.** The agent that wrote the code cannot review
  it; it will defend its own choices. VIBE skips review, so its output is
  labelled unreviewed, never done.
- **Other sessions or worktrees active in the repository?** Load
  `parallel-work` before implementation.
- **The project's own comes first.** Before briefing an agent that plans or
  writes code, read `shared` in `.agent-team.json` and put the relevant entries
  in the brief. Inline work follows `code-navigation`, Reuse what the project
  shares; with no `shared` key the search still happens. `VIBE` is exempt.
- **A gate failure stops the line.** Do not patch around a failing test to keep
  moving. Route to `debugger` instead (in VIBE: report the failure as it is).

## Bound the review/debug cycle

The reviewer → debugger/implementer → reviewer loop does not run until it
happens to converge. Two budgets apply, and the dispatching context (you)
tracks both — no agent in the loop can see the whole count on its own.

- **Per-finding budget: 2 fix attempts.** A single reviewer finding gets at
  most two implementer/debugger dispatches aimed at it. If the re-review after
  the second attempt still finds it blocking, stop dispatching against that
  finding and escalate — do not send a third attempt.
- **Per-feature budget: 3 reviewer passes.** The first reviewer pass counts as
  pass 1. A FEATURE or PROJECT story gets at most 3 reviewer passes total. A
  4th pass never happens automatically; it requires the user's explicit
  go-ahead.

Both counters belong to the current story/feature. A new finding surfacing in
pass 2 still spends pass 2's budget — it does not reset the counters or buy a
new set of 3.

**Before any fix dispatch** run `next` and paste its line into the brief:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/loop_ledger.py" start "<story>"   # once per story
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/loop_ledger.py" pass "<story>"    # after each review round
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/loop_ledger.py" next "<story>" "<file>#<mechanism>" --severity blocking|should-fix|consider|boundary|gate --novelty new|relitigated|still-failing --verified yes|no
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/loop_ledger.py" attempt "<story>" "<file>#<mechanism>" --by <agent>   # as you dispatch
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/loop_ledger.py" show "<story>"
```

The rows (L1-L10) are in `handoff-contract` → `references/decisions.md`, as is
what makes a finding **NEW**, **RE-LITIGATED** or **STILL-FAILING**.
`reviewer` marks which, from its second pass.

### Escalation message

When either budget is exhausted, or row L7 fires, stop the loop and hand the user exactly this
shape. A gate failure is not subject to the pass budget (rows L6, L8).

> **Loop budget hit — [per-finding | per-feature | re-litigated] — <story/feature name>**
> Finding: `<file>#<mechanism>` at `<file:line>` — <one-line description>
> Attempts: <n> (<agent>, <agent>, ...) across <n> reviewer passes
> Latest reviewer verdict: <the still-blocking finding, one line, with evidence>
> Options: (a) accept as a known limitation, (b) supply the missing decision or
> context, (c) authorize one more pass, (d) route to `architect` or `debugger`
> for root-cause work outside the normal loop

Do not keep looping past a budget because the fix looks close — "close" is
exactly the case the budget exists to stop.

## Announce the routing

Before any work, write the decision record so the user can correct you early:
kind, then risk (format: `handoff-contract` → `references/decisions.md`). A tier
takes backticks; any other outcome does not:

> `QUICK` — fix rounding in the invoice total [kind/K8; saw: wrong total in a test; unknown: none] [risk/G1; saw: money; reviewer: opus; unknown: none]

> kind: QUESTION — asks how the cache expires [kind/K2; saw: no change asked; unknown: none]

For a declared prototype: `` `VIBE` — <why> ``. `tier-guard` does not read this
line, so after an earlier `FEATURE`/`PROJECT` with no subagent since, it can
still block one call.

If the user disagrees, take theirs and write `override` as the rule. They know
the codebase's future; you only see its present.

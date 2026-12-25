---
name: context-discipline
description: Keep the working context small, scoped and truthful - declare what part of the repo this team owns, fold sub-work into subagents, and re-state the constraints that a compaction silently deletes. Use at the start of any session and whenever context grows long.
when_to_use: Starting work in an unfamiliar or shared repository, delegating a sub-task, or resuming after a compaction or summary. Do NOT use as an excuse to skip reading code that is genuinely in scope.
---

# Context discipline

A large context window is not a large working memory. As the context fills,
recall degrades - and the model does not report an error, it simply attends
less accurately to the signal buried under the noise. Every token that enters
the context has to earn its place.

Four operations, in the order you should reach for them:

| Operation | Meaning | Where it lands here |
|---|---|---|
| **scope** | decide what is even eligible to enter | `references/scope.md` |
| **isolate** | run sub-work in a context that is not this one | fold, below |
| **compress** | keep the conclusion, drop the transcript | evidence, below |
| **write** | put durable facts in a file, not in the conversation | artifacts, memory |

## 1. Scope before you search

In a shared repository you rarely own all of it. Joining a project to work on
the backend does not make the frontend your business - reading it costs context,
reviewing it produces findings nobody asked for, and changing it is out of bounds.

Read `scope` from `.agent-team.json` before the first search. If it is absent
and the repository clearly has more than one surface, **ask which part this team
owns** rather than assuming all of it. The full rules, the config shape, and
what "out of scope" permits are in `references/scope.md`.

Out of scope does not mean invisible. You may read an out-of-scope file as
**evidence** - to learn the contract a caller expects. You may not plan, change,
gate or review it, and a finding there is reported as a note to the owning team,
never as a blocking review item.

## 2. Fold sub-work into a subagent

When a sub-task will generate a lot of intermediate material - a wide search, a
long file crawl, a noisy test run, an exploratory read of an unfamiliar module -
run it in a subagent and keep only what it returns. The intermediate tokens die
with that context instead of sitting in yours for the rest of the session.

Fold when the sub-task is:

- **wide** - it touches many files to answer one question
- **noisy** - most of what it reads is not the answer
- **self-contained** - you can state what it must return in one sentence

Do not fold when you need the material itself, not a summary of it. A subagent
that reads the code you are about to change and hands you a paraphrase has cost
you the accuracy of the actual source. Fold the *search*, keep the *reading*.

The agent chain in this plugin is already this pattern: analyst, planner,
implementer and reviewer each hold their own context and pass an artifact. The
leak is when the main context does the work itself instead of delegating.

This applies as much to fetching as to searching. WebFetch, WebSearch, and any
long document or API response are payloads, and a payload read into the main
context stays there for the rest of the session, re-read on every turn that
follows. Measured on this repository: one session's main context took 227k
tokens of WebFetch across 16 calls - 36% of a 729k context - and paid for it on
every subsequent turn. Fetch research material inside a subagent and keep only
its distilled report; the raw payload dies with that context instead of being
re-read for the rest of the session. The heavy-load guard is the enforcement
backstop for this - it blocks a WebFetch or Skill load into an already-large
context once - but the hook is a backstop for a mistake, not the reason to do
it right; fetch in a subagent by default.

## 3. Keep evidence, not transcript

When you summarise what happened, keep:

- the exact command and its exit code
- the failing assertion, verbatim
- file paths and symbol names you will need again
- the decision and the reason for it

Drop the reasoning that led there, the paths you abandoned, and the full output
of anything that passed. A gate that passed needs one line; a gate that failed
needs its real output. A failed tool call is waste in the context too:
`tool-discipline` covers the ones that are predictable.

## 4. What must survive a compaction

This is the failure mode that costs the most and is noticed the least. When a
long session is summarised, the material that gets dropped first is the
material stated once at the beginning - which is exactly where constraints live.
The work then continues, fluently, without them.

After **any** compaction, summary, or context handoff, re-state before doing
anything else:

1. **Scope** - which part of the repository this team owns
2. **The declared dependency rule** and any ADR the work is bound by
3. **The real gate commands**, and which of them have actually been run
4. **What is still unverified** - assumptions and open questions carried forward

If you cannot recover one of these from the surviving context or from a file on
disk, say so explicitly and re-derive it. Do not proceed on a constraint you
half remember. The full checklist is in `references/compaction.md`.

Write durable facts to disk *before* they are needed, not after: `.agent-team.json`
for scope and gates, an ADR for a structural decision, the plan file for the
task list. A fact in a file survives a compaction; a fact in the conversation
does not.

## 5. A long context is billed again on every turn

This is the part that is invisible while it happens. A context is not paid for
once when it is built — it is re-read on every request that follows it. The cost
of a session is roughly **context size × number of turns**, so a context that
doubles halfway through does not cost 2x more, it costs 2x more *for every
remaining turn*.

Measured on this repository with `scripts/measure-tokens.js`:

| | |
|---|---|
| Share of spend that was re-reading existing context | **53%** |
| Most expensive session, all in one context, no delegation | **$272** |
| That session's context, start → end | 50k → **729k** |
| One skill load, in one turn | **234k tokens**, and cost per turn went $0.49 → $1.55 |
| `WebFetch` — 16 calls | **227k tokens, 36%** of everything that filled it |
| `Bash` — 154 calls | 31k tokens, 5% |

Read the last two rows together, because they are the counter-intuitive part.
The 154 Bash calls are not the problem; one WebFetch costs about a hundred of
them. What makes a turn expensive is the size of what it drags in, not how many
turns there are — and a fetched page is never reclaimed, so a page pulled in at
turn 50 is still being re-read at turn 400.

Worth naming: none of this was doctrine. The plugin's own skills did not appear
in the top ten of that session. The expensive things were a skill read into the
wrong context and a handful of web pages.

Three rules follow from that, in the order they pay off:

1. **Compact or hand off before the context passes ~150k.** Past that point
   every further turn is paying to re-read material it is mostly not using.
   Section 4 is what makes this safe to do.
2. **Pull heavy material in inside a subagent, not here.** A large reference
   skill, or a fetched web page, read into the main context stays there for the
   rest of the session. Read in a subagent, it dies with that context and you
   keep the conclusion. This is the fold from section 2, applied to doctrine and
   to sources rather than to code. Fetch the page, return the answer — not the
   page.
3. **Delegate by default on anything wide.** In the sessions measured above, the
   two most expensive spawned **no subagents at all** and did the work inline;
   the session that delegated 75% of its spend held its main context at 91k.

Run `node scripts/measure-tokens.js --fillers` to see the same breakdown for the
project you are in. It reports the main/subagent split per session, so "we should
delegate more" becomes a number rather than an opinion.

## 6. Small Models (SLMs) & Selective Inspection

Frontier reasoning models (`opus`, `pro`) are expensive and slow. Modern small models
(`haiku`, `flash`, `flash_lite`) are 10-20x cheaper and respond in milliseconds:

1. **Tiered Model Delegation (`Hydrogen + Flash + Pro` Triad)**:
   - **Triage & Routing**: Always run on `haiku` / `flash_lite` or `--offline` (instant System One).
   - **Quality Gates & Test Execution**: Run deterministically (`run-gates.sh`, the `TaskCompleted` hook) — zero tokens.
     Running full test suites or verifying exit codes on any model wastes budget a script does not spend.
   - **Search Folding**: Run on `haiku` / `flash`.
   - **Core TDD Implementation & Planning (`sonnet` / `inherit` -> Gemini 4 Hydrogen `medium`/`high`)**:
     Handles 80%+ of execution (`analyst`, `pm`, `ux-designer`, `planner`, `implementer`, `backend-implementer`, `frontend-implementer`, `reviewer`, `qa-verifier`) with fast tool-calling and flat token economics (`$1.50/$7.50`), avoiding Argon/Carbon latency and cost overhead.
   - **Architecture & RCA Debugging (`opus` / `pro` or Hydrogen `xhigh`)**: Reserve `pro` exclusively for `architect` (system boundaries/ADRs) and `debugger` on a gate failure or a fix that did not hold.
2. **Selective File Inspection & ACI Context Kernel (`context_kernel.py`)**:
   - Never dump an entire 800-line file into context just to inspect a 20-line function.
   - Use `python3 plugins/agent-team/scripts/context_kernel.py skeleton <dir_or_file>` (RepoGraph / Aider AST Skeletonization — cuts ~93% of tokens) to inspect signatures and `[Lstart-Lend]` coordinates first.
   - Use `python3 plugins/agent-team/scripts/context_kernel.py extract <file> <symbol>` (AutoCodeRover surgical AST retrieval) or targeted line ranges (`StartLine`/`EndLine`) to load only the target function.
3. **Piped Output & Log Sanitization (`context_kernel.py compress-log`)**:
   - A passing test suite needs one line (`"59 tests passed in 0.6s"`), not 500 lines of dots or verbose logs. When a command fails, pipe or filter through `python3 plugins/agent-team/scripts/context_kernel.py compress-log` (SWE-agent ACI observation masking) to include only the relevant failure capsule and summary.
4. **MCP Schema Compression & Gemini Prefix Caching (`context_kernel.py compress-mcp` / `prefix-pack`)**:
   - Eliminate Tool Space Interference (TSI) by compressing MCP tool schemas via `python3 plugins/agent-team/scripts/context_kernel.py compress-mcp <mcp_tools.json> --query "<task>" --limit 10`.
   - Structure immutable static prefixes ($\ge 4,096$ tokens) for Gemini Implicit/Explicit Context Caching via `python3 plugins/agent-team/scripts/context_kernel.py prefix-pack <dir_or_file> --limit 50`, keeping mutable tool outputs redirected to files (`kernel-tool-forge`).
5. **Strict Handoff Capsule (30-50 lines)**:
   - Inter-agent reports must be concise capsules (`[observed]`, `[inferred]`, `[assumed]`),
     never narrative essays re-explaining the entire project history.

## Never do these

- Load the whole repository "for context" when the task names its files
- Load a large reference skill, or fetch a web page, into the main context when
  a subagent could read it and hand back the answer
- Keep working in a context past ~150k because compacting feels like losing
  progress - section 4 is how you keep the progress
- Treat a compaction summary as authoritative about what was verified - it
  records what was said, not what was run
- Report a constraint as satisfied when you only remember agreeing to it
- Delegate a question to a subagent and then re-read the same files yourself
- Silently widen scope because a fix "was easier over there"

## Reporting

When context has been folded or scoped, say so in the closing block from
`handoff-contract`, under **Not covered**:

> Not covered: `web/` - out of scope for this team per `.agent-team.json`;
> the two callers of `GET /api/reports` there were read as evidence, not changed.

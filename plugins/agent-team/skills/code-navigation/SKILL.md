---
name: code-navigation
description: Find code by structure rather than by crawling files - query an index or language tooling first, establish the blast radius before changing a shared symbol, and never treat a grep miss as proof of absence. Use before reading, planning, changing, or reviewing unfamiliar code, and before writing UI, logic or a check that the project may already have.
when_to_use: Locating where something lives, tracing a flow, finding every caller before a change, or judging what a change can break. Do NOT use as a substitute for reading the code it points you at.
---

# Code navigation

The default failure is not getting lost. It is **crawling** — grep, open a file,
grep again, rebuild the call graph by hand — and arriving with a confident map
that is missing the one edge that mattered.

## Order of discovery

Cheapest and most complete first. Drop to the next only when the one above is
unavailable:

1. **A code index**, when the repository has one — a `.codegraph/` directory
   means one query returns the relevant source, the call paths between symbols,
   and the blast radius, including dynamic-dispatch hops. Commands in
   `references/codegraph.md`.
2. **AST Skeleton & Surgical Extraction (`context_kernel.py`)** — when no
   `.codegraph/` exists, run `python3 plugins/agent-team/scripts/context_kernel.py skeleton <path>`
   to get the AST signature map with `[Lstart-Lend]` spans (~93% token reduction),
   then `python3 plugins/agent-team/scripts/context_kernel.py extract <file> <symbol>`
   to read only the target AST node instead of dumping entire files.
3. **Language tooling** — the type checker, "find references", the build
   system's dependency graph. It knows what text search cannot.
4. **Search** — `rg` for a symbol, `git log -S` for when a behaviour appeared,
   `git blame` for why.
5. **Reading files**, once you know which ones.

Most crawling is step 3 and 4 doing step 1's job.

## Do not delegate the search you can answer directly

A structural query answers in one call. Handing the same question to an
exploration subagent that reads files reintroduces the crawl and pays for it
twice — the subagent burns the context, and you still have to verify its
summary. Delegate breadth, not structure: many independent questions, yes; one
call graph, no.

## A search that found nothing has not proved anything

Text search cannot follow: dynamic dispatch and interface→implementation,
dependency injection, string-keyed registries and event names, reflection,
generated or bundled code, framework routing that maps a URL to a handler by
convention, re-exports and barrel files that rename on the way through.

So `[observed] rg found no callers` supports only `[inferred] there may be no
static callers`. Before deleting or changing a signature on that basis, check
the graph, the DI container, the route table, and the string literals. Say which
of these you checked — that list is the evidence, not the empty grep output.

## Establish the blast radius before you change a shared symbol

Before editing anything with more than one caller, get: every caller, every
implementation of the interface, and the tests that cover them. `planner` names
them in the plan, `implementer` checks them before changing a signature, and
`reviewer` treats an unexamined caller as a real finding.

The question is not "does my change compile" but **"which callers assumed the
old behaviour"** — a compatible signature with different semantics breaks
silently, which is worse.

Then find the tests the change actually affects, and run those first — a fast
targeted run before the full suite is a shorter feedback loop, not a substitute
for it.

## Reuse what the project shares

This rule goes by what the code does, inline included: a piece of UI (markup or
a control), a literal style value, state or effect logic, a helper, a client or
wrapper for a service, a validation, an error shape, a mapping or formatting
step, a new file or folder. Before you write any of these, search for anything
that already does the job, shared or not. In this order:

1. **Use** it.
2. **Extend** it when it nearly fits: add the prop, parameter or variant, keep
   its callers working, and say what you added.
3. **Create** only when nothing does the job, or you can show why neither using
   nor extending works: name what extending would break, or the architecture
   boundary that forbids it. State what you searched and found.

"It lacks X", "requirements differ" without saying how, and "it has many
callers" are reasons to extend, not to create.

If what does the job is private to another feature and you are its second user,
move it to the shared place and point both at it. Do not copy code that does the
same job; only a reason under 3 permits another copy. A copy is code that does the same job and would change for the same
reason. Idiom, boilerplate, test setup and code that only looks alike are not
copies. "Duplicate once and wait" applies only to code that looks alike but does
a different job; code that does the same job is used, extended, or moved to the
shared place, so it never permits a second copy of it.

If what you would extend or move is outside your scope or track, or is a file
your role may not edit, do not copy it and do not work around it. Use it as it
is when that fully does the job. Otherwise build what does not depend on it,
stop on that part, and hand it back in your report, naming the extension needed.

**Shared** means: listed under `shared` in `.agent-team.json`; or in a place
meant for sharing and not inside a single feature's folder, such as components,
ui, hooks, lib, utils, common, shared, core, pkg, internal, theme, tokens or a
workspace package; or already imported by two or more unrelated features.
Conventions that sibling files follow (validation, error shape, naming, folder
layout) count too.

**Search** the record first, then by name and by behaviour (synonyms), then how
sibling features do the same job, then libraries already in the manifest.

**Nothing new.** `Reuse: nothing new` means the change only edits values or text
in lines that exist, or wires together things that already exist, and writes
none of the kinds above. Only then do you skip the search.

The record's format, what a missing or stale one means, and where to look for
each kind of thing: `references/reuse.md`.

## An index can be stale

Any derived view — a graph, a cached symbol list, a summary from an earlier
turn — describes the code as of some moment. Before trusting it for a claim,
check its freshness, and read the file directly when it is behind. Treat an
index answer as `[observed]` only when you have reason to believe it is current;
otherwise it is `[inferred]`, per `handoff-contract`.

## Report what you searched

State the tool, the query, and the scope: "graph query for `AppButton` callers
across the repo" or "`rg` over `src/`, excluding generated". A finding with no
stated scope cannot be judged, and a scope silently narrower than the reader
assumes is how a missed caller ships.

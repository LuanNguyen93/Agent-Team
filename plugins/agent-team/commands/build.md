---
description: Route a build request through the agent team at the right planning depth - QUICK, FEATURE, or PROJECT.
argument-hint: [what you want built]
---

Route this request through the agent team: **$ARGUMENTS**

Load the `workflow-router` skill and follow it.

1. **Classify** the request with the K table in `workflow-router` → "Classify"
   and write the decision record before doing anything else, so the user can
   correct you. A QUESTION, DIAGNOSIS or OPERATION is not forced into a tier:
   - a tier: `` `QUICK` — <why> [kind/K<n>; saw: <fact>; unknown: <none|what>] ``
   - any other kind, without backticks: `kind: DIAGNOSIS — <why> [kind/K<n>; ...]`
   - risk, before any implementation: `` `ORDINARY` — <why> [risk/G<n>; saw: <fact>; unknown: <none|what>] ``,
     levels in `quality-gates` → `references/gauntlet.md`, "Risk scaling". A
     QUESTION has none.

   The `router` agent can do the classifying cheaply; the announcement is still yours.
2. **Route** as that table says for the outcome.
3. **Stop for sign-off** after the PRD on a PROJECT, before spending tokens on
   architecture and design.

Hold these regardless of tier:

- No code before a plan — on QUICK the plan may be one sentence.
- Review runs on a fresh context. The agent that wrote the code does not review it.
- A failing gate stops the line. Route to `debugger`; do not patch around it.

`/agent-team:build` always leaves `VIBE`. If the request names something built in
`VIBE` mode, this means harden it: follow
`workflow-router` → `references/vibe.md`.

QUESTION, DIAGNOSIS and OPERATION follow their own routes in that table, not a
build pipeline.

---
name: anti-patterns
description: Questions to ask before and while writing code, so the common defects are not written at all - partial failure, a second writer or copy that diverges, producer and consumer that disagree, tests that stay green on broken code, controls wired to nothing. Use when writing, planning, debugging or reviewing code.
when_to_use: Any change to behaviour. Do NOT use for pure reads, prose or generated files, and do NOT use a pattern's name as proof of a defect.
---

# Anti-patterns

Most defects that reach review are not style. They are a path nobody walked: the
step that fails after the money moved, the second copy that disagrees. Ask
before you write, while the answer is still cheap.

## Ask before writing

Ask the ones your change touches. A one-line change usually touches one or none.

1. **What if this stops halfway?** A throw, timeout or early return right after
   a side effect, or a step that fails and nobody checks: what is left behind,
   what releases it, and what is the caller told?
2. **Who else writes this, or holds a copy of it?** A retry, a concurrent
   request, a second code path, a dry run, a test double, a list that mirrors
   this one. What makes them agree? What other list, registry or manifest must
   name this?
3. **What does the other side actually send and accept?** Open its code or
   schema: null, absent, extra, untrimmed, the error body.
4. **What breakage would leave my test green?** Name the most likely wrong
   implementation, then make the test fail on it.
5. **Who triggers this, and what happens then?** Follow each control, handler,
   flag and limit from trigger to effect, on every path that reaches it.
6. **How many times does this run, and on how fresh a value?** Once, or per
   item, request, render, instance? What if the value it depends on changes, or
   fetching it fails?
7. **What did I just make harder to change?** A rule now stated twice, structure
   for one case, one more flag on a growing condition.

When an answer shows a defect in code you are writing, write the failing test
for that path first (`tdd-discipline`). For an accepted risk, state the reason
where the code is. A question you could not answer from the code goes under Open
in your report as `[assumed]`.

## What is not an anti-pattern

- Idiom of the language or framework, and this codebase's conventions of style,
  naming and structure. A defect repeated from existing code is still a defect:
  say so in your report instead of copying it.
- A deliberate trade-off with its reason stated.
- The duplication `code-navigation` allows: code that only looks alike and does
  a different job.
- A pattern's name is not evidence. A claim needs the failing input or path and
  the wrong result; a structural claim names its present cost.

## Look up

- `references/lookup.md`: named anti-patterns, each with its tell and fix or
  owner. Open the family that matches the question you could not answer.
- `${CLAUDE_PLUGIN_ROOT}/stacks/<stack>.md`, "Things to check in review on this
  stack": read it before writing on that stack. Skip it on a one-line change.
- A rule that holds for one project only (a folder a deploy list must mirror, a
  script that is replayed) belongs in that project's `CLAUDE.md`, not here. When
  you find one, suggest it in your report.

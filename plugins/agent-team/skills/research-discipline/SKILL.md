---
name: research-discipline
description: Answer a question with evidence - how the codebase works, which option to choose, or what a primary source says about a version, limit, price or API. Fixes the question and depth first, ranks sources, hunts the disconfirming case, and reports the answer before the evidence.
when_to_use: Any question whose answer needs reading code or checking sources. Do NOT use for building or changing code, or for reverse-engineering a competitor product - that is `market-recon`.
---

# Research discipline

The default failure is a fluent answer from memory, or a tour of everything read.

## Before reading

1. Restate the question in one sentence.
2. Name the decision it serves. If you cannot, the question is not sharp: ask
   one clarifying question, or state the interpretation you chose.
3. Set the depth. A lookup is one search, one file read, or one page fetch.
   - **quick**: 5 lookups or fewer.
   - **standard** (default): 15 lookups or fewer.
   - **deep**: 40 lookups or fewer. Only when a wrong answer is expensive.

   When the budget is spent, stop and report what is open. Never widen silently.
4. Pick the kind and read its method:

| Question | Method |
|---|---|
| How does X work, where does Y happen, what breaks if Z changes | `references/codebase-question.md` |
| Library A or B, approach 1 or 2 | `references/option-comparison.md` |
| A version, limit, price, API behaviour, standard | `references/external-facts.md` |

## Which source wins

1. The code, and what running it shows
2. Primary documentation
3. Maintainers' statements
4. Secondary write-ups
5. Memory

Label claims per `handoff-contract`. A claim resting only on memory is
`[assumed]`.

## Try to prove yourself wrong

Before reporting, spend one search on the answer being false. Say what you
looked for and did not find. A search that found nothing is not proof of
absence (`code-navigation`).

## Report

1. **Answer** first, in two or three sentences.
2. **Evidence**, each item with its citation: `path:line`, a command and its
   output, or a URL and the date read.
3. **Confidence**, and what would change the answer.
4. **Not checked**.

No padding. No list of everything you read.

When the finding is durable (a decision, a non-obvious mechanism), recommend
saving it with `obsidian-second-brain`. The dispatcher saves it.

## Good and bad

Question: "Can we send 500 recipients in one call to our mail provider?"

Bad:

```
Yes, most providers support this. The latest SDK (v4.2) handles batching for
you, so it should be fine. You may want to consider rate limits.
```

No citation, a version from memory, and no answer the user can act on.

Good (names and numbers are invented to show the shape):

```
Answer: No. One call takes 100 recipients at most, so 500 needs 5 calls.
[observed] https://docs.example-mail.test/limits (read 2026-03-02): "max 100 per request"
[observed] src/mail/send.ts:41 passes the whole list in one call
Confidence: high. A different plan tier with a higher limit would change it.
Looked for and did not find: chunking elsewhere in src/mail/.
Not checked: the per-minute rate limit.
```

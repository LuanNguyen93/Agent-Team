---
description: Answer a research question with cited evidence through the read-only researcher agent, keeping the wide reading out of this context.
argument-hint: [question]
---

Research this question: **$ARGUMENTS**

1. Dispatch the `researcher` agent with:
   - the question, in one sentence
   - the decision it serves, if known
   - the depth: `quick`, `standard` (default) or `deep`
2. Comparing three or more independent options? You may dispatch one
   `researcher` per option in a single message, so they run in parallel. Give
   every one the **same** criteria.
3. Relay the answer: the answer first, then the key evidence, confidence and
   what was not checked. Keep the `[observed]` / `[inferred]` / `[assumed]`
   labels.
4. If the finding is durable, offer to save it with `obsidian-second-brain`.

Do not repeat the reading in this context. Do not start building; that is a
separate request.

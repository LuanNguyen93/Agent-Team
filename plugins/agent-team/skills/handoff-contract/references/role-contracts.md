# Role report shapes

Each role's consumer needs specific fields. Produce these, in this order, after
whatever narrative the role calls for. Every shape ends with the closing block
from `SKILL.md`.

Decision records, ask-or-decide, ADR and loop tables: `decisions.md`.

## The verdict line

A role that judges something — `reviewer`, `qa-verifier`, `debugger` — ends
its report, after the closing block, with one last line and nothing after it:

```
Verdict: PASS | BLOCK | UNVERIFIED
```

It is the one line a script or a dispatcher reads without parsing prose, so it
must agree with the report above it. `UNVERIFIED` is the honest answer whenever
something that decides the outcome could not be run or read; it is never
rounded up to `PASS`. What each word means is stated under each of those three
roles below.

## analyst → pm

```
Problem (one sentence):
Success criteria:      each one checkable
Glossary:              the agreed nouns
Open questions:        [OPEN: ...] with who resolves each
```

Nothing here may be `[assumed]` and unmarked. A brief that quietly fills a gap
becomes a PRD requirement nobody asked for.

## pm → architect, ux-designer

```
Epics / stories:       each story cites the FRs it satisfies
Requirements:          FR-n, each with a Given/When/Then that can be run
Dropped as out of scope:
Requirements I could not make checkable:
```

## architect → planner

```
Shape (three sentences):
Close calls:           the option not taken, and why
Made harder later:     the cost this design pays
Components:            each with what it is NOT responsible for
```

Mark any component or interface that does not exist yet as `[assumed]` until it
is written. Planner cites real paths, and cannot tell yours apart otherwise.

## ux-designer → implementer (or frontend-implementer, on a split)

```
Style direction and why:
DESIGN.md:             path (docs/DESIGN.md, optional/when produced) & audit status
Tokens:                colour by role, type, spacing, radius (docs/tokens.json)
Directions:            each: name, point of view, status chosen / pending / existing
Prototype:             docs/prototype.html (bio_design_gate.py result; rendered: yes / no)
Screens:               each in loading / empty / error / populated, with its screen job (docs/ui-spec.md)
Conflicts:             where the existing codebase disagrees with this system
```

## planner → implementer

```
Steps:                 ordered, each with a real file path and its test
Reuse:                 per new thing: searched <terms> in <scope>; found <path or nothing>;
                       use / extend (what is added) / new because <reason>. "nothing new" only as code-navigation defines it
Unsure about:          [assumed] steps the implementer must verify first
PRs:                   one / independent / stack - per PR: files, hot files, merge order
Rollback:
```

A step naming a path you did not open is `[assumed]`, not `[observed]`.

## planner → backend-implementer + frontend-implementer

Used only when the change spans both surfaces. The same document goes to both
halves, unchanged.

```
Contract:              per endpoint - method, path, request, response
Errors:                per failure - name, status, body shape, what the user sees
Owns shared files:     which track may edit each file both would touch
Reuse:                 same fields, per track
Backend track:         ordered steps, each executable without the frontend
Frontend track:        ordered steps, each executable against stubs only
Parallel safe:         yes / no, and what would make it no
PRs:                   one / independent / stack - per PR: files, hot files, merge order
```

An `Errors` row that says "standard error handling" is not a contract. If the
list is empty, the tracks are not safe to run in parallel — say so.

## implementer (or either split implementer) → qa-verifier, reviewer

```
Built:                 behaviour by behaviour
Reuse:                 same fields, for what was actually built
Suggested shared entry: optional, when the project has no record or lacks an entry
Tests added:           what each one asserts
Rendered:              UI changes only - screen, width, extreme content used, screenshot path; or "not rendered — <reason>"
Screen job:            new or rearranged screens only - module, who, job, how often, where; kind; steps; data volume and deciding fields; block order; primary action; rules with source; references (or no reference seen); unknowns [assumed]
Gate results:          command, exit code, real output
Task sync status:      <checked>/<total> [x] in docs/tasks.md|plan.md|stories (via task_sync.py)
Loop line:             the `loop/` line from the brief, or `no loop line in brief`;
                       add the Failed-Hypothesis Ledger when a fix failed
Blast radius:          touched files, layers, and callers affected
Spec approved:         yes / no — no downgrades the report's confidence
Decisions:             each `DECIDE` record, or none
Deviated from plan:    what and why
Could not do:
```

## qa-verifier → debugger, user

```
| Gate | Command | Result |     PASS / FAIL with output / absent / not run
Findings:              each with evidence
Not verified:          explicitly, and why
```

Absent and not-run are results. Neither is a pass.

Verdict: `PASS` only when every gate that exists ran and passed **and** the
user path was driven. Any failure is `BLOCK`. A gate or a surface you could
not run is `UNVERIFIED`, even when everything you did run was green.

Worked example — the test script is missing:

```
Good:
| Gate | Command | Result |
| typecheck | absent - no type checker configured | absent |
| test | make test | FAIL to run: make: ./run_tests.sh: No such file or directory (exit 2) |
| build | not run - blocked by test | not run |
Not verified: every behaviour; the suite never started.
Verdict: UNVERIFIED

Bad:
Tests look fine, the code is straightforward. Verdict: PASS
```

The bad report claims a result nobody observed. That is the one failure this
role exists to prevent.

## reviewer → user

```
Criteria:              each one met / partially met / missed
Findings by severity:  blocking, should fix, consider, boundary
  each: id `<file>#<mechanism>`, file:line, the concrete failure (input → wrong result), a direction;
        NEW / RE-LITIGATED / STILL-FAILING from the second pass;
        on blocking and should fix, verified: yes|no
Reuse check:           each job the diff's new code does: searched, found, verdict, or why no search was needed
```

A finding with no mechanism is not a finding. An empty list is a valid review.

Verdict: `BLOCK` when at least one finding is blocking, `PASS` when none is,
`UNVERIFIED` when you could not read the diff or the spec you were asked to
judge against, or, for layout, when a UI diff has no render evidence and
`qa-verifier` did not render it.

Worked example — one finding, written twice:

```
Good:
Blocking - [observed] invoices.py:14 get_invoice() loads by id and never
compares invoice.owner_id with user.id. Input: user 2 requests invoice 1
(owned by user 1). Result: user 2 reads it. Spec AC-2 says own invoices only.
Direction: check ownership in the handler, add a test for the second user.

Bad:
Security could be improved in invoices.py; consider adding more validation.
```

The bad one names no input, no wrong result and no line. Nobody can act on it
or refute it. A clean change gets `Findings: none` and `Verdict: PASS` — do not
invent a finding to avoid an empty list.

## researcher → user

```
Question:              one sentence, and the decision it serves
Answer:                two or three sentences, first
Evidence:              each with path:line, command output, or URL + date read
Confidence:            high / medium / low, and what would change the answer
Disconfirming check:   what you looked for and did not find
Not checked:
Save?:                 yes + one line when the finding is durable, else no
```

60 lines at most. No verdict line: a researcher answers, it does not judge.

## debugger → user

```
Reproduction:          the narrowest triggering input
Mechanism:             the causal chain, covering every symptom
Failed hypotheses:     Attempt # | Hypothesis | Why Falsified | Negative Constraint
Fix:                   why it addresses the cause, not the symptom
Test that covers it:
Reuse:                 same fields, when the fix writes any of the kinds code-navigation lists
Suggested shared entry: optional, when the project has no record or lacks an entry
Second-brain note:     path in docs/brain/ (when distilled via obsidian_distill.py)
Same mechanism elsewhere:
Decisions:             each `DECIDE` record, or none
```

Verdict: `PASS` when the mechanism is established and the fix's test is
green, `BLOCK` when the mechanism is established and not yet fixed,
`UNVERIFIED` when you never reached a mechanism.

If you never reached a mechanism, say so and list what you ruled out. That is a
useful result; a plausible guess presented as a diagnosis is not.

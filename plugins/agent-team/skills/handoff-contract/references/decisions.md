# Decision records, ask or decide, ADR, and the loop

A decision that leaves no line cannot be checked or corrected. Every table here
has a closed set of outcomes, ordered questions, and a default row. Answer each
question yes / no / unknown; the first yes wins. Try to settle an unknown with
at most 2 reads before taking its unknown path.

The other two tables live where they are used: request kind (K1-K9) in
`workflow-router` -> "Classify", risk (G1-G3) in `quality-gates` ->
`references/gauntlet.md`, "Risk scaling".

## The record

One line per decision:

`OUTCOME` — <why, one clause> [<decision>/<rule>; saw: <fact>; unknown: <none|what>]

- `<decision>` is `kind`, `risk`, `ask`, `adr` or `loop`; `<rule>` is the row
  that fired. When the user overrides, take theirs and write `override`.
- `saw` is the fact that made the answer yes, not a restatement of the outcome.
- The hook kernel reads a backticked `QUICK`, `FEATURE` or `PROJECT` followed
  by a dash as a tier announcement and restarts its count of undelegated edits.
  Never write a backticked tier followed by a dash for anything but a real
  announcement. An outcome that is not a tier takes no backticks in the kind
  record:

```
kind: DIAGNOSIS — asks why the deploy fails, no fix asked [kind/K3; saw: "why does it keep failing"; unknown: none]
```

Where it goes: kind and risk in the main context's reply before any work;
ask/decide inline, or under `Decisions:` in an agent report; ADR in the ADR and
the report; loop lines pasted from the script into the reply and the fix brief.

## Ask or decide

Run this for a choice the request, the plan and the standing instructions do
not settle.

- `ASK`: the choice is not taken until the user answers. It is not a progress
  check or a request to approve routine work.
- `DECIDE`: take it, record it, continue. It is not a licence to widen the task.

| Rule | Question | Outcome | If unknown |
|---|---|---|---|
| A1 | Is it hard to undo: data lost or rewritten, something published, released or sent, a contract consumers rely on? | `ASK` | `ASK` |
| A2 | Does it reach outside this repository and session: a live branch, a message, a third-party account, an upload? | `ASK` | `ASK` |
| A3 | Does it cost money, or add a paid or new external dependency? | `ASK` | `ASK` |
| A4 | Would it do more, less or other than what was asked? | `ASK` | go to A5; unless it says `ASK`, take the narrower reversible reading and list it under `Open:` |
| A5 | Does it contradict a stated requirement, instruction or accepted ADR? | `ASK` | `DECIDE` the narrower reversible reading, list it under `Open:` |
| A6 | default: all of the above are no | `DECIDE` | - |

The user's standing instructions answer A1 and A2 for the actions they name.
Record a `DECIDE` only where a reviewer or the user might have chosen
differently.

The question shape, one decision per block:

```
Question: <one decision, one sentence>
Why yours: <the A rule and the fact>
Options: (a) <what, cost>  (b) <what, cost>
Recommendation: <one>, because <evidence>
If no answer: <reversible default, or "this item stays untouched; the rest gets done">
```

A subagent cannot ask. It finishes everything that does not depend on the
answer and returns the block under `Open:`. The dispatcher runs A1-A5 itself,
answers from the conversation if it can, and otherwise asks the user. It cannot
approve A1-A3 on its own authority.

## ADR or not

- `ADR`: an architecture decision record, written only by `architect`; anyone
  else hands the decision back. It is not a note in a report.
- `NO-ADR`: the `DECIDE` record is enough. It is not permission to skip that
  record.

| Rule | Question | Outcome | If unknown |
|---|---|---|---|
| D1 | Would reversing it need a data migration, a public contract change, or a rewrite of more than one module? | `ADR` | `ADR` |
| D2 | Does it add or replace a datastore, framework, external service, auth model, or module or layer boundary? | `ADR` | `ADR` |
| D3 | Does it break or amend the dependency rule or an accepted ADR? | `ADR` | `ADR` |
| D4 | Is it a ruling on a `Boundary` finding (who owns what)? | `ADR` | `ADR` |
| default | all of the above are no | `NO-ADR` | - |

## After a review or gate failure

Outcomes:

- `FIX`: one fix dispatch. Not a second guess at a fix that already failed.
- `DEBUG`: dispatch `debugger`. Not another blind fix.
- `ESCALATE`: stop and send the loop-budget message in `workflow-router`. Not
  one more try.
- `ACCEPT`: list it as noted, dispatch nothing. Not "fixed".
- `VERIFY`: show the input and the wrong result first. Not a fix.
- `ARBITRATE`: `architect` rules on ownership. Nothing is fixed.

A finding is keyed by `<file>#<mechanism-slug>`, not by line number:

- `NEW`: first report of that mechanism.
- `RE-LITIGATED`: reported before, code unchanged since.
- `STILL-FAILING`: reported before, code changed, the failure remains. If you
  cannot tell whether the code changed, use this one.

A pass is one round of review dispatches sent in one message, whatever it is
named: 3A and 3B sent in separate rounds are two passes. Attempts are fix
dispatches per finding.

| Row | First match | Outcome |
|---|---|---|
| L1 | severity is Boundary | `ARBITRATE` |
| L2 | not verified: no concrete failure (input to wrong result), or unknown | `VERIFY`; if it cannot be shown, `ACCEPT` |
| L3 | severity is Consider | `ACCEPT` |
| L4 | Should fix, 0 attempts and fewer than 3 passes | `FIX` once, re-run the gates; it alone buys no new pass |
| L5 | any other Should fix | `ACCEPT` |
| L6 | a review finding with 3 or more passes, or anything with 2 or more attempts | `ESCALATE` |
| L7 | `RE-LITIGATED` with 1 or more attempts | `ESCALATE` |
| L8 | a gate failure, `STILL-FAILING`, or a Blocking finding already attempted once | `DEBUG` |
| L9 | Blocking with 0 attempts | `FIX` |
| L10 | default: anything else (kept as the default for a hand-applied table; the script never reaches it) | `ESCALATE` |

The pass budget counts review rounds, so it does not apply to a gate failure: a
gate failure is not a review finding.

The only severities are Blocking, Should fix, Consider, Boundary and gate (a
failed gate). Anything else, "MINOR" for one, is rejected by the script: have
the reviewer restate it once.

`scripts/loop_ledger.py` counts on disk, so the counts survive a new session:

- `start`: once per story.
- `pass`: after each round of review.
- `next`: before any fix dispatch; takes the finding id, its severity and
  novelty, and whether it is verified.
- `attempt`: as you dispatch the fix, naming the agent.
- `show`: the counts so far.

The runnable command lines are in `workflow-router` -> "Bound the review/debug
cycle". With only this file at hand: the script is `scripts/loop_ledger.py` in
the plugin root, the folder that holds `skills/` (three directories above this
file).

`next` prints the outcome line. Paste it into the fix brief and into any later
`reviewer` brief:

```
`FIX` — blocking finding, not yet attempted [loop/L9; saw: passes=1 attempts=0 seq=3; unknown: none]
```

State the script cannot read is absent, not zero: it prints
`absent (never started)` or `corrupt`. Only then run `start` and replay with
`pass` and `attempt` what the reports show; if they do not show it, `ESCALATE`.
Any other exit 2 (a rejected argument, `not locked, try again`) is a command
that failed: fix it or run it again, and replay nothing, or the counts double.
`loop: script absent` applies only when no file exists at that path, not when a
command failed; then apply the table by hand and label the counts `[assumed]`.

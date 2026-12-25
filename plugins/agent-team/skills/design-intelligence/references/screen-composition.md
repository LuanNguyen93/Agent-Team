# Screen composition

The module's business job and rules decide what is on the screen and in what order. References and
current taste may only change how it is composed, never what the domain requires.

This is for a new screen, or one whose blocks move. A copy, style or single-field change skips it,
unless the change removes or hides something a rule requires: then the Fit check still applies.

## The screen job

Answer before any layout. Look first; ask only for what is missing.

| Question | Look in |
|---|---|
| Which module (sub-system), and which one task in it does this screen serve? | story, PRD requirements, brief, routes and names |
| Who uses it, and how often? | PRD users table, permission matrix, role checks in code |
| What are the task's steps, where does the user come from and go next, and where do they get stuck or are interrupted today? | story, acceptance criteria, existing screens, support notes; else `[assumed]` |
| How much data, and which fields decide the action? | schema, types, API contract, seed data, page limits. Code shows which fields exist, not which decide: that needs a requirement or the user |
| What must never be missed, what is irreversible, what needs confirmation? | business rules (`BR-nn`), state machine, validation and permission checks, tests |
| Where is it used: desk, counter, warehouse, one hand? Which input? | PRD, constraints, target platforms, `surfaces` |
| What does a mistake cost? | the rules; anything moving money, stock or access |

The module decides which fields lead and which rules apply, so the same list is arranged differently
in two of them. Goods receipts in a warehouse module lead with location and quantity still to
receive; in an accounting module, with supplier, amount and whether an invoice matches.

Ask only when the answer would change what comes first, the primary action, or whether an action
needs confirmation; ask those together. An agent that cannot ask takes the safer reading (confirm
before anything irreversible), marks it `[assumed]` and lists it under Open.

Record it beside the screen in `docs/ui-spec.md`, or in the report where there is none yet:

    Screen job: <module>: <role> <does what>, <how often>, <where, on what>
    Kind:       <from the table below, or none fits>
    Steps:      <entry, the steps, what comes next; known friction>
    Data:       <volume; the fields that decide>
    Order:      <blocks, most important first, each with the task step or rule it serves>
    Action:     <the one primary action>
    Rules:      <rule - source; seen or confirmed; what a mistake costs>
    References: <URL - Convention or Fashion, for each pattern taken; or "no reference seen">
    Unknown:    <[assumed] answers, or none>

## Kind of screen

| Kind | First on screen | Density | Primary action | Errors and safety |
|---|---|---|---|---|
| Approve or decide | what is asked, the deciding fields, what breaks a rule | one case in focus, evidence in view | the decision, beside its evidence | reject and irreversible actions confirm and say the consequence |
| Enter data fast | the first empty field, running totals | compact, keyboard order equals work order | save and next without leaving the input device in use | check in place, never clear input, catch duplicates |
| Monitor | exceptions, worst first, and how fresh the data is | dense; normal is quiet | open the exception | stale or failed data is visibly so, never shown as normal |
| Search and compare | the query, filters, comparable columns | dense, aligned | open or pick | no results differs from no data; filters survive going back |
| Transact at a counter | what is being sold to pick from, current items and total | large targets, little else | take payment or finish | no double charge; undo a line easily; offline state visible |
| Configure | current values, grouped by what they affect | sparse, explained | save | show what will change and for whom; warn on unsaved |
| Do a physical task step by step (scan, pick, count) | the current item and what is left | one step per screen, large targets | the scan or confirm | wrong item and short quantity handled in place |
| Work a queue | the next items, with what decides their order | dense rows | open or act on the next | batch actions confirm and report what failed |

The rows are starting points; where the screen job (device, frequency, rules) differs, the screen job
wins. If none fits, say so and order by Arrange. Name the one job done most. A screen serving two
kinds equally is a candidate to split. Charts inside a screen: `dataviz`. Marketing and content pages
are not in this table: order them by what the visitor must understand, then do.

## Arrange

1. **Priority.** List every candidate block with the task step or rule it serves. No step and no
   rule: cut it. Rank first what picks the next action, then what the action needs, then context; the
   rest goes behind disclosure.
2. **Grouping.** Group by the step where things are used, not by table or API shape. What is compared
   sits side by side; an action sits with the information that decides it; destructive actions sit
   apart from the primary one.
3. **Hierarchy.** One dominant thing. Reading order follows priority. Show weight by position, size
   and space before colour; never state by colour alone.
4. **Density.** From the kind and the frequency: daily users take compact screens (except where the device or input calls for large targets), occasional users
   need labels and explanation. Hit-target floors still hold.

At narrow width the priority order is the stacking order. Design directions differ in how they
compose these blocks, never in what is required or what comes first.

## Self-checks

Run them on a screenshot at the narrowest supported width, not on the code. Report the result in one
line beside the screen job: "Self-checks: run on <screenshot>", or "Self-checks: not run" when there
is no screenshot.

- **First look** - list what is seen first, second, third. Does it match the order above?
- **Blur** - are the dominant block and the groups still visible?
- **Task walk** - go through the main task step by step. At each step, is what you read and what you
  press on screen together? Does any step scroll or tap past blocks the task does not use?
- **Remove** - take a block away. If the task still completes and no rule breaks, move it down or
  drop it.
- **Bad case** - load the case the rules care about (overdue, over limit, duplicate). Is it obvious
  without colour?

## Current products

Look them up for a new visual direction, or a kind of screen this product does not have yet (in
Conform they inform arrangement only, never the look). Skip it in Conform when the product already
has a screen of this kind (follow that screen), and always in QUICK and VIBE. A skipped lookup
records nothing, so leave out the `References:` line.

Read `docs/recon.md` first if present. Otherwise the dispatcher sends `researcher`; a designer sent
without its report does the lookup under `research-discipline`, standard depth. Implementers do not
research: where a lookup is due and the brief has no report, they write "no reference seen". Use
`market-recon` only to study a product the user names.

Look at three products that do the same job for the same kind of user, through public docs,
screenshots or videos. Search by the job, never by the project's name or data. Record per product:
name, URL, date read, what is first on screen, primary action, grouping, handling of the risky case.
Label each pattern:

- **Convention** - seen in at least two of the three, or a platform guideline. Follow it unless a
  rule of this module says otherwise, and name the rule.
- **Fashion** - one product, or appearance only. Optional; adopt it only for a reason from this
  module's users.

Fewer than three found: say how many. None seen: record "no reference seen". What you remember but
did not look at is `[assumed]` and never a convention. The clean-room rule applies.

The per-product record goes in the designer's report, or in the `docs/recon.md` section the
dispatcher names; the `References:` line carries the patterns taken.

## Fit check

For the reviewer, and shown with the screen job to the person choosing.

| Check | If it fails |
|---|---|
| **must** - what a rule or acceptance criterion requires for the decision is present: the deciding value, or a summary of it, sits beside the action, and the full evidence is reachable in one step from there. In a step flow, the deciding values are shown on the confirming step | blocking |
| **must** - actions a rule marks irreversible or confirm-first are guarded. Fails only when a confirm-first action has no confirm step, or a single accidental tap or keypress commits an irreversible one, with no confirm and no undo | blocking |
| every block traces to a task step or rule | note |
| anything taken from a reference is justified by this module's users | note |
| the order matches the screen job | note |

Blocking needs the rule cited: `BR-nn`, requirement, criterion, or the check in code. A rule that is
`[assumed]`, or a matter of taste, never blocks.

The reviewer takes the rules from the story, the `BR-nn` list and the code, not only from the author's
`Rules:` line; an author's `[assumed]` tag does not unblock a rule the reviewer can cite.

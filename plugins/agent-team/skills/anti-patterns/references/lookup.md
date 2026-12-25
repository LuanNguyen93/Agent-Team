# Lookup

Name, tell, fix. Where a skill already owns the rule, the entry points to it.
Open the family that matches the question you could not answer, not the whole
file. Skip it on a one-line change.

## Failure paths

- *Orphaned hold*: something is reserved, locked or marked pending, then a call
  can throw. Fix: handle that path and release or settle it; an unknown outcome
  stays reconcilable.
- *False rollback report*: an error raised after the commit is reported as
  "nothing happened". Fix: report what committed, apart from what failed after.
- *Success on failure*: the result of a delete, send or script step is ignored.
  Fix: check it; in shell, make sure `set -e` or pipefail cannot exit with no
  message.
- *Swallowed error*: an empty handler turns a failure into silence. See
  `backend-discipline`, Production Epistemology.

## Concurrency

- *Check-then-act*: a read decides a write that another request can make first.
  See `backend-discipline`, Transactions.
- *Unmapped conflict*: the constraint catches the race and the loser gets a
  server error. Fix: map the violation to the conflict response.
- *Retry doubles the effect*: a second delivery charges, sends or inserts again.
  See `backend-discipline`, Anything that can be retried must be idempotent.
- *Loser overwrites winner*: a failing concurrent attempt updates the shared
  row. Fix: update only if the state is still the one it read, then re-read.
- *Lost update*: a save with no version or condition drops the earlier change.
  See `database-architecture`, Concurrency, Reservation Leases & Transactional
  Outbox.
- *Stale recipient*: work queued for one owner is delivered after the device,
  seat or account has moved to another. Fix: check the owner at delivery, or
  drop pending work on reassignment.

## Parallel paths and parity

- *Bypass path*: a new write goes around the wrapper that emits events, audits
  or validates. Fix: go through it, or do all that it does.
- *Lenient double*: an in-memory or mock store behaves unlike the real one.
  Fix: run the real query in at least one test.
- *Preview differs from apply*: the dry run and the real run decide separately.
  Fix: one decision function for both.
- *Mirrored list*: two lists must be kept matching by hand. Fix: derive one from
  the other, or add a test that compares them.
- *Copied knowledge*: a limit, rule or helper is written again beside the one
  that exists, then only one gets changed. See `code-navigation`, Reuse what the
  project shares.

## Contracts

- *Stricter reader*: the parser rejects a value the producer sends, such as
  null. Fix: take the shape from the producer and test with its real output.
- *Wrong envelope*: fields are read where the producer does not put them. Fix:
  copy the nesting from a real response, the error body included.
- *Drifted validator*: the same rule on both sides disagrees, or one value is
  validated and another stored. Fix: one definition, or shared test cases; store
  what was validated.
- *Silent breaking change*: a shape, status or required field changes and every
  caller still compiles. See `backend-discipline`, Contracts.

## State and effects

- *Stale seed*: state is copied once from props or server data and the source
  moves on. See `react-performance`, `references/hooks.md`, useEffect is for
  external synchronisation.
- *Stale fallback*: a query fails, older data stands in, and the action goes
  ahead on it. Fix: block the action and show the error.
- *Self-triggering effect*: an effect depends on what it sets and runs again.
  See `react-performance`, `references/hooks.md`, Dependency arrays.
- *One listener per instance*: every use of a hook or widget subscribes and
  refetches. Fix: one shared subscription; for deduping see `react-performance`,
  `references/data-fetching.md`, Client-side data.

## Wiring

- *Dead control*: a button, tap, notification or route whose handler is empty or
  missing. Fix: wire it and test the effect, or do not show it.
- *One-sided limit*: a cap or permission is enforced on one entry path only.
  Fix: enforce it where all paths meet.

## Tests

- *Tautology*: the test asserts the literal it passed in. Fix: assert something
  the code had to work out.
- *Encoded bug*: the expectation was copied from current output. Fix: take it
  from the requirement or the producer.
- *Mocked subject*: the thing under test is replaced and only the call is
  asserted. Fix: replace only what is outside it and assert the result.
- *Hollow stub*: an empty or skipped test is counted as coverage. Fix: write it,
  or report the path as untested.

## Configuration and lists

- *Added here, not applied there*: a new file, variable or migration that another
  list must also name. Fix: search for a sibling's name to find every list.
- *Replay narrows*: a re-run script removes values that a later one added. Fix:
  keep each script safe to run again after its successors.
- *Unsafe migration*: old code cannot survive the new schema while a deploy
  rolls. See `backend-discipline`, `references/migrations.md`.

## Security, types and data access

- *Unchecked object*: a valid session reads or changes someone else's record.
  See `security-discipline`, Authorisation, and `backend-discipline`, The trust
  boundary is the server.
- *Silenced type*: `any` or a cast hides a shape nobody checked. See
  `typescript-discipline`, Core Rules.
- *Rebuilt every time*: a lookup table or client is built again per item, request
  or render. Fix: build it once at the scope that owns it, and say what
  invalidates it. The owning scope of anything holding user, tenant, request or
  transaction state is that request, session or tenant key: never hoist it into
  a scope other users share unkeyed.
- *Query in a loop*: one round trip per row. See `database-architecture`, ORM &
  Data-Access Layer Engineering.

## Abstraction and cost

- *Speculative structure*: an interface, layer or generic for a single case. See
  `architecture-discipline`, Right-size it.
- *Growing conditional*: each new type adds another branch. See
  `architecture-discipline`, Design patterns are applied, not decorated.
- *Hidden quadratic*: a loop inside a loop over the same growing input. See
  `architecture-discipline`, State the cost of every algorithm.

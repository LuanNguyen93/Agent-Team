# Split the implementation when it spans both surfaces

A change that touches both the server and the client can be built by two agents
at once, but only against a written contract. The condition, the one-message
spawn and the convergence dispatch are in `SKILL.md`; this is the rest.

## The condition

The plan contains a contract section naming, per endpoint: method, path,
request shape, success response with real field names, and the error cases with
their statuses and body shapes. No contract, or a contract with no error cases,
means **no split**: run the single `implementer` and say why. Two halves
guessing at the same shape costs more than doing it in order.

When the plan's `Parallel safe:` row and the contract disagree (a `yes` over a
contract with missing error cases), **the contract wins**. The row is the
planner's claim; the contract is the evidence, and evidence beats claims
(`handoff-contract`). Send the mismatch back to `planner` as a finding, and run
sequentially in the meantime.

## The split

Hand the same plan to `backend-implementer` and `frontend-implementer` in one
message with two tool calls. Two consecutive messages run sequentially.

The observed failure is silent: the plan says `Parallel safe: yes`, the split
gets mentioned, and then one `implementer` does both halves because briefing
two felt harder. The code lands and the tests pass. Treat a `yes` you did not
act on as a routing error.

Neither half waits for the other: the frontend builds against stubs that return
the contract's shapes. Neither half changes the contract on its own. A contract
that turns out wrong goes back to `planner` or `architect`, and both halves are
re-briefed together.

## One pull request

Both halves ship in one PR, and neither half opens its own: the dispatcher opens
it after convergence, review and verification.

## Converge

Green on the frontend side only means the stub worked. The backend had not
landed while `frontend-implementer` ran, so its first report says "stub in
place, wire-up pending", and that is correct, not incomplete. When
`backend-implementer` reports green, spawn `frontend-implementer` a second
time: replace the stub with the real call, run the path against the running
server, report. A split whose convergence dispatch never happened is unfinished
work, whatever the two first reports said.

Only then do `reviewer` and `qa-verifier` run. `qa-verifier` checks the wire
independently, because a leftover fixture renders a screen that looks correct.

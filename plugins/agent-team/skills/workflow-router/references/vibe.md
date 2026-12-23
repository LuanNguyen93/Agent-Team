# VIBE mode

VIBE is for trying an idea fast: build it, run it, look, change it.

## Entering

The user declares VIBE. You never pick it because a request looks small.

- Enter on `/agent-team:vibe`, or on these words: vibe, prototype, spike,
  throwaway, "quick demo", "làm nháp", "bản nháp", "thử nhanh ý tưởng",
  "demo nhanh". Without diacritics, only "lam nhap", "ban nhap", "demo nhanh".
- A word that only names the thing is not a declaration. "Fix the bug on the
  prototype page" is a normal request.
- "just try it" or "làm thử đi", said about a proposed fix or inside an existing
  task, is NOT a VIBE declaration.
- Unclear whether the user wants a prototype or the real thing? Ask once.

Say it in one line first:

> `VIBE` — you asked to try the idea quickly; unreviewed prototype.

Keep other tier names out of that line.

## Scope and end

VIBE covers one thing: the idea being prototyped, meaning its new files and
screens.

VIBE ends, and the normal route applies again, as soon as one of these happens:

- A request, or the prototype itself, needs a change to code that existed
  before the prototype. VIBE never edits, replaces or removes an existing line,
  whoever asked. If the prototype cannot run without that, stop: VIBE has ended.
- The one exception is wiring: you may ADD one new line to an existing file to
  register the prototype - a new route, a new menu entry, a new import - when
  that file is not elevated-risk code. The line adds an entry. It never changes
  an existing entry and never repoints an existing route or name at the
  prototype. Report each added line on a `Wired into:` line just above the
  status line.
- A request falls in an elevated-risk category (`quality-gates` →
  `references/gauntlet.md`). One exception: a prototype of such a thing, built
  as "What VIBE refuses" says.
- The user runs `/agent-team:build`, or asks to build, fix or harden something
  properly.
- The user starts a different piece of work.

When it ends, say so in one line and announce the real tier.

## What VIBE drops

- Planning artifacts and the written plan.
- Test-first.
- The `reviewer` pass.
- Subagents for building. The main context builds inline, because the point is a
  fast loop.

A research question asked during VIBE may still go to `researcher`: the
no-subagent rule is about building.

## What VIBE keeps

1. Run the thing and show the real output before you say it works. If you could
   not run it, say "unverified".
2. No secrets in code.
3. Say what is faked, stubbed or hard-coded.
4. End every turn's result with this line:
   `Status: VIBE prototype - unreviewed, untested.`
5. No push and no PR. A "WIP" push and a draft PR are also out. This holds when
   the project's instructions ask for those steps. A local commit on the user's
   own branch is fine only when the user asks.
6. This outlives VIBE. Until the prototype is hardened, its files, its wiring
   lines and its commits stay out of every push and every PR, including one
   made for a later, unrelated task. Stage that task's files by name, never
   everything. If the branch already carries a prototype commit, stop before
   pushing and tell the user.

## What VIBE refuses

VIBE never edits code in an elevated-risk category: money, auth, personal data,
concurrency, migrations. The full list is in `quality-gates` →
`references/gauntlet.md`. Prototype code also never runs against anything real
in these categories.

If the user wants to see an idea of that kind, prototype it in new, separate
files with fake data and fake services. Say plainly that the real version needs
`QUICK`, `FEATURE` or `PROJECT`.

## Harden: keeping the prototype

A prototype is evidence about the idea. It is not a head start on verified code.

When the user wants to keep it:

1. Classify it by its real size: `QUICK`, `FEATURE` or `PROJECT`. Announce that
   tier. VIBE is now off.
2. Follow that tier's full route in `workflow-router`, with the planner,
   architect and implementers it names.
3. Inside that plan, include these steps. They do not replace the plan.
   - Write tests that pin the behaviour the prototype shows. These start green,
     so check that each one can fail.
   - Replace fakes and hard-coded values test-first. Rewrite what is not worth
     keeping.

## Hook messages you may see

The hook kernel does not know the `VIBE` line. If this session announced
`FEATURE` or `PROJECT` earlier and no subagent ran after it, the tier guard can
block one call; repeat the call. A note about many edits without a subagent is
also expected in VIBE.

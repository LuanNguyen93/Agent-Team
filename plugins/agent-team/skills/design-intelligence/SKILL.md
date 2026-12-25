---
name: design-intelligence
description: Judge and choose a UI design for one subject and audience - write a point of view, build distinct directions, critique the rendered screens, hold the accessibility floors, and let a person pick. Use when building or reviewing any user-facing screen.
when_to_use: Creating a design system, laying out a screen, choosing colours or fonts, comparing design directions, or reviewing UI quality, including a design that looks generic or interchangeable. Do NOT use for charts or the encoding of data inside them - use the dataviz skill for those. Arranging a monitoring or dashboard screen stays here.
---

# Design intelligence

## What good means

A design is beautiful when its audience can grasp its order easily, finds enough
in it to reward attention, and sees that it belongs to this subject and purpose.
Ease and interest have empirical support; belonging to the subject is
practitioner judgement. The evidence is about quick liking ratings, not profound
beauty.

Beautiful is not the same as usable. Whether one predicts the other is
contested, so check them separately and never infer one from the other.

Principles and their confidence: `references/aesthetics.md`.

## Floors

These floors block every design, whatever its direction:

- WCAG AA contrast: 4.5:1 body text, 3:1 large text and UI boundaries
- Visible focus on every interactive element
- Hit targets of 40–44px
- `prefers-reduced-motion` honoured
- Four states: populated, loading, empty, error
- Long-reading line length of about 45–75 characters
- Holds at the narrowest supported width (`ui-layout`)
- No hostile error copy

Details: `references/a11y.md` and `references/ux-rules.md`.

## Which case you are in

Decide this before designing. **Existing UI** means screens, a component
library, or a theme or token file already in the project, with or without a
design document.

- **Conform** - there is existing UI and nobody asked for a new look. A new
  screen in an existing app is this case. There is one direction, the existing
  one: use its components, tokens and patterns, and introduce no second visual
  style. No three directions and no choice step. Conform needs no prototype and
  no `docs/tokens.json`: do step 1, build the real screen, then steps 5 and 6 on
  it. Raise a conflict with a floor, or a gap the existing design does not
  cover, instead of restyling around it.
- **New direction** - an explicit request for a new visual direction or
  redesign, or the task of designing a new product or a surface with no existing
  UI to conform to. Follow the whole method. This is `ux-designer`'s work.
- **Build without design** - you are implementing, there is no existing UI and
  no design input, and nobody asked for directions. Do steps 1 and 2, build the
  screen, then steps 5 and 6 on it, and report the choices as assumptions.

Never create `docs/tokens.json` or `docs/prototype.html` just to satisfy a
command. One exception without directions: a project with `docs/ui-spec.md` is
expected to have the prototype; keep it current, or report that it is missing.

## Method

### 1. Brief

Write down the subject, audience (taste varies), task and this product's own data and
words. For a new or rearranged screen, also write its screen job (`references/screen-composition.md`).

### 2. Point of view

Write one sentence of point of view tied to the subject and the audience. Type,
colour and layout follow from it. If the sentence fits any product, rewrite it.

### 3. Three directions

Produce three distinct directions, each from a different concept, differing in
layout, type and colour logic. Palette swaps of one layout do not count. Keep
structure and controls conventional; put the novelty in type, colour, imagery
and composition.

Write each one's tokens to `docs/directions/NAME.tokens.json` in the full shape
of `references/tokens.json`, including its `pairs` list: the pairs actually used
as text on a background, and UI boundaries marked `"ui"`. `contrast.py` checks
those pairs; without the list it guesses, and can fail pairs you never use.

### 4. Prototype

Generate the scaffold:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/design-intelligence/scripts/bio_design_gate.py" . --init-prototype docs/prototype.html --direction NAME=docs/directions/NAME.tokens.json ... --title "..."
```

Repeat `--direction` once per direction. With none given you get three, named
`a`, `b` and `c`. A direction's tokens file that defines `color` must define
every colour role; the script exits 2 and names the missing ones. It also exits 2
rather than overwrite an existing `docs/prototype.html`, so generate it once and
edit the file. `--force` is only for deliberately starting over, such as a
redesign over an old prototype; it discards the designed content.

The scaffold carries only a review bar (direction toggles, four state toggles)
and the tokens. You write all layout and content, using the product's real data
and words. The state toggles act on any element inside a direction whose
`data-state` is `populated`, `loading`, `empty` or `error`. Keep that attribute
on each state's container: every direction needs all four, and the gate blocks a
direction with a missing state.

### 5. Render and critique

Screenshot each direction, or in the other two cases the built screen, and judge
the pictures, not the code.

- **Thumbnail** - shrink or blur it: hierarchy still clear? With a screen job, run its self-checks.
- **Conform** - does it belong to this product, with the same components,
  spacing, type and colour as its neighbours, and one thing clearly dominant?
- **Swap test** (New direction, Build without design) - if it could serve an
  unrelated product unchanged, reject it.
- **Earlier work** (New direction, Build without design) - compare with earlier
  outputs. If it looks like the last one, the subject did not drive it.

If nothing could be rendered, report "not rendered" instead of a judgement.

### 6. Check floors

```bash
# New direction: each direction's tokens file, and the prototype
python3 "${CLAUDE_PLUGIN_ROOT}/skills/design-intelligence/scripts/contrast.py" docs/directions/NAME.tokens.json
python3 "${CLAUDE_PLUGIN_ROOT}/skills/design-intelligence/scripts/bio_design_gate.py" . --require-prototype
# Conform and Build without design: the built screen
python3 "${CLAUDE_PLUGIN_ROOT}/skills/design-intelligence/scripts/contrast.py" "<foreground>" "<background>"
python3 "${CLAUDE_PLUGIN_ROOT}/skills/design-intelligence/scripts/bio_design_gate.py" .
```

Run them again after the last change (not the `--init-prototype` command).
Without directions, point `contrast.py` at the project's token file only if it is
JSON with a `color` object and a `pairs` list; otherwise (a CSS theme, a JS
config) check each colour pair the screen uses, as hex values. The pair form
judges at 4.5:1; for large text or a UI boundary, read the ratio against 3:1.
A contrast failure is fixed in the tokens, never per component. In Conform, raise
a failure in the project's own colours instead of changing them.

The gate's blocking findings are floors; its advisory findings never block. In
source files it does not check contrast, focus styles, hit-target size or line
length, so check those in the rendered page. A prototype state still showing the
scaffold's placeholder blocks, so an untouched scaffold does not pass. The
per-direction contrast check reads only hex values set directly on
`[data-direction="NAME"]`; convert other notations to hex for `contrast.py`.

Markers `allow-outline-none` (another visible indicator exists),
`allow-hover-lift` and `allow-uniform-grid` apply to the rule or line they are on
(for the first, a CSS comment inside that rule's block). State the reason.

### 7. A person chooses

Show the directions with their point of view and let a person pick. Gates block
defects; they cannot score beauty. Record the point of view, the directions
considered and the choice in `docs/design-system.md`, and the chosen tokens in
`docs/tokens.json`, then run `contrast.py` on that file. `docs/DESIGN.md` is
optional; where a project has one, it must agree with both.

## After the choice

Tokens before components: colour roles, type scale, spacing scale, radius,
shadow, border and motion.
Build or reuse primitives (`Button`, `Input`, `Dialog`) before screens. Express
variants with CVA or a typed map, and compose through slots rather than extra
markup. Keep presentational vs container apart: presentational components take
typed props and fetch nothing. No arbitrary utility values. Render primitives and
their states on an isolated preview route (`/design` or Storybook) and screenshot it.

## Checklist

- [ ] Every floor above holds, checked in the rendered page
- [ ] New direction, Build without design: the screen follows from a written point of view and passed the swap test
- [ ] Conform: the screen looks like it belongs to this product
- [ ] One element is clearly dominant
- [ ] Real content tested: long names, 0 rows, many rows
- [ ] Dark mode, where offered, comes from tokens

## Habits to question

These are defaults that models converge on. Each can be right when the subject
asks for it; none should arrive unexamined.

A purple-to-blue gradient as the brand device, rows of equal-weight cards,
static cards that float on hover, emoji as icons, and uniform padding everywhere
(which hides what belongs together).

Swapping these for another fixed set repeats the problem. Go back to the point
of view.

One rule here is mandatory, the clean-room rule: copy no proprietary logos,
licensed fonts, verbatim copy or signature brand values from a reference app.

## References

- `references/`: `aesthetics.md` (principles, limits, sources), `styles.md` (vocabulary), `palettes.md` (colour roles), `typography.md`, `a11y.md`, `ux-rules.md`, `screen-composition.md` (screen job, arrangement, fit)
- `references/tokens.json` - the shape of a token file, not a default theme
- `awesome-design-md` - real-world design systems to study for structure (`design_md.py search/show/init`)
- `docs/design-system.md` - the project's record of point of view and choice; `docs/DESIGN.md` is optional

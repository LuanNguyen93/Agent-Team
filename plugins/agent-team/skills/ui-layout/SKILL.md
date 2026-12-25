---
name: ui-layout
description: Layout that survives real content, on web, React Native and Flutter - the narrowest supported width, the extreme-content matrix, the mechanics that break, layout tests, and the look-before-you-report render. Use when writing, changing, reviewing or verifying rendered UI.
when_to_use: A change or diff touches a screen, component, style or theme, or a layout is cut off, overlapping or squeezed. Do NOT use for visual direction (design-intelligence), React render performance, or changes with no rendered UI.
paths:
  - "**/*.tsx"
  - "**/*.jsx"
  - "**/*.vue"
  - "**/*.svelte"
  - "**/*.css"
  - "**/*.scss"
  - "**/*.dart"
---

# Layout that survives real content

Build for the content the screen will really get, not the sample in the design.

## Width

The narrowest supported width is `surfaces.minWidth` in `.agent-team.json`,
else 320 (CSS px on web, dp on mobile). It wins over any wider example
elsewhere.

On the web, a row that fits on a phone and on a wide screen can still squeeze
between them, so the matrix lists the widths in between.

## Content matrix

- Text: shortest and longest text, a long unbroken string, another locale
- Data: missing fields; 0, 1 and many items; large numbers
- Screen: narrowest width; a short screen (landscape, small phone); enlarged
  text (web: 200% zoom on a desktop-size window; mobile: font scale 1.3 or
  more); keyboard open; notches and safe areas; web: each breakpoint the screen
  changes at, and 1024px for a desktop layout

## What breaks

| Breaks | Web | React Native |
|---|---|---|
| Flex child squeezes or overflows | `min-width: 0` on the flex child holding the text; `flex-wrap` on rows | `flexShrink: 1` with a sensible `minWidth`, or words break into pieces; `flexWrap` on rows |
| Long unbroken string spills out | `overflow-wrap: anywhere` | bounded width: `flexShrink: 1` on the text's container in a row, with the same `minWidth` as above |
| Meaning hidden by truncation | ellipsis only where the full value is reachable | no `numberOfLines` on status, price, or anything the user acts on |
| Fixed height on a text container | `min-height` | `minHeight` |
| Grid column sized to content | `minmax(0, 1fr)`, not `max-content` | n/a |
| Hard-coded top or bottom allowance | `env(safe-area-inset-*)` (needs `viewport-fit=cover`) | safe-area insets, never a number copied from the design frame |
| Content taller than the screen | the page or panel scrolls; nothing the user must reach sits in a fixed-height container that does not scroll | a `ScrollView` or list scrolls the screen or panel; same rule for fixed heights |
| Keyboard covers input or action | scrollable form; `dvh` does not shrink for the keyboard (unless the page sets `interactive-widget=resizes-content`), so use `visualViewport` for what must stay above it | keyboard avoidance plus a scroll view |
| Absolute positioning over flowing content | avoid | avoid |
| Nested same-direction scrolling | one scroll container | one; no `FlatList` inside a `ScrollView` going the same way |
| Images | `max-width: 100%` with `aspect-ratio` | `aspectRatio` |

Flutter: `Expanded` or `Flexible` around text in a `Row`, `SafeArea`, and a
scroll view so content stays reachable on a short screen or with the keyboard
open.

## Tests

A layout test uses the extreme fixture at the narrowest width, never only tidy
sample data. Never assert the thing that causes the bug: single-line labels, a
sum of fixed heights. A test that only reads style props does not prove layout,
and jsdom and React Native Testing Library compute no layout at all: only a
render shows that content fits.

## Look before you report

Render the built screen (web: `browser-verify`; mobile and desktop:
`app-verify`), capture it, open the capture and check it: nothing cut off,
overlapping, off screen, broken mid-word, or under a system bar or the keyboard.
Scale to the change:

- Copy or colour tweak: one render, narrowest width, longest text.
- New component, or any change to size, flex, grid, wrap, position or spacing:
  narrowest width with long, empty and many,
  plus enlarged text; on the web also the breakpoints it changes at, and 1024px
  for a desktop layout; keyboard open when the change adds an input or a
  sheet; a short screen when it adds height.
- New screen: every matrix row that applies.

Report it in the `Rendered:` row (`handoff-contract`), naming any render your
tier lists that you could not do, and keep the capture file so that whoever
checks the work can open it.

Cannot render (no dev server, no emulator): write
`Rendered: not rendered — <reason>` and cover what your tier above lists with
layout tests using extreme fixtures (a copy or colour tweak needs only its own
tier). No layout is computed, so assert that the extreme fixture renders all its
content and that no truncation or fixed height is applied to it. Those tests are
not a render. A UI change that says `not rendered`, or has no `Rendered:` row,
is unverified, not passed.

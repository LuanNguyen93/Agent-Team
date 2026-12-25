# Typography

Type carries much of the hierarchy, so choose and set it for this content.

## Choose for the content

- Look at what will be set: long prose, short labels, figures, code, names in several languages. Pick faces that handle it.
- Let the point of view decide the character. Say in one line why this face suits this subject.
- Check the characters the content needs (accents, currency, digits) before committing.
- Start with one family. Add a second only when it marks a real difference in role.
- Use fonts the project is licensed to use.

One example, not a default: a product built around long reading might set
headings and prose in Source Serif and keep controls and labels in IBM Plex Sans.

## Scale

Make levels differ enough to be told apart at a glance. Sizes a pixel or two
apart read as a mistake, not a hierarchy. Use few levels on one screen, and let
weight as well as size separate neighbours. Two or three weights are enough.

## Measure and line height

- Long reading: about 45-75 characters per line. Set a `max-width` in `ch`.
- Body text: a line height around 1.5. Large headings: tighter, around 1.1-1.25.
- Keep long prose left-aligned.

## Numbers

Set `font-variant-numeric: tabular-nums` for data: tables, prices, counters and
timers, so digits line up and do not shift as values change. Right-align numeric
columns.

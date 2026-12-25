# Colour

## Take colour from the subject's world

Start from what the product is about: its objects, materials, places,
documents, and the colours its audience already reads a meaning into. Say in one
line where each colour comes from. No palette suits every product, and colour
preference differs between people and cultures, so judge the result on the
rendered screen.

## Define roles first, then values

Components use role names only, so a theme can change without touching them.

| Role | Purpose |
|---|---|
| `bg` | Page background |
| `surface` | Raised or grouped areas |
| `text` | Primary content |
| `text-muted` | Secondary content and captions |
| `border` | Dividers |
| `border-input` | Edges of form controls |
| `accent` | The primary action |
| `on-accent` | Text and icons on `accent` |
| `ring` | Keyboard focus |
| `success`, `warning`, `danger` | State |

Add hover or pressed variants when a component needs them.

## Use

- **The accent marks what to act on.** If most of the screen is accent-coloured, nothing is emphasised.
- **State colours are for state.** Danger red used as decoration teaches people to ignore real errors.
- **Colour never carries meaning alone.** Pair it with text, an icon or a shape.
- **Dark mode redefines the same roles.** It is not an inversion; check its contrast and look again.

## Contrast floors

| Pair | Minimum |
|---|---|
| `text` on `bg` and on `surface` | 4.5:1 |
| `text-muted` on `bg` and on `surface` | 4.5:1 |
| `on-accent` on `accent` | 4.5:1 |
| Large text (24px and up) | 3:1 |
| Control edges and focus ring against their background | 3:1 |

List these pairs under `pairs` in the token file and verify them with
`contrast.py`. "Looks fine" is not a measurement.

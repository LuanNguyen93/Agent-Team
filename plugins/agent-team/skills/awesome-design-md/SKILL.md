---
name: awesome-design-md
description: Reference library of 134 real-world DESIGN.md design systems and CLI tooling to search, inspect, clean-room adapt into a project DESIGN.md, and audit tokens against bio-adaptive anti-halation rules.
when_to_use: Choosing or referencing a visual aesthetic (e.g., Linear, Stripe, Vercel), authoring a project docs/DESIGN.md, or auditing DESIGN.md color tokens. Always pair with design-intelligence.
---

# Awesome DESIGN.md

A curated reference library of **134 real-world `DESIGN.md` systems** (categorized in `references/catalog.md` and stored under `references/design-md/<slug>/DESIGN.md`) for clean-room structural and token inspiration.

## `awesome-design-md` vs `design-intelligence`

Use both skills together — they solve different halves of UI quality:

| Skill | Role | Output |
|---|---|---|
| `awesome-design-md` | Real-world aesthetic reference & concise LLM-readable design contract | `docs/DESIGN.md` (optional/recommended) |
| `design-intelligence` | Bio-adaptive photobiology, 5 Art Direction Archetypes, 6 Supreme Philosophies, WCAG contrast & prototype gates | `docs/tokens.json`, `docs/design-system.md`, `docs/ui-spec.md`, `docs/prototype.html` |

`design-intelligence` **always governs** final contrast, anti-halation (`4.5:1 <= ratio <= 19.5:1`), asymmetric `7:5`/`8:4` composition, and interactive prototype verification.

## CLI: `scripts/design_md.py`

Zero-dependency Python 3 CLI for searching, inspecting, initializing, and auditing `DESIGN.md` files:

```bash
# 1. List or search the 134 reference brands
python3 "${CLAUDE_PLUGIN_ROOT}/skills/awesome-design-md/scripts/design_md.py" list
python3 "${CLAUDE_PLUGIN_ROOT}/skills/awesome-design-md/scripts/design_md.py" search linear

# 2. Inspect a brand's tokens and section structure
python3 "${CLAUDE_PLUGIN_ROOT}/skills/awesome-design-md/scripts/design_md.py" show linear.app

# 3. Scaffold a clean-room project docs/DESIGN.md
python3 "${CLAUDE_PLUGIN_ROOT}/skills/awesome-design-md/scripts/design_md.py" init stripe \
  --out docs/DESIGN.md --project-name "My App" --archetype monolithic-precision

# 4. Extract tokens and audit for halation / WCAG AA issues
python3 "${CLAUDE_PLUGIN_ROOT}/skills/awesome-design-md/scripts/design_md.py" extract-tokens docs/DESIGN.md
python3 "${CLAUDE_PLUGIN_ROOT}/skills/awesome-design-md/scripts/design_md.py" audit docs/DESIGN.md
```

## Clean-Room & Anti-Halation Rules (Mandatory)

1. **Never copy proprietary assets**: never reuse a reference brand's logos, icons, illustrations, licensed font files, or verbatim marketing copy. Substitute open icons (Lucide, Phosphor, Heroicons, Tabler) and open fonts (Inter, Geist, IBM Plex, Manrope, Source Serif).
2. **Never copy raw `#000000` + `#ffffff` halation**: many reference sites use `21:1` pure black-on-white. Adapt ink and canvas to bio-adaptive surfaces (`#1C1917` on `#FAF8F5`, or `#111418` / `#F8FAFC`) within `4.5:1 <= ratio <= 19.5:1`.
3. **Always verify downstream**: after authoring `docs/DESIGN.md` and `docs/tokens.json`, run:
   - `python3 "${CLAUDE_PLUGIN_ROOT}/skills/awesome-design-md/scripts/design_md.py" audit docs/DESIGN.md`
   - `python3 "${CLAUDE_PLUGIN_ROOT}/skills/design-intelligence/scripts/contrast.py" docs/tokens.json`
   - `python3 "${CLAUDE_PLUGIN_ROOT}/skills/design-intelligence/scripts/bio_design_gate.py" . --require-prototype`

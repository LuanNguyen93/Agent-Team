---
name: awesome-design-md
description: Reference library of 134 real-world DESIGN.md design systems and CLI tooling to search, inspect, clean-room adapt into a project DESIGN.md, and audit token contrast.
when_to_use: Choosing or referencing a visual aesthetic (e.g., Linear, Stripe, Vercel), authoring a project docs/DESIGN.md, or auditing DESIGN.md color tokens. Always pair with design-intelligence.
---

# Awesome DESIGN.md

A curated reference library of **134 real-world `DESIGN.md` systems** (categorized in `references/catalog.md` and stored under `references/design-md/<slug>/DESIGN.md`) for clean-room structural and token inspiration.

## `awesome-design-md` vs `design-intelligence`

Use both skills together — they solve different halves of UI quality:

| Skill | Role | Output |
|---|---|---|
| `awesome-design-md` | Real-world aesthetic reference & concise LLM-readable design contract | `docs/DESIGN.md` (optional) |
| `design-intelligence` | Judgement and process: point of view, distinct directions, critique of rendered screens, accessibility floors, a person chooses | `docs/tokens.json`, `docs/design-system.md`, `docs/ui-spec.md`, `docs/prototype.html` |

Write the point of view before picking a reference, so the reference serves the idea and not the reverse.

The point of view, the directions considered and the choice are recorded in `docs/design-system.md`, and the chosen tokens in `docs/tokens.json`. `docs/DESIGN.md` is optional; where a project uses it, it must agree with both.

## CLI: `scripts/design_md.py`

Zero-dependency Python 3 CLI for searching, inspecting, initializing, and auditing `DESIGN.md` files:

```bash
# 1. List or search the 134 reference brands
python3 "${CLAUDE_PLUGIN_ROOT}/skills/awesome-design-md/scripts/design_md.py" list
python3 "${CLAUDE_PLUGIN_ROOT}/skills/awesome-design-md/scripts/design_md.py" search linear

# 2. Inspect a brand's tokens and section structure
python3 "${CLAUDE_PLUGIN_ROOT}/skills/awesome-design-md/scripts/design_md.py" show linear.app

# 3. Scaffold a clean-room project docs/DESIGN.md (colour roles left empty)
python3 "${CLAUDE_PLUGIN_ROOT}/skills/awesome-design-md/scripts/design_md.py" init stripe \
  --out docs/DESIGN.md --project-name "My App"

# 4. Extract tokens and audit WCAG AA text contrast
python3 "${CLAUDE_PLUGIN_ROOT}/skills/awesome-design-md/scripts/design_md.py" extract-tokens docs/DESIGN.md
python3 "${CLAUDE_PLUGIN_ROOT}/skills/awesome-design-md/scripts/design_md.py" audit docs/DESIGN.md
```

## Clean-Room Rules (Mandatory)

1. **Never copy proprietary assets**: never reuse a reference brand's logos, icons, illustrations, licensed font files, or verbatim marketing copy. Substitute open icons (Lucide, Phosphor, Heroicons, Tabler) and open fonts (Inter, Geist, IBM Plex, Manrope, Source Serif).
2. **Always verify downstream**: after authoring `docs/DESIGN.md` and `docs/tokens.json`, run:
   - `python3 "${CLAUDE_PLUGIN_ROOT}/skills/awesome-design-md/scripts/design_md.py" audit docs/DESIGN.md`
   - `python3 "${CLAUDE_PLUGIN_ROOT}/skills/design-intelligence/scripts/contrast.py" docs/tokens.json`
   - `python3 "${CLAUDE_PLUGIN_ROOT}/skills/design-intelligence/scripts/bio_design_gate.py" . --require-prototype`

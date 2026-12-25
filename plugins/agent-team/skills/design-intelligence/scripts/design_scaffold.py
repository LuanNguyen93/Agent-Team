#!/usr/bin/env python3
"""The prototype scaffold `bio_design_gate.py --init-prototype` writes: one section per
direction, each with a container per required state, and the script that toggles them."""

from __future__ import annotations

import html
import re
from typing import Dict, Iterator, Optional, Sequence, Tuple

REQUIRED_PROTOTYPE_STATES = ("populated", "loading", "empty", "error")
PLACEHOLDER_ATTR = "data-scaffold-placeholder"  # the gate blocks while one is left

DEFAULT_DIRECTIONS = ("a", "b", "c")
DIRECTION_NAME_RE = re.compile(r"[A-Za-z0-9_-]+")
TOKEN_GROUPS = ("color", "font", "type", "space", "radius", "shadow", "motion")
PIXEL_GROUPS = ("type", "space", "radius")
UNSAFE_CSS_VALUE_RE = re.compile(r"[<>{};]")

# Fallbacks for anything the project's tokens leave out: greys and system fonts.
DEFAULT_TOKENS = {
    "color": {
        "bg": "#f5f5f5",
        "surface": "#ffffff",
        "border": "#d0d0d0",
        "border-input": "#767676",
        "text": "#1f1f1f",
        "text-muted": "#555555",
        "accent": "#333333",
        "on-accent": "#ffffff",
    },
    "font": {"sans": "system-ui, sans-serif", "mono": "ui-monospace, monospace"},
    "type": {
        "sm": {"size": 14, "line": 20, "weight": 400},
        "base": {"size": 16, "line": 24, "weight": 400},
        "lg": {"size": 20, "line": 28, "weight": 600},
    },
    "space": [0, 4, 8, 12, 16, 24, 32, 48, 64],
    "radius": {"sm": 4, "md": 8},
    "shadow": {"card": "none"},
    "motion": {"fast": "120ms", "base": "200ms", "ease": "ease-out"},
}

# `currentColor` keeps the focus ring visible whatever palette a direction uses.
SCAFFOLD_CSS = """
    * { box-sizing: border-box; margin: 0; padding: 0; }
    [hidden] { display: none !important; }
    body { font-family: system-ui, sans-serif; background: #f5f5f5; color: #1f1f1f; }
    .review-bar {
      position: sticky; top: 0; z-index: 1000;
      display: flex; flex-wrap: wrap; align-items: center; gap: 8px 24px;
      padding: 8px 16px; background: #ffffff; border-bottom: 1px solid #d0d0d0;
      font-size: 14px;
    }
    .review-bar [role="group"] { display: flex; flex-wrap: wrap; gap: 8px; }
    .review-bar button {
      min-height: 44px; min-width: 44px; padding: 0 16px;
      border: 1px solid #767676; border-radius: 4px;
      background: #ffffff; color: #1f1f1f; font: inherit; cursor: pointer;
    }
    .review-bar button[aria-pressed="true"] { background: #1f1f1f; color: #ffffff; }
    :focus-visible { outline: 3px solid currentColor; outline-offset: 2px; }
    .review-bar button:focus-visible { outline-color: #1f1f1f; }
    main > [data-direction] {
      min-height: 100vh;
      background: var(--color-bg); color: var(--color-text);
      font-family: var(--font-sans);
      font-size: var(--type-base-size); line-height: var(--type-base-line);
    }
    .state-note { padding: var(--space-5) var(--space-4); color: var(--color-text-muted); }
    @media (prefers-reduced-motion: reduce) {
      *, *::before, *::after {
        animation-duration: 0.01ms !important;
        animation-iteration-count: 1 !important;
        transition-duration: 0.01ms !important;
        scroll-behavior: auto !important;
      }
    }
"""

# A shared shell may wrap directions and states, so both are found at any depth.
# A `data-direction` inside a direction, another `data-state` value, or a state-named element
# inside a state view is the design's own.
SCAFFOLD_JS = """
    const STATES = 'populated loading empty error'.split(' ');
    function bindToggle(name, views) {
      const buttons = document.querySelectorAll('[data-set-' + name + ']');
      buttons.forEach((button) => {
        button.addEventListener('click', () => {
          const chosen = button.getAttribute('data-set-' + name);
          buttons.forEach((other) => other.setAttribute('aria-pressed', String(other === button)));
          views().forEach((view) => {
            view.hidden = view.getAttribute('data-' + name) !== chosen;
          });
        });
      });
    }
    const find = (selector) => Array.from(document.querySelectorAll(selector));
    bindToggle('direction', () => find('main [data-direction]')
      .filter((view) => !view.parentElement.closest('[data-direction]')));
    bindToggle('state', () => find('main [data-direction] [data-state]')
      .filter((view) => STATES.includes(view.getAttribute('data-state')))
      .filter((view, _, all) => !all.some((outer) => outer !== view && outer.contains(view))));
"""


def _token_leaves(value: object, path: Tuple[str, ...]) -> Iterator[Tuple[Tuple[str, ...], object]]:
    """Yield (path, value) for every string or number under a token group."""
    if isinstance(value, list):
        value = {str(index): child for index, child in enumerate(value)}
    if isinstance(value, dict):
        for key, child in value.items():
            if not key.startswith("_"):
                yield from _token_leaves(child, path + (key,))
    elif isinstance(value, (str, int, float)) and not isinstance(value, bool):
        yield path, value


def _css_value(path: Tuple[str, ...], value: object) -> str:
    if isinstance(value, str):
        # The value lands inside <style>, so it must not end the rule or the element.
        if UNSAFE_CSS_VALUE_RE.search(value):
            raise ValueError(f"unsafe CSS value for token {'.'.join(path)!r}")
        return value
    # Font weights, and line heights given as a ratio, take no unit.
    ratio = path[-1] == "weight" or (path[-1] == "line" and value < 4)
    return f"{value}px" if path[0] in PIXEL_GROUPS and not ratio else str(value)


def _token_declarations(tokens: dict) -> str:
    declared: Dict[str, str] = {}
    for source in (DEFAULT_TOKENS, tokens):
        for group in TOKEN_GROUPS:
            for path, value in _token_leaves(source.get(group, {}), (group,)):
                name = "-".join(re.sub(r"[^A-Za-z0-9_-]", "-", part) for part in path)
                declared[f"--{name}"] = _css_value(path, value)
    return "\n".join(f"      {name}: {value};" for name, value in declared.items())


def _require_every_color_role(direction: str, tokens: dict) -> None:
    """A partial palette would be completed from the light defaults, mixing two themes."""
    if "color" not in tokens:
        return
    defined = {"-".join(path) for path, _ in _token_leaves(tokens["color"], ())}
    missing = [role for role in DEFAULT_TOKENS["color"] if role not in defined]
    if missing:
        raise ValueError(f"direction {direction!r}: color is missing {', '.join(missing)}")


def _toggle_button(kind: str, value: str, label: str, pressed: bool) -> str:
    return (
        f'<button type="button" data-set-{kind}="{value}" '
        f'aria-pressed="{str(pressed).lower()}">{label}</button>'
    )


def _direction_section(name: str, visible: bool) -> str:
    states = "\n".join(
        f'      <div data-state="{state}"{"" if index == 0 else " hidden"}>\n'
        f'        <p class="state-note" {PLACEHOLDER_ATTR}>The {state} state is not designed yet.</p>\n'
        f"      </div>"
        for index, state in enumerate(REQUIRED_PROTOTYPE_STATES)
    )
    hidden = "" if visible else " hidden"
    return (
        f'    <section data-direction="{name}" aria-label="Direction {name}"{hidden}>\n'
        f"{states}\n"
        f"    </section>"
    )


def generate_prototype_html(
    title: str,
    tokens: Optional[dict] = None,
    directions: Optional[Sequence[Tuple[str, Optional[dict]]]] = None,
) -> str:
    """Build the scaffold. A direction with no tokens of its own uses `tokens`."""
    if directions is None:
        directions = [(name, None) for name in DEFAULT_DIRECTIONS]
    names = [name for name, _ in directions]
    for name in names:
        if not DIRECTION_NAME_RE.fullmatch(name):
            raise ValueError(f"bad direction name {name!r}: use letters, digits, '-' or '_'")
    if len(set(names)) != len(names):
        raise ValueError("direction names must be unique")
    effective = [(tokens or {}) if own is None else own for _, own in directions]
    for name, chosen in zip(names, effective):
        _require_every_color_role(name, chosen)

    safe_title = html.escape(title)
    safe_names = [html.escape(name) for name in names]
    scopes = "\n".join(
        f'    [data-direction="{safe}"] {{\n'
        f"{_token_declarations(chosen)}\n"
        f"    }}"
        for safe, chosen in zip(safe_names, effective)
    )
    direction_buttons = "\n      ".join(
        _toggle_button("direction", safe, safe, index == 0)
        for index, safe in enumerate(safe_names)
    )
    state_buttons = "\n      ".join(
        _toggle_button("state", state, state.capitalize(), index == 0)
        for index, state in enumerate(REQUIRED_PROTOTYPE_STATES)
    )
    sections = "\n".join(
        _direction_section(safe, index == 0) for index, safe in enumerate(safe_names)
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{safe_title}</title>
  <style>
{scopes}
{SCAFFOLD_CSS}  </style>
</head>
<body>
  <header class="review-bar" aria-label="Prototype review controls">
    <strong>{safe_title}</strong>
    <div role="group" aria-label="Direction">
      {direction_buttons}
    </div>
    <div role="group" aria-label="State">
      {state_buttons}
    </div>
  </header>

  <main>
{sections}
  </main>

  <script>{SCAFFOLD_JS}  </script>
</body>
</html>
"""

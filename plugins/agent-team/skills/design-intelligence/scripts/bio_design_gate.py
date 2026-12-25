#!/usr/bin/env python3
"""
Design gate for Agent Team.

Two jobs:
1. `--init-prototype OUT_HTML` writes a neutral scaffold: a review bar, one
   section per design direction and a container per UX state. It carries the
   project's tokens and no layout or copy of its own; the designer writes those.
2. Audit (the default) checks the tokens, `docs/prototype.html` and UI files.
   Blocking findings are accessibility and ergonomic floors and exit 1.
   Advisory findings are habits worth a second look; they are printed and never
   change the exit code.

Standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))  # for loaders that skip the script dir
from contrast import HEX as HEX_RE, parse_hex, ratio as contrast_ratio
from design_scaffold import (
    DEFAULT_TOKENS,
    PLACEHOLDER_ATTR,
    REQUIRED_PROTOTYPE_STATES,
    generate_prototype_html,
)

ADVISORY_KINDS = frozenset(
    {
        "ai_slop_purple_neon_gradient",
        "robotic_linear_motion",
        "robotic_motion_token",
        "static_card_hover_float_cliche",
        "symmetric_card_soup_slop",
    }
)

# (kind, pattern, message, marker that suppresses a match)
UI_PATTERNS = [
    (
        "ai_slop_purple_neon_gradient",
        re.compile(
            r"(from-indigo-[456]00\s+via-purple-[456]00|from-purple-[456]00\s+to-pink-[456]00|"
            r"linear-gradient\([^)]*(?:#6366f1|#8b5cf6|#a855f7|#d946ef)[^)]*\))",
            re.IGNORECASE,
        ),
        "Indigo/purple/pink gradient, a common default of generated UIs. Check that the subject calls for it.",
        None,
    ),
    (
        "robotic_linear_motion",
        re.compile(
            r"transition(?:-timing-function)?\s*:\s*[^;}\n]*\blinear\b",
            re.IGNORECASE,
        ),
        "`linear` CSS transition. Movement usually reads better with an ease-out curve.",
        None,
    ),
    (
        "hostile_error_copy",
        re.compile(
            r">\s*(?:FATAL ERROR|OPERATION FAILED|NO DATA FOUND|INVALID INPUT|SYSTEM FAILURE)\s*<",
        ),
        "Hostile UI copy. Say what happened and what the reader can do next.",
        None,
    ),
    (
        "static_card_hover_float_cliche",
        re.compile(
            r"(?:\.(?:[a-z0-9_-]*card|panel|metric-box|kpi-box|tile|surface)[a-z0-9_-]*:hover\s*\{[^}]*transform\s*:\s*translateY\(\s*-\d+(?:\.\d+)?px\s*\)"
            r"|class(?:Name)?\s*=\s*[\"'][^\"']*\b(?:card|panel|tile)\b[^\"']*\bhover:-translate-y-\d+\b)",
            re.IGNORECASE,
        ),
        "A card or panel lifts on hover. Check that it is a control and that the movement means something.",
        "allow-hover-lift",
    ),
    (
        "symmetric_card_soup_slop",
        re.compile(
            r"grid-template-columns\s*:\s*repeat\(\s*auto-(?:fit|fill)\s*,\s*minmax\(\s*2[0-6]0px\s*,\s*1fr\s*\)\s*\)",
            re.IGNORECASE,
        ),
        "Grid of equal-width cards, a habit worth questioning: check that the items really carry equal weight.",
        "allow-uniform-grid",
    ),
]

VIEWPORT_META_RE = re.compile(r"<meta\s[^>]*\bname\s*=\s*[\"']?viewport\b", re.IGNORECASE)
OUTLINE_ALLOW_MARKER = "allow-outline-none"
# A start tag, quoted attribute values (which may hold `>`) included.
TAG_RE = re.compile(r"<[a-zA-Z](?:\"[^\"]*\"|'[^']*'|[^<>\"'])*>")
STYLE_BLOCK_RE = re.compile(r"<style\b[^>]*>(.*?)(?:</style\s*>|\Z)", re.IGNORECASE | re.DOTALL)
STYLE_ATTR_RE = re.compile(r"(?<![-\w])style\s*=\s*(?:\"([^\"]*)\"|'([^']*)')", re.IGNORECASE)
CSS_STRING = r"\"(?:\\.|[^\"\\\n])*\"?|'(?:\\.|[^'\\\n])*'?"
CSS_COMMENT_RE = re.compile(rf"(/\*.*?(?:\*/|\Z))|{CSS_STRING}", re.DOTALL)
CSS_STRUCTURE_RE = re.compile(rf"{CSS_STRING}|[{{}};()]")
CSS_FUNCTION_RE = re.compile(r"[\w-]*\([^()]*\)")
CSS_ZERO_RE = re.compile(r"[+-]?(?:0+(?:\.0*)?|\.0+)(?:[a-z]+|%)?")
BORDER_RE = re.compile(r"border(?:-(?:top|right|bottom|left|block|inline)(?:-(?:start|end))?)?")
MOUSE_ONLY_RE = re.compile(
    r":focus:not\(\s*:focus-visible\s*\)|:not\(\s*:focus-visible\s*\):focus(?![-\w])"
)
DIRECTION_SCOPE_RE = re.compile(r"\[data-direction\s*=\s*([\"']?)([A-Za-z0-9_-]+)\1\s*\]")
CONTRAST_PAIRS = tuple(
    (f"--color-{fg}", f"--color-{bg}") for fg in ("text", "text-muted") for bg in ("bg", "surface")
)

VOID_TAGS = frozenset("area base br col embed hr img input link meta source track wbr".split())


def _finding(kind: str, file: object, message: str, **extra: object) -> Dict[str, object]:
    severity = "advisory" if kind in ADVISORY_KINDS else "blocking"
    return {"kind": kind, "severity": severity, "file": str(file), "message": message, **extra}


def load_tokens(tokens_path: Path) -> dict:
    """Read a tokens file. Raises OSError or ValueError if it is not a JSON object."""
    data = json.loads(tokens_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("top level must be a JSON object")
    return data


def audit_tokens_bio(tokens_path: Path) -> List[Dict[str, object]]:
    try:
        data = load_tokens(tokens_path)
    except (OSError, ValueError) as exc:
        return [_finding("token_parse_error", tokens_path, str(exc))]

    findings: List[Dict[str, object]] = []
    colors = data.get("color", {})
    text_hex = colors.get("text")
    bg_hex = colors.get("bg")
    if isinstance(text_hex, str) and isinstance(bg_hex, str):
        if HEX_RE.match(text_hex) and HEX_RE.match(bg_hex):
            ratio = contrast_ratio(text_hex, bg_hex)
            if ratio < 4.5:
                findings.append(
                    _finding(
                        "wcag_aa_failure",
                        tokens_path,
                        f"Primary text/bg contrast is {ratio:.2f}:1 (< 4.5:1 minimum).",
                        ratio=round(ratio, 2),
                    )
                )

    ease = str(data.get("motion", {}).get("ease", ""))
    if "linear" in ease.lower():
        findings.append(
            _finding(
                "robotic_motion_token",
                tokens_path,
                "Motion token uses `linear` easing; ease-out is the usual choice for movement.",
            )
        )
    return findings


def _find_pattern_matches(
    text: str, regex: re.Pattern, allow_marker: Optional[str]
) -> List[int]:
    lines = text.splitlines()
    matched_lines: List[int] = []
    for m in regex.finditer(text):
        line_no = text[: m.start()].count("\n") + 1
        line_str = lines[line_no - 1] if 0 < line_no <= len(lines) else ""
        if allow_marker and (allow_marker in line_str or allow_marker in m.group(0)):
            continue
        matched_lines.append(line_no)
    return matched_lines


def _pattern_findings(text: str, file: object) -> List[Dict[str, object]]:
    return [
        _finding(kind, file, message, line=line_no)
        for kind, regex, message, allow_marker in UI_PATTERNS
        for line_no in _find_pattern_matches(text, regex, allow_marker)
    ]


class CssRule(NamedTuple):
    context: str  # the at-rules around it
    selectors: Tuple[str, ...]  # empty for a `style` attribute
    declarations: List[Tuple[str, str, int]]  # (property, value, offset in the file)
    exempt: Set[int]  # offsets of the declarations an outline marker covers


def _open_rule(parent: CssRule, prelude: str) -> CssRule:
    if prelude.startswith("@"):
        return CssRule(f"{parent.context} {prelude}", parent.selectors, [], set())
    own = [part.strip() for part in re.split(r",(?![^()]*\))", prelude)]
    if parent.selectors:  # CSS nesting
        own = [
            part.replace("&", outer) if "&" in part else f"{outer} {part}"
            for outer in parent.selectors
            for part in own
        ]
    return CssRule(parent.context, tuple(own), [], set())


def _marker_beside(css: str, mark: int, at: int) -> bool:
    """True if the marker comment at `mark` shares a line with the declaration at `at` and
    belongs to it: trailing it with no other rule opened in between, or leading the line."""
    low, high = sorted((mark, at))
    if "\n" in css[low:high]:
        return False
    if at < mark:
        return "{" not in css[at:mark]
    return not css[css.rfind("\n", 0, mark) + 1 : mark].strip() and "}" not in css[mark:at]


def _parse_css(css: str, base: int) -> List[CssRule]:
    """Split CSS into rules. One pass; `base` is where `css` starts in the file."""
    source = css
    marks = [
        m.start() for m in CSS_COMMENT_RE.finditer(css) if m[1] and OUTLINE_ALLOW_MARKER in m[1]
    ]
    marked: Set[int] = set()  # id() of each rule with a marker inside its block
    css = CSS_COMMENT_RE.sub(lambda m: " " * len(m[0]) if m[1] else m[0], css)
    rules = [CssRule("", (), [], set())]
    stack = list(rules)
    start = depth = 0

    def declare(end: int) -> None:
        if any(start <= mark < end for mark in marks):
            marked.add(id(stack[-1]))
        chunk = css[start:end]
        name, separator, value = chunk.partition(":")
        if separator:
            offset = base + start + len(chunk) - len(chunk.lstrip())
            stack[-1].declarations.append((name.strip().lower(), value.strip(), offset))

    for match in CSS_STRUCTURE_RE.finditer(css):
        token = match[0]
        if token == "(":
            depth += 1
        elif token == ")":
            depth = max(depth - 1, 0)
        elif token == "{":
            rules.append(_open_rule(stack[-1], css[start : match.start()].strip()))
            stack.append(rules[-1])
            start, depth = match.end(), 0
        elif token == "}" or (token == ";" and not depth):
            declare(match.start())
            if token == "}" and len(stack) > 1:
                stack.pop()
            start, depth = match.end(), 0
    declare(len(css))
    for rule in rules:
        rule.exempt.update(
            offset
            for _, _, offset in rule.declarations
            if id(rule) in marked or any(_marker_beside(source, m, offset - base) for m in marks)
        )
    return rules


def _prototype_css(content: str) -> Iterator[CssRule]:
    """Rules of every `<style>` block, then of every `style` attribute."""
    for block in STYLE_BLOCK_RE.finditer(content):
        yield from _parse_css(block[1], block.start(1))
    markup = STYLE_BLOCK_RE.sub(lambda m: " " * len(m[0]), content)
    # A marker anywhere in an element's tag covers that element's `style` attribute.
    tagged = [tag.span() for tag in TAG_RE.finditer(markup) if OUTLINE_ALLOW_MARKER in tag[0]]
    for attr in STYLE_ATTR_RE.finditer(markup):
        group = 1 if attr[1] is not None else 2
        rules = _parse_css(attr[group], attr.start(group))
        if any(low <= attr.start() < high for low, high in tagged):
            for rule in rules:
                rule.exempt.update(offset for _, _, offset in rule.declarations)
        yield from rules


def _css_words(value: str) -> List[str]:
    value = value.lower().split("!")[0]
    while CSS_FUNCTION_RE.search(value):  # so `rgb(0 0 0)` holds no zero lengths
        value = CSS_FUNCTION_RE.sub("fn", value)
    return value.split()


def _is_blank(word: str) -> bool:
    return word in ("none", "transparent") or bool(CSS_ZERO_RE.fullmatch(word))


def _removes_outline(prop: str, value: str) -> bool:
    words = _css_words(value)
    if prop == "outline":
        return any(_is_blank(word) for word in words)
    if prop == "outline-width":
        return bool(words) and bool(CSS_ZERO_RE.fullmatch(words[0]))
    return prop == "outline-style" and words[:1] == ["none"]


def _draws(prop: str, value: str) -> bool:
    """True if the declaration paints something that can stand in for a focus ring."""
    words = _css_words(value)
    if not words or words[0] in ("initial", "unset"):
        return False
    if prop == "box-shadow":
        return words != ["none"]
    if prop == "border-color" or (prop.endswith("-color") and BORDER_RE.fullmatch(prop[:-6])):
        return any(word != "transparent" for word in words)
    if prop == "outline" or BORDER_RE.fullmatch(prop):
        return not any(_is_blank(word) for word in words)
    return False


def _base_selector(selector: str, pseudo: re.Pattern) -> str:
    explicit = re.sub(r"(^|[\s>+~])(?=:)", r"\1*", selector.lower())
    return " ".join(pseudo.sub("", explicit).split())


def _removal_replaced(rule: CssRule, index: int, rings: Set[str]) -> bool:
    replaced = any(
        prop != "outline" and _draws(prop, value) for prop, value, _ in rule.declarations
    ) or any(
        prop == "outline" and _draws(prop, value)
        for prop, value, _ in rule.declarations[index + 1 :]
    )
    return bool(rule.selectors) and all(
        (replaced and ":focus" in selector.lower())
        or (
            MOUSE_ONLY_RE.search(selector.lower())
            and not rings.isdisjoint(("*", _base_selector(selector, MOUSE_ONLY_RE)))
        )
        for selector in rule.selectors
    )


def _outline_findings(content: str, file: object) -> List[Dict[str, object]]:
    rules = list(_prototype_css(content))
    # Base selectors that have a keyboard focus ring; "*" is a global one.
    rings = {
        _base_selector(selector, re.compile(":focus-visible"))
        for rule in rules
        if any(p in ("outline", "box-shadow") and _draws(p, v) for p, v, _ in rule.declarations)
        for selector in rule.selectors
        if ":focus-visible" in selector.lower() and not MOUSE_ONLY_RE.search(selector.lower())
    }
    return [
        _finding(
            "focus_outline_removed",
            file,
            "Focus outline is removed with no visible replacement. Draw one in the same "
            "`:focus` rule. If it is drawn elsewhere, say so in that rule with a "
            f"`/* {OUTLINE_ALLOW_MARKER} */` comment (in the element's tag for `style=`).",
            line=content.count("\n", 0, offset) + 1,
        )
        for rule in rules
        for index, (prop, value, offset) in enumerate(rule.declarations)
        if offset not in rule.exempt
        and _removes_outline(prop, value)
        and not _removal_replaced(rule, index, rings)
    ]


class _DirectionStates(HTMLParser):
    """The outermost state views inside each outermost `data-direction` element,
    and where each scaffold placeholder that is still there sits."""

    def __init__(self) -> None:
        super().__init__()
        self.states: Dict[str, Set[str]] = {}
        self.placeholders: List[Tuple[Optional[str], Optional[str]]] = []  # (direction, state)
        # (tag, direction it opened, state view it opened)
        self._open: List[Tuple[str, Optional[str], Optional[str]]] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        values = dict(attrs)
        inside = next((name for _, name, _ in self._open if name is not None), None)
        outer = next((state for _, _, state in self._open if state is not None), None)
        opened = None
        state = None
        if inside is not None:  # a `data-direction` in here is the design's own
            if values.get("data-state") in REQUIRED_PROTOTYPE_STATES:
                state = values["data-state"]
                if outer is None:
                    self.states[inside].add(state)
        elif "data-direction" in values and tag not in VOID_TAGS:
            opened = values["data-direction"] or ""
            self.states.setdefault(opened, set())
        if PLACEHOLDER_ATTR in values:
            self.placeholders.append((inside or opened, outer or state))
        if tag not in VOID_TAGS:
            self._open.append((tag, opened, state))

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self._open) - 1, -1, -1):
            if self._open[index][0] == tag:
                del self._open[index:]
                return


def _state_findings(content: str, file: object) -> List[Dict[str, object]]:
    parser = _DirectionStates()
    parser.feed(content)
    parser.close()
    undesigned = [
        _finding(
            "prototype_state_not_designed",
            file,
            f"Direction '{direction or '-'}', state '{state or '-'}' still holds the scaffold "
            "placeholder. Replace the placeholder with the designed state.",
            direction=direction,
            state=state,
        )
        for direction, state in parser.placeholders
    ]
    if not parser.states:  # no directions: the states only have to be somewhere
        return undesigned + [
            _finding(
                "missing_prototype_state",
                file,
                f"Prototype is missing interactive state view '{state}'.",
                state=state,
            )
            for state in REQUIRED_PROTOTYPE_STATES
            if f'data-state="{state}"' not in content and f"'{state}'" not in content
        ]
    return undesigned + [
        _finding(
            "missing_prototype_state",
            file,
            f"Direction '{name}' is missing the '{state}' state view.",
            direction=name,
            state=state,
        )
        for name, found in parser.states.items()
        for state in REQUIRED_PROTOTYPE_STATES
        if state not in found
    ]


def _contrast_findings(content: str, file: object) -> List[Dict[str, object]]:
    """AA body-text contrast of each direction's own colours, apart for each at-rule context."""
    scopes: Dict[Tuple[str, str], Dict[str, str]] = {}
    for rule in _prototype_css(content):
        for scope in filter(None, map(DIRECTION_SCOPE_RE.fullmatch, rule.selectors)):
            colors = scopes.setdefault((rule.context.strip(), scope[2]), {})
            colors.update((prop, value) for prop, value, _ in rule.declarations)

    findings: List[Dict[str, object]] = []
    for (context, name), colors in scopes.items():
        for fg, bg in CONTRAST_PAIRS:
            try:
                ratio = contrast_ratio(colors.get(fg, ""), colors.get(bg, ""))
            except ValueError:  # missing, or not a hex colour
                continue
            if ratio < 4.5:
                where = f" in `{context}`" if context else ""
                message = f"Direction '{name}'{where}: {fg} on {bg} is {ratio:.2f}:1 (< 4.5:1)."
                findings.append(
                    _finding(
                        "wcag_aa_failure", file, message, direction=name, ratio=round(ratio, 2)
                    )
                )
    return findings


def audit_prototype_file(proto_path: Path) -> List[Dict[str, object]]:
    if not proto_path.exists():
        return [
            _finding(
                "missing_interactive_prototype",
                proto_path,
                "Interactive human-reviewable prototype (`docs/prototype.html`) is missing.",
            )
        ]

    content = proto_path.read_text(encoding="utf-8", errors="replace")
    findings = _state_findings(content, proto_path)

    if "prefers-reduced-motion" not in content:
        findings.append(
            _finding(
                "missing_vestibular_guard",
                proto_path,
                "Prototype lacks a `@media (prefers-reduced-motion: reduce)` block.",
            )
        )

    if not VIEWPORT_META_RE.search(content):
        findings.append(
            _finding(
                "missing_viewport_meta",
                proto_path,
                'Prototype lacks `<meta name="viewport">`, so narrow screens get a shrunken desktop page.',
            )
        )

    findings.extend(_outline_findings(content, proto_path))
    findings.extend(_contrast_findings(content, proto_path))

    findings.extend(_pattern_findings(content, proto_path))
    return findings


def scan_ui_files_for_slop(root: Path, skip: Optional[Path] = None) -> List[Dict[str, object]]:
    """Run the UI patterns over every UI file under root, except `skip`."""
    findings: List[Dict[str, object]] = []
    skip_dirs = {".git", "node_modules", "dist", "build", ".next", "__pycache__", "archive"}
    ui_exts = {".css", ".tsx", ".jsx", ".html", ".vue", ".svelte"}

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs]
        for fname in sorted(filenames):
            fpath = Path(dirpath) / fname
            if fpath.suffix not in ui_exts or fpath == skip:
                continue
            try:
                text = fpath.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            rel = str(fpath.relative_to(root)).replace("\\", "/")
            findings.extend(_pattern_findings(text, rel))
    return findings


def _scaffold_tokens(path: Path) -> dict:
    try:
        return load_tokens(path)
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read tokens file {path}: {exc}") from exc


def _direction_arg(spec: str) -> Tuple[str, Optional[dict]]:
    name, separator, path = spec.partition("=")
    return name, _scaffold_tokens(Path(path)) if separator else None


def _init_prototype(args: argparse.Namespace, ws: Path) -> int:
    out_path = Path(args.init_prototype)
    if not out_path.is_absolute():
        out_path = ws / out_path
    if out_path.exists() and not args.force:
        print(f"error: {out_path} exists; pass --force to overwrite it", file=sys.stderr)
        return 2
    tok_path = Path(args.tokens) if args.tokens else (ws / "docs" / "tokens.json")
    try:
        tokens = _scaffold_tokens(tok_path) if args.tokens or tok_path.exists() else None
        directions = [_direction_arg(spec) for spec in args.direction or ()]
        page = generate_prototype_html(args.title, tokens, directions or None)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(page, encoding="utf-8")
    print(f"Prototype scaffold written to: {out_path}")
    return 0


def _print_report(findings: List[Dict[str, object]], blocking: int) -> None:
    for f in findings:
        prefix = "~ advisory" if f["severity"] == "advisory" else "-"
        line = f":{f['line']}" if "line" in f else ""
        print(f"{prefix} [{f['kind']}] {f['file']}{line}: {f['message']}")
    print(f"Design gate: {blocking} blocking, {len(findings) - blocking} advisory.")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Design gate.")
    add = parser.add_argument
    add("workspace", nargs="?", default=".", help="Workspace or file path")
    add("--init-prototype", metavar="OUT_HTML", help="Write a neutral HTML prototype scaffold to OUT_HTML")
    add("--force", action="store_true", help="Let --init-prototype overwrite an existing file")
    add("--direction", action="append", metavar="NAME[=TOKENS_JSON]",
        help="Design direction in the scaffold; repeatable (default: a, b, c)")
    add("--tokens", metavar="TOKENS_JSON", help="Optional path to tokens.json for prototype generation or audit")
    add("--title", default="Product Surface Prototype", help="Title for generated prototype")
    add("--json", action="store_true", help="Output JSON report")
    add("--require-prototype", action="store_true", help="Fail if docs/prototype.html is missing")

    args = parser.parse_args(argv)
    ws = Path(args.workspace).resolve()

    if args.init_prototype:
        return _init_prototype(args, ws)

    findings: List[Dict[str, object]] = []
    tok_path = Path(args.tokens) if args.tokens else (ws / "docs" / "tokens.json")
    if tok_path.exists():
        findings.extend(audit_tokens_bio(tok_path))

    proto_path = ws / "docs" / "prototype.html"
    ui_spec_path = ws / "docs" / "ui-spec.md"
    if args.require_prototype or proto_path.exists() or ui_spec_path.exists():
        findings.extend(audit_prototype_file(proto_path))

    if ws.is_dir():
        # The prototype is already audited above; scanning it again would count it twice.
        findings.extend(scan_ui_files_for_slop(ws, skip=proto_path))

    blocking = sum(f["severity"] == "blocking" for f in findings)

    if args.json:
        report = {
            "workspace": str(ws).replace("\\", "/"),
            "finding_count": len(findings),
            "blocking_count": blocking,
            "advisory_count": len(findings) - blocking,
            "findings": findings,
        }
        print(json.dumps(report, indent=2))
    else:
        _print_report(findings, blocking)

    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Awesome DESIGN.md CLI — search, inspect, clean-room init, and audit DESIGN.md files.

Standard library only. Zero external dependencies.
"""

import argparse
import json
import os
import re
import sys
from collections.abc import Iterator

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
DESIGN_MD_DIR = os.path.join(SKILL_DIR, "references", "design-md")
CATALOG_PATH = os.path.join(SKILL_DIR, "references", "catalog.md")

HEX_RE = re.compile(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})\b")
CATALOG_LINE_RE = re.compile(
    r"^-\s+\*\*(?P<name>[^*]+)\*\*\s+\(`(?P<slug>[^`]+)`\)\s+—\s+(?P<summary>.+?)\s+→"
)

MIN_AA_CONTRAST = 4.5

# The roles `init` leaves empty, named as in design-intelligence's token file.
COLOUR_ROLES = (
    "bg", "surface", "border", "border-input", "text", "text-muted",
    "accent", "on-accent", "danger", "success",
)
# A colour key with no value: nothing, empty quotes, or only a comment. A comment
# has a space after "#", which a hex value never has.
UNFILLED_COLOUR_RE = re.compile(
    r"""^[ \t]+([A-Za-z0-9_.-]+):[ \t]*(?:""|'')?[ \t]*(?:#[ \t].*)?$"""
)


def parse_hex(value: str) -> tuple[int, int, int]:
    cleaned = value.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(c * 2 for c in cleaned)
    if len(cleaned) != 6:
        raise ValueError(f"Invalid hex color: {value!r}")
    return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))


def relative_luminance(rgb: tuple[int, int, int]) -> float:
    def channel(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(fg: str, bg: str) -> float:
    la = relative_luminance(parse_hex(fg))
    lb = relative_luminance(parse_hex(bg))
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def load_catalog() -> list[dict[str, str]]:
    meta: dict[str, dict[str, str]] = {}
    if os.path.isfile(CATALOG_PATH):
        current_cat = "Uncategorized"
        with open(CATALOG_PATH, encoding="utf-8") as fh:
            for raw in fh:
                line = raw.strip()
                if line.startswith("### "):
                    current_cat = line[4:].strip()
                    continue
                m = CATALOG_LINE_RE.match(line)
                if m:
                    slug = m.group("slug")
                    meta[slug] = {
                        "slug": slug,
                        "name": m.group("name").strip(),
                        "category": current_cat,
                        "summary": m.group("summary").strip(),
                    }

    entries: list[dict[str, str]] = []
    if not os.path.isdir(DESIGN_MD_DIR):
        return entries

    for slug in sorted(os.listdir(DESIGN_MD_DIR)):
        dm_path = os.path.join(DESIGN_MD_DIR, slug, "DESIGN.md")
        if not os.path.isfile(dm_path):
            continue
        info = meta.get(
            slug,
            {
                "slug": slug,
                "name": slug,
                "category": "Uncategorized",
                "summary": "",
            },
        )
        entries.append({**info, "path": dm_path})
    return entries


def resolve_brand(brand: str) -> dict[str, str]:
    entries = load_catalog()
    q = brand.strip().lower()
    for e in entries:
        if e["slug"].lower() == q or e["name"].lower() == q:
            return e
    partial = [e for e in entries if q in e["slug"].lower() or q in e["name"].lower()]
    if len(partial) == 1:
        return partial[0]
    if len(partial) > 1:
        slugs = ", ".join(p["slug"] for p in partial[:8])
        raise ValueError(f"Ambiguous brand {brand!r}; matches: {slugs}")
    raise FileNotFoundError(f"Brand {brand!r} not found in {DESIGN_MD_DIR}")


def split_frontmatter(text: str) -> tuple[str, str]:
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
    if not m:
        return "", text
    return m.group(1), m.group(2)


def colour_block_lines(frontmatter: str) -> Iterator[str]:
    """Yield the lines nested under the `colors:` key."""
    in_colors = False
    for line in frontmatter.splitlines():
        if re.match(r"^colors:\s*$", line):
            in_colors = True
        elif line and not line.startswith((" ", "\t")):
            in_colors = False
        elif in_colors:
            yield line


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def unfilled_colour_roles(text: str) -> list[str]:
    fm, _ = split_frontmatter(text)
    lines = [line for line in colour_block_lines(fm) if line.strip() and not line.lstrip().startswith("#")]
    roles: list[str] = []
    for line, following in zip(lines, lines[1:] + [""]):
        m = UNFILLED_COLOUR_RE.match(line)
        # A key with deeper-indented lines under it groups colours; it needs no value.
        if m and _indent(following) <= _indent(line):
            roles.append(m.group(1))
    return roles


def extract_tokens_from_text(text: str) -> dict[str, str]:
    fm, body = split_frontmatter(text)
    tokens: dict[str, str] = {}
    for line in colour_block_lines(fm):
        m = re.match(r'^\s+([A-Za-z0-9_.-]+):\s*["\']?(#[0-9a-fA-F]{6}|#[0-9a-fA-F]{3})(?![0-9a-fA-F])["\']?', line)
        if m:
            tokens[m.group(1)] = m.group(2)

    if not tokens:
        for idx, match in enumerate(HEX_RE.finditer(body)):
            tokens[f"color-{idx + 1}"] = f"#{match.group(1)}"
    return tokens


def extract_tokens_from_file(path: str) -> dict[str, str]:
    with open(path, encoding="utf-8") as fh:
        return extract_tokens_from_text(fh.read())


def cmd_list(args: argparse.Namespace) -> int:
    entries = load_catalog()
    if args.category:
        cat_q = args.category.strip().lower()
        entries = [e for e in entries if cat_q in e["category"].lower()]
    if args.json:
        print(json.dumps(entries, indent=2))
        return 0
    for e in entries:
        print(f"{e['slug']:<22} [{e['category']}] {e['summary']}")
    print(f"\nTotal: {len(entries)} brands")
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    q = args.query.strip().lower()
    entries = [
        e
        for e in load_catalog()
        if q in e["slug"].lower()
        or q in e["name"].lower()
        or q in e["category"].lower()
        or q in e["summary"].lower()
    ]
    if args.json:
        print(json.dumps(entries, indent=2))
        return 0
    if not entries:
        print(f"No brands matching {args.query!r}")
        return 1
    for e in entries:
        print(f"{e['slug']:<22} [{e['category']}] {e['summary']}")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    try:
        entry = resolve_brand(args.brand)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    with open(entry["path"], encoding="utf-8") as fh:
        text = fh.read()

    if args.full:
        print(text)
        return 0

    tokens = extract_tokens_from_text(text)
    _, body = split_frontmatter(text)
    headings = [line.strip() for line in body.splitlines() if line.startswith("#")]

    if args.json:
        print(json.dumps({"brand": entry, "colors": tokens, "headings": headings}, indent=2))
        return 0

    print(f"# {entry['name']} ({entry['slug']})")
    print(f"Category: {entry['category']}")
    if entry["summary"]:
        print(f"Summary:  {entry['summary']}")
    print(f"Source:   {entry['path']}\n")
    if tokens:
        print("Colors:")
        for k, v in list(tokens.items())[:20]:
            print(f"  {k:<24} {v}")
    if headings:
        print("\nSections:")
        for h in headings[:20]:
            print(f"  {h}")
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    try:
        entry = resolve_brand(args.brand)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    with open(entry["path"], encoding="utf-8") as fh:
        ref_text = fh.read()

    project_name = args.project_name or "Project Design System"

    _, ref_body = split_frontmatter(ref_text)
    headings = [line.strip() for line in ref_body.splitlines() if line.startswith("## ")]

    color_lines = "".join(f'  {role}: ""\n' for role in COLOUR_ROLES)
    section_outline = "\n".join(f"{h}\n\n_Adapt structurally for {project_name}._\n" for h in headings[:8])
    if not section_outline:
        section_outline = (
            "## Color & Surface Hierarchy\n\n## Typography Scale\n\n"
            "## Layout & Spacing\n\n## Components & States\n"
        )

    out_content = (
        "---\n"
        f"name: {project_name}\n"
        f"structural_reference: {entry['slug']}\n"
        "colors:\n"
        "  # Fill each role from the subject, matching docs/tokens.json.\n"
        "  # `audit` fails while one is empty; delete a role you do not use.\n"
        f"{color_lines}"
        "---\n\n"
        f"# {project_name} — DESIGN.md\n\n"
        "> **Clean-room notice:** Structurally inspired by "
        f"`{entry['slug']}` via `awesome-design-md` for `{project_name}`. Do NOT copy proprietary "
        "logos, icons, licensed fonts, verbatim copy, or signature brand values. Use open icons "
        "(Lucide / Phosphor) and open fonts (Inter / Geist / IBM Plex).\n\n"
        "## Point of view\n\n"
        "_Designer: one sentence tied to the subject and the audience. Type, colour and layout "
        "follow from it._\n\n"
        "## Floors\n\n"
        "Every design meets the floors in the `design-intelligence` skill, whatever its direction.\n\n"
        f"{section_outline}"
    )

    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(out_content)
    print(f"Created clean-room DESIGN.md at {args.out} (reference: {entry['slug']})")
    return 0


def audit_design_md(path: str) -> dict[str, object]:
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    tokens = extract_tokens_from_text(text)
    errors: list[str] = []
    unfilled = unfilled_colour_roles(text)
    if unfilled:
        errors.append(f"Colours not filled in: {', '.join(unfilled)}")
    checks: list[dict[str, object]] = []

    fg_keys = [k for k in tokens if any(t in k.lower() for t in ("ink", "text", "fg", "body"))]
    bg_keys = [k for k in tokens if any(t in k.lower() for t in ("canvas", "bg", "background", "surface"))]

    for fk in fg_keys:
        for bk in bg_keys:
            r = contrast_ratio(tokens[fk], tokens[bk])
            checks.append({"fg": fk, "bg": bk, "fg_hex": tokens[fk], "bg_hex": tokens[bk], "ratio": round(r, 2)})
            if r < MIN_AA_CONTRAST and fk.lower() in ("ink", "text"):
                errors.append(
                    f"Low WCAG AA contrast: {fk} ({tokens[fk]}) on {bk} ({tokens[bk]}) is {r:.2f}:1 (< {MIN_AA_CONTRAST}:1)"
                )

    return {
        "file": path,
        "token_count": len(tokens),
        "checks": checks,
        "errors": errors,
        "passed": not errors,
    }


def cmd_extract_tokens(args: argparse.Namespace) -> int:
    try:
        tokens = extract_tokens_from_file(args.path)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(tokens, indent=2))
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    try:
        report = audit_design_md(args.path)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"Audited {args.path}: {report['token_count']} color tokens")
        for err in report["errors"]:
            print(f"  [ERROR] {err}")
        if report["passed"]:
            print("  [PASS]  No primary text contrast failures.")
    return 0 if report["passed"] else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Awesome DESIGN.md reference library CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="List all reference brands")
    p_list.add_argument("--category", help="Filter by category substring")
    p_list.add_argument("--json", action="store_true", help="Output JSON")
    p_list.set_defaults(func=cmd_list)

    p_search = sub.add_parser("search", help="Search reference brands")
    p_search.add_argument("query", help="Search query")
    p_search.add_argument("--json", action="store_true", help="Output JSON")
    p_search.set_defaults(func=cmd_search)

    p_show = sub.add_parser("show", help="Show a reference DESIGN.md summary or full text")
    p_show.add_argument("brand", help="Brand slug or name")
    p_show.add_argument("--full", action="store_true", help="Print full DESIGN.md")
    p_show.add_argument("--json", action="store_true", help="Output JSON")
    p_show.set_defaults(func=cmd_show)

    p_init = sub.add_parser("init", help="Create a clean-room project DESIGN.md from a reference")
    p_init.add_argument("brand", help="Reference brand slug or name")
    p_init.add_argument("--out", default="docs/DESIGN.md", help="Output path (default: docs/DESIGN.md)")
    p_init.add_argument("--project-name", default="", help="Target project name")
    p_init.set_defaults(func=cmd_init)

    p_ext = sub.add_parser("extract-tokens", help="Extract hex color tokens from a DESIGN.md")
    p_ext.add_argument("path", help="Path to DESIGN.md")
    p_ext.set_defaults(func=cmd_extract_tokens)

    p_audit = sub.add_parser("audit", help="Audit a DESIGN.md for WCAG AA text contrast")
    p_audit.add_argument("path", help="Path to DESIGN.md")
    p_audit.add_argument("--json", action="store_true", help="Output JSON")
    p_audit.set_defaults(func=cmd_audit)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

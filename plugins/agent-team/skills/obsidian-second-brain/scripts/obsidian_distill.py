#!/usr/bin/env python3
"""
Obsidian Second-Brain Distillation & Vault Hygiene Tool for Agent Team.

Distils architectural decisions (ADRs), root-cause analysis (RCA) lessons,
domain invariants, and reusable engineering patterns into atomic Obsidian
Flavored Markdown notes (YAML frontmatter, callouts, [[wikilinks]]) and
maintains the vault's Map of Content (00-MOC.md).

Standard library only.
"""

import argparse
import datetime
import json
import os
import re
import sys
from typing import Dict, List, Optional, Sequence, Tuple

VALID_TYPES = ("adr", "rca", "domain", "pattern", "lesson")
VALID_OUTCOMES = ("success", "failure", "mixed")
VALID_CONFIDENCE = ("observed", "inferred", "assumed")
TRIED = "## What Was Tried"
POINTER = "agent-team-brain"


# A vault is committed, shared and fed back to agents, so a leaked value would
# spread. Refusing is cheap: the note only has to be reworded.
SECRETS = (
    ("access token", r"\b(?:gh[pousr]_|github_pat_|glpat-|xox[abprs]-|sk-(?:ant-|proj-)?)[A-Za-z0-9_-]{16,}"),
    ("payment key", r"\b[srp]k_(?:live|test)_\w{10,}"),
    ("Google API key", r"\bAIza[\w-]{30,}"),
    ("AWS access key", r"\bAKIA[0-9A-Z]{16}\b"),
    ("signed token", r"\beyJ[\w-]{8,}\.[\w-]{8,}"),
    ("bearer token", r"(?i)\bbearer\s+(?=[^\s]*\d)[\w.~+/-]{16,}"),
    ("private key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ("password in a URL", r"\w://[^\s:/@]*:[^\s:/@<>${}]+@"),
    (
        "credential value",
        r"(?i)(?:password|passwd|pwd|secret|token|credential|api[_-]?key|access[_-]?key)"
        # PASSWORD_ADMIN holds a secret; token_url, password_file and tokenizer do not.
        r"(?!izer)(?![\w-]{0,40}(?:url|uri|file|path|name|type)[\"']?\s*[=:])[\w-]{0,40}"
        r"[\"']?\s*[=:]\s*[\"']?"
        # Code that reads or computes a value is not the value.
        r"(?!(?:process|os|env|config|settings|self|this)\.)(?![\w.]*\()"
        r"(?=[^\s\"']*\d)(?=[^\s\"']*[a-z])[^\s\"'<>${}()]{8,}",
    ),
)
# Checked before a note leaves its project.
PERSONAL = (
    ("email address", r"(?<![\w.])(?!git@)[\w.+-]+@(?:[\w-]+\.)+[A-Za-z]{2,}\b"),
    ("phone number", r"(?<![\w.,-])(?:\+84|0(?!\.\d{4}))(?:[ .-]?\d){9}(?![\w-])"),
    ("phone number", r"(?<!\w)\+\d{1,3}(?:[ .()-]{0,2}\d){8,12}(?!\w)"),
    ("phone number", r"(?<![\w.,-])\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}(?![\w-])"),
)
# A note name. `[[ -f x ]]` and `[[:space:]]` are shell, not links.
LINK = r"\[\[(?!00-MOC\]\])([A-Za-z0-9][\w ./-]*)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]"
CODE = r"(```.*?(?:```|\Z)|`[^`\n]*`)"


def refuse(text: str, patterns: Sequence[Tuple[str, str]]) -> None:
    """Raise when text holds one of patterns, without repeating the value."""
    for label, pattern in patterns:
        if re.search(pattern, text):
            raise ValueError(f"Refused: the note contains what looks like a {label}. Describe it instead.")


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "untitled"


def today_iso() -> str:
    return datetime.date.today().isoformat()


def normalize_wikilink(link: str) -> str:
    s = link.strip()
    if s.startswith("[[") and s.endswith("]]"):
        return s
    return f"[[{s}]]"


def _yaml_list(key: str, items: Sequence[str]) -> str:
    """A frontmatter list. JSON strings are valid YAML and keep quotes and backslashes intact."""
    if not items:
        return ""
    return f"{key}:\n" + "".join(f"  - {json.dumps(i, ensure_ascii=False)}\n" for i in items)


def _clean(items: Optional[Sequence[str]]) -> List[str]:
    return list(dict.fromkeys(" ".join(i.split()) for i in items or [] if i.strip()))


def _extend_list(text: str, key: str, items: Sequence[str]) -> str:
    """Add the items a frontmatter list does not hold yet."""
    head, sep, body = text.partition("\n---\n")
    new = [i for i in items if f"  - {json.dumps(i, ensure_ascii=False)}" not in head.splitlines()]
    if not new or not sep:
        return text
    lines = _yaml_list(key, new)
    if re.search(rf"^{key}:$", head, re.M):
        head = re.sub(rf"^{key}:\n", lambda _: lines, head, count=1, flags=re.M)
    else:
        head += "\n" + lines.rstrip("\n")
    return head + sep + body


def _extend_tried(text: str, items: Sequence[str]) -> str:
    new = "".join(f"- {i}\n" for i in items if f"- {i}" not in text.splitlines())
    if not new:
        return text
    if f"{TRIED}\n\n" in text:
        return text.replace(f"{TRIED}\n\n", f"{TRIED}\n\n{new}", 1)
    return text.rstrip("\n") + f"\n\n{TRIED}\n\n{new}"


def _update_moc(vault_dir: str, note_id: str, title: str, note_type: str, domain: str) -> str:
    entry_line = f"- [[{note_id}|{title}]] (`{note_type}` · `{domain}`)"
    moc_path = _ensure_moc(vault_dir)
    with open(moc_path, "r", encoding="utf-8") as fh:
        existing = fh.read()

    existing = re.sub(r"^updated:\s*.*$", f"updated: {today_iso()}", existing, flags=re.M)
    if f"[[{note_id}|" not in existing and f"[[{note_id}]]" not in existing:
        if not existing.endswith("\n"):
            existing += "\n"
        existing += f"{entry_line}\n"

    with open(moc_path, "w", encoding="utf-8") as fh:
        fh.write(existing)
    return moc_path


def _ensure_moc(vault_dir: str) -> str:
    moc_path = os.path.join(vault_dir, "00-MOC.md")
    today = today_iso()

    if not os.path.isfile(moc_path):
        content = (
            "---\n"
            "id: 00-moc\n"
            "title: \"Second Brain Map of Content\"\n"
            "type: moc\n"
            "domain: engineering\n"
            "confidence: observed\n"
            "verified_by: \"obsidian_distill.py\"\n"
            f"created: {today}\n"
            f"updated: {today}\n"
            "tags:\n"
            "  - agent-team\n"
            "  - second-brain\n"
            "  - moc\n"
            "---\n\n"
            "# Second Brain — Map of Content\n\n"
            "> [!abstract] Living Engineering Memory\n"
            "> Atomic evergreen notes distilled from verified ADRs, RCAs, and domain invariants.\n\n"
            "## Distilled Notes\n\n"
        )
        with open(moc_path, "w", encoding="utf-8") as fh:
            fh.write(content)
    return moc_path


def distill_note(
    vault_dir: str,
    note_type: str,
    title: str,
    domain: str,
    summary: str,
    details: str = "",
    confidence: str = "observed",
    verified_by: str = "manual",
    links: Optional[List[str]] = None,
    tags: Optional[List[str]] = None,
    outcome: str = "",
    signals: Optional[List[str]] = None,
    paths: Optional[List[str]] = None,
    tried: Optional[List[str]] = None,
    reuse_when: str = "",
) -> str:
    """Create or merge an atomic evergreen Obsidian note and update 00-MOC.md."""
    ntype = note_type.lower().strip()
    if ntype not in VALID_TYPES:
        raise ValueError(f"Invalid note_type {note_type!r}; expected one of {VALID_TYPES}")
    conf = confidence.lower().strip()
    if conf not in VALID_CONFIDENCE:
        raise ValueError(f"Invalid confidence {confidence!r}; expected one of {VALID_CONFIDENCE}")

    if (ntype == "lesson" or outcome) and outcome not in VALID_OUTCOMES:
        raise ValueError(f"Invalid outcome {outcome!r}; expected one of {VALID_OUTCOMES}")
    signals, paths, tried = _clean(signals), _clean(paths), _clean(tried)
    title, verified_by = " ".join(title.split()), " ".join(verified_by.split())
    given = [title, domain, summary, details, verified_by, reuse_when]
    refuse("\n".join([*given, *signals, *paths, *tried, *(links or []), *(tags or [])]), SECRETS)

    os.makedirs(vault_dir, exist_ok=True)
    note_id = f"{ntype}-{slugify(title)}"
    note_path = os.path.join(vault_dir, f"{note_id}.md")
    today = today_iso()

    tag_list = ["agent-team", ntype, slugify(domain)]
    for t in tags or []:
        st = slugify(t)
        if st and st not in tag_list:
            tag_list.append(st)

    norm_links = [normalize_wikilink(lk) for lk in (links or []) if lk.strip()]
    if "[[00-MOC]]" not in norm_links:
        norm_links.insert(0, "[[00-MOC]]")

    essence = "".join(f"> {line}\n" for line in summary.strip().splitlines())
    if os.path.isfile(note_path):
        with open(note_path, "r", encoding="utf-8") as fh:
            existing = fh.read()
        if re.search(r"^status:\s*approved", existing.partition("\n---\n")[0], re.M):
            raise ValueError(f"{note_id} is approved: change it in its own project and promote it again")
        # The essence is the line recall shows, so a correction has to reach it.
        existing = re.sub(
            r"^> \[!abstract\].*\n(?:>.*\n)*", lambda _: f"> [!abstract] Essence\n{essence}", existing, count=1, flags=re.M
        )
        existing = re.sub(r"^updated:\s*.*$", f"updated: {today}", existing, flags=re.M)
        existing = re.sub(
            r"^verified_by:\s*.*$",
            f'verified_by: "{verified_by.replace(chr(34), chr(39))}"',
            existing,
            flags=re.M,
        )
        if outcome:
            existing = re.sub(r"^outcome:\s*.*$", f"outcome: {outcome}", existing, count=1, flags=re.M)
        existing = _extend_list(existing, "signals", signals)
        existing = _extend_list(existing, "paths", paths)
        existing = _extend_tried(existing, tried)
        if details and details.strip() not in existing:
            if not existing.endswith("\n"):
                existing += "\n"
            existing += f"\n### Incremental Evidence ({today})\n\n{details.strip()}\n"
        for lk in norm_links:
            if lk not in existing:
                existing += f"\n- Related: {lk}\n"
        with open(note_path, "w", encoding="utf-8") as fh:
            fh.write(existing)
    else:
        tags_yaml = "\n".join(f"  - {t}" for t in tag_list)
        links_md = "\n".join(f"- {lk}" for lk in norm_links)
        safe_title = title.replace('"', "'")
        safe_verified = verified_by.replace('"', "'")
        body = (
            "---\n"
            f"id: {note_id}\n"
            f"title: \"{safe_title}\"\n"
            f"type: {ntype}\n"
            f"domain: {slugify(domain)}\n"
            f"confidence: {conf}\n"
            f"verified_by: \"{safe_verified}\"\n"
            f"created: {today}\n"
            f"updated: {today}\n"
            + (f"outcome: {outcome}\n" if outcome else "")
            + _yaml_list("signals", signals)
            + _yaml_list("paths", paths)
            + "tags:\n"
            f"{tags_yaml}\n"
            "---\n\n"
            f"# {title}\n\n"
            "> [!abstract] Essence\n"
            f"{essence}\n"
            "## Mechanism & Invariant\n\n"
            f"{details.strip() or summary.strip()}\n\n"
            + (f"{TRIED}\n\n" + "".join(f"- {t}\n" for t in tried) + "\n" if tried else "")
            + (f"## Reuse When\n\n{reuse_when.strip()}\n\n" if reuse_when.strip() else "")
            + "## Verification & Evidence\n\n"
            f"- **Confidence**: `[{conf}]`\n"
            f"- **Verified by**: `{verified_by}`\n\n"
            "## Graph Links\n\n"
            f"{links_md}\n"
        )
        with open(note_path, "w", encoding="utf-8") as fh:
            fh.write(body)

    _update_moc(vault_dir, note_id, title, ntype, slugify(domain))
    return note_path


def promote_note(vault_dir: str, note_id: str, shared_dir: str, approved_by: str, origin: str) -> str:
    """Copy a note a person approved into the shared vault, without what only its project understands."""
    if not re.fullmatch(r"[a-z0-9-]+", note_id):
        raise ValueError(f"Invalid note id {note_id!r}")
    approved_by, origin = " ".join(approved_by.split()), " ".join(origin.split())
    if not approved_by or not origin:
        raise ValueError("--approved-by (the person who approved it) and --origin (the project) are required")
    with open(os.path.join(vault_dir, f"{note_id}.md"), "r", encoding="utf-8") as fh:
        head, sep, body = fh.read().partition("\n---\n")
    if not sep:
        raise ValueError(f"{note_id} has no frontmatter")

    head = re.sub(r"^paths:\n(?:  - .*\n?)+", "", head + "\n", flags=re.M).rstrip("\n")
    head = re.sub(r"^(?:status|approved_by|approved_on|origin):.*\n?", "", head, flags=re.M).rstrip("\n")
    chunks = re.split(CODE, body, flags=re.S)
    for i in range(0, len(chunks), 2):
        prose = re.sub(rf"^- (?:Related: )?{LINK}\s*\n", "", chunks[i], flags=re.M)
        chunks[i] = re.sub(LINK, lambda m: m.group(2) or m.group(1), prose)
    body = "".join(chunks)
    refuse(head + body, SECRETS + PERSONAL)

    target = os.path.join(shared_dir, f"{note_id}.md")
    origin_line = f"origin: {json.dumps(origin, ensure_ascii=False)}"
    if os.path.isfile(target):
        with open(target, "r", encoding="utf-8") as fh:
            if origin_line not in fh.read().splitlines():
                raise ValueError(f"{note_id} already exists in the shared vault from another project; merge by hand")
    head += (
        "\nstatus: approved\n"
        f"approved_by: {json.dumps(approved_by, ensure_ascii=False)}\n"
        f"approved_on: {today_iso()}\n{origin_line}"
    )
    os.makedirs(shared_dir, exist_ok=True)
    with open(target, "w", encoding="utf-8") as fh:
        fh.write(head + sep + body)

    def value(key: str) -> str:
        m = re.search(rf'^{key}:\s*"?(.*?)"?\s*$', head, re.M)
        return m.group(1) if m else ""

    _update_moc(shared_dir, note_id, value("title") or note_id, value("type"), value("domain"))
    return target


def init_shared(shared_dir: str, config_dir: str) -> str:
    """Create the shared vault and the pointer file through which hooks find it."""
    shared_dir = os.path.abspath(shared_dir)
    os.makedirs(shared_dir, exist_ok=True)
    _ensure_moc(shared_dir)
    os.makedirs(config_dir, exist_ok=True)
    pointer = os.path.join(config_dir, POINTER)
    with open(pointer, "w", encoding="utf-8") as fh:
        fh.write(shared_dir + "\n")
    return pointer


def shared_vault(config_dir: str) -> str:
    """The configured shared vault, resolved the way the hook kernel does it."""
    if os.environ.get("OBSIDIAN_VAULT_PATH"):
        return os.environ["OBSIDIAN_VAULT_PATH"]
    try:
        with open(os.path.join(config_dir, POINTER), "r", encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def lint_vault(vault_dir: str) -> Dict[str, object]:
    """Validate YAML frontmatter and [[wikilinks]] across all Markdown notes in vault_dir."""
    errors: List[str] = []
    files: List[str] = []
    known_targets = set()

    if not os.path.isdir(vault_dir):
        return {"vault": vault_dir, "notes": 0, "errors": [f"Vault directory not found: {vault_dir}"]}

    for fn in sorted(os.listdir(vault_dir)):
        if not fn.endswith(".md"):
            continue
        files.append(fn)
        stem = os.path.splitext(fn)[0]
        known_targets.add(stem.lower())

    required_keys = ("id:", "title:", "type:", "domain:", "confidence:", "verified_by:")

    for fn in files:
        path = os.path.join(vault_dir, fn)
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()

        m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
        if not m:
            errors.append(f"{fn}:1: missing YAML frontmatter block")
        else:
            fm = m.group(1)
            for req in required_keys:
                if req not in fm:
                    errors.append(f"{fn}:1: frontmatter missing required key '{req[:-1]}'")
            if re.search(r"^type:\s*lesson\s*$", fm, re.M) and not re.search(
                rf"^outcome:\s*(?:{'|'.join(VALID_OUTCOMES)})\s*$", fm, re.M
            ):
                errors.append(f"{fn}:1: a lesson needs outcome: one of {', '.join(VALID_OUTCOMES)}")
            id_match = re.search(r"^id:\s*(\S+)", fm, re.M)
            if id_match:
                known_targets.add(id_match.group(1).strip().lower())

    # Second pass: verify [[wikilinks]] resolve to a known file stem or id (unless external domain placeholder)
    # and detect orphan notes (notes neither referenced in 00-MOC.md nor linking to [[00-MOC]]).
    moc_text = ""
    moc_file = os.path.join(vault_dir, "00-MOC.md")
    if os.path.isfile(moc_file):
        with open(moc_file, "r", encoding="utf-8") as fh:
            moc_text = fh.read().lower()

    for fn in files:
        path = os.path.join(vault_dir, fn)
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
        links_in_note = []
        for match in re.finditer(r"\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]", text):
            target = match.group(1).strip().lower()
            if target:
                links_in_note.append(target)
            if target and target not in known_targets and not target.startswith("domain-"):
                errors.append(f"{fn}: broken wikilink [[{match.group(1)}]]")

        stem = os.path.splitext(fn)[0].lower()
        if stem != "00-moc" and f"[[{stem}" not in moc_text and "00-moc" not in links_in_note:
            errors.append(f"{fn}: orphan note (neither linked in 00-MOC.md nor linking to [[00-MOC]])")

    return {"vault": vault_dir, "notes": len(files), "errors": errors}


def main() -> None:
    parser = argparse.ArgumentParser(description="Obsidian Second-Brain Distillation & Linter")
    parser.add_argument("--vault", default="docs/brain", help="Path to Obsidian vault or docs/brain directory")
    parser.add_argument("--lint", nargs="?", const="", default=None, help="Lint the vault (optionally pass vault path)")
    parser.add_argument("--merge", action="store_true", help="Merge into existing note if slug already exists (default behaviour)")
    parser.add_argument("--type", choices=VALID_TYPES, default="pattern", help="Note category")
    parser.add_argument("--title", help="Atomic note title")
    parser.add_argument("--domain", default="engineering", help="Business or engineering domain")
    parser.add_argument("--summary", help="One-sentence essence of the insight")
    parser.add_argument("--details", default="", help="Mechanism, causal chain, or invariant details")
    parser.add_argument("--confidence", choices=VALID_CONFIDENCE, default="observed")
    parser.add_argument("--verified-by", default="manual", help="Command or test that verified this truth")
    parser.add_argument("--link", action="append", default=[], help="Related [[wikilink]] (repeatable)")
    parser.add_argument("--tag", action="append", default=[], help="Tag to attach (repeatable)")
    parser.add_argument("--outcome", choices=VALID_OUTCOMES, default="", help="How it went (required for a lesson)")
    parser.add_argument("--signal", action="append", default=[], help="Stable error text that should recall this note")
    parser.add_argument("--path", action="append", default=[], help="File or directory the note is about (repeatable)")
    parser.add_argument("--tried", action="append", default=[], help="An approach and how it went (repeatable)")
    parser.add_argument("--reuse-when", default="", help="When this applies again")
    parser.add_argument("--init-shared", metavar="DIR", help="Create a vault shared by every project")
    parser.add_argument("--promote", metavar="NOTE_ID", help="Copy an approved note into the shared vault")
    parser.add_argument("--approved-by", default="", help="The person who approved the promotion")
    parser.add_argument("--origin", default="", help="Project the note comes from (default: current directory name)")
    args = parser.parse_args()

    config_dir = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    if args.init_shared:
        print(init_shared(args.init_shared, config_dir))
        return

    if args.lint is not None:
        vault_target = args.lint if args.lint else args.vault
        report = lint_vault(vault_target)
        print(json.dumps(report, indent=2))
        sys.exit(1 if report["errors"] else 0)

    if args.promote:
        shared = shared_vault(config_dir)
        if not shared:
            parser.error("no shared vault: create one with --init-shared DIR")
        origin = args.origin or os.path.basename(os.getcwd())
        try:
            print(promote_note(args.vault, args.promote, shared, args.approved_by, origin))
        except (ValueError, OSError) as err:
            sys.exit(str(err))
        return

    if not args.title or not args.summary:
        parser.error("--title and --summary are required when distilling a note (or pass --lint)")

    try:
        out_path = distill_note(
            vault_dir=args.vault,
            note_type=args.type,
            title=args.title,
            domain=args.domain,
            summary=args.summary,
            details=args.details,
            confidence=args.confidence,
            verified_by=args.verified_by,
            links=args.link,
            tags=args.tag,
            outcome=args.outcome,
            signals=args.signal,
            paths=args.path,
            tried=args.tried,
            reuse_when=args.reuse_when,
        )
    except ValueError as err:
        sys.exit(str(err))
    print(out_path)


if __name__ == "__main__":
    main()

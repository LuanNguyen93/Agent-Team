#!/usr/bin/env python3
"""Count the fix loop on disk and decide what follows a review or gate failure.

One JSON file per story under <project>/.agent-team/loop/, so the counts survive
a new session. Absent or unreadable state is reported (exit 2), never read as
zero.
"""

import argparse
import contextlib
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path
from typing import Callable, NamedTuple

SEVERITIES = ("blocking", "should-fix", "consider", "boundary", "gate")
NOVELTIES = ("new", "relitigated", "still-failing")
OUTCOMES = ("FIX", "DEBUG", "ESCALATE", "ACCEPT", "VERIFY", "ARBITRATE")

PASS_BUDGET = 3
ATTEMPT_BUDGET = 2
LOCK_WAIT_SECONDS = 10
LOCK_STALE_SECONDS = 30  # a call takes milliseconds, so an older lock is dead


class Facts(NamedTuple):
    severity: str
    novelty: str
    verified: bool
    passes: int
    attempts: int


class Row(NamedTuple):
    id: str
    when: Callable[[Facts], bool]
    outcome: str
    reason: str


# First match wins, so the order is part of the table. The doctrine copy is in
# handoff-contract -> references/decisions.md.
ROWS = (
    Row("L1", lambda f: f.severity == "boundary",
        "ARBITRATE", "ownership dispute: the architect rules, nothing is fixed"),
    Row("L2", lambda f: not f.verified,
        "VERIFY", "no verified failure: show input to wrong result, else accept"),
    Row("L3", lambda f: f.severity == "consider",
        "ACCEPT", "consider finding: list it as noted"),
    Row("L4", lambda f: (f.severity == "should-fix" and f.attempts == 0
                         and f.passes < PASS_BUDGET),
        "FIX", "should-fix: one attempt, re-run the gates, it buys no new pass"),
    Row("L5", lambda f: f.severity == "should-fix",
        "ACCEPT", "should-fix with no attempt left: list it as noted"),
    # A gate failure is not a review finding, so review passes do not count against it.
    Row("L6", lambda f: ((f.severity != "gate" and f.passes >= PASS_BUDGET)
                         or f.attempts >= ATTEMPT_BUDGET),
        "ESCALATE", "fix budget, or review budget for a finding, spent: stop and ask the user"),
    Row("L7", lambda f: f.novelty == "relitigated" and f.attempts >= 1,
        "ESCALATE", "re-litigated after a fix attempt: stop and ask the user"),
    Row("L8", lambda f: (f.severity == "gate" or f.novelty == "still-failing"
                         or (f.severity == "blocking" and f.attempts >= 1)),
        "DEBUG", "gate failure or a fix that did not hold: send the debugger"),
    Row("L9", lambda f: f.severity == "blocking" and f.attempts == 0,
        "FIX", "blocking finding, not yet attempted"),
    Row("L10", lambda f: True,
        "ESCALATE", "no rule covers these facts: have the reviewer restate the severity once"),
)


def decide(facts):
    return next(row for row in ROWS if row.when(facts))


def nfc(text):
    return unicodedata.normalize("NFC", text).strip()


def story_slug(name):
    """A file name that is safe on Windows and differs when the story differs.

    The digest keeps names apart that fold to the same ASCII, and keeps the
    result clear of reserved device names such as CON.
    """
    folded = " ".join(nfc(name).casefold().split())
    ascii_text = unicodedata.normalize("NFKD", folded.replace("đ", "d"))
    ascii_text = ascii_text.encode("ascii", "ignore").decode("ascii")
    words = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")[:60].strip("-")
    digest = hashlib.sha1(folded.encode("utf-8", "surrogatepass")).hexdigest()[:8]
    return f"{words or 'story'}-{digest}"


def project_dir(override):
    chosen = override or os.environ.get("CLAUDE_PROJECT_DIR")
    if chosen:
        return Path(chosen)
    try:
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True, encoding="utf-8", timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return Path.cwd()
    return Path(top.stdout.strip()) if top.returncode == 0 else Path.cwd()


class Unusable(Exception):
    """The state cannot answer. The message completes `loop story=<name>: `."""


def is_count(value):
    return type(value) is int and value >= 0


def is_decision(value):
    return (isinstance(value, dict) and isinstance(value.get("outcome"), str)
            and isinstance(value.get("row"), str) and is_count(value.get("seq")))


def load_state(path):
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise Unusable("absent (never started)") from None
    except ValueError:
        raise Unusable("corrupt") from None
    if isinstance(state, dict):
        state.setdefault("last", {})  # absent before decisions were recorded
    if not (
        isinstance(state, dict)
        and is_count(state.get("passes"))
        and is_count(state.get("seq"))
        and isinstance(state.get("findings"), dict)
        and all(isinstance(agents, list) for agents in state["findings"].values())
        and isinstance(state["last"], dict)
        and all(is_decision(last) for last in state["last"].values())
    ):
        raise Unusable("corrupt")
    return state


def save_state(path, state):
    handle, temp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(state, stream, ensure_ascii=False, indent=2)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


@contextlib.contextmanager
def locked(path):
    """One call at a time per story, so parallel dispatches lose no count."""
    lock = path.with_suffix(".lock")
    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        # Windows raises PermissionError while a released lock is being deleted.
        except (FileExistsError, PermissionError) as error:
            if time.monotonic() > deadline:
                raise Unusable(f"not locked, try again ({error})") from None
            with contextlib.suppress(OSError):
                if time.time() - lock.stat().st_mtime > LOCK_STALE_SECONDS:
                    lock.unlink()
            time.sleep(0.02)
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def make_state_dir(folder):
    folder.mkdir(parents=True, exist_ok=True)
    ignore = folder / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")


def start(path, args):
    note = "started"
    try:
        old = load_state(path)
    except Unusable as problem:
        old = None
        if str(problem) == "corrupt":
            note = "started over a corrupt file, counts are zero: replay what the reports show"
    if old and not args.reset:
        return (f"loop story={args.story}: already started, counts kept "
                f"(passes={old['passes']} seq={old['seq']}); --reset zeroes them")
    seq = (old["seq"] if old else 0) + 1
    save_state(path, {"story": args.story, "passes": 0, "seq": seq, "findings": {}})
    return f"loop story={args.story}: {note} (passes=0 seq={seq})"


def record_pass(path, args):
    state = load_state(path)
    state["passes"] += 1
    state["seq"] += 1
    save_state(path, state)
    return f"loop story={args.story}: passes={state['passes']} seq={state['seq']}"


def attempt(path, args):
    state = load_state(path)
    agents = state["findings"].setdefault(args.finding, [])
    agents.append(args.by)
    state["seq"] += 1
    save_state(path, state)
    if state["last"].get(args.finding, {}).get("outcome") not in ("FIX", "DEBUG"):
        print(f"loop story={args.story} finding={args.finding}: "
              "attempt recorded without a FIX/DEBUG decision for this finding",
              file=sys.stderr)
    return (f"loop story={args.story} finding={args.finding}: "
            f"attempts={len(agents)} by={args.by} seq={state['seq']}")


def show(path, args):
    state = load_state(path)
    lines = [f"loop story={args.story}: passes={state['passes']} seq={state['seq']}"]
    findings, decisions = state["findings"], state["last"]
    for finding in [args.finding] if args.finding else sorted({*findings, *decisions}):
        agents = findings.get(finding, [])
        by = f" by={', '.join(map(str, agents))}" if agents else ""
        last = decisions.get(finding)
        was = f" last={last['outcome']} [loop/{last['row']} seq={last['seq']}]" if last else ""
        lines.append(f"  finding={finding}: attempts={len(agents)}{by}{was}")
    return "\n".join(lines)


def next_step(path, args):
    state = load_state(path)
    attempts = len(state["findings"].get(args.finding, []))
    facts = Facts(args.severity, args.novelty, args.verified == "yes", state["passes"], attempts)
    row = decide(facts)
    state["seq"] += 1
    state["last"][args.finding] = {"outcome": row.outcome, "row": row.id, "seq": state["seq"]}
    save_state(path, state)
    return (f"`{row.outcome}` — {row.reason} [loop/{row.id}; saw: passes={facts.passes} "
            f"attempts={attempts} seq={state['seq']}; unknown: none]")


def text_value(value):
    value = nfc(value)
    if not value:
        raise argparse.ArgumentTypeError("must not be empty")
    return value


def finding_id(value):
    # One finding, one count, whichever way the path was typed.
    return text_value(value).replace("\\", "/")


def build_parser():
    parser = argparse.ArgumentParser(
        prog="loop_ledger.py",
        description="Count review passes and fix attempts, and name the next step.",
        epilog=f"Outcomes of `next` (closed set): {', '.join(OUTCOMES)}. "
               "Exit 2: the state is absent or corrupt, or an argument is not allowed. "
               "A severity outside the allowed set is rejected before the table: "
               "have the reviewer restate it.",
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    def command(name, run, summary):
        sub = commands.add_parser(name, help=summary, description=summary)
        sub.set_defaults(run=run)
        sub.add_argument("story", type=text_value)
        sub.add_argument("--dir", help="project root (default: CLAUDE_PROJECT_DIR, "
                                       "git top level, current directory)")
        return sub

    sub = command("start", start, "open the ledger of a story")
    sub.add_argument("--reset", action="store_true", help="zero the counts")
    command("pass", record_pass, "record one round of review dispatches")
    sub = command("attempt", attempt, "record one fix dispatch aimed at a finding")
    sub.add_argument("finding", type=finding_id, help="<file>#<mechanism-slug>")
    sub.add_argument("--by", required=True, type=text_value, help="agent dispatched")
    sub = command("show", show, "print the counts")
    sub.add_argument("finding", nargs="?", type=finding_id)
    sub = command("next", next_step, "decide what follows a finding")
    sub.add_argument("finding", type=finding_id, help="<file>#<mechanism-slug>")
    sub.add_argument("--severity", required=True, choices=SEVERITIES)
    sub.add_argument("--novelty", required=True, choices=NOVELTIES)
    sub.add_argument("--verified", required=True, choices=("yes", "no"),
                     help="was a concrete failure shown (input to wrong result)")
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    folder = project_dir(args.dir) / ".agent-team" / "loop"
    path = folder / f"{story_slug(args.story)}.json"
    try:
        if args.command == "start":
            make_state_dir(folder)
        elif not path.exists():
            raise Unusable("absent (never started)")
        with locked(path):
            report = args.run(path, args)
        print(report)
    except (Unusable, OSError) as problem:
        print(f"loop story={args.story}: {problem}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

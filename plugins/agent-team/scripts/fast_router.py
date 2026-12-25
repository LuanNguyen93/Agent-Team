#!/usr/bin/env python3
"""
System One Fast Router for Agent Team Workflow using Gemini Flash.

Names the kind of an incoming request from a closed set of outcomes: a tier
(QUICK, FEATURE, PROJECT), a non-build kind (QUESTION, DIAGNOSIS, OPERATION) or
UNCLASSIFIED. Offline it walks an ordered rule table (`--explain` shows the walk,
`--validate` checks the table); with a key it asks Gemini under a schema.
The pattern tables and word lists are in `fast_router_patterns.py`.

Standard library only: this ships inside a plugin and runs on whatever Python
the user has, so it cannot assume `requests` or `pydantic` are installed.

Exit codes: 0 classified, 1 routing failed or the table is broken,
2 no API key (absent, not a result).
"""

import argparse
import json
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from typing import Callable, List, NamedTuple, Optional, Sequence

# Loaded by path (the tests, an importlib caller), this file's folder is not on sys.path.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fast_router_patterns import (  # noqa: E402
    ACCENTED_CHANGE_PATTERN, ACCENTED_FEATURE_PATTERN, ASKS_FOR_WORK_PATTERNS, BACKEND_PATTERN,
    COMPOUND_PATTERNS, DOUBT_PATTERNS, FAILURE_PATTERN, FEATURE_DOUBT_PATTERNS, FEATURE_PATTERNS,
    FRONTEND_PATTERN, INVESTIGATE_PATTERNS, ONE_QUESTION, OPERATION_PATTERNS, PROJECT_PATTERNS,
    QUESTION_PATTERNS, QUICK_PATTERNS, RESTRUCTURE_PATTERN, SCOPE_PATTERNS, SMALL_UNITS,
    WHY_PATTERNS, _ACCENTED_ASK_FOR_WORK, _ALSO_ASKS, _ASKS, _ASKS_LATE, _BUILD_OBJECT,
    _CLAUSE_BREAK, _COMMAND, _EDIT_CLAUSE, _HARMLESS, _NAMES_AN_EDIT, _NOUN_PHRASE,
    _OPERATION_BREAK, _OPERATION_END, _OPERATION_LEAD, _PART_BREAK, _POLITE, _QUESTION_BREAK,
    _STILL_THE_OPERATION, _SYMPTOM, _VI_SUBJECT_WHY,
)

TIERS = ("QUICK", "FEATURE", "PROJECT")
# VIBE is not here: only the user's own words declare it, which the skill reads.
OUTCOMES = ("QUESTION", "DIAGNOSIS", "OPERATION") + TIERS + ("UNCLASSIFIED",)

# Agents that exist in this plugin. Anything else the model suggests is dropped,
# because a suggestion that is followed spawns a subagent_type that is not there.
KNOWN_AGENTS = (
    "analyst", "pm", "architect", "ux-designer", "planner", "implementer",
    "backend-implementer", "frontend-implementer", "reviewer", "qa-verifier",
    "debugger", "researcher",
)


@dataclass
class RouteDecision:
    outcome: str
    rule: str
    reason: str
    unknown: str = "none"
    parallel_safe: bool = False
    suggested_agents: List[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> "RouteDecision":
        """Read a live model reply; an outcome outside the closed set raises."""
        outcome = str(data.get("outcome", "")).upper()
        if outcome not in OUTCOMES:
            raise ValueError(f"unknown outcome: {data.get('outcome')!r}")
        agents = [a for a in data.get("suggested_agents") or [] if a in KNOWN_AGENTS]
        return cls(
            outcome=outcome,
            rule="live",
            reason=str(data.get("reason", "")).strip(),
            unknown=str(data.get("unknown") or "none").strip(),
            parallel_safe=bool(data.get("parallel_safe", False)),
            suggested_agents=agents,
        )


ROUTER_SYSTEM_INSTRUCTION = f"""
You are the System One routing engine for an Agent Team software engineering pipeline.
Name the kind of the incoming request. Ask these in order; the first yes wins:

1. QUESTION: does it ask only for an answer (how, which, "is there a way"), with no change asked and
   nothing observed failing?
2. DIAGNOSIS: does it ask why something observed fails, or to investigate, with no fix asked?
3. OPERATION: does it only act on git, a deploy, data or a server, with no product file edited?
   Writing a migration, a script or a CI file is not an operation.
4. UNCLASSIFIED: can you NOT say in one sentence what will differ afterwards?
5. PROJECT: does it need new architecture, a new data model, migrating a system or its data to a
   new shape (one additive column is not that), or more than one epic?
6. FEATURE: does it add or change intended behaviour a user could describe? Restoring what was
   already meant to happen is "no". File count does not decide this.
7. QUICK: does it edit files? Bug fix, typo, copy, rename, dependency bump.

Rules:
- When torn between two tiers, pick the smaller one and name what is unknown.
- unknown is "none", or the one thing you could not tell from the request.
- parallel_safe is true ONLY if backend and frontend work can be decoupled behind a contract.
- suggested_agents may only contain: {", ".join(KNOWN_AGENTS)}.
"""

RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "outcome": {"type": "STRING", "enum": list(OUTCOMES)},
        "reason": {"type": "STRING"},
        "unknown": {"type": "STRING"},
        "parallel_safe": {"type": "BOOLEAN"},
        "suggested_agents": {
            "type": "ARRAY",
            "items": {"type": "STRING", "enum": list(KNOWN_AGENTS)},
        },
    },
    "required": ["outcome", "reason", "unknown", "parallel_safe", "suggested_agents"],
}


def _read_dotenv_key(path: str) -> Optional[str]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith(("GEMINI_API_KEY=", "GOOGLE_API_KEY=")):
                    return line.split("=", 1)[1].strip().strip("'\"") or None
    except OSError:
        return None
    return None


def get_gemini_api_key(explicit_key: Optional[str] = None) -> Optional[str]:
    """Retrieve the key from the argument, the environment, or the project's .env.

    Only the project directory's own .env is read. Walking upward from here
    would, once installed, walk out of the plugin cache into the user's home.
    """
    if explicit_key:
        return explicit_key

    for env_var in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        key = os.getenv(env_var)
        if key:
            return key

    project_dir = os.getenv("CLAUDE_PROJECT_DIR") or os.getcwd()
    return _read_dotenv_key(os.path.join(project_dir, ".env"))


def _post_json(url: str, payload: dict, headers: dict, timeout: float) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST"
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def route_request(
    prompt: str,
    api_key: str,
    model: str = "gemini-2.5-flash",
    timeout: float = 10.0,
) -> RouteDecision:
    """Call Gemini with a structured-output schema to classify the prompt."""
    # The key goes in a header, never the URL: URLs end up in error messages,
    # and error messages end up in an agent's transcript.
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
    payload = {
        "contents": [{"parts": [{"text": f"Task request to classify:\n{prompt}"}]}],
        "systemInstruction": {"parts": [{"text": ROUTER_SYSTEM_INSTRUCTION}]},
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
            "responseSchema": RESPONSE_SCHEMA,
        },
    }

    try:
        data = _post_json(url, payload, headers, timeout)
    except urllib.error.HTTPError as err:
        body = err.read().decode("utf-8", "replace")[:500]
        raise RuntimeError(f"Gemini API error (status {err.code}): {body}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        reason = getattr(err, "reason", err)
        raise RuntimeError(f"Gemini API unreachable: {reason}") from None

    try:
        raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
        return RouteDecision.from_dict(json.loads(raw_text))
    except (KeyError, IndexError, TypeError, ValueError) as err:
        raise RuntimeError(f"Failed to parse structured response from Gemini: {err}") from None


def _strip_diacritics(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.replace("\u0111", "d"))
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _matches(patterns, text: str) -> bool:
    return any(re.search(p, text) for p in patterns)


def _builds_something_unsized(text: str) -> bool:
    return any(phrase.split()[-1].rstrip("s") not in SMALL_UNITS
               for phrase in re.findall(_BUILD_OBJECT, text))


class Signals(NamedTuple):
    """What the word lists found in one request; the rules read only this."""
    why_fails: bool
    question: bool
    operation: bool
    investigate: bool
    quick: bool
    project: bool
    feature: bool
    doubt: bool
    larger: bool
    restructure: bool
    symptom: bool
    unsized: bool
    mixed: bool


def _asks(text: str, accented: str) -> bool:
    """The request opens as a question or an investigation, or holds one and opens no command."""
    if re.search(_ASKS_LATE, re.split(_PART_BREAK, text, maxsplit=1)[0]):
        return True
    if re.search(_COMMAND, text) or re.search(r"^" + ACCENTED_FEATURE_PATTERN, accented):
        return False
    return (_matches((_ASKS, _ALSO_ASKS, r"\bwhy\b"), text)
            or _matches(WHY_PATTERNS + QUESTION_PATTERNS + INVESTIGATE_PATTERNS, text))


def _only_asks(text: str, accented: str) -> bool:
    """Every part of a question is recognised as the question; what is not may ask for a change."""
    for pattern, kept in ONE_QUESTION:
        text = re.sub(pattern, kept, text)
    if (_matches(ASKS_FOR_WORK_PATTERNS, re.sub(r"^" + _POLITE, "", text))
            or re.search(_ACCENTED_ASK_FOR_WORK, accented)):
        return False
    first, new_sentence = True, False
    for piece in re.split(r"(" + _QUESTION_BREAK + r")", text):
        piece = piece.strip(" -*")
        if not piece:
            continue
        if re.fullmatch(_PART_BREAK + r"|so|but|also|plus", piece):
            new_sentence = new_sentence or not (piece == "," or piece == "&" or piece.isalpha())
            continue
        if not (_matches((_ASKS, _HARMLESS), piece)
                or (first and _matches((_SYMPTOM, _VI_SUBJECT_WHY), piece))
                or (not first and not new_sentence and re.search(_NOUN_PHRASE, piece))):
            return False
        first, new_sentence = False, False
    return True


def _opening_operation(text: str) -> Optional["re.Match[str]"]:
    """The operation the request opens with, looked for in the opening part by itself too:
    whether "push to origin" is one must not depend on what follows it."""
    lead = re.match(_OPERATION_LEAD, text).end()
    end = re.compile(_OPERATION_END).search(text, lead)
    opening = text[:end.start()].rstrip() if end else text
    return next(filter(None, (re.search(p, t) for t in (text, opening) for p in OPERATION_PATTERNS)), None)


def _only_operates(text: str, found: "re.Match[str]") -> bool:
    """Every part after the opening operation is recognised as part of it, or as another one."""
    inside = re.split(_OPERATION_BREAK, found.group())[1:]
    object_end, *others = re.split(_OPERATION_BREAK, text[found.end():])
    if any(re.search(_NAMES_AN_EDIT, part) for part in (*inside, object_end)):
        return False
    parts = (part.strip(" -*") for part in others)
    return all(_matches(OPERATION_PATTERNS + _STILL_THE_OPERATION, part) for part in parts if part)


def _is_mixed_operation(text: str, accented: str) -> bool:
    clauses = [c.strip() for c in re.split(_CLAUSE_BREAK, text) if c.strip()]
    others = [c for c in clauses if not _matches(OPERATION_PATTERNS, c)]
    if len(others) == len(clauses):
        return False
    return (any(re.search(_EDIT_CLAUSE, c) for c in others)
            or bool(re.search(ACCENTED_CHANGE_PATTERN, accented)))


def read_signals(prompt: str) -> Signals:
    accented = unicodedata.normalize("NFC", prompt.strip().lower()).replace("\u2019", "'")
    text = _strip_diacritics(accented)

    rest = text
    for pattern in QUICK_PATTERNS:
        rest = re.sub(pattern, " | ", rest)
    asks = _asks(text, accented)
    only_asks = asks and _only_asks(text, accented)
    why_fails = only_asks and _matches(WHY_PATTERNS, text) and bool(re.search(FAILURE_PATTERN, text))
    question = only_asks and _matches(QUESTION_PATTERNS, text)
    investigate = only_asks and _matches(INVESTIGATE_PATTERNS, text)
    opening = _opening_operation(text)
    operation = not asks and opening is not None and _only_operates(text, opening)

    return Signals(
        why_fails=why_fails,
        question=question,
        operation=operation,
        investigate=investigate,
        quick=rest != text,
        project=_matches(PROJECT_PATTERNS, text),
        feature=(_matches(FEATURE_PATTERNS, rest)
                 or bool(re.search(ACCENTED_FEATURE_PATTERN, accented))),
        doubt=_matches(DOUBT_PATTERNS, text),
        # Signs of more work than the first clause says. PROJECT is already the largest.
        larger=_matches(SCOPE_PATTERNS, text) or _matches(COMPOUND_PATTERNS, text),
        restructure=bool(re.search(RESTRUCTURE_PATTERN, text)),
        symptom=_matches(FEATURE_DOUBT_PATTERNS, text),
        unsized=_builds_something_unsized(text),
        # What opened as a question or an operation and is not only that defers before any tier.
        mixed=((asks and not (why_fails or question or investigate))
               or (opening is not None and not operation)
               or _is_mixed_operation(text, accented)),
    )


class Rule(NamedTuple):
    id: str
    when: Callable[[Signals], bool]
    outcome: str
    reason: str
    example: str
    unknown: str = "none"


def _always(_signals: Signals) -> bool:
    return True


# First match wins. UNCLASSIFIED means "read more or ask", never "take the smallest tier".
RULES = (
    Rule("R01", lambda s: s.why_fails, "DIAGNOSIS",
         "asks why something fails, with no fix asked",
         "why does the deploy job keep failing?"),
    Rule("R02", lambda s: s.question, "QUESTION",
         "asks for an answer, not for a change",
         "is there a way to speed up CI?"),
    Rule("R03", lambda s: s.operation, "OPERATION",
         "a git, deploy, data or server action with no file edit asked",
         "merge uat into main"),
    Rule("R04", lambda s: s.investigate, "DIAGNOSIS",
         "asks to investigate, with no fix asked",
         "investigate the memory growth in the worker"),
    Rule("R05", lambda s: s.mixed or (s.quick and (s.project or s.feature)), "UNCLASSIFIED",
         "a question or an operation not recognised as only that, or quick-fix and larger build signals",
         "fix logout crash and add audit log", "which part sets the tier"),
    Rule("R06", lambda s: s.quick and (s.doubt or s.larger or s.restructure), "UNCLASSIFIED",
         "quick-fix words, but the scope or architecture named is larger",
         "refactor the whole app", "how large the change is"),
    Rule("R07", lambda s: s.project, "PROJECT",
         "needs new architecture, a new data model or several epics",
         "build a booking system from scratch"),
    Rule("R08", lambda s: s.quick, "QUICK",
         "a local fix, rename or bump with no new contract",
         "fix typo in checkout header"),
    Rule("R09", lambda s: s.feature and s.doubt, "UNCLASSIFIED",
         "a feature that may need a data model or architecture change",
         "add a tags column to the products table", "whether the data model changes"),
    Rule("R10", lambda s: s.feature and s.symptom, "UNCLASSIFIED",
         "a symptom report, or a part with its own infrastructure",
         "the search box is broken, add a retry", "whether this is a fix or a feature"),
    Rule("R11", lambda s: s.feature and (s.larger or s.unsized), "UNCLASSIFIED",
         "more than one change, or something whole with no scope given",
         "build a CRM", "the size of the work"),
    Rule("R12", lambda s: s.feature, "FEATURE",
         "adds or changes behaviour within the existing architecture",
         "add an export to CSV button on the orders table"),
    Rule("R99", _always, "UNCLASSIFIED",
         "no rule matched the request",
         "asdf qwerty", "what is being asked"),
)


def _first_match(signals: Signals, rules: Sequence[Rule]) -> Optional[Rule]:
    return next((rule for rule in rules if rule.when(signals)), None)


def validate_rules(rules: Sequence[Rule] = RULES) -> List[str]:
    """Every way the table is broken; an empty list means it is sound."""
    problems = []
    seen = set()
    for position, rule in enumerate(rules, 1):
        if rule.id in seen:
            problems.append(f"{rule.id}: duplicate id")
        seen.add(rule.id)
        if rule.outcome not in OUTCOMES:
            problems.append(f"{rule.id}: outcome {rule.outcome!r} is not in the closed set")
        if rule.when is _always and position != len(rules):
            problems.append(f"{rule.id}: the catch-all is not last")
        fired = _first_match(read_signals(rule.example), rules)
        if fired is not rule:
            problems.append(f"{rule.id}: its example {rule.example!r} does not fire it "
                            f"(fires {fired.id if fired else 'nothing'}): unreachable or shadowed")
    if not rules or rules[-1].when is not _always or rules[-1].outcome != "UNCLASSIFIED":
        problems.append("missing catch-all: the last rule must match everything as UNCLASSIFIED")
    return problems


def explain(prompt: str, rules: Sequence[Rule] = RULES) -> str:
    signals = read_signals(prompt)
    lines = [f"{r.id}  {r.outcome:<12}  {'yes' if r.when(signals) else 'no':<3}  {r.reason}"
             for r in rules]
    fired = _first_match(signals, rules)
    lines.append(f"fired: {fired.id} {fired.outcome}" if fired else "fired: nothing")
    return "\n".join(lines)


def _suggest(outcome: str, prompt: str):
    """Return (parallel_safe, suggested_agents) for an outcome."""
    if outcome == "PROJECT":
        return False, ["analyst", "pm", "architect", "planner", "implementer", "reviewer", "qa-verifier"]
    if outcome == "FEATURE":
        text = prompt.lower()
        parallel_safe = bool(re.search(BACKEND_PATTERN, text) and re.search(FRONTEND_PATTERN, text))
        builders = ["backend-implementer", "frontend-implementer"] if parallel_safe else ["implementer"]
        return parallel_safe, ["planner", *builders, "reviewer", "qa-verifier"]
    agents = {"QUICK": ["implementer", "reviewer"], "QUESTION": ["researcher"], "DIAGNOSIS": ["debugger"]}
    return False, agents.get(outcome, [])


def classify_offline(prompt: str, rules: Sequence[Rule] = RULES) -> RouteDecision:
    """Zero-token deterministic System One classifier when no API key is present."""
    rule = _first_match(read_signals(prompt), rules)
    parallel_safe, agents = _suggest(rule.outcome, prompt)
    return RouteDecision(rule.outcome, rule.id, rule.reason, rule.unknown, parallel_safe, agents)


def _one_line(text: str) -> str:
    # Backticks go: a live reason quoting a tier would reset the tier guard.
    return " ".join(text.replace("`", "").split())


def format_line(decision: RouteDecision) -> str:
    """The decision record. Only a tier is printed the way the tier guard recognises."""
    source = "live" if decision.rule == "live" else f"offline:{decision.rule}"
    reason = _one_line(decision.reason)
    if decision.outcome == "UNCLASSIFIED":
        return f"not classified [kind/{source}; {reason}] \u2014 ask the router agent"
    record = f"[kind/{source}; unknown: {_one_line(decision.unknown) or 'none'}]"
    if decision.outcome not in TIERS:
        return f"kind: {decision.outcome} \u2014 {reason} {record}"
    agents = ",".join(decision.suggested_agents) or "-"
    parallel = "parallel" if decision.parallel_safe else "serial"
    return f"`{decision.outcome}` \u2014 {reason} {record} ({parallel}, agents: {agents})"


def _emit(decision: RouteDecision, output_format: str) -> None:
    if output_format == "json":
        print(json.dumps(asdict(decision), indent=2))
    else:
        print(format_line(decision))


def main(argv: Optional[List[str]] = None, rules: Sequence[Rule] = RULES) -> None:
    parser = argparse.ArgumentParser(description="System One Router using Gemini Flash or Offline Rules")
    parser.add_argument("request", nargs="?", help="Task request string to classify")
    parser.add_argument("--model", default="gemini-2.5-flash", help="Gemini model to use")
    parser.add_argument("--api-key", help="Gemini/Google API key (or set GEMINI_API_KEY)")
    parser.add_argument("--offline", action="store_true", help="Use zero-token deterministic System One rules")
    parser.add_argument("--explain", action="store_true", help="Show every offline rule and which one fired")
    parser.add_argument("--validate", action="store_true", help="Check the offline rule table and exit")
    parser.add_argument("--format", choices=["json", "line"], default="json")
    args = parser.parse_args(argv)

    # The announce line carries an em dash; a Windows console on cp1252 would
    # otherwise raise UnicodeEncodeError after a successful route.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    if args.validate:
        problems = validate_rules(rules)
        for problem in problems:
            sys.stderr.write(f"fast_router: {problem}\n")
        if not problems:
            print(f"rule table ok: {len(rules)} rules")
        sys.exit(1 if problems else 0)

    request_text = args.request
    if not request_text:
        if not sys.stdin.isatty():
            request_text = sys.stdin.read().strip()
        else:
            parser.print_help()
            sys.exit(1)

    if args.explain:
        print(explain(request_text, rules))
        sys.exit(0)

    if args.offline:
        _emit(classify_offline(request_text, rules), args.format)
        sys.exit(0)

    api_key = get_gemini_api_key(args.api_key)
    if not api_key:
        sys.stderr.write(
            "fast_router: absent - GEMINI_API_KEY or GOOGLE_API_KEY is not set.\n"
            "Set it in the environment, pass --api-key, add it to .env, or pass --offline.\n"
        )
        sys.exit(2)

    try:
        decision = route_request(request_text, api_key=api_key, model=args.model)
    except RuntimeError as e:
        sys.stderr.write(f"Routing failed: {e}\n")
        sys.exit(1)

    _emit(decision, args.format)


if __name__ == "__main__":
    main()

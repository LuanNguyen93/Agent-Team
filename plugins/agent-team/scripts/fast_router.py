#!/usr/bin/env python3
"""
System One Fast Router for Agent Team Workflow using Gemini Flash.

Classifies incoming development requests into QUICK, FEATURE, or PROJECT
with schema-constrained output and a confidence score.

Standard library only: this ships inside a plugin and runs on whatever Python
the user has, so it cannot assume `requests` or `pydantic` are installed.

Exit codes: 0 routed, 1 routing failed, 2 no API key (absent, not a result).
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
from typing import Dict, List, Optional

TIERS = ("QUICK", "FEATURE", "PROJECT")

# Agents that exist in this plugin. Anything else the model suggests is dropped,
# because a suggestion that is followed spawns a subagent_type that is not there.
KNOWN_AGENTS = (
    "analyst", "pm", "architect", "ux-designer", "planner", "implementer",
    "backend-implementer", "frontend-implementer", "reviewer", "qa-verifier",
    "debugger", "researcher",
)


@dataclass
class RouteDecision:
    tier: str
    confidence: float
    reason: str
    parallel_safe: bool
    suggested_agents: List[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> "RouteDecision":
        tier = str(data.get("tier", "")).upper()
        if tier not in TIERS:
            raise ValueError(f"unknown tier: {data.get('tier')!r}")
        try:
            confidence = float(data.get("confidence", 0.0))
        except (TypeError, ValueError):
            confidence = 0.0
        # A model that answers 85 meant 0.85; one that answers 1.2 meant "sure".
        if confidence > 1.0:
            confidence = confidence / 100.0 if confidence <= 100.0 else 1.0
        confidence = min(max(confidence, 0.0), 1.0)
        agents = [a for a in data.get("suggested_agents") or [] if a in KNOWN_AGENTS]
        return cls(
            tier=tier,
            confidence=confidence,
            reason=str(data.get("reason", "")).strip(),
            parallel_safe=bool(data.get("parallel_safe", False)),
            suggested_agents=agents,
        )


ROUTER_SYSTEM_INSTRUCTION = f"""
You are the System One routing engine for an Agent Team software engineering pipeline.
Classify the incoming task into one of three tiers. Ask these in order; the first yes wins:

1. PROJECT: does it need new architecture, a new data model, migrating a system or its data to a
   new shape (one additive column is not that), or more than one epic?
   Example: "Build real-time chat with WebSockets and a redis cluster".
2. FEATURE: does it add or change observable behaviour a user could describe?
   File count does not decide this: a new validation rule in one file is still FEATURE.
   Example: "Add export to CSV button on orders table", "Reject emails without a TLD at signup".
3. QUICK: everything else - bug fix, typo, dependency bump, rename, refactor with no behaviour change.
   Example: "Fix typo in login button text", "Handle null in date formatter".

Rules:
- When torn between two tiers, pick the smaller one.
- confidence is a number between 0.0 and 1.0.
- parallel_safe is true ONLY if backend and frontend work can be decoupled behind a contract.
- suggested_agents may only contain: {", ".join(KNOWN_AGENTS)}.
"""

RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "tier": {"type": "STRING", "enum": list(TIERS)},
        "confidence": {"type": "NUMBER", "minimum": 0.0, "maximum": 1.0},
        "reason": {"type": "STRING"},
        "parallel_safe": {"type": "BOOLEAN"},
        "suggested_agents": {
            "type": "ARRAY",
            "items": {"type": "STRING", "enum": list(KNOWN_AGENTS)},
        },
    },
    "required": ["tier", "confidence", "reason", "parallel_safe", "suggested_agents"],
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


def normalize_error_signature(error_text: str) -> str:
    """Normalize a stack trace or failure line into a stable Error Signature."""
    cleaned = re.sub(r"line\s+\d+|:\d+:\d+|0x[0-9a-fA-F]+", "", error_text.strip().lower())
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:160]


def check_strike_loop(error_history: List[str], max_strikes: int = 2) -> Dict[str, object]:
    """Deterministic System One circuit breaker for repeated in-flight failure signatures."""
    if not error_history:
        return {"circuit_break": False, "strikes": 0, "signature": "", "action": "CONTINUE"}

    sigs = [normalize_error_signature(e) for e in error_history if e and e.strip()]
    if not sigs:
        return {"circuit_break": False, "strikes": 0, "signature": "", "action": "CONTINUE"}

    latest = sigs[-1]
    consecutive = 0
    for s in reversed(sigs):
        if s == latest:
            consecutive += 1
        else:
            break

    broken = consecutive >= max_strikes
    return {
        "circuit_break": broken,
        "strikes": consecutive,
        "signature": latest,
        "action": "STOP_REVERT_AND_PIVOT" if broken else "RECORD_HYPOTHESIS_AND_RETRY",
    }


# The offline rules. Patterns run on lowercased text with diacritics stripped, so
# Vietnamese typed with or without them matches the same entry. The aim is to know
# when the rules do not know, not to cover every phrasing.

# Not preposition, so "create a button for the app" does not read as a new app.
_WORD = r"(?:(?!(?:for|to|in|on|of|with|from|that)\b)[\w-]+ )"
_NOT_PART_OF_AN_APP = r"(?!\s+(?:icon|logo|name|settings?|screen|page|button|tray|version))"

PROJECT_PATTERNS = (
    r"\bfrom scratch\b",
    r"\bgreenfield\b",
    r"\bre-?architect\w*",
    r"\bre-?writ(?:e|ing)\b[^.,;]{0,30}?\b(?:app|application|system|service|backend|frontend"
    r"|platform|codebase|engine|server|client|website)\b",
    r"\bnew (?:micro-?)?(?:app|application|service|subsystem|system|platform)\b" + _NOT_PART_OF_AN_APP,
    r"\b(?:build|create|design|develop)(?: me)? (?:a|an|our) " + _WORD
    + r"{0,3}?(?:app|application|system|platform|workspace|marketplace)\b" + _NOT_PART_OF_AN_APP,
    r"\b(?:design|build|introduce|move|split|convert|migrat\w+|redesign|rework)\b[^.]{0,80}"
    r"\b(?:architecture|microservices|multi-tenan(?:t|cy)|event-driven)\b",
    r"\bnew (?:architecture|data model|database schema)\b",
    r"\bmigrat\w*\b[^.]{0,40}\b(?:monolith\w*|database|backend|platform|app)\b",
    r"\b(?:multiple|several) epics\b",
    r"\b(?:xay dung|viet|lam|thiet ke|phat trien)\b[^.]{0,80}\btu dau\b",
    r"\bviet lai\b[^.]{0,30}\b(?:he thong|ung dung|app|backend|frontend|toan bo|website)\b",
    r"\b(?:xay dung|xay|tao|thiet ke|phat trien|lam)(?: mot)? (?:he thong|ung dung|nen tang|dich vu moi|app moi)\b",
    r"\b(?:thiet ke|xay dung)(?: lai)? kien truc\b|\btai kien truc\b|\bkien truc (?:moi|lai)\b",
    r"\b(?:di chuyen|chuyen doi)\b[^.]{0,40}\b(?:he thong|co so du lieu|database|kien truc|microservices)\b",
)

# Matched first and cut out of the text, so "add a missing null check" does not
# also count as the feature verb "add".
QUICK_PATTERNS = (
    r"\badd(?:ing)? (?:a |an |the )?(?:missing )?(?:null checks?|code comments?|comments? (?:to|explaining)|type annotations?)\b",
    r"\b(?:typos?|misspell\w*|spelling|null checks?|copyright|code comments?|dead code)\b",
    r"\b(?:hover|button) colou?r\b",
    r"\bunused (?:imports?|variables?)\b",
    r"\bhandle (?:a )?(?:null|undefined)\b",
    r"\bno behaviou?r(?:al)? change\b",
    r"\blint (?:errors?|warnings?)\b",
    r"\b(?:fix(?:es|ed|ing)?|bugs?|bugfix|hotfix|bump(?:ing)?|rename|refactor(?:ing)?|crash(?:es|ing)?)\b",
    r"\b(?:upgrade|update)\b[^.]{0,40}\b(?:dependenc\w+|packages?|library|to v?\d+\.\d+)",
    r"\bsua\b[^.]{0,20}\bloi\b|\bkhac phuc loi\b|\bchinh ta\b",
    r"\bdoi (?:ten|mau)\b",
    r"\b(?:nang cap|cap nhat) (?:thu vien|phien ban|dependency|package)\b",
)

# Imperative position: start of the request or of a clause. Elsewhere these words
# are usually nouns ("fix the build", "the support page").
_CLAUSE = r"(?:^|[.;,]\s*|\band |\bplease )"
_VI_THING = (r"(?:man hinh|nut|tinh nang|chuc nang|trang|api|endpoint|cot|truong|bo loc"
             r"|form|bao cao|dang nhap|thong bao|che do)\b")

# A bare verb is the request's action only at the start of a clause or after a lead-in
# ("can you", "need to"). Elsewhere it is often a noun: "the enable toggle".
_ACTION = r"(?:^|[.;:,\n]\s*(?:[-*] )?|\b(?:and|also|then|please|you|to|should|must) )"

FEATURE_PATTERNS = (
    _ACTION + r"(?:add(?:s|ing)?|implement(?:s|ing)?|introduce|integrate|allow(?:s|ing)?|enable|reject"
    r"|validate|let users)\b",
    _CLAUSE + r"(?:show|display|send|support|export|import|create|build|develop)\b",
    r"\b(?:build|create) (?:a|an|new)\b",
    r"\bthem (?:(?:mot|cac) )?" + _VI_THING,
    r"\b(?:tao|lam|xay dung|phat trien|bo sung)(?: them)?(?: mot)? " + _VI_THING,
    r"\b(?:cho phep|tich hop)\b",
    _CLAUSE + r"hien thi\b",
)

# Stripped of its accents "them" is an English word, so the bare verb only counts accented.
ACCENTED_FEATURE_PATTERN = "\\bth\u00eam\\b"

# A feature verb next to one of these may really be a PROJECT (data model or architecture).
DOUBT_PATTERNS = (
    r"\b(?:migrat\w+|schema|data model|architecture|microservices|multi-tenan(?:t|cy)|re-?write|kien truc|viet lai)\b",
    r"\b(?:add|drop|remove)\b[^.]{0,30}\bcolumns?\b[^.]{0,30}\btable\b",
    r"\bthem cot\b",
)

# Words that say a "fix" or "refactor" is not a small one.
SCOPE_PATTERNS = (
    r"\b(?:whole|entire|everything|toan bo)\b",
    r"\ball (?:(?:of )?(?:the|our) )?(?:services|apps|modules)\b",
)

# A second clause with its own verb or want makes a request compound: the tier the
# first clause suggests no longer covers it. A bare conjunction ("and its callers")
# does not. Each language has its own verbs, so English "them" is not "th\u00eam".
_LEAD_IN = r"(?:(?:also|then|please|we|i|you|it|they|should|must|to|can|will) )*"
COMPOUND_PATTERNS = (
    r"(?:\band\b|\balso\b|;|\bso(?: that)? it\b|\bthen\b|\bplus\b) *" + _LEAD_IN
    + r"(?:add|implement|build|create|replace|remove|drop|turn|move|split|convert|support|make"
    r"|change|rewrite|redesign|migrate|introduce|integrate|allow|enable|send|show|display|export"
    r"|import|store|sell|handle|switch|want|need|would like)(?:s|es)?\b",
    r"(?:\bva\b|\bdong thoi\b|\broi\b|;) *(?:(?:cung|toi|chung toi) )*"
    r"(?:them|xoa|sua|thay|chuyen|tach|gop|lam|tao|xay|viet|doi|cho phep|tich hop|bo sung|muon|can"
    r"|nang cap|cap nhat|hien thi|gui|ho tro|thiet ke|bien)\b",
)

# A "rename" or "refactor" whose result is a different shape is not a small one.
RESTRUCTURE_PATTERN = (
    r"\binto (?:a|an|its own|their own|separate|multiple|several|independent|distinct|different|smaller)\b"
    r"|\btach\b[^.]{0,40}\bthanh\b"
)

# "Build a <thing>" is a confident feature only when the thing is a small unit.
# The head noun decides: "page builder" is a builder, not a page.
_BUILD_OBJECT = (
    r"\b(?:build|create|develop|make)(?: me| us)? (?:a|an|our|new) (?:new )?(.+?)"
    r"(?= (?:for|to|in|on|of|with|from|that|which|so|and|showing|using|when|where|by|as)\b|[.,;:]|$)"
)
SMALL_UNITS = frozenset((
    "button endpoint screen page field test column table form dialog modal toggle filter "
    "component function method helper script command flag option setting report notification "
    "email webhook job hook route api dropdown checkbox tooltip banner menu tab card chart "
    "widget icon link view query list"
).split())

# A question asks for an answer or a diagnosis first, whatever verbs it contains.
QUESTION_PATTERN = r"^(?:why|how come|how do|how does|what|does|is it|is there|tai sao|vi sao)\b"

# A symptom report, or a part that brings its own infrastructure.
FEATURE_DOUBT_PATTERNS = (
    r"\b(?:does nothing|do nothing|nothing happens|does(?:n't| not) work|(?:not|stopped) working|is broken)\b",
    r"\bits own (?:database|service|deployment)\b",
)

BACKEND_PATTERN = r"\b(?:apis?|endpoints?|s3|webhooks?|jobs?|database|postgres(?:ql)?|totp|auth|authentication|csv)\b"
FRONTEND_PATTERN = r"\b(?:dialogs?|ui|tables?|screens?|buttons?|forms?|qr codes?|notifications?|profile)\b"


def _strip_diacritics(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.replace("\u0111", "d"))
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _matches(patterns, text: str) -> bool:
    return any(re.search(p, text) for p in patterns)


def _builds_something_unsized(text: str) -> bool:
    return any(phrase.split()[-1].rstrip("s") not in SMALL_UNITS
               for phrase in re.findall(_BUILD_OBJECT, text))


def _weigh_evidence(prompt: str):
    """Return (tier, confidence, reason) from the signals actually found."""
    accented = unicodedata.normalize("NFC", prompt.strip().lower())
    text = _strip_diacritics(accented)

    rest = text
    for pattern in QUICK_PATTERNS:
        rest = re.sub(pattern, " | ", rest)
    quick = rest != text
    project = _matches(PROJECT_PATTERNS, text)
    feature = _matches(FEATURE_PATTERNS, rest) or bool(re.search(ACCENTED_FEATURE_PATTERN, accented))

    doubt = _matches(DOUBT_PATTERNS, text)
    # Signs of more work than the first clause says. PROJECT is already the largest.
    larger = _matches(SCOPE_PATTERNS, text) or _matches(COMPOUND_PATTERNS, text)

    undecided = "Offline rules could not decide: "
    if re.search(QUESTION_PATTERN, text):
        return "QUICK", 0.50, undecided + "a question, not yet a request for a change."
    if quick and (project or feature):
        other = "project" if project else "feature"
        return "QUICK", 0.50, undecided + f"both quick-fix and {other} signals; smaller tier picked."
    if quick and (doubt or larger or re.search(RESTRUCTURE_PATTERN, text)):
        return "QUICK", 0.50, undecided + "quick-fix words, but the scope or architecture named is larger."
    if project:
        return "PROJECT", 0.90, "Requires system architecture, a new data model, or multi-epic planning."
    if quick:
        return "QUICK", 0.90, "Localized fix, rename, or minor adjustment with no new contract."
    if feature and doubt:
        return "FEATURE", 0.55, undecided + "may need a data model or architecture change."
    if feature and _matches(FEATURE_DOUBT_PATTERNS, text):
        return "FEATURE", 0.55, undecided + "a symptom report, or a part with its own infrastructure."
    if feature and (larger or _builds_something_unsized(text)):
        return "FEATURE", 0.55, undecided + "more than one change, or something whole with no scope given."
    if feature:
        return "FEATURE", 0.85, "Adds or modifies user-observable behaviour within existing architecture."
    return "QUICK", 0.40, undecided + "no signal matched; smallest tier picked."


def classify_offline(prompt: str) -> RouteDecision:
    """Zero-token deterministic System One classifier when no API key is present."""
    tier, confidence, reason = _weigh_evidence(prompt)

    parallel_safe = False
    if tier == "PROJECT":
        agents = ["analyst", "pm", "architect", "planner", "implementer", "reviewer", "qa-verifier"]
    elif tier == "QUICK":
        agents = ["implementer", "reviewer"]
    else:
        text = prompt.lower()
        parallel_safe = bool(re.search(BACKEND_PATTERN, text) and re.search(FRONTEND_PATTERN, text))
        builders = ["backend-implementer", "frontend-implementer"] if parallel_safe else ["implementer"]
        agents = ["planner", *builders, "reviewer", "qa-verifier"]

    return RouteDecision(tier, confidence, reason, parallel_safe, agents)


def format_line(decision: RouteDecision) -> str:
    """The announce line workflow-router expects, which the tier guard recognises."""
    agents = ",".join(decision.suggested_agents) or "-"
    parallel = "parallel" if decision.parallel_safe else "serial"
    return (
        f"`{decision.tier}` — {decision.reason} "
        f"(confidence {decision.confidence:.2f}, {parallel}, agents: {agents})"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="System One Router using Gemini Flash or Offline Rules")
    parser.add_argument("request", nargs="?", help="Task request string to classify")
    parser.add_argument("--model", default="gemini-2.5-flash", help="Gemini model to use")
    parser.add_argument("--api-key", help="Gemini/Google API key (or set GEMINI_API_KEY)")
    parser.add_argument("--offline", action="store_true", help="Use zero-token deterministic System One rules")
    parser.add_argument("--format", choices=["json", "line"], default="json")
    args = parser.parse_args()

    # The announce line carries an em dash; a Windows console on cp1252 would
    # otherwise raise UnicodeEncodeError after a successful route.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    request_text = args.request
    if not request_text:
        if not sys.stdin.isatty():
            request_text = sys.stdin.read().strip()
        else:
            parser.print_help()
            sys.exit(1)

    if args.offline:
        decision = classify_offline(request_text)
        if args.format == "json":
            print(json.dumps(asdict(decision), indent=2))
        else:
            print(format_line(decision))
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

    if args.format == "json":
        print(json.dumps(asdict(decision), indent=2))
    else:
        print(format_line(decision))


if __name__ == "__main__":
    main()

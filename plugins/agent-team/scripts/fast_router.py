#!/usr/bin/env python3
"""
System One Fast Router for Agent Team Workflow using Gemini Flash.

Names the kind of an incoming request from a closed set of outcomes: a tier
(QUICK, FEATURE, PROJECT), a non-build kind (QUESTION, DIAGNOSIS, OPERATION) or
UNCLASSIFIED. Offline it walks an ordered rule table (`--explain` shows the walk,
`--validate` checks the table); with a key it asks Gemini under a schema.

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

# Where a request for a change can start: the whole request, a new sentence, or after
# "please" / "can you". A question or an investigation that also asks for one is not
# read-only, so "why does it crash? fix it" is left to the build rules.
_ASKED = (r"(?:^|[.;?!\n]\s*|\b(?:please|pls|hay|giup|gium|(?:can|could|would|will) you) )"
          r"(?:(?:please|also|then|just|and|luon) )*")
# After a comma or a conjunction only "fix it" counts: "how to add and remove X" asks nothing.
_THEN_FIX = r"(?:,\s*|\b(?:and|then|roi|va) )(?:(?:then|also|please) )*(?:fix|sua|khac phuc)\b"
_CHANGE_VERB = (r"(?:fix|add|implement|build|create|change|update|rename|remove|replace|refactor|make"
                r"|write|patch|introduce|integrate|bump|upgrade|migrate|rewrite|sua|doi|khac phuc"
                r"|viet lai|tao)\b")
CHANGE_REQUEST_PATTERN = _ASKED + _CHANGE_VERB + "|" + _THEN_FIX
# Accented text only, like ACCENTED_FEATURE_PATTERN: unaccented "them" is English.
ACCENTED_CHANGE_PATTERN = "(?:^|[.;?!\\n]\\s*|\\b(?:h\u00e3y|gi\u00fap|r\u1ed3i|v\u00e0) )th\u00eam\\b"

_SENTENCE = r"(?:^|[.;:,?!\n]\s*)"
# "sao luu" (back up) and "sao chep" (copy) open with the Vietnamese word for "why".
_SAO = r"sao(?! (?:luu|chep)\b)"
_QUESTION_LEAD = r"^(?:(?:hi|hey|hello|so|ok|okay|and|also)[,!]? +)*"
QUESTION_PATTERNS = (
    _QUESTION_LEAD + r"(?:why|how|what|which|where|who|does|is (?:it|there|this|that)|are there"
    r"|do (?:we|you|i)|should (?:we|i)|when (?:is|does|do|did|will)|lam (?:sao|the nao)|co nen"
    r"|the nao|cach nao|tai sao|vi sao|" + _SAO + r")\b",
    r"\bco cach nao\b|\bis there (?:a|any) way\b",
)
# Asking for a cause, not merely asking something.
WHY_PATTERNS = (
    r"(?:" + _SENTENCE + r"|\b(?:tell me|explain|understand|know|check|see|and|so) )"
    r"(?:why|how come|what(?:'s| is)? (?:causes?|causing|wrong|broke|breaks))\b",
    r"\b(?:tai sao|vi sao)\b|^" + _SAO + r"\b",
)
FAILURE_PATTERN = (
    r"\b(?:fail\w*|errors?|broken|breaks?|broke|crash\w*|bugs?|wrong|hang(?:s|ing)?|stuck"
    r"|times? ?out|timed out|slow|flaky|exceptions?|does(?:n't| not) work|(?:not|stopped) working"
    r"|do(?:es)? nothing|nothing happens|loi|hong|sap|treo|cham|khong chay|khong hoat dong|that bai)\b"
)
INVESTIGATE_PATTERNS = (
    r"(?:" + _SENTENCE + r"|\b(?:please|pls|you|and|also|then|hay|giup|gium) )"
    r"(?:investigate|diagnose|look into|dieu tra)\b",
    r"\b(?:find|figure) out why\b|\bfind the root cause\b",
    r"\btim(?: ra| hieu)? nguyen nhan\b|\btim hieu (?:tai|vi) sao\b",
)

# An operation is a git, deploy, data or server verb that opens the request AND takes a
# git, deploy or data object: "merge uat into main", not "merge the two dropdowns".
_OPERATION_LEAD = (r"^(?:(?:please|pls|now|ok|okay|then|just|hay|lam on|(?:can|could|would|will) you"
                   r"|(?:giup|gium)(?: (?:toi|minh|em|anh))?)[,:]? +)*")
# A following code noun turns the object into something to edit: "the database helper".
_NOT_CODE = (r"(?!\s+(?:page|screen|button|list|view|form|component|dropdown|menu|template|selector"
             r"|picker|dialog|helper|function|method|class|module|code|client|wrapper|column|field"
             r"|script|job|pipeline|config\w*|file|step|workflow|logs?|notes?|seeds?)\b)")
_ENVIRONMENT = r"(?:prod|production|staging|uat|dev|live)"
# A branch name counts only where the phrase ends on it, so "merge the main and
# sidebar menus" is not a merge of main.
_BRANCH = (r"(?:(?:the|our|my) )?(?:branch )?(?:main|master|develop|dev|uat|staging|prod|production"
           r"|release|origin(?:/[\w./-]+)?|(?:feat|fix|hotfix|release|chore)/[\w./-]+)"
           r"(?=$|\s*[.,;!?]| (?:branch|into|onto|to|from|with|vao|now|first|please|roi"
           r"|and (?:push|deploy|release|tag|delete))\b)")
_GIT_THING = (r"(?:(?:the|this|that|these|my|our|all) )?(?:[\w/.#-]+ )??"
              r"(?:branch(?:es)?|commits?|pr|mr|pull request|merge request)\b" + _NOT_CODE)
_CHANGES = r"(?:it|this|that|these|them|everything|(?:(?:the|my|our) )?(?:latest|changes|code|work|fix|tag))"
# Vietnamese puts the modifier after the noun: "nhanh hien tai" is "the current branch".
# The modifiers are a closed list, so "nhanh else len dau ham" stays a code move.
_VI_BRANCH = (r"(?:nhanh|branch)(?: (?:hien tai|nay|do|moi|dang lam|cua (?:toi|minh|em|anh)"
              r"|main|master|develop|dev|uat|staging|[\w.-]+/[\w./-]+))?")
_RUNNING_THING = r"(?:app|service|backend|frontend|site|website|api|server|build|main|uat|staging|prod|production)"

OPERATION_PATTERNS = tuple(_OPERATION_LEAD + pattern for pattern in (
    r"(?:merge|rebase|cherry-?pick|gop|tron)(?: (?:" + _GIT_THING + r"|#\d+|nhanh\b|" + _BRANCH + r")"
    r"|[^.,;]{0,60}? (?:into|onto|vao) " + _BRANCH + r")",
    r"(?:push|pull) (?:" + _GIT_THING + r"|(?:(?:" + _CHANGES + r"|" + _VI_BRANCH
    + r") )?(?:(?:to|from|len) )?" + _BRANCH
    + r"|" + _CHANGES + r" (?:to|from) (?:the )?(?:remote|github|gitlab)\b)",
    r"day (?:(?:code|commit|" + _VI_BRANCH + r") )*len " + _BRANCH,
    r"commit(?: and push\b| (?:(?:the|my|these|all|this) )?(?:changes?|files?|work|code)\b|$)",
    r"(?:open|create|raise|make|tao|mo) (?:(?:a|an|the|mot) )?(?:draft )?"
    r"(?:pr|mr|pull request|merge request)\b" + _NOT_CODE,
    r"(?:deploy|redeploy|release|publish|ship|trien khai|phat hanh)(?: [\w./#-]+){0,4}?"
    r" (?:to|on|len) (?:the )?(?:" + _ENVIRONMENT + r"|server)\b",
    r"(?:deploy|redeploy) (?:(?:it|this)\b|(?:(?:the|our) )?(?:(?:latest|new) )?"
    + _RUNNING_THING + r"\b" + _NOT_CODE + r")",
    r"(?:release|publish|tag) (?:(?:the )?(?:version )?v?\d+\.\d+|the (?:release|package)\b" + _NOT_CODE + r")",
    r"(?:roll ?back|revert) (?:" + _GIT_THING + r"|(?:(?:the|this|that|our) )?(?:(?:last|latest|previous) )?"
    r"(?:deploy(?:ment)?|release|merge|migration|prod|production|staging)\b" + _NOT_CODE + r")",
    r"(?:restart|reboot|khoi dong lai) (?:(?:the|our|a) )?(?:[\w-]+ )??"
    r"(?:server|service|container|database|db|pod|cluster|worker|instance)s?\b" + _NOT_CODE,
    r"(?:drop|truncate|wipe|delete|xoa)(?: (?:the|all|our|old|merged|stale))* (?:[\w-]+ )??"
    r"(?:branch(?:es)?|tags?|database|db|nhanh)\b" + _NOT_CODE,
    r"(?:back ?up|restore|sao luu|khoi phuc)\b[^.,;]{0,30}?"
    r"\b(?:database|db|data|du lieu|snapshot|backup)\b" + _NOT_CODE,
    r"(?:run|apply|chay) (?:(?:the|all|pending) )*(?:(?:database|db) )?migrations?\b" + _NOT_CODE,
))
# What, after the operation itself, asks for a file edit as well.
ALSO_CHANGES_PATTERN = (r"(?:[.;,?!\n]\s*|\b(?:and|also|then|please|roi|va) )"
                        r"(?:(?:then|also|please) )*" + _CHANGE_VERB)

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


def _is_operation(text: str) -> bool:
    for pattern in OPERATION_PATTERNS:
        found = re.search(pattern, text)
        if found:
            # The "x" keeps a noun right after the object from reading as a new sentence.
            return not re.search(ALSO_CHANGES_PATTERN, "x" + text[found.end():])
    return False


def read_signals(prompt: str) -> Signals:
    accented = unicodedata.normalize("NFC", prompt.strip().lower()).replace("\u2019", "'")
    text = _strip_diacritics(accented)

    rest = text
    for pattern in QUICK_PATTERNS:
        rest = re.sub(pattern, " | ", rest)
    asks_change = bool(re.search(CHANGE_REQUEST_PATTERN, text)
                       or re.search(ACCENTED_CHANGE_PATTERN, accented))

    return Signals(
        why_fails=(not asks_change and _matches(WHY_PATTERNS, text)
                   and bool(re.search(FAILURE_PATTERN, text))),
        question=not asks_change and _matches(QUESTION_PATTERNS, text),
        operation=_is_operation(text),
        investigate=not asks_change and _matches(INVESTIGATE_PATTERNS, text),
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
    Rule("R05", lambda s: s.quick and (s.project or s.feature), "UNCLASSIFIED",
         "both quick-fix and larger build signals",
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

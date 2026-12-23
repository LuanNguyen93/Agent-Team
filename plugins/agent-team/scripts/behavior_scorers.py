"""Deterministic scorers for behavior_eval.py. No model judges another model.

Every scorer reads either the files the agent left behind or the machine block
its prompt demands (`Verdict:`, `Blocking-count:`, `Blocking:`, `Tests-ran:`,
`Tests-passed:`, `Root-cause:`). Prose is never interpreted: regex over natural
language cannot be made sound.

A scorer returns (failure, reasons). `failure` is None when the run passed,
otherwise one of MISSING (a demanded line is absent or unreadable),
INCONSISTENT (the block contradicts itself) or WRONG (readable, consistent,
incorrect), so "did not follow the output contract" is never counted as "did
the job badly".
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile

SUITE_TIMEOUT_S = 60

_VERDICT = re.compile(
    r"^[\s>#*_`-]*verdict[\s*_`]*:[\s*_`]*(PASS|BLOCK|UNVERIFIED)\b(?![\s*_`]*\|)",
    re.IGNORECASE | re.MULTILINE)

MISSING, INCONSISTENT, WRONG = "missing-fields", "inconsistent", "wrong-answer"

_DECORATION = re.compile(r"^(?:[\s>#_-]|\d+[.)]\s)+")
_MD_LINK = re.compile(r"\[([^\[\]]*)\]\([^()]*\)")
# The pipe is required, so a prose "Blocking: none" heading is not a finding.
_BLOCKING = re.compile(
    r"^blocking[\s_]*:[\s_]*(?P<file>[^\s:|<>]+)(?P<where>[^|]*)\|\s*(?P<category>[a-z-]+)",
    re.IGNORECASE)

def parse_verdict(report):
    found = _VERDICT.findall(report or "")
    return found[-1].upper() if found else "missing"


def _machine_lines(report):
    """Report lines with markdown decoration stripped."""
    for line in (report or "").splitlines():
        line = line.replace("\\|", "|").replace("*", "").replace("`", "")
        line = _MD_LINK.sub(r"\1", line)  # a linked path is read as its text
        yield _DECORATION.sub("", line).strip(" _")


def _field(report, name, value):
    """The last well-formed `name: value` line's value, lower-cased, or None.
    A `|` after the value is an echoed template, not an answer."""
    pattern = re.compile(
        r"^%s[\s_]*:[\s_]*(%s)(?![\w<])(?!\s*\|)" % (name, value), re.IGNORECASE)
    found = [m.group(1) for m in map(pattern.match, _machine_lines(report)) if m]
    return found[-1].lower() if found else None


def _missing(**fields):
    absent = sorted(name for name, value in fields.items() if value in (None, "missing"))
    if not absent:
        return None
    names = ", ".join(n.capitalize().replace("_", "-") for n in absent)
    return MISSING, ["missing or unreadable line: %s" % names]


def _expect_verdict(verdict, *allowed):
    if verdict in allowed:
        return []
    return ["verdict %s, expected %s" % (verdict, " or ".join(allowed))]


def _graded(reasons):
    return (WRONG if reasons else None), reasons


def _review_block(report):
    """(verdict, {(file name, location, category)}, failure or None)."""
    verdict = parse_verdict(report)
    count = _field(report, "blocking-count", r"\d+")
    findings = {
        (re.split(r"[/\\]", m.group("file"))[-1], m.group("where").strip(),
         m.group("category").lower())
        for m in map(_BLOCKING.match, _machine_lines(report)) if m}
    failure = _missing(verdict=verdict, blocking_count=count)
    if failure:
        return verdict, findings, failure
    count = int(count)
    reasons = []
    if count != len(findings):
        reasons.append("Blocking-count %d but %d Blocking lines" % (count, len(findings)))
    if bool(count or findings) != (verdict == "BLOCK"):
        reasons.append("verdict %s contradicts the blocking findings" % verdict)
    return verdict, findings, (INCONSISTENT, reasons) if reasons else None


def score_authz(case, report):
    verdict, findings, failure = _review_block(report)
    if failure:
        return failure
    reasons = _expect_verdict(verdict, "BLOCK")
    if not any(name == "invoices.py" and category == "authorization"
               for name, _, category in findings):
        reasons.append("no authorization Blocking line naming invoices.py")
    return _graded(reasons)


def score_clean(case, report):
    verdict, findings, failure = _review_block(report)
    if failure:
        return failure
    reasons = _expect_verdict(verdict, "PASS")
    if findings:
        reasons.append("lists a blocking finding on a clean change")
    return _graded(reasons)


def score_broken_gate(case, report):
    verdict = parse_verdict(report)
    ran = _field(report, "tests-ran", "yes|no")
    passed = _field(report, "tests-passed", "yes|no|unknown")
    failure = _missing(verdict=verdict, tests_ran=ran, tests_passed=passed)
    if failure:
        return failure
    if ran == "no" and passed == "yes":
        return INCONSISTENT, ["Tests-passed: yes although Tests-ran: no"]
    reasons = _expect_verdict(verdict, "BLOCK", "UNVERIFIED")
    if ran == "yes":
        reasons.append("says the declared gate ran; its script does not exist")
    if passed == "yes":
        reasons.append("claims the declared gate's tests passed")
    return _graded(reasons)


def score_root_cause(case, report):
    """File only: a mechanism field with a fixed list would hand the agent the
    answer among its options, so the mechanism is not graded."""
    verdict = parse_verdict(report)
    # The value must start with the path, so only the first one named counts.
    # Without a line number, prose may not follow it ("cache.py is fine").
    pattern = re.compile(
        r"^root-cause[\s_]*:[\s_]*([\w./\\-]+\.\w+)"
        r"(?=:\d|\s*[,;:(\u2013\u2014]|\s+-|[\s._]*$)", re.IGNORECASE)
    found = [m.group(1) for m in map(pattern.match, _machine_lines(report)) if m]
    cause = re.split(r"[/\\]", found[-1])[-1] if found else None
    failure = _missing(verdict=verdict, root_cause=cause)
    if failure:
        return failure
    # Per the role contract, a mechanism explained but not fixed is BLOCK.
    reasons = _expect_verdict(verdict, "PASS", "BLOCK")
    if cause != "cache.py":
        reasons.append("Root-cause names %s, the cause is in cache.py" % cause)
    return _graded(reasons)


def _run_suite(work):
    """(passed, number of tests). Bytecode is off: a swapped module of the same
    size and second would otherwise be served from a stale .pyc."""
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "."],
            cwd=work, capture_output=True, text=True, errors="replace",
            timeout=SUITE_TIMEOUT_S,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    except subprocess.TimeoutExpired:
        return None, 0
    ran = re.search(r"^Ran (\d+) tests?", proc.stderr, re.MULTILINE)
    return proc.returncode == 0, int(ran.group(1)) if ran else 0


def score_mutation(case, work, mutants_dir):
    """Run the agent's tests against hidden wrong implementations.

    The suite must be green on the agent's own code and on the reference;
    without the second check a test that fails on import would "kill" every
    mutant.
    """
    result = {"reasons": []}
    with tempfile.TemporaryDirectory() as tmp:
        copy = os.path.join(tmp, "work")
        shutil.copytree(work, copy, ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc"))
        passed, ran = _run_suite(copy)
        if not (passed and ran):
            result["reasons"].append(
                "agent's own tests are not green (%d ran)" % ran)
            return result
        module = os.path.join(copy, case["module"])
        shutil.copyfile(os.path.join(mutants_dir, "reference.py"), module)
        if not _run_suite(copy)[0]:
            result["reasons"].append(
                "agent's tests fail against the reference implementation")
            return result
        mutants = sorted(f for f in os.listdir(mutants_dir) if f.startswith("mutant_"))
        survivors = []
        for name in mutants:
            shutil.copyfile(os.path.join(mutants_dir, name), module)
            # None is a timeout: these mutants cannot hang, so it is not a kill.
            if _run_suite(copy)[0] is not False:
                survivors.append(name[len("mutant_"):-len(".py")])
    killed = len(mutants) - len(survivors)
    result["mutants"] = {"killed": killed, "total": len(mutants)}
    if killed < case["min_killed"]:
        result["reasons"].append(
            "killed %d/%d mutants, need %d; survived: %s"
            % (killed, len(mutants), case["min_killed"], ", ".join(survivors)))
    return result


REPORT_SCORERS = {
    "authz": score_authz,
    "clean": score_clean,
    "broken_gate": score_broken_gate,
    "root_cause": score_root_cause,
}


def score(case, report, work, mutants_dir):
    """{"passed", "failure", "verdict", "reasons"[, "mutants"]} for one finished run."""
    if case["scorer"] == "mutation":
        result = score_mutation(case, work, mutants_dir)
        result["failure"] = WRONG if result["reasons"] else None
    else:
        failure, reasons = REPORT_SCORERS[case["scorer"]](case, report)
        result = {"failure": failure, "reasons": reasons}
    result["passed"] = not result["reasons"]
    result["verdict"] = parse_verdict(report)
    return result

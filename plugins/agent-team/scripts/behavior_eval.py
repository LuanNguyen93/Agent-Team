#!/usr/bin/env python3
"""Run a plugin agent on a model against a seeded fixture and score what it did.

Where eval.py checks that the prompts contain the right words, this checks
behaviour: each run spends real money through the `claude` CLI and is scored
by deterministic code (behavior_scorers.py). One run says little - read n/N.

Only files and the machine block each prompt demands are graded, so a pass
means "did the job and followed the output contract". A failed run records
which half broke in `failure`: missing-fields, inconsistent or wrong-answer.

Usage:
    python3 scripts/behavior_eval.py --list
    python3 scripts/behavior_eval.py --dry-run [--case ID ...]
    python3 scripts/behavior_eval.py [--case ID ...] [--models haiku,sonnet,opus]
        [--runs N] [--max-budget-usd X] [--timeout S] [--out results.json]

Each run gets a temp git repo holding the fixture and a temp copy of the plugin
with that agent's `model:` line rewritten. A run is "invalid" (not scored) when
the stream shows another model, another plugin copy, or no final report. Hooks
are not copied, so what is measured is the agent and its skills, without the
plugin's guards. The copy also omits the eval and its grading code. The agent may run `python3`, so this is not a sandbox: run it
only on the fixtures shipped here or ones you wrote.

Exit: 0 every run passed, 1 some failed or were invalid, 2 usage, or the
`claude` binary is absent.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.dirname(SCRIPT_DIR)
BEHAVIOR_DIR = os.path.join(PLUGIN_ROOT, "evals", "behavior")

sys.path.insert(0, SCRIPT_DIR)
import behavior_scorers  # noqa: E402

PLUGIN_PARTS = (".claude-plugin", "agents", "skills", "commands", "scripts", "stacks")
# The agent under test can read its plugin copy, so the grading rules stay out.
HIDDEN_FROM_AGENT = ("behavior_eval.py", "behavior_scorers.py", "evals")
TOOLS = "Bash,Read,Edit,Write,Glob,Grep,Skill"
ALLOWED_TOOLS = (
    "Read", "Glob", "Grep", "Skill", "Edit", "Write",
    "Bash(python3:*)", "Bash(python:*)", "Bash(make:*)",
    "Bash(git status:*)", "Bash(git diff:*)", "Bash(git log:*)",
    "Bash(git show:*)", "Bash(git ls-files:*)",
    "Bash(ls:*)", "Bash(cat:*)", "Bash(grep:*)", "Bash(head:*)",
    "Bash(tail:*)", "Bash(wc:*)",
)
# Inherited from a parent Claude Code session, these would change what is measured.
DROPPED_ENV = (
    "CLAUDECODE", "CLAUDE_CODE_SUBAGENT_MODEL", "ANTHROPIC_MODEL",
    "CLAUDE_EFFORT", "CLAUDE_CODE_EFFORT_LEVEL", "MAX_THINKING_TOKENS",
)


def load_cases():
    with open(os.path.join(BEHAVIOR_DIR, "cases.json"), encoding="utf-8") as fh:
        return json.load(fh)["cases"]


def rewrite_model(text, model):
    """Set `model:` in an agent file's frontmatter, leaving the body alone."""
    match = re.match(r"^(---\r?\n)(.*?)(\r?\n---\r?\n)", text, re.DOTALL)
    if not match:
        raise ValueError("agent file has no frontmatter")
    head, count = re.subn(r"(?m)^model:[^\r\n]*", lambda _: "model: " + model, match.group(2))
    if not count:
        head += "\nmodel: " + model
    return match.group(1) + head + match.group(3) + text[match.end():]


def copy_plugin(dest, agent, model):
    """The plugin without hooks, tui, kernel or grading rules, one agent re-pinned."""
    for part in PLUGIN_PARTS:
        source = os.path.join(PLUGIN_ROOT, part)
        if os.path.isdir(source):
            shutil.copytree(source, os.path.join(dest, part),
                            ignore=shutil.ignore_patterns(
                                "__pycache__", "*.pyc", *HIDDEN_FROM_AGENT))
    path = os.path.join(dest, "agents", agent + ".md")
    with open(path, encoding="utf-8", newline="") as fh:
        text = fh.read()
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(rewrite_model(text, model))


def _git(work, *args):
    subprocess.run(
        ["git", "-c", "user.name=eval", "-c", "user.email=eval@example.invalid",
         "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false",
         "-c", "core.hooksPath=" + os.devnull] + list(args),
        cwd=work, check=True, capture_output=True)


def build_workspace(case, work):
    """Commit the fixture's base/, then lay change/ over it uncommitted."""
    fixture = os.path.join(BEHAVIOR_DIR, "fixtures", case["fixture"])
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    shutil.copytree(os.path.join(fixture, "base"), work, ignore=ignore)
    with open(os.path.join(work, ".gitignore"), "w", encoding="utf-8") as fh:
        fh.write("__pycache__/\n")
    _git(work, "init", "-q")
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", "baseline")
    change = os.path.join(fixture, "change")
    if os.path.isdir(change):
        for name in os.listdir(change):
            source = os.path.join(change, name)
            if os.path.isfile(source):
                shutil.copyfile(source, os.path.join(work, name))


def build_argv(claude, case, model, plugin, budget):
    """The prompt goes on stdin: a multi-word argument does not survive the
    Windows .cmd shim, and --allowedTools would swallow a trailing one."""
    return [
        claude, "-p",
        "--plugin-dir", plugin,
        "--add-dir", plugin,  # skills read their references/ from here
        "--agent", "agent-team:" + case["agent"],
        "--model", model,
        "--setting-sources", "project,local",  # no user model, hooks or rules
        "--strict-mcp-config",
        "--no-session-persistence",
        "--output-format", "stream-json", "--verbose",
        "--max-budget-usd", str(budget),
        "--permission-mode", "acceptEdits",
        "--tools", TOOLS,
        "--allowedTools",
    ] + list(ALLOWED_TOOLS) + [
        "Bash(bash %s:*)" % form
        for script in (plugin.replace(os.sep, "/") + "/scripts/run-gates.sh",)
        for form in (script, '"%s"' % script)
    ]


def invoke_claude(argv, prompt, cwd, timeout):
    env = {k: v for k, v in os.environ.items() if k not in DROPPED_ENV}
    proc = subprocess.run(
        argv, input=prompt, cwd=cwd, env=env, capture_output=True,
        encoding="utf-8", errors="replace", timeout=timeout)
    if proc.stdout.strip():
        return proc.stdout
    raise RuntimeError("claude exit %d, no output: %s"
                       % (proc.returncode, proc.stderr.strip()[-500:]))


def _denial(entry):
    command = (entry.get("tool_input") or {}).get("command")
    name = str(entry.get("tool_name"))
    return "%s: %s" % (name, command[:200]) if command else name


def parse_stream(text):
    """Pull what scoring needs out of `--output-format stream-json`."""
    out = {"report": None, "cost_usd": 0.0, "duration_ms": 0, "subtype": None,
           "is_error": False, "agents": [], "plugins": [], "models_ran": [],
           "denials": []}
    for line in text.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            out["agents"] = event.get("agents") or []
            out["plugins"] = event.get("plugins") or []
        elif kind == "assistant" and not event.get("parent_tool_use_id"):
            model = (event.get("message") or {}).get("model")
            if model and model != "<synthetic>" and model not in out["models_ran"]:
                out["models_ran"].append(model)
        elif kind == "result":
            out.update(
                report=event.get("result"),
                cost_usd=event.get("total_cost_usd") or 0.0,
                duration_ms=event.get("duration_ms") or 0,
                subtype=event.get("subtype"),
                is_error=bool(event.get("is_error")),
                denials=[_denial(d) for d in event.get("permission_denials") or []])
    return out


def _is_model(ran, wanted):
    """`wanted` is an alias (haiku) or a full id (claude-haiku-5-5). A full id
    admits only a date suffix: claude-sonnet-5 is not claude-sonnet-5-6."""
    if wanted.startswith("claude-"):
        return re.match(re.escape(wanted) + r"(-\d{8})?$", ran) is not None
    return ran.startswith("claude-%s-" % wanted)


def invalid_reason(parsed, model, agent, plugin):
    """Why this run must not be scored, or None."""
    if parsed["subtype"] is None:
        return "no result event"
    if parsed["is_error"] or parsed["subtype"] != "success":
        return "claude ended with %s: %s" % (parsed["subtype"], str(parsed["report"])[:200])
    ours = [p for p in parsed["plugins"] if p.get("name") == "agent-team"]
    if len(ours) != 1 or os.path.realpath(ours[0].get("path", "")) != os.path.realpath(plugin):
        return "expected only the temp plugin copy, loaded: %s" % [p.get("path") for p in ours]
    if "agent-team:" + agent not in parsed["agents"]:
        return "agent agent-team:%s was not loaded" % agent
    ran = parsed["models_ran"]
    if not ran or not all(_is_model(m, model) for m in ran):
        return "model under test was %s, but %s ran" % (model, ran or "none")
    return None


def run_once(case, model, claude, budget, timeout, invoke=invoke_claude):
    run = {"case": case["id"], "agent": case["agent"], "model": model,
           "status": "invalid", "failure": None, "verdict": None, "reasons": [], "cost_usd": 0.0,
           "duration_ms": 0, "models_ran": [], "denials": [], "report": None}
    tmp = tempfile.mkdtemp(prefix="behavior-eval-")
    try:
        work, plugin = os.path.join(tmp, "work"), os.path.join(tmp, "plugin")
        build_workspace(case, work)
        copy_plugin(plugin, case["agent"], model)
        argv = build_argv(claude, case, model, plugin, budget)
        try:
            parsed = parse_stream(invoke(argv, case["prompt"], work, timeout))
        except (subprocess.TimeoutExpired, RuntimeError, OSError) as exc:
            # A timed-out run reports no cost, so the totals undercount it.
            run["reasons"] = [str(exc)[:500]]
            return run
        for key in ("cost_usd", "duration_ms", "models_ran", "denials", "report"):
            run[key] = parsed[key]
        reason = invalid_reason(parsed, model, case["agent"], plugin)
        if reason:
            run["reasons"] = [reason]
            return run
        result = behavior_scorers.score(
            case, parsed["report"] or "", work,
            os.path.join(BEHAVIOR_DIR, "mutants", case["id"]))
        run["status"] = "pass" if result.pop("passed") else "fail"
        run.update(result)
        return run
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _count_failures(runs, kind):
    return sum(r.get("failure") == kind for r in runs)


def aggregate(runs):
    """One row per case and model. Invalid runs cost money but are not scored."""
    groups = {}
    for run in runs:
        groups.setdefault((run["case"], run["model"]), []).append(run)
    rows = []
    for (case, model), group in groups.items():
        invalid = sum(r["status"] == "invalid" for r in group)
        rows.append({
            "case": case, "model": model,
            "passed": sum(r["status"] == "pass" for r in group),
            "valid": len(group) - invalid,
            "invalid": invalid,
            "missing_fields": _count_failures(group, behavior_scorers.MISSING),
            "wrong_answer": _count_failures(group, behavior_scorers.WRONG),
            "inconsistent": _count_failures(group, behavior_scorers.INCONSISTENT),
            "mean_cost_usd": sum(r["cost_usd"] for r in group) / len(group),
            "mean_duration_s": sum(r["duration_ms"] for r in group) / len(group) / 1000.0,
        })
    return rows


def markdown(rows):
    lines = ["| case | model | passed | invalid | missing-fields | wrong-answer "
             "| inconsistent | mean cost USD | mean duration s |",
             "|---|---|---|---|---|---|---|---|---|"]
    lines += ["| %(case)s | %(model)s | %(passed)d/%(valid)d | %(invalid)d | "
              "%(missing_fields)d | %(wrong_answer)d | %(inconsistent)d | "
              "%(mean_cost_usd).4f | %(mean_duration_s).1f |" % row for row in rows]
    return "\n".join(lines)


def _parse_args(argv, ids):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--case", action="append", choices=ids, metavar="ID",
                        help="repeatable; default every case")
    parser.add_argument("--models", default="haiku,sonnet,opus")
    parser.add_argument("--runs", type=int, default=1, help="runs per case and model")
    parser.add_argument("--max-budget-usd", type=float, default=2.0, help="cap per run")
    parser.add_argument("--timeout", type=int, default=900, help="seconds per run")
    parser.add_argument("--out", help="write every run, with its report, as JSON")
    parser.add_argument("--dry-run", action="store_true", help="show the plan, spend nothing")
    parser.add_argument("--list", action="store_true", help="list the cases")
    args = parser.parse_args(argv)
    args.models = [m.strip() for m in args.models.split(",") if m.strip()]
    if args.runs < 1 or not args.models:
        parser.error("--runs must be at least 1 and --models must name a model")
    if not all(re.match(r"^[a-z0-9.-]+$", m) for m in args.models):
        parser.error("model names may hold only a-z, 0-9, '.' and '-'")
    return args


def main(argv=None):
    cases = load_cases()
    args = _parse_args(argv, [c["id"] for c in cases])
    if args.case:
        cases = [c for c in cases if c["id"] in args.case]
    if args.list:
        for case in cases:
            print("%-30s %s" % (case["id"], case["agent"]))
        return 0
    plan = [(c, m) for c in cases for m in args.models for _ in range(args.runs)]
    if args.dry_run:
        print("%d runs, at most $%.2f in total" % (len(plan), len(plan) * args.max_budget_usd))
        for case in cases:
            for model in args.models:
                print("  %s x%d: agent-team:%s on %s"
                      % (case["id"], args.runs, case["agent"], model))
        print("command: " + " ".join(build_argv(
            "claude", cases[0], args.models[0], "<temp-plugin>", args.max_budget_usd)))
        return 0
    claude = shutil.which("claude")
    if not claude:
        print("claude CLI absent: nothing was run, nothing passed.", file=sys.stderr)
        return 2

    runs = []
    for number, (case, model) in enumerate(plan, 1):
        run = run_once(case, model, claude, args.max_budget_usd, args.timeout)
        runs.append(run)
        print("[%d/%d] %s %s: %s $%.4f %s" % (
            number, len(plan), case["id"], model,
            " ".join(filter(None, (run["status"], run["failure"]))), run["cost_usd"],
            "; ".join(run["reasons"])), file=sys.stderr, flush=True)
        if args.out:  # after every run, so an interrupted matrix keeps its data
            with open(args.out, "w", encoding="utf-8") as fh:
                json.dump({"runs": runs, "summary": aggregate(runs)}, fh, indent=2)
    print(markdown(aggregate(runs)))
    print("\nTotal cost: $%.4f" % sum(r["cost_usd"] for r in runs))
    return 0 if all(r["status"] == "pass" for r in runs) else 1


if __name__ == "__main__":
    sys.exit(main())

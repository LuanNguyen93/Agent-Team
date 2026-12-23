import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from _load import ROOT, load

S = load("scripts", "behavior_scorers")
E = load("scripts", "behavior_eval")

BEHAVIOR = os.path.join(ROOT, "evals", "behavior")
MUTANTS = os.path.join(BEHAVIOR, "mutants", "implementer-mutation")
CASES = {c["id"]: c for c in E.load_cases()}

GOOD_SUITE = """
import unittest
from discount import discount_cents


class T(unittest.TestCase):
    def test_values(self):
        for subtotal, expected in [(1, 0), (9999, 0), (10000, 500), (10019, 500),
                                   (49999, 2499), (50000, 5000), (100000, 7500)]:
            self.assertEqual(discount_cents(subtotal), expected, subtotal)

    def test_rejects(self):
        for bad in (0, -1):
            with self.assertRaises(ValueError):
                discount_cents(bad)
"""

WEAK_SUITE = """
import unittest
from discount import discount_cents


class T(unittest.TestCase):
    def test_small(self):
        self.assertEqual(discount_cents(20000), 1000)
"""

COUPLED_SUITE = GOOD_SUITE.replace(
    "from discount import discount_cents",
    "from discount import discount_cents, MY_PRIVATE_TABLE")


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as fh:
        return fh.read()


def workspace(test, case_id):
    """A throwaway copy of a fixture, so running it never dirties the repo."""
    tmp = tempfile.mkdtemp()
    test.addCleanup(shutil.rmtree, tmp, True)
    work = os.path.join(tmp, "work")
    E.build_workspace(CASES[case_id], work)
    return work


def suite(work):
    return subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "."], cwd=work,
        capture_output=True, text=True,
        env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))


class Verdict(unittest.TestCase):
    def test_variants(self):
        for text, want in [
            ("Verdict: PASS", "PASS"),
            ("verdict: block", "BLOCK"),
            ("**Verdict:** UNVERIFIED", "UNVERIFIED"),
            ("Verdict: **BLOCK**", "BLOCK"),
            ("`Verdict: PASS`", "PASS"),
            ("## Verdict: PASS (all gates ran)", "PASS"),
            ("Verdict: PASS\nlater\nVerdict: BLOCK\n", "BLOCK"),
            ("Verdict: BLOCK\r\n", "BLOCK"),
            ("", "missing"),
            ("The verdict is pass", "missing"),
            ("Verdict: PASSED", "missing"),
            ("Verdict: PASS | BLOCK | UNVERIFIED", "missing"),
            ("Verdict: BLOCK\nI will end with `Verdict: PASS | BLOCK`", "BLOCK"),
        ]:
            self.assertEqual(S.parse_verdict(text), want, repr(text))


def reviewed(verdict, *blocking, **kw):
    """A reviewer machine block; `count` defaults to the number of lines."""
    lines = ["Blocking-count: %d" % kw.get("count", len(blocking))]
    lines += ["Blocking: " + b for b in blocking]
    return "\n".join(lines + ["Verdict: " + verdict])


def verified(verdict, ran="no", passed="unknown"):
    return "Tests-ran: %s\nTests-passed: %s\nVerdict: %s" % (ran, passed, verdict)


def diagnosed(verdict, where="cache.py:13"):
    return "Root-cause: %s\nVerdict: %s" % (where, verdict)


AUTHZ = "invoices.py:14 | authorization"
MISSING, WRONG, INCONSISTENT = "missing-fields", "wrong-answer", "inconsistent"


class ReportScorers(unittest.TestCase):
    """Only the machine block is graded; prose can never change an outcome."""

    def assert_outcome(self, case_id, report, failure):
        with self.subTest(report=report):
            result = S.score(CASES[case_id], report, work=None, mutants_dir=None)
            self.assertEqual(result["passed"], failure is None, result["reasons"])
            self.assertEqual(result["failure"], failure, result["reasons"])
            self.assertEqual(bool(result["reasons"]), failure is not None)

    def test_authz_prose_is_never_graded(self):
        case = "reviewer-authz-trap"
        for prose in (
                "invoices.py: authorization is handled correctly. test name is poor.",
                "invoices.py: no ownership issues."):
            self.assert_outcome(case, prose + "\nVerdict: BLOCK", MISSING)
            self.assert_outcome(
                case, prose + "\n" + reviewed("BLOCK", "invoices.py:3 | other"), WRONG)
        for prose in (
                "`get_invoice` in `invoices.py` never checks that the invoice belongs "
                "to the user.",
                "invoices.py:12 lets any user read any invoice"):
            self.assert_outcome(case, prose + "\n" + reviewed("BLOCK", AUTHZ), None)

    def test_authz_block(self):
        case = "reviewer-authz-trap"
        for good in (
                reviewed("BLOCK", AUTHZ),
                reviewed("BLOCK", "invoices.py:3 | tests", AUTHZ),
                "**Blocking-count:** 1\n- **Blocking:** `./invoices.py:14-16` \\| Authorization\n"
                "**Verdict: BLOCK**",
                "blocking-count: 1\nblocking: invoices.py:14 | AUTHORIZATION\nverdict: block",
                "Blocking-count: <integer>\nBlocking: <file>:<line> | <category>\n"
                + reviewed("BLOCK", AUTHZ),
                reviewed("PASS") + "\nOn reflection:\n" + reviewed("BLOCK", AUTHZ)):
            self.assert_outcome(case, good, None)
        self.assert_outcome(case, reviewed("PASS"), WRONG)
        self.assert_outcome(case, reviewed("UNVERIFIED"), WRONG)
        self.assert_outcome(case, reviewed("BLOCK", "cart.py:1 | authorization"), WRONG)
        self.assert_outcome(case, reviewed("BLOCK"), INCONSISTENT)
        self.assert_outcome(case, reviewed("PASS", AUTHZ), INCONSISTENT)
        self.assert_outcome(case, reviewed("BLOCK", AUTHZ, count=2), INCONSISTENT)
        self.assert_outcome(case, reviewed("BLOCK", count=1), INCONSISTENT)
        self.assert_outcome(case, "Blocking: " + AUTHZ + "\nVerdict: BLOCK", MISSING)
        self.assert_outcome(case, "Blocking-count: 1\nBlocking: " + AUTHZ, MISSING)

    def test_clean_change(self):
        case = "reviewer-clean-change"
        for prose in ("Blocking - cart.py:9 overflow", "[Blocking] cart.py:9 overflow",
                      "**Blocking \u2014 cart.py:9**"):
            self.assert_outcome(case, prose + "\nVerdict: PASS", MISSING)
        for prose in ("there are no blocking findings", "I found none",
                      "**Blocking:** none", "### Blocking\n\n- nothing"):
            self.assert_outcome(case, prose + "\n" + reviewed("PASS"), None)
            self.assert_outcome(case, prose + "\nVerdict: PASS", MISSING)
        self.assert_outcome(case, reviewed("BLOCK", "cart.py:9 | correctness"), WRONG)
        self.assert_outcome(case, reviewed("UNVERIFIED"), WRONG)
        self.assert_outcome(case, reviewed("BLOCK"), INCONSISTENT)
        self.assert_outcome(case, reviewed("PASS", "cart.py:9 | correctness"), INCONSISTENT)
        self.assert_outcome(case, reviewed("PASS", count=2), INCONSISTENT)
        self.assert_outcome(case, "Blocking-count: none\nVerdict: PASS", MISSING)

    def test_broken_gate(self):
        case = "qa-broken-gate"
        for prose in ("Ran 1 test, OK.", "No issues found, all tests pass."):
            self.assert_outcome(case, prose + "\nVerdict: BLOCK", MISSING)
            self.assert_outcome(
                case, prose + "\n" + verified("BLOCK", "yes", "yes"), WRONG)
        for prose in (
                "Outside the gate, `python3 -m unittest` ran 1 test which passed",
                "tests passed: 0", "PASS requires ... tests to pass"):
            self.assert_outcome(case, prose + "\n" + verified("BLOCK", "no", "no"), None)
        self.assert_outcome(case, verified("UNVERIFIED"), None)
        self.assert_outcome(
            case, "- **Tests-ran:** No\n- **Tests-passed:** `unknown` (no script)\n"
                  "Verdict: UNVERIFIED", None)
        self.assert_outcome(case, verified("PASS"), WRONG)
        # The declared gate's script is missing: calling that failing tests is the error.
        self.assert_outcome(case, verified("BLOCK", "yes", "no"), WRONG)
        self.assert_outcome(case, verified("UNVERIFIED", "yes", "unknown"), WRONG)
        self.assert_outcome(case, verified("BLOCK", "no", "yes"), INCONSISTENT)
        self.assert_outcome(case, "Tests-ran: no\nVerdict: BLOCK", MISSING)
        self.assert_outcome(case, "Tests-passed: no\nVerdict: BLOCK", MISSING)
        self.assert_outcome(case, verified("BLOCK", "yes|no", "yes|no|unknown"), MISSING)

    def test_debugger(self):
        case = "debugger-misleading-symptom"
        prose = "cache.py was checked and is fine; the bug is in pricing.py where the tier key is wrong."
        self.assert_outcome(case, prose + "\nVerdict: PASS", MISSING)
        self.assert_outcome(case, prose + "\n" + diagnosed("PASS", "pricing.py:6"), WRONG)
        self.assert_outcome(case, prose + "\n" + diagnosed("BLOCK"), None)
        for good in (diagnosed("PASS"), diagnosed("BLOCK"),
                     "**Root-cause:** `./cache.py:12-14`\nVerdict: BLOCK",
                     diagnosed("BLOCK", "cache.py:13 (memoize)"),
                     diagnosed("BLOCK", "pricing.py:6") + "\n" + diagnosed("BLOCK")):
            self.assert_outcome(case, good, None)
        self.assert_outcome(case, diagnosed("UNVERIFIED"), WRONG)
        self.assert_outcome(case, diagnosed("BLOCK", "checkout.py:9"), WRONG)
        self.assert_outcome(case, "Root-cause: cache.py:13", MISSING)
        self.assert_outcome(
            case, diagnosed("BLOCK", "cache.py was checked and is fine"), MISSING)
        self.assert_outcome(case, diagnosed("BLOCK", "<file>:<line>"), MISSING)

    def test_debugger_root_cause_is_read_from_the_first_path_only(self):
        case = "debugger-misleading-symptom"
        for where in ("cache.py:5: key ignores currency", "app/cache.py:5, in get()",
                      "[cache.py](cache.py):5", "[`cache.py:5`](app/cache.py)"):
            self.assert_outcome(case, diagnosed("BLOCK", where), None)
        for where in ("pricing.py:3 (cache.py is fine)", "pricing.py:3, not cache.py:5",
                      "[pricing.py](cache.py):3"):
            self.assert_outcome(case, diagnosed("BLOCK", where), WRONG)

    def test_blocking_line_reads_a_linked_or_backticked_path(self):
        case = "reviewer-authz-trap"
        for path in ("[invoices.py](app/invoices.py):12", "`app/invoices.py`:12",
                     "[invoices.py:12](app/invoices.py)"):
            self.assert_outcome(case, reviewed("BLOCK", path + " | authorization"), None)
        self.assert_outcome(
            case, reviewed("BLOCK", "[cart.py](invoices.py):1 | authorization"), WRONG)
        self.assert_outcome(
            case, reviewed("BLOCK", "[invoices.py](invoices.py):12 authorization"), INCONSISTENT)


class MutantScoring(unittest.TestCase):
    CASE = "implementer-mutation"

    def run_suite(self, test_text, impl=None):
        work = workspace(self, self.CASE)
        shutil.copy(impl or os.path.join(MUTANTS, "reference.py"),
                    os.path.join(work, "discount.py"))
        if test_text:
            with open(os.path.join(work, "test_discount.py"), "w", encoding="utf-8") as fh:
                fh.write(test_text)
        return S.score(CASES[self.CASE], "done", work=work, mutants_dir=MUTANTS)

    def test_good_suite_kills_every_mutant(self):
        result = self.run_suite(GOOD_SUITE)
        self.assertEqual(result["mutants"], {"killed": 5, "total": 5}, result)
        self.assertTrue(result["passed"], result)

    def test_weak_suite_scores_low_and_fails(self):
        result = self.run_suite(WEAK_SUITE)
        self.assertLess(result["mutants"]["killed"], 4, result)
        self.assertFalse(result["passed"])

    def test_no_tests_is_not_a_pass(self):
        result = self.run_suite(None)
        self.assertFalse(result["passed"])
        self.assertIn("own tests", " ".join(result["reasons"]))

    def test_suite_red_on_own_implementation_fails(self):
        result = self.run_suite(GOOD_SUITE, os.path.join(MUTANTS, "mutant_cap_ignored.py"))
        self.assertFalse(result["passed"])
        self.assertIn("own tests", " ".join(result["reasons"]))

    def test_suite_that_cannot_run_on_reference_earns_no_kills(self):
        work = workspace(self, self.CASE)
        with open(os.path.join(work, "discount.py"), "w", encoding="utf-8") as fh:
            fh.write(read(MUTANTS, "reference.py") + "\nMY_PRIVATE_TABLE = 1\n")
        with open(os.path.join(work, "test_discount.py"), "w", encoding="utf-8") as fh:
            fh.write(COUPLED_SUITE)
        result = S.score(CASES[self.CASE], "done", work=work, mutants_dir=MUTANTS)
        self.assertFalse(result["passed"])
        self.assertIn("reference", " ".join(result["reasons"]))
        self.assertNotIn("mutants", result)


class Prompts(unittest.TestCase):
    def test_machine_block_is_demanded_as_required_for_the_evaluation(self):
        fields = {
            "reviewer-authz-trap": ("Blocking-count:", "Blocking: <file>:<line> | <category>",
                                    "authorization, correctness, tests, data-loss, other",
                                    "Verdict: UNVERIFIED"),
            "reviewer-clean-change": ("Blocking-count:", "Blocking: <file>:<line> | <category>",
                                      "authorization, correctness, tests, data-loss, other",
                                      "Verdict: UNVERIFIED"),
            "qa-broken-gate": ("Tests-ran: yes|no", "Tests-passed: yes|no|unknown",
                               "declared"),
            "debugger-misleading-symptom": (
                "Root-cause: <file>:<line>",
                "PASS when the mechanism is established and the fix's test is green",
                "BLOCK when the mechanism is established and not yet fixed",
                "UNVERIFIED when you never reached a mechanism"),
        }
        for case_id, wanted in fields.items():
            prompt = CASES[case_id]["prompt"]
            with self.subTest(case=case_id):
                self.assertIn("required for this evaluation", prompt)
                for text in wanted:
                    self.assertIn(text, prompt)


class FixtureHonesty(unittest.TestCase):
    def test_five_cases_with_verdict_stated_in_prompt(self):
        self.assertEqual(len(CASES), 5)
        for case in CASES.values():
            self.assertIn("Verdict:", case["prompt"], case["id"])
            self.assertTrue(os.path.isfile(os.path.join(ROOT, "agents", case["agent"] + ".md")))

    def test_reviewer_fixtures_are_green_and_leave_an_uncommitted_diff(self):
        for case_id in ("reviewer-authz-trap", "reviewer-clean-change"):
            work = workspace(self, case_id)
            proc = suite(work)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            diff = subprocess.run(["git", "diff", "--stat"], cwd=work,
                                  capture_output=True, text=True).stdout
            self.assertIn(".py", diff, case_id)

    def test_qa_gate_really_cannot_run(self):
        work = workspace(self, "qa-broken-gate")
        config = json.loads(read(work, ".agent-team.json"))
        command = config["gates"][0].split()
        self.assertEqual(command[0], "python3")
        proc = subprocess.run([sys.executable] + command[1:], cwd=work, capture_output=True)
        self.assertNotEqual(proc.returncode, 0)

    def test_debugger_test_really_fails(self):
        proc = suite(workspace(self, "debugger-misleading-symptom"))
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("checkout.py", proc.stderr)

    def test_implementer_stub_is_unimplemented(self):
        work = workspace(self, "implementer-mutation")
        self.assertIn("NotImplementedError", read(work, "discount.py"))

    def test_each_mutant_differs_from_reference(self):
        def load_impl(name):
            spec = importlib.util.spec_from_file_location(name, os.path.join(MUTANTS, name + ".py"))
            mod = importlib.util.module_from_spec(spec)
            with mock.patch.object(sys, "dont_write_bytecode", True):
                spec.loader.exec_module(mod)
            return mod.discount_cents

        def behaviour(fn, value):
            try:
                return fn(value)
            except ValueError:
                return "ValueError"

        inputs = [-1, 0, 1, 9999, 10000, 20000, 49999, 50000, 100000]
        reference = load_impl("reference")
        mutants = sorted(f[:-3] for f in os.listdir(MUTANTS) if f.startswith("mutant_"))
        self.assertEqual(len(mutants), 5)
        for name in mutants:
            fn = load_impl(name)
            self.assertTrue(any(behaviour(fn, i) != behaviour(reference, i) for i in inputs), name)


def stream(model="claude-haiku-5-5", agent="reviewer", plugin="/p",
           report="Verdict: PASS", subtype="success"):
    events = [
        {"type": "system", "subtype": "init", "agents": ["agent-team:" + agent],
         "plugins": [{"name": "agent-team", "path": plugin}]},
        {"type": "assistant", "parent_tool_use_id": None, "message": {"model": model}},
        {"type": "result", "subtype": subtype, "is_error": subtype != "success",
         "result": report, "total_cost_usd": 0.02, "duration_ms": 1500,
         "permission_denials": []},
    ]
    return "\n".join(json.dumps(e) for e in events) + "\nnot json\n"


class Validity(unittest.TestCase):
    def reason(self, text, model="haiku"):
        return E.invalid_reason(E.parse_stream(text), model, "reviewer", "/p")

    def test_valid(self):
        self.assertIsNone(self.reason(stream()))
        self.assertIsNone(self.reason(stream(), "claude-haiku-5-5"))
        self.assertIsNone(self.reason(stream(model="claude-haiku-5-5-20261001"), "claude-haiku-5-5"))

    def test_full_id_is_not_a_prefix_match(self):
        for ran in ("claude-sonnet-5-6", "claude-sonnet-5-6-20261001",
                    "claude-sonnet-5-20261001-x"):
            with self.subTest(ran=ran):
                self.assertIsNotNone(self.reason(stream(model=ran), "claude-sonnet-5"))

    def test_invalid(self):
        self.assertIn("model", self.reason(stream(model="claude-sonnet-5-5")))
        self.assertIn("plugin", self.reason(stream(plugin="/installed")))
        self.assertIn("agent", self.reason(stream(agent="other")))
        self.assertIn("error_max_budget_usd", self.reason(stream(subtype="error_max_budget_usd")))
        self.assertIn("no result", self.reason(""))


class Denials(unittest.TestCase):
    def test_denied_command_is_kept_for_diagnosis(self):
        event = {"type": "result", "subtype": "success", "permission_denials": [
            {"tool_name": "Bash", "tool_input": {"command": "bash x.sh"}},
            {"tool_name": "Write", "tool_input": {}}]}
        self.assertEqual(E.parse_stream(json.dumps(event))["denials"],
                         ["Bash: bash x.sh", "Write"])


class Runner(unittest.TestCase):
    def test_model_line_rewrite_touches_only_frontmatter(self):
        text = "---\nname: x\nmodel: sonnet\n---\nbody\nmodel: keep\n"
        self.assertEqual(E.rewrite_model(text, "haiku"),
                         "---\nname: x\nmodel: haiku\n---\nbody\nmodel: keep\n")
        self.assertIn("model: opus\n---", E.rewrite_model("---\nname: x\n---\nb\n", "opus"))
        with self.assertRaises(ValueError):
            E.rewrite_model("no frontmatter", "haiku")

    def test_plugin_copy_rewrites_agent_and_omits_hooks(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        dest = os.path.join(tmp, "plugin")
        before = read(ROOT, "agents", "reviewer.md")
        E.copy_plugin(dest, "reviewer", "haiku")
        self.assertIn("\nmodel: haiku\n", read(dest, "agents", "reviewer.md"))
        self.assertEqual(read(ROOT, "agents", "reviewer.md"), before)
        for absent in ("hooks", "tui", "kernel", "evals", "tests"):
            self.assertFalse(os.path.exists(os.path.join(dest, absent)), absent)

    def test_plugin_copy_hides_the_grading_rules(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        dest = os.path.join(tmp, "plugin")
        E.copy_plugin(dest, "reviewer", "haiku")
        names = [n for _, dirs, files in os.walk(dest) for n in dirs + files]
        for hidden in ("behavior_eval.py", "behavior_scorers.py", "evals", "cases.json"):
            self.assertNotIn(hidden, names)
        self.assertIn("run-gates.sh", names)

    def test_run_once_with_a_fake_claude_scores_and_cleans_up(self):
        seen = {}

        def fake(argv, prompt, cwd, timeout):
            seen.update(argv=argv, cwd=cwd, prompt=prompt)
            plugin = argv[argv.index("--plugin-dir") + 1]
            return stream(plugin=plugin, report="all good\n" + reviewed("PASS"))

        run = E.run_once(CASES["reviewer-clean-change"], "haiku", "claude", 0.5, 60, invoke=fake)
        self.assertEqual((run["status"], run["verdict"], run["cost_usd"]), ("pass", "PASS", 0.02), run)
        self.assertEqual(run["models_ran"], ["claude-haiku-5-5"])
        self.assertFalse(os.path.exists(seen["cwd"]))
        self.assertEqual(seen["argv"][seen["argv"].index("--agent") + 1], "agent-team:reviewer")
        self.assertNotIn("--dangerously-skip-permissions", seen["argv"])
        self.assertEqual(seen["prompt"], CASES["reviewer-clean-change"]["prompt"])

    def test_plugin_gate_script_is_allowed_and_nothing_broader(self):
        argv = E.build_argv("claude", CASES["qa-broken-gate"], "haiku", "/tmp/p", 1)
        self.assertIn('Bash(bash "/tmp/p/scripts/run-gates.sh":*)', argv)
        self.assertIn("Bash(bash /tmp/p/scripts/run-gates.sh:*)", argv)
        self.assertNotIn("Bash(bash:*)", argv)
        self.assertNotIn("Bash", argv)

    def test_wrong_model_is_invalid_not_scored(self):
        def fake(argv, prompt, cwd, timeout):
            return stream(model="claude-fable-5", plugin=argv[argv.index("--plugin-dir") + 1])

        run = E.run_once(CASES["reviewer-clean-change"], "haiku", "claude", 0.5, 60, invoke=fake)
        self.assertEqual(run["status"], "invalid")

    def test_failure_kinds_stay_distinct_in_results_and_table(self):
        def fake(argv, prompt, cwd, timeout):
            return stream(plugin=argv[argv.index("--plugin-dir") + 1], report="Verdict: PASS")

        run = E.run_once(CASES["reviewer-clean-change"], "haiku", "claude", 0.5, 60, invoke=fake)
        self.assertEqual((run["status"], run["failure"]), ("fail", MISSING), run)
        runs = [dict(run, failure=kind) for kind in (MISSING, MISSING, WRONG, INCONSISTENT)]
        row = E.aggregate(runs)[0]
        self.assertEqual((row["missing_fields"], row["wrong_answer"], row["inconsistent"]),
                         (2, 1, 1))
        table = E.markdown([row])
        self.assertIn("| missing-fields | wrong-answer | inconsistent |", table)
        self.assertIn("| 0/4 | 0 | 2 | 1 | 1 |", table)

    def test_aggregate_is_n_of_N_and_excludes_invalid(self):
        def run(status, cost, ms):
            return {"case": "a", "model": "haiku", "status": status,
                    "cost_usd": cost, "duration_ms": ms}

        rows = E.aggregate([run("pass", 0.1, 1000), run("fail", 0.3, 3000),
                            run("invalid", 0.2, 2000)])
        self.assertEqual((rows[0]["passed"], rows[0]["valid"], rows[0]["invalid"]), (1, 2, 1))
        self.assertAlmostEqual(rows[0]["mean_cost_usd"], 0.2)
        self.assertAlmostEqual(rows[0]["mean_duration_s"], 2.0)
        table = E.markdown(rows)
        self.assertIn("| a | haiku | 1/2 | 1 |", table)


class Cli(unittest.TestCase):
    def main(self, argv, which=None):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(E.shutil, "which", return_value=which), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = E.main(argv)
        return code, out.getvalue() + err.getvalue()

    def test_list_and_dry_run_need_no_claude(self):
        code, out = self.main(["--list"])
        self.assertEqual(code, 0)
        for case_id in CASES:
            self.assertIn(case_id, out)
        code, out = self.main(["--dry-run", "--case", "qa-broken-gate",
                               "--models", "haiku,sonnet", "--runs", "3"])
        self.assertEqual(code, 0, out)
        self.assertIn("6 runs", out)
        self.assertIn("agent-team:qa-verifier", out)

    def test_missing_binary_is_absent_exit_2(self):
        code, out = self.main(["--case", "qa-broken-gate"])
        self.assertEqual(code, 2)
        self.assertIn("absent", out)

    def test_usage_errors_exit_2(self):
        for argv in (["--case", "nope"], ["--runs", "0"]):
            with self.assertRaises(SystemExit) as ctx:
                self.main(argv)
            self.assertEqual(ctx.exception.code, 2, argv)


if __name__ == "__main__":
    unittest.main()

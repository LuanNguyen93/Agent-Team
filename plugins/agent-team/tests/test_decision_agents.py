"""The router, /build, session start and the architect follow the decision tables."""

import os
import re
import shutil
import subprocess
import tempfile
import unittest

from _load import ROOT


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def flat(text):
    """Collapse line wraps so a phrase is found wherever the prose breaks."""
    return " ".join(text.split())


def session_message():
    bash = r"C:\Program Files\Git\bin\bash.exe"
    if not os.path.isfile(bash):
        bash = shutil.which("bash") or "bash"
    with tempfile.TemporaryDirectory() as d:
        env = dict(os.environ, CLAUDE_PROJECT_DIR=d)
        env.pop("AGENT_TEAM_NO_AUTOROUTE", None)
        out = subprocess.run([bash, os.path.join(ROOT, "scripts", "session-routing.sh")],
                             input="", cwd=d, env=env, capture_output=True,
                             text=True, encoding="utf-8").stdout
    # A missing hook kernel adds a warning that is not part of the routing text.
    return out.split("\nagent-team guards are OFF")[0].strip()


class Router(unittest.TestCase):
    def setUp(self):
        self.text = flat(read("agents", "router.md"))

    def test_names_the_kind_table_and_every_outcome(self):
        self.assertIn("**Classify**", self.text)
        self.assertIn("K1-K9", self.text)
        for outcome in ("VIBE", "QUESTION", "DIAGNOSIS", "OPERATION", "UNCLEAR",
                        "PROJECT", "FEATURE", "QUICK"):
            self.assertIn(outcome, self.text)

    def test_names_the_risk_table_and_its_levels(self):
        for phrase in ("references/gauntlet.md", "Risk scaling", "G1-G3",
                       "ELEVATED", "COSMETIC", "ORDINARY"):
            self.assertIn(phrase, self.text)

    def test_returns_a_record_line_per_decision(self):
        fields = "saw: <fact>; unknown: <none|what>]"
        self.assertIn("[kind/K<n>; " + fields, self.text)
        self.assertIn("[risk/G<n>; " + fields, self.text)
        self.assertIn("kind: <VIBE | QUESTION | DIAGNOSIS | OPERATION | UNCLEAR>", self.text)

    def test_reports_no_confidence(self):
        self.assertNotIn("confidence", self.text.lower())

    def test_an_unanswerable_question_is_unclear_not_a_guess(self):
        self.assertRegex(self.text, r"at most 2 reads.{0,200}`UNCLEAR`.{0,200}[Nn]ever guess")

    def test_keeps_dispatch_hints_and_its_limits(self):
        for phrase in ("PARALLEL_SAFE:", "SUGGESTED_AGENTS:", "## What you do not do"):
            self.assertIn(phrase, self.text)


class BuildCommand(unittest.TestCase):
    def setUp(self):
        self.text = flat(read("commands", "build.md"))

    def test_classifies_the_kind_and_does_not_force_a_tier(self):
        for phrase in ("K table", "QUESTION", "DIAGNOSIS", "OPERATION",
                       "not forced into a tier"):
            self.assertIn(phrase, self.text)

    def test_states_both_records_before_implementation(self):
        for phrase in ("decision record", "[kind/K<n>;", "[risk/G<n>;",
                       "before any implementation"):
            self.assertIn(phrase, self.text)


class SessionStart(unittest.TestCase):
    def test_asks_for_the_record_and_the_counted_loop(self):
        msg = flat(session_message())
        self.assertIn("decision record (kind and risk, with the rule)", msg)
        self.assertIn("`loop_ledger.py`", msg)

    def test_names_what_still_needs_approval(self):
        msg = flat(session_message())
        self.assertIn("ask before irreversible, outward, paid or scope-changing ones", msg)

    def test_stays_under_its_cap(self):
        self.assertLessEqual(len(session_message().encode("utf-8")), 1600)


class Architect(unittest.TestCase):
    def setUp(self):
        self.text = flat(read("agents", "architect.md"))

    def test_points_at_the_adr_table(self):
        for phrase in ("references/decisions.md", '"ADR or not"', "D1-D4"):
            self.assertIn(phrase, self.text)
        self.assertNotIn("not obvious", self.text)
        self.assertNotIn("non-obvious decision", self.text)

    def test_a_boundary_ruling_is_an_adr(self):
        self.assertRegex(self.text, r"`Boundary` ruling \(D4\) is recorded as an ADR")

    def test_questions_use_the_question_shape_and_return_under_open(self):
        for phrase in ("A1-A5", "question shape", "`Open:`"):
            self.assertIn(phrase, self.text)


if __name__ == "__main__":
    unittest.main()

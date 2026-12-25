"""The agents inside the review/fix loop point at the decision tables."""

import os
import re
import unittest

from _load import ROOT


IMPLEMENTERS = ("implementer", "backend-implementer")
DECISIONS_REF = "`references/decisions.md`"


def read(name):
    with open(os.path.join(ROOT, "agents", name + ".md"), encoding="utf-8") as fh:
        return fh.read()


def flat(text):
    """Collapse line wraps so a phrase is found wherever the prose breaks."""
    return " ".join(text.split())


def section(name, heading):
    parts = re.split(r"(?m)^## ", read(name))
    found = [p for p in parts if p.split("\n", 1)[0].strip() == heading]
    return flat(found[0]) if found else ""


class Reviewer(unittest.TestCase):
    def test_every_finding_has_a_mechanism_id(self):
        body = section("reviewer", "Severity")
        self.assertIn("`<file>#<mechanism-slug>`", body)
        self.assertIn("not a line number", body)
        self.assertIn("its id", section("reviewer", "Output"))

    def test_novelty_is_defined_in_the_decisions_reference(self):
        body = section("reviewer", "Severity")
        for label in ("**NEW**", "**RE-LITIGATED**", "**STILL-FAILING**"):
            self.assertIn(label, body)
        self.assertIn(DECISIONS_REF, body)
        self.assertIn('"After a review or gate failure"', body)
        self.assertNotIn("criteria in `workflow-router`", flat(read("reviewer")))

    def test_severity_labels_are_a_closed_set(self):
        body = section("reviewer", "Severity")
        self.assertIn(
            "exactly **Blocking**, **Should fix**, **Consider** and **Boundary**", body
        )
        self.assertIn("no other label", body)
        self.assertNotRegex(read("reviewer"), r"\b(MINOR|NIT)\b")

    def test_a_finding_that_can_be_fixed_says_whether_it_was_verified(self):
        body = section("reviewer", "Severity")
        self.assertIn("On each Blocking and Should fix finding", body)
        self.assertIn("`verified: yes`", body)
        self.assertIn("`verified: no`", body)

    def test_elevated_risk_off_opus_asks_for_a_redispatch(self):
        body = section("reviewer", "Output")
        self.assertIn("risk record", body)
        self.assertIn("`ELEVATED`", body)
        self.assertIn('"re-dispatch on opus" under `Open:`', body)


class Debugger(unittest.TestCase):
    def test_says_when_it_is_dispatched(self):
        body = flat(read("debugger"))
        self.assertIn("`DEBUG` outcome", body)
        for cause in ("a gate failure", "a fix that did not hold",
                      "a Blocking finding already attempted once"):
            self.assertIn(cause, body)

    def test_a_diagnosis_brief_edits_nothing(self):
        body = flat(read("debugger"))
        self.assertIn('"diagnose only, no edits"', body)
        self.assertIn("`DIAGNOSIS`", body)
        self.assertIn("stop without editing", body)

    def test_a_missing_loop_line_is_reported(self):
        body = flat(read("debugger"))
        self.assertIn("`loop/` line", body)
        self.assertIn("say so under `Open:`", body)

    def test_a_fix_that_changes_more_than_the_defect_is_asked_or_decided(self):
        body = flat(read("debugger"))
        for phrase in ("A choice the brief does not settle goes through", '"Ask or decide"',
                       DECISIONS_REF, "under `Decisions:`", "a subagent cannot ask",
                       "question block under `Open:`"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, body)
        # A paraphrase of some rows reads as the whole list.
        self.assertNotIn("drop data", body)


class Implementers(unittest.TestCase):
    def test_a_fix_brief_carries_the_loop_line(self):
        for name in IMPLEMENTERS:
            with self.subTest(agent=name):
                body = flat(read(name))
                self.assertIn("`loop/` line", body)
                self.assertIn("say so under `Open:`", body)
                self.assertIn("do not guess the attempt count", body)

    def test_an_unsettled_choice_is_asked_or_decided(self):
        for name in IMPLEMENTERS:
            with self.subTest(agent=name):
                body = flat(read(name))
                self.assertIn('"Ask or decide"', body)
                self.assertIn(DECISIONS_REF, body)
                self.assertIn("under `Decisions:`", body)
                self.assertIn("a subagent cannot ask", body)
                self.assertIn("question block under `Open:`", body)
                self.assertIn("D1-D4", body)


class Planner(unittest.TestCase):
    def test_every_ask_outcome_is_a_question(self):
        duties = section("planner", "What you do")
        for phrase in ("any `ASK` outcome", "A1-A5", "question shape", DECISIONS_REF):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, duties)
        # A paraphrase of some rows reads as the whole list.
        self.assertNotIn("costs money", duties)

    def test_a_structural_decision_goes_to_the_architect(self):
        duties = section("planner", "What you do")
        self.assertIn("D1-D4", duties)
        self.assertIn("hand it to `architect`", duties)


if __name__ == "__main__":
    unittest.main()

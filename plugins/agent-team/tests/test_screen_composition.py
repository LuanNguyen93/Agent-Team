"""The screen job, block arrangement and references follow the module's business."""

import os
import re
import unittest

from _load import ROOT


REF = ("skills", "design-intelligence", "references", "screen-composition.md")
SKILL = ("skills", "design-intelligence", "SKILL.md")


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def flat(text):
    """Collapse line wraps so a phrase is found wherever the prose breaks."""
    return " ".join(text.split())


def section(text, heading):
    m = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(heading), text, re.M | re.S)
    return m.group(1) if m else ""


def rows(text):
    """Table rows without the header and its rule, as lists of cells."""
    found = [line for line in text.splitlines() if line.startswith("|")]
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in found[2:]]


class ScreenCompositionReference(unittest.TestCase):
    def body(self, heading):
        found = section(read(*REF), heading)
        self.assertTrue(found, "missing section: " + heading)
        return found

    def assert_terms(self, heading, *terms):
        body = flat(self.body(heading))
        for term in terms:
            self.assertIn(term, body)

    def test_opens_with_the_domain_rule(self):
        self.assertTrue(flat(read(*REF)).startswith(
            "# Screen composition "
            "The module's business job and rules decide what is on the screen "
            "and in what order. References and current taste may only change how "
            "it is composed, never what the domain requires."
        ))

    def test_stays_short(self):
        self.assertLess(len(read(*REF).splitlines()), 140)

    def test_sections_in_order(self):
        self.assertEqual(
            re.findall(r"^## (.*)$", read(*REF), re.M),
            ["The screen job", "Kind of screen", "Arrange",
             "Self-checks", "Current products", "Fit check"],
        )

    def test_screen_job_names_the_module(self):
        self.assert_terms(
            "The screen job",
            "module (sub-system)", "warehouse module", "accounting module",
            "Screen job: <module>",
            "`BR-nn`", "`[assumed]`",
        )

    def test_eight_kinds_of_screen(self):
        self.assertEqual(
            [row[0] for row in rows(self.body("Kind of screen"))],
            ["Approve or decide", "Enter data fast", "Monitor",
             "Search and compare", "Transact at a counter", "Configure",
             "Do a physical task step by step (scan, pick, count)",
             "Work a queue"],
        )

    def test_kind_rows_give_way_to_the_screen_job(self):
        self.assert_terms("Kind of screen", "starting points", "none fits")

    def test_skip_does_not_cover_what_a_rule_requires(self):
        preamble = flat(read(*REF).split("\n## ")[0])
        self.assertIn("removes or hides", preamble)

    def test_screen_job_asks_for_the_steps_and_friction(self):
        body = self.body("The screen job")
        questions = " ".join(row[0] for row in rows(body))
        self.assertIn("get stuck", questions)
        self.assertRegex(body, r"(?m)^    Steps: ")

    def test_record_has_a_line_for_references(self):
        self.assertRegex(
            self.body("The screen job"), r"(?m)^    References: "
        )

    def test_self_check_result_is_reported(self):
        self.assert_terms("Self-checks", "Self-checks: run on")

    def test_research_record_has_an_owner_and_a_place(self):
        self.assert_terms(
            "Current products",
            "designer's report", "`References:`",
            "Implementers do not research", "records nothing",
        )

    def test_fit_check_accepts_step_flows_and_guarded_actions(self):
        self.assert_terms(
            "Fit check",
            "reachable in one step", "confirming step",
            "single accidental tap", "no confirm and no undo",
        )
        text = flat(read(*REF))
        self.assertNotIn("without opening something else", text)
        self.assertNotIn("easiest accidental tap", text)

    def test_reviewer_does_not_take_the_rules_from_the_author_alone(self):
        self.assert_terms("Fit check", "not only from the author")

    def test_arranges_in_order(self):
        self.assertEqual(
            re.findall(r"^\d\. \*\*(\w+)\.\*\*", self.body("Arrange"), re.M),
            ["Priority", "Grouping", "Hierarchy", "Density"],
        )

    def test_five_self_checks_on_the_render(self):
        self.assertEqual(
            re.findall(r"^- \*\*([\w ]+)\*\*", self.body("Self-checks"), re.M),
            ["First look", "Blur", "Task walk", "Remove", "Bad case"],
        )
        self.assert_terms("Self-checks", "screenshot", "narrowest supported width")

    def test_current_products(self):
        self.assert_terms(
            "Current products",
            "three products", "**Convention**", "**Fashion**",
            "QUICK", "VIBE", "no reference seen", "`[assumed]`",
        )

    def test_redesign_is_not_skipped_for_an_existing_kind(self):
        self.assert_terms(
            "Current products",
            "Skip it in Conform when the product already has a screen of this kind",
        )

    def test_only_cited_domain_rules_block(self):
        checks = rows(self.body("Fit check"))
        must = [row for row in checks if row[0].startswith("**must**")]
        self.assertEqual([row[1] for row in must], ["blocking", "blocking"])
        self.assertEqual(
            {row[1] for row in checks if row not in must}, {"note"}
        )
        self.assert_terms(
            "Fit check",
            "Blocking needs the rule cited",
            "A rule that is `[assumed]`, or a matter of taste, never blocks.",
        )


class DesignIntelligencePointsToIt(unittest.TestCase):
    def test_brief_step_asks_for_the_screen_job(self):
        step = flat(read(*SKILL).split("### 1. Brief")[1].split("### 2.")[0])
        self.assertIn("references/screen-composition.md", step)
        self.assertIn("screen job", step)
        self.assertIn("this product's own data", step)

    def test_render_step_runs_the_self_checks(self):
        step = flat(read(*SKILL).split("### 5.")[1].split("### 6.")[0])
        self.assertIn("With a screen job, run its self-checks.", step)

    def test_listed_in_references(self):
        self.assertIn(
            "`screen-composition.md`", section(read(*SKILL), "References")
        )


if __name__ == "__main__":
    unittest.main()

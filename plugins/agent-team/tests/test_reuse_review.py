import os
import re
import unittest

from _load import ROOT


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def flat(text):
    """Collapse line wraps so a phrase is found wherever the prose breaks."""
    return " ".join(text.split())


def section(text, heading):
    m = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(heading), text, re.M | re.S)
    return m.group(1) if m else ""


def blocking_item():
    severity = section(read("agents", "reviewer.md"), "Severity")
    return flat(severity.split("- **Should fix**")[0])


def should_fix_item():
    severity = section(read("agents", "reviewer.md"), "Severity")
    return flat(severity.split("- **Should fix**")[1].split("- **Consider**")[0])


def report_shape(heading):
    contracts = read("skills", "handoff-contract", "references", "role-contracts.md")
    return contracts[contracts.index("## " + heading):].split("```")[1]


class ReuseReview(unittest.TestCase):
    def test_planner_writes_the_reuse_row(self):
        body = flat(read("agents", "planner.md"))
        self.assertIn("`Reuse:`", body)
        self.assertIn("already exists", body)
        self.assertIn("shared or not", body)

    def test_reviewer_blocks_a_copy_even_when_the_lack_is_real(self):
        blocking = blocking_item()
        self.assertIn("hand-written equivalent", blocking)
        self.assertIn("listed in `shared` or not", blocking)
        self.assertIn("third copy", blocking)
        self.assertIn("moving", blocking)
        self.assertIn("shows why none of those works", blocking)
        self.assertIn('"it lacks X" never qualifies', blocking)
        self.assertNotIn("partial overlap", should_fix_item())

    def test_reviewer_searches_for_inline_work_too(self):
        text = read("agents", "reviewer.md")
        item = flat(text.split("**Reuse and simplification**")[1].split("\n5. ")[0])
        self.assertIn("each job", item)
        self.assertIn("inline", item)
        self.assertIn("outside the diff", item)
        self.assertIn("`Reuse: nothing new`", item)
        self.assertIn("any of the kinds `code-navigation` lists", item)

    def test_reviewer_report_shows_the_reuse_check(self):
        output = section(read("agents", "reviewer.md"), "Output")
        report = flat(output[output.index("\nReport:"):])
        self.assertIn("`Reuse check:`", report)
        self.assertIn("or why no search was needed", flat(report_shape("reviewer")))

    def test_implementer_report_has_a_place_for_a_suggested_entry(self):
        shape = report_shape("implementer (or either split implementer)")
        self.assertRegex(shape, r"(?m)^Reuse: .*\nSuggested shared entry: ")

    def test_reviewer_searches_outside_the_diff_and_can_block(self):
        text = read("agents", "reviewer.md")
        frontmatter = text.split("---")[1]
        self.assertRegex(frontmatter, r"(?m)^  - code-navigation$")
        self.assertIn("outside the diff", flat(text))
        blocking = blocking_item()
        self.assertIn("**Blocking**", blocking)
        self.assertIn("shared", blocking)

    def test_debugger_reports_the_reuse_row(self):
        self.assertIn("`Reuse:`", read("agents", "debugger.md"))
        shape = report_shape("debugger")
        self.assertRegex(shape, r"(?m)^Reuse: .*\nSuggested shared entry: ")

    def test_implementer_duplicates_only_look_alike_code(self):
        body = flat(read("agents", "implementer.md"))
        self.assertIn("only looks alike but does a different job", body)
        self.assertNotIn("When nothing existing does the job", body)

    def test_router_passes_shared_entries(self):
        rules = section(read("skills", "workflow-router", "SKILL.md"), "Rules that hold at every tier")
        bullets = [flat(b) for b in re.split(r"(?m)^- ", rules)[1:]]
        self.assertTrue(
            any("`shared`" in b and "brief" in b for b in bullets),
            "no single bullet names `shared` and the brief",
        )
        inline = [b for b in bullets if "Inline work" in b]
        self.assertEqual(len(inline), 1, inline)
        self.assertIn("`code-navigation`, Reuse what the project shares", inline[0])
        self.assertIn("no `shared` key the search still happens", inline[0])

    def test_other_roles_point_to_the_rule(self):
        self.assertIn("Reuse what the project shares", flat(read("agents", "debugger.md")))
        self.assertIn("do not redesign what exists", flat(read("agents", "architect.md")))


if __name__ == "__main__":
    unittest.main()

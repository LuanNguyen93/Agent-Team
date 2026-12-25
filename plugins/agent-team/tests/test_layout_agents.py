import os
import re
import unittest

from _load import ROOT

WRITERS = ("implementer.md", "frontend-implementer.md")
TOUCHED = WRITERS + ("reviewer.md", "qa-verifier.md")


def read(name):
    with open(os.path.join(ROOT, "agents", name), encoding="utf-8") as fh:
        return fh.read()


def flat(text):
    """Collapse line wraps so a phrase is found wherever the prose breaks."""
    return " ".join(text.split())


def skills(text):
    """The names under `skills:` in the frontmatter."""
    frontmatter = text.split("---\n", 2)[1]
    block = re.search(r"^skills:\n((?:[ \t]+- .*\n)*)", frontmatter, re.M)
    return re.findall(r"- (\S+)", block.group(1)) if block else []


def row(text, skill):
    """The "When" cell of a skill's row in the conditional loading table."""
    match = re.search(r"^\| `%s` \| (.*) \|$" % re.escape(skill), text, re.M)
    return match.group(1) if match else ""


def step_zero(text):
    return flat(re.search(r"\*\*Step 0\*\*.*?\n\n", text, re.S).group(0))


def severity(text, level):
    """One level's bullet under `## Severity`."""
    section = text.split("\n## Severity\n", 1)[1]
    bullet = re.search(r"^- \*\*%s\*\*.*?(?=^- \*\*|\Z)" % level, section, re.M | re.S)
    return flat(bullet.group(0))


class Writers(unittest.TestCase):
    def test_architecture_row_reaches_logic_added_to_an_existing_file(self):
        for name in WRITERS:
            with self.subTest(agent=name):
                cell = row(read(name), "architecture-discipline")
                self.assertIn("existing file", cell)
                self.assertIn("component, hook, helper, constant or type", cell)

    def test_report_carries_the_rendered_row(self):
        for name in WRITERS:
            with self.subTest(agent=name):
                report = flat(read(name).split("\nReport: ", 1)[1].split("\n## ", 1)[0])
                self.assertIn("`Rendered:` row (`ui-layout`, Look before you report)", report)

    def test_implementer_loads_ui_layout_only_when_ui_is_touched(self):
        text = read("implementer.md")
        cell = row(text, "ui-layout")
        for suffix in (".tsx", ".jsx", ".vue", ".svelte", ".css", ".scss", ".html", ".dart"):
            self.assertIn(suffix, cell)
        self.assertIn("`surfaces.ui` is not `false`", cell)
        self.assertNotIn("ui-layout", skills(text))

    def test_frontend_implementer_declares_and_loads_ui_layout(self):
        text = read("frontend-implementer.md")
        self.assertIn("ui-layout", skills(text))
        self.assertIn("`ui-layout`", step_zero(text))

    def test_frontend_implementer_defers_width_and_render_to_ui_layout(self):
        text = flat(read("frontend-implementer.md"))
        self.assertIn("**Layout survives real content**: follow `ui-layout`.", text)
        self.assertIn(
            "Look before you report, per `ui-layout`. Web: `browser-verify`. Mobile: `app-verify`.",
            text,
        )
        self.assertNotEqual("", row(read("frontend-implementer.md"), "app-verify"))


class Checkers(unittest.TestCase):
    def test_qa_verifier_renders_for_itself(self):
        text = flat(read("qa-verifier.md"))
        self.assertIn(
            "the renders `ui-layout` lists for a change of its size (Look before you report)",
            text,
        )
        self.assertNotIn("at the narrowest width", text)
        self.assertIn("load `ui-layout` via the Skill tool", text)
        self.assertIn(
            "render the screen yourself. If you cannot, the verdict is `UNVERIFIED`", text
        )
        self.assertNotIn("narrow viewport", text)

    def test_reviewer_loads_ui_layout_on_a_ui_diff(self):
        self.assertIn("rendered UI", row(read("reviewer.md"), "ui-layout"))

    def test_reviewer_checks_placement_and_render_evidence(self):
        text = flat(read("reviewer.md"))
        self.assertIn("`architecture-discipline`, What kind of thing, and where", text)
        self.assertIn("read the `Rendered:` row and open the screenshot", text)
        self.assertIn("layout is unverified, not passed", text)

    def test_reviewer_cannot_pass_an_unrendered_ui_change(self):
        self.assertIn(
            "your verdict is `UNVERIFIED` for layout unless `qa-verifier` rendered it",
            flat(read("reviewer.md")),
        )
        path = os.path.join(ROOT, "skills", "handoff-contract", "references", "role-contracts.md")
        with open(path, encoding="utf-8") as fh:
            contracts = fh.read()
        section = contracts.split("\n## reviewer → user\n", 1)[1].split("\n## ", 1)[0]
        rule = flat(re.search(r"^Verdict: `BLOCK`.*?\n\n", section, re.M | re.S).group(0))
        self.assertIn(
            "when a UI diff has no render evidence and `qa-verifier` did not render it", rule
        )

    def test_reviewer_severity_covers_layout(self):
        text = read("reviewer.md")
        self.assertIn(
            "hides or blocks content or an action at a supported width",
            severity(text, "Blocking"),
        )
        should = severity(text, "Should fix")
        for phrase in ("no render evidence and no reason", "only ideal data", "half-and-half"):
            self.assertIn(phrase, should)

    def test_reviewer_design_limit_does_not_cancel_the_layout_blocker(self):
        limit = re.search(r"On design, only .*?\*\*Blocking\*\*", flat(read("reviewer.md")))
        self.assertIn("layout defects", limit.group(0))


class Shared(unittest.TestCase):
    def test_no_touched_agent_states_its_own_width(self):
        for name in TOUCHED:
            with self.subTest(agent=name):
                self.assertNotIn("375", read(name))

    def test_reuse_wording_is_still_present(self):
        for name in WRITERS:
            with self.subTest(agent=name):
                self.assertIn("Reuse what the project shares", flat(read(name)))
                self.assertIn("`Reuse:` row", flat(read(name)))
        review = read("reviewer.md")
        self.assertIn("`Reuse check:` row", flat(review))
        self.assertIn("equivalent of something shared", severity(review, "Blocking"))


if __name__ == "__main__":
    unittest.main()

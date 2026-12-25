import os
import re
import unittest

from _load import ROOT

POINTED = ("ux-designer.md", "frontend-implementer.md", "implementer.md", "reviewer.md")
WRITERS = ("implementer.md", "frontend-implementer.md")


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


def report(name):
    """The `Report:` paragraph of an implementer."""
    return flat(read(name).split("\nReport: ", 1)[1].split("\n## ", 1)[0])


class Pointers(unittest.TestCase):
    def test_each_agent_names_the_composition_file(self):
        for name in POINTED:
            with self.subTest(agent=name):
                text = flat(read(name))
                self.assertIn("design-intelligence", text)
                self.assertIn("references/screen-composition.md", text)

    def test_ux_designer_writes_the_job_before_any_layout(self):
        text = flat(read("ux-designer.md"))
        self.assertIn(
            "It carries the method and the floors. Before any layout or direction, "
            "write each screen's job and arrange it per",
            text,
        )
        self.assertIn(
            "using the current-products report in your brief or running that lookup "
            "as the file says",
            text,
        )
        self.assertIn(
            "In pass 1 and in Conform without `docs/ui-spec.md`, the screen job goes "
            "in your report.",
            text,
        )
        output = flat(read("ux-designer.md").split("\n## Output\n", 1)[1].split("\n## ", 1)[0])
        self.assertIn("each screen job", output)

    def test_frontend_implementer_builds_to_the_job_before_markup(self):
        text = flat(read("frontend-implementer.md"))
        self.assertIn("**A new screen, or blocks that move:** follow", text)
        self.assertIn("before writing markup", text)
        self.assertIn("already gives the screen job, build to it.", text)
        self.assertLess(text.index("A new screen, or blocks that move"), text.index("**Gate:**"))

    def test_writers_report_the_screen_job_row(self):
        for name in WRITERS:
            with self.subTest(agent=name):
                self.assertIn("the `Screen job:` row when it applies", report(name))

    def test_implementer_reads_the_file_at_any_tier(self):
        text = flat(read("implementer.md"))
        self.assertNotIn("Unless the dispatch is QUICK", text)
        self.assertIn(
            "Before adding a screen or moving its blocks, read "
            "`${CLAUDE_PLUGIN_ROOT}/skills/design-intelligence/references/"
            "screen-composition.md` and follow it",
            text,
        )

    def test_no_reference_is_recorded_only_for_a_new_kind_of_screen(self):
        for name in WRITERS:
            with self.subTest(agent=name):
                text = flat(read(name))
                self.assertIn(
                    "for a kind of screen new to the product with no current-products "
                    "report in your brief, read `docs/recon.md` first if present",
                    text,
                )
                self.assertIn('record "no reference seen" in the `Screen job:` row', text)

    def test_ux_designer_loads_research_discipline_only_for_the_lookup(self):
        text = read("ux-designer.md")
        self.assertIn("load `research-discipline` for it", flat(text))
        self.assertNotIn("research-discipline", skills(text))

    def test_implementer_does_not_research(self):
        text = flat(read("implementer.md"))
        self.assertIn("You do not research", text)
        self.assertIn("no current-products report in your brief", text)
        self.assertIn('record "no reference seen" in the `Screen job:` row', text)
        self.assertIn("say so under Open", text)

    def test_implementer_frontmatter_is_unchanged(self):
        self.assertEqual(
            skills(read("implementer.md")),
            [
                "tdd-discipline",
                "handoff-contract",
                "parallel-work",
                "database-architecture",
                "code-navigation",
                "anti-patterns",
                "tool-discipline",
            ],
        )


class Reviewer(unittest.TestCase):
    def test_fit_check_follows_the_render_evidence(self):
        text = flat(read("reviewer.md"))
        sentence = (
            "On a diff that adds a screen, moves its blocks, or removes or hides "
            "something a rule requires, apply the fit check in "
            "`design-intelligence` → `references/screen-composition.md` to the "
            "`Screen job:` row and the screenshot."
        )
        self.assertIn(sentence, text)
        self.assertLess(text.index("read the `Rendered:` row"), text.index(sentence))
        self.assertLess(text.index(sentence), text.index("On design, only floors"))

    def test_rules_do_not_come_only_from_the_author(self):
        self.assertIn(
            "Take the rules from the story, the `BR-nn` list and the code, not only "
            "from the author's row.",
            flat(read("reviewer.md")),
        )

    def test_only_a_cited_must_line_blocks(self):
        limit = re.search(
            r"On design, only floors.*?taste points.*?\.", flat(read("reviewer.md"))
        ).group(0)
        blockable, notes = limit.split("can be **Blocking**", 1)
        self.assertIn("a failed **must** line of the fit check with its rule cited", blockable)
        self.assertIn("layout defects", blockable)
        self.assertIn("every other line of the fit check", notes)


class Earlier(unittest.TestCase):
    def test_reuse_and_layout_wording_is_still_present(self):
        for name in WRITERS:
            with self.subTest(agent=name):
                row = report(name)
                self.assertIn("`Reuse:` row", row)
                self.assertIn("`Rendered:` row (`ui-layout`, Look before you report)", row)
        review = flat(read("reviewer.md"))
        self.assertIn("`Reuse check:` row", review)
        self.assertIn("read the `Rendered:` row and open the screenshot", review)


if __name__ == "__main__":
    unittest.main()

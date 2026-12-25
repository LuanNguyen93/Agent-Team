import os
import re
import unittest

from _load import ROOT

IMPLEMENTERS = ("implementer.md", "backend-implementer.md", "frontend-implementer.md")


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


class ReuseAgents(unittest.TestCase):
    def test_every_code_writer_loads_the_reuse_rule(self):
        agents = sorted(f for f in os.listdir(os.path.join(ROOT, "agents")) if f.endswith(".md"))
        writers = [f for f in agents if "tdd-discipline" in skills(read(f))]
        self.assertTrue(set(IMPLEMENTERS) <= set(writers), writers)
        for name in writers:
            with self.subTest(agent=name):
                text = read(name)
                self.assertIn("code-navigation", skills(text))
                self.assertIn("Reuse what the project shares", flat(text))
                self.assertNotRegex(text, r"(?m)^\| `code-navigation` \|")

    def test_implementers_load_the_reuse_rule_at_step_0(self):
        for name in IMPLEMENTERS:
            with self.subTest(agent=name):
                paragraphs = read(name).split("\n\n")
                step0 = [p for p in paragraphs if p.startswith("**Step 0**: load ")]
                self.assertEqual(len(step0), 1, step0)
                self.assertIn("`code-navigation`", step0[0])

    def test_code_writers_report_the_reuse_row(self):
        for name in IMPLEMENTERS:
            with self.subTest(agent=name):
                self.assertIn("`Reuse:`", read(name))

    def test_frontend_looks_for_the_project_library_first(self):
        text = flat(read("frontend-implementer.md"))
        self.assertIn("component library", text)
        self.assertIn("design documents", text)
        self.assertLess(text.index("component library"), text.index("design documents"))


if __name__ == "__main__":
    unittest.main()

import os
import re
import unittest

from _load import ROOT

IMPLEMENTERS = ("implementer.md", "backend-implementer.md", "frontend-implementer.md")

ASK = "Put the `anti-patterns` questions to each behaviour before its RED test"

# agent -> (section the pointer sits in, the pointer sentence)
POINTERS = {
    "implementer.md": (
        "Match the codebase",
        "**Ask before you write.** %s." % ASK,
    ),
    "backend-implementer.md": (
        "Reuse before you write",
        "%s; on this surface start with stopping halfway and the second writer." % ASK,
    ),
    "frontend-implementer.md": (
        "Reuse before you write",
        "%s; on this surface start with what the server actually sends, "
        "and who triggers each control." % ASK,
    ),
}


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


def step_zero(text):
    return flat(re.search(r"\*\*Step 0\*\*.*?\n\n", text, re.S).group(0))


def section(text, heading):
    return flat(text.split("\n## %s\n" % heading, 1)[1].split("\n## ", 1)[0])


class AntiPatternWriters(unittest.TestCase):
    def test_writers_declare_the_skill_and_load_it_at_step_0(self):
        for name in IMPLEMENTERS:
            with self.subTest(agent=name):
                text = read(name)
                self.assertIn("anti-patterns", skills(text))
                self.assertIn("`anti-patterns`", step_zero(text))

    def test_writers_ask_before_each_red_test(self):
        for name, (heading, sentence) in POINTERS.items():
            with self.subTest(agent=name):
                self.assertIn(sentence, section(read(name), heading))

    def test_implementer_counts_five_forced_skills(self):
        paragraph = step_zero(read("implementer.md"))
        self.assertIn("Those five apply to every change", paragraph)
        self.assertIn("what you ask before you write", paragraph)

    def test_implementer_loads_backend_discipline_only_for_server_work(self):
        text = read("implementer.md")
        self.assertIn(
            "\n| `backend-discipline` | the change is server-side: a request handler, "
            "job, queue consumer, payment or external call, query or migration, "
            "whatever folder it is in |\n",
            text,
        )
        self.assertNotIn("backend-discipline", skills(text))

    def test_earlier_wording_is_still_there(self):
        kept = {
            "implementer.md": (
                "`ui-layout`", "`architecture-discipline`", "`Reuse:`",
                "`Rendered:`", "`Screen job:`", "screen-composition.md",
            ),
            "backend-implementer.md": (
                "`architecture-discipline`", "`Reuse:`",
                "Reuse what the project shares",
            ),
            "frontend-implementer.md": (
                "`ui-layout`", "`architecture-discipline`", "`Reuse:`",
                "`Rendered:`", "`Screen job:`", "screen-composition.md",
                "Reuse what the project shares",
            ),
        }
        for name, phrases in kept.items():
            text = flat(read(name))
            for phrase in phrases:
                with self.subTest(agent=name, phrase=phrase):
                    self.assertIn(phrase, text)


if __name__ == "__main__":
    unittest.main()

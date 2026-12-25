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


def agent(name):
    return read("agents", name + ".md")


def frontmatter_skills(name):
    frontmatter = agent(name).split("---\n", 2)[1]
    block = re.search(r"^skills:\n((?:[ \t]+- .*\n)*)", frontmatter, re.M)
    return re.findall(r"- (\S+)", block.group(1))


def step_zero(name):
    return " ".join(flat(p) for p in re.split(r"\n\s*\n", agent(name)) if "Skill tool" in p)


def severity():
    return section(agent("reviewer"), "Severity")


def blocking_item():
    return flat(severity().split("- **Should fix**")[0])


def name_paragraph():
    """The Severity paragraph that follows the Boundary bullet."""
    after = severity().split("- **Boundary**")[1]
    found = [flat(p) for p in re.split(r"\n\s*\n", after) if "anti-pattern's name" in flat(p)]
    return found[0] if found else ""


class Loads(unittest.TestCase):
    def test_each_role_declares_and_loads_the_skill(self):
        for name in ("debugger", "reviewer", "planner"):
            with self.subTest(agent=name):
                self.assertIn("anti-patterns", frontmatter_skills(name))
                self.assertIn("`anti-patterns`", step_zero(name))

    def test_planner_stays_read_only(self):
        self.assertIn("\ndisallowedTools: Edit, Write, NotebookEdit\n", agent("planner"))


class Debugger(unittest.TestCase):
    def test_questions_the_cause_and_the_fix_before_fixing(self):
        body = flat(section(agent("debugger"), "Fix the mechanism, not the symptom"))
        self.assertIn("Before fixing, put the `anti-patterns` questions to the cause and to your fix", body)
        self.assertIn("a second path or copy with the same defect belongs in the report", body)


class Reviewer(unittest.TestCase):
    def test_all_five_stay_forced(self):
        self.assertIn("All five stay forced", step_zero("reviewer"))

    def test_correctness_searches_with_the_questions(self):
        axis = section(agent("reviewer"), "Review on three axes")
        item = flat(axis.split("**Correctness**")[1].split("\n2. ")[0])
        self.assertIn("Search with the `anti-patterns` questions", item)
        self.assertIn("they say where to look, not what is wrong", item)

    def test_a_name_sets_no_severity(self):
        paragraph = name_paragraph()
        self.assertIn("name sets no severity", paragraph)
        self.assertIn("blocks only through the defect it causes", paragraph)
        self.assertIn("the failing input or path and the wrong result", paragraph)
        self.assertIn("takes\nthat defect's severity".replace("\n", " "), " ".join(paragraph.split()))
        self.assertIn("breakage that would stay green", " ".join(paragraph.split()))
        self.assertIn("cites the rule", " ".join(paragraph.split()))
        self.assertIn("Without the failing input or path it is not a correctness finding", paragraph)
        self.assertIn("names the cost it has today", paragraph)
        self.assertIn("are Should fix or Consider", " ".join(paragraph.split()))
        self.assertIn("is not reported", " ".join(paragraph.split()))
        self.assertNotIn("Without that it is Should fix or Consider", paragraph)
        self.assertIn("A rule already listed as Blocking stays Blocking", paragraph)

    def test_blocking_bullet_does_not_name_anti_patterns(self):
        self.assertIn("**Blocking**", blocking_item())
        self.assertNotIn("anti-pattern", blocking_item().lower())

    def test_existing_reuse_layout_and_fit_wording_stays(self):
        body = flat(agent("reviewer"))
        for phrase in (
            "search outside the diff",
            "`Reuse check:`",
            "`Rendered:` row",
            "fit check",
            "`Screen job:` row",
            "failed **must** line",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, body)


class Planner(unittest.TestCase):
    def test_names_the_failure_path_and_the_second_writer(self):
        duties = flat(section(agent("planner"), "What you do"))
        item = duties.split("10. ")[1] if "10. " in duties else ""
        self.assertIn("Name the failure path and the second writer", item)
        self.assertIn("a side effect that can be left half done", item)
        self.assertIn("state that something else writes or copies", item)
        self.assertIn("say which, how it is handled and which test shows it", item)
        self.assertIn("(`anti-patterns`)", item)
        self.assertIn("A step with neither says nothing", item)


if __name__ == "__main__":
    unittest.main()

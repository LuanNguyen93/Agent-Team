import json
import os
import re
import unittest

from _load import ROOT


# What every "duplicate once" mention must say: it covers look-alikes only.
LOOKALIKE_ONLY = (
    r"only to code that looks alike but does a different job; "
    r"code that does the same job is used, extended, or moved to the shared place"
    r".{0,40}`code-navigation`, Reuse what the project shares"
)


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def flat(text):
    """Collapse line wraps so a phrase is found wherever the prose breaks."""
    return " ".join(text.split())


def section(text, heading):
    m = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(heading), text, re.M | re.S)
    return m.group(1) if m else ""


def shape(contracts, heading):
    m = re.search(r"```\n(.*?)\n```", section(contracts, heading), re.S)
    return m.group(1) if m else ""


class ReuseDoctrine(unittest.TestCase):
    def doctrine(self):
        body = section(read("skills", "code-navigation", "SKILL.md"), "Reuse what the project shares")
        self.assertTrue(body, "no 'Reuse what the project shares' section in code-navigation")
        return body

    def test_order(self):
        self.assertRegex(flat(self.doctrine()), r"\*\*Use\*\*.*\*\*Extend\*\*.*\*\*Create\*\*")

    def test_cost(self):
        body = flat(self.doctrine())
        self.assertIn("nothing new", body)
        self.assertIn("never permits a second copy", body)

    def test_trigger_covers_inline_work(self):
        body = flat(self.doctrine())
        self.assertIn("what the code does, inline included", body)
        self.assertIn("markup or a control", body)
        ref = flat(read("skills", "code-navigation", "references", "reuse.md"))
        self.assertIn("inline code included", ref)
        self.assertNotIn("Only for the kinds your change adds", ref)

    def test_nothing_new_is_defined(self):
        self.assertRegex(flat(self.doctrine()), r"`Reuse: nothing new` means.{0,200}writes none of the kinds above")

    def test_unshared_code_is_covered(self):
        body = flat(self.doctrine())
        self.assertIn("shared or not", body)
        self.assertIn("Do not copy code that does the same job", body)
        self.assertIn("move it to the shared place", body)

    def test_lacking_is_not_a_reason_to_create(self):
        self.assertRegex(flat(self.doctrine()), r'"It lacks X".{0,120}reasons to extend, not to create')

    def test_scope_conflict_is_handed_back(self):
        body = flat(self.doctrine())
        self.assertIn("do not copy it", body)
        self.assertIn("hand it back", body)

    def test_blocked_work_is_not_worked_around(self):
        paragraphs = [flat(p) for p in self.doctrine().split("\n\n")]
        scope = [p for p in paragraphs if p.startswith("If what you would extend or move")]
        self.assertEqual(len(scope), 1)
        self.assertIn("do not work around it", scope[0])
        self.assertNotIn("compose", scope[0].lower())
        ref = flat(read("skills", "code-navigation", "references", "reuse.md"))
        self.assertIn("do not work around it", ref)

    def test_copy_is_defined(self):
        self.assertIn("does the same job and would change for the same reason", flat(self.doctrine()))

    def test_service_kind_is_a_client_or_wrapper(self):
        body = flat(self.doctrine())
        self.assertIn("a client or wrapper for a service", body)
        self.assertNotIn("a call to a service", body)

    def test_suggested_entry_names_its_report(self):
        ref = flat(read("skills", "code-navigation", "references", "reuse.md"))
        self.assertRegex(ref, r"`Suggested shared entry:`.{0,100}the implementer's or debugger's report")

    def test_feature_folder_is_not_shared(self):
        self.assertIn("not inside a single feature's folder", flat(self.doctrine()))

    def test_sonar_names_the_exception(self):
        text = flat(read("skills", "quality-gates", "references", "sonarqube.md"))
        self.assertRegex(text, r'"duplicate once, abstract on the third".{0,200}' + LOOKALIKE_ONLY)

    def test_schema(self):
        ref = read("skills", "code-navigation", "references", "reuse.md")
        blocks = re.findall(r"```json\n(.*?)\n```", ref, re.S)
        self.assertEqual(len(blocks), 1)
        entries = json.loads(blocks[0])["shared"]
        self.assertTrue(entries)
        for entry in entries:
            self.assertEqual(sorted(entry), ["holds", "path"])
            self.assertNotIn("*", entry["path"])
        self.assertIn("Absent means unknown", flat(ref))

    def test_duplicate_once(self):
        text = flat(read("skills", "architecture-discipline", "SKILL.md"))
        self.assertRegex(text, r"Duplicate once and wait.{0,200}" + LOOKALIKE_ONLY)

    def test_duplicate_once_in_the_doctrine(self):
        self.assertIn("looks alike but does a different job", flat(self.doctrine()))

    def test_contract_rows(self):
        contracts = read("skills", "handoff-contract", "references", "role-contracts.md")
        for heading in (
            "planner → implementer",
            "planner → backend-implementer + frontend-implementer",
            "implementer (or either split implementer) → qa-verifier, reviewer",
        ):
            self.assertRegex(shape(contracts, heading), re.compile(r"^Reuse:\s", re.M), heading)
        self.assertRegex(shape(contracts, "reviewer → user"), re.compile(r"^Reuse check:\s", re.M))
        self.assertNotIn("Reusing:", contracts)


if __name__ == "__main__":
    unittest.main()

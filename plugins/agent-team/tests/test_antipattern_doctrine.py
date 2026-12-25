"""Questions asked while writing, and a lookup of named anti-patterns.

These tests pin wording and pointers only; they cannot show that an agent
behaves differently.
"""

import glob
import os
import re
import unittest

from _load import ROOT


SKILL = ("skills", "anti-patterns", "SKILL.md")
LOOKUP = ("skills", "anti-patterns", "references", "lookup.md")

# One key phrase per question, in order.
QUESTIONS = (
    "stops halfway",
    "Who else writes this",
    "actually send",
    "test green",
    "Who triggers this",
    "How many times",
    "harder to change",
)

# Area heading -> entries that must be named under it.
AREAS = {
    "Failure paths": (
        "Orphaned hold",
        "False rollback report",
        "Success on failure",
        "Swallowed error",
    ),
    "Concurrency": (
        "Check-then-act",
        "Unmapped conflict",
        "Retry doubles the effect",
        "Loser overwrites winner",
        "Lost update",
        "Stale recipient",
    ),
    "Parallel paths and parity": (
        "Bypass path",
        "Lenient double",
        "Preview differs from apply",
        "Mirrored list",
        "Copied knowledge",
    ),
    "Contracts": (
        "Stricter reader",
        "Wrong envelope",
        "Drifted validator",
        "Silent breaking change",
    ),
    "State and effects": (
        "Stale seed",
        "Stale fallback",
        "Self-triggering effect",
        "One listener per instance",
    ),
    "Wiring": ("Dead control", "One-sided limit"),
    "Tests": ("Tautology", "Encoded bug", "Mocked subject", "Hollow stub"),
    "Configuration and lists": (
        "Added here, not applied there",
        "Replay narrows",
        "Unsafe migration",
    ),
    "Security, types and data access": (
        "Unchecked object",
        "Silenced type",
        "Rebuilt every time",
        "Query in a loop",
    ),
    "Abstraction and cost": (
        "Speculative structure",
        "Growing conditional",
        "Hidden quadratic",
    ),
}

# (skill, file inside it, heading the lookup cites)
POINTERS = (
    ("backend-discipline", "SKILL.md", "Production Epistemology"),
    ("backend-discipline", "SKILL.md", "Transactions"),
    ("backend-discipline", "SKILL.md",
     "Anything that can be retried must be idempotent"),
    ("backend-discipline", "SKILL.md", "Contracts"),
    ("backend-discipline", "SKILL.md", "The trust boundary is the server"),
    ("backend-discipline", "references/migrations.md", None),
    ("architecture-discipline", "SKILL.md", "Right-size it"),
    ("architecture-discipline", "SKILL.md", "Design patterns are applied"),
    ("architecture-discipline", "SKILL.md", "State the cost of every algorithm"),
    ("database-architecture", "SKILL.md",
     "Concurrency, Reservation Leases & Transactional Outbox"),
    ("database-architecture", "SKILL.md",
     "ORM & Data-Access Layer Engineering"),
    ("react-performance", "references/hooks.md",
     "useEffect is for external synchronisation"),
    ("react-performance", "references/hooks.md", "Dependency arrays"),
    ("react-performance", "references/data-fetching.md", "Client-side data"),
    ("code-navigation", "SKILL.md", "Reuse what the project shares"),
    ("security-discipline", "SKILL.md", "Authorisation"),
    ("typescript-discipline", "SKILL.md", "Core Rules"),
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


def frontmatter(key):
    block = read(*SKILL).split("---")[1]
    m = re.search(r"(?m)^%s: (.*)$" % key, block)
    return m.group(1).strip() if m else ""


class Skill(unittest.TestCase):
    def body(self, heading):
        found = section(read(*SKILL), heading)
        self.assertTrue(found, "missing section: " + heading)
        return found

    def test_name_and_listing_budget(self):
        self.assertEqual(frontmatter("name"), "anti-patterns")
        description = frontmatter("description")
        when = frontmatter("when_to_use")
        self.assertTrue(description and when)
        self.assertLessEqual(len(description) + len(when), 1536)

    def test_stays_short(self):
        self.assertLessEqual(len(read(*SKILL).splitlines()), 60)

    def test_seven_questions_in_order(self):
        ask = self.body("Ask before writing")
        items = re.findall(r"(?ms)^\d\. (.*?)(?=^\d\. |^\s*$)", ask)
        self.assertEqual(len(items), len(QUESTIONS))
        for phrase, item in zip(QUESTIONS, items):
            self.assertIn(phrase, flat(item))

    def test_questions_reach_the_repeated_defects(self):
        ask = self.body("Ask before writing")
        items = [flat(i) for i in re.findall(r"(?ms)^\d\. (.*?)(?=^\d\. |^\s*$)", ask)]
        for number, phrase in (
            (1, "or a step that fails and nobody checks"),
            (2, "What other list, registry or manifest must name this?"),
            (4, "Name the most likely wrong implementation, then make the test fail on it"),
        ):
            with self.subTest(question=number):
                self.assertIn(phrase, items[number - 1])

    def test_cost_and_what_an_answer_leads_to(self):
        ask = flat(self.body("Ask before writing"))
        self.assertIn("A one-line change usually touches one or none", ask)
        for term in ("failing test", "`tdd-discipline`", "under Open", "`[assumed]`"):
            self.assertIn(term, ask)

    def test_guards_against_false_findings(self):
        excluded = flat(self.body("What is not an anti-pattern"))
        for term in ("Idiom", "trade-off", "`code-navigation`", "not evidence"):
            self.assertIn(term, excluded)

    def test_existing_code_does_not_excuse_a_defect(self):
        excluded = flat(self.body("What is not an anti-pattern"))
        self.assertIn("this codebase's conventions of style, naming and structure", excluded)
        self.assertIn("A defect repeated from existing code is still a defect", excluded)
        self.assertNotIn("the way this codebase already does it", excluded)
        self.assertIn("a structural claim names its present cost", excluded)

    def test_look_up(self):
        look = flat(self.body("Look up"))
        for term in (
            "`references/lookup.md`",
            "${CLAUDE_PLUGIN_ROOT}/stacks/<stack>.md",
            "Things to check in review on this stack",
            "`CLAUDE.md`",
            "Open the family that matches the question you could not answer",
        ):
            self.assertIn(term, look)
        # The project config has no field that holds a rule.
        self.assertNotIn(".agent-team.json", read(*SKILL))

    def test_every_stack_profile_has_the_cited_section(self):
        profiles = glob.glob(os.path.join(ROOT, "stacks", "*.md"))
        self.assertTrue(profiles)
        for path in profiles:
            with open(path, encoding="utf-8") as fh:
                self.assertRegex(
                    fh.read(), r"(?m)^## Things to check in review on this stack$", path)


class Lookup(unittest.TestCase):
    def test_header_says_how_to_pick_and_when_to_skip(self):
        header = flat(read(*LOOKUP).split("\n## ")[0])
        self.assertIn("Open the family that matches the question you could not answer", header)
        self.assertIn("Skip it on a one-line change.", header)

    def test_rebuilt_every_time_spares_per_request_state(self):
        area = section(read(*LOOKUP), "Security, types and data access")
        entry = flat(area.split("*Rebuilt every time*")[1].split("\n- ")[0])
        for term in ("user, tenant, request or transaction state",
                     "request, session or tenant key", "other users share unkeyed"):
            self.assertIn(term, entry)

    def test_areas_name_their_entries(self):
        text = read(*LOOKUP)
        for area, entries in AREAS.items():
            found = flat(section(text, area))
            self.assertTrue(found, "missing area: " + area)
            for entry in entries:
                self.assertIn("*%s*" % entry, found, area)

    def test_every_entry_has_a_fix_or_an_owner(self):
        entries = re.findall(r"(?ms)^- (.*?)(?=^- |^## |\Z)", read(*LOOKUP))
        self.assertTrue(entries)
        for entry in entries:
            self.assertRegex(flat(entry), r"Fix:|[Ss]ee `")

    def test_pointers_name_headings_that_exist(self):
        lookup = flat(read(*LOOKUP))
        for skill, filename, heading in POINTERS:
            self.assertIn("`%s`" % skill, lookup)
            target = read("skills", skill, *filename.split("/"))
            if filename != "SKILL.md":
                self.assertIn("`%s`" % filename, lookup)
            if heading:
                self.assertIn(heading, lookup)
                self.assertRegex(
                    target,
                    r"(?m)^#{1,3} (?:\d+\. )?%s" % re.escape(heading),
                    "%s/%s" % (skill, filename))


if __name__ == "__main__":
    unittest.main()

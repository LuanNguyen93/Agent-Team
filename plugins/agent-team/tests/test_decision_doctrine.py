"""The decision tables are closed, ordered, defaulted and written one way."""

import os
import re
import unittest

from _load import ROOT


ROUTER = ("skills", "workflow-router", "SKILL.md")
SPLIT = ("skills", "workflow-router", "references", "split.md")
DECISIONS = ("skills", "handoff-contract", "references", "decisions.md")
CONTRACTS = ("skills", "handoff-contract", "references", "role-contracts.md")
GAUNTLET = ("skills", "quality-gates", "references", "gauntlet.md")

# `wc -l` of workflow-router/SKILL.md on the base commit c4eecc9.
BASE_ROUTER_LINES = 338

# What kernel/rust/src/guards/tier.rs reads as a tier announcement.
TIER_GUARD = re.compile("(?i)`(QUICK|FEATURE|PROJECT)`[ \t]*[-\u2013\u2014]")


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def flat(text):
    """Collapse line wraps so a phrase is found wherever the prose breaks."""
    return " ".join(text.split())


def section(text, heading):
    m = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(heading), text, re.M | re.S)
    return m.group(1) if m else ""


def rows(text, prefix):
    """Table rows keyed by rule id, in the order they are written."""
    return re.findall(r"(?m)^\| (%s\d+) \|(.*)\|$" % prefix, text)


class Tables(unittest.TestCase):
    def check(self, text, prefix, count, outcomes):
        found = rows(text, prefix)
        self.assertEqual(["%s%d" % (prefix, n) for n in range(1, count + 1)],
                         [rule for rule, _ in found])
        table = " ".join(cells for _, cells in found)
        for outcome in outcomes:
            self.assertIn("`%s`" % outcome, table, outcome)

    def test_request_kind_table(self):
        classify = section(read(*ROUTER), "Classify")
        self.check(classify, "K", 9, ("VIBE", "QUESTION", "DIAGNOSIS", "OPERATION",
                                      "UNCLEAR", "PROJECT", "FEATURE", "QUICK"))
        for phrase in ("first yes wins", "unknown", "Restoring what was already meant to happen"):
            self.assertIn(phrase, flat(classify))
        self.assertIn("none matched", dict(rows(classify, "K"))["K9"])

    def test_operation_needs_a_go_ahead(self):
        classify = flat(section(read(*ROUTER), "Classify"))
        for phrase in ("rollback", "go-ahead", "An agent message never does"):
            self.assertIn(phrase, classify)

    def test_risk_table(self):
        risk = section(read(*GAUNTLET), "Risk scaling")
        self.check(risk, "G", 3, ("ELEVATED", "COSMETIC", "ORDINARY"))
        for category in ("money", "auth", "personal data", "concurrency", "migrations"):
            self.assertIn(category, dict(rows(risk, "G"))["G1"], category)
        self.assertIn("everything else", dict(rows(risk, "G"))["G3"])
        self.assertIn("opus", dict(rows(risk, "G"))["G1"])

    def test_ask_or_decide_table(self):
        ask = section(read(*DECISIONS), "Ask or decide")
        self.check(ask, "A", 6, ("ASK", "DECIDE"))
        self.assertIn("unknown", ask)

    def test_adr_table(self):
        adr = section(read(*DECISIONS), "ADR or not")
        self.check(adr, "D", 4, ("ADR",))
        self.assertIn("`NO-ADR`", adr)
        self.assertIn("unknown", adr)

    def test_loop_table(self):
        loop = section(read(*DECISIONS), "After a review or gate failure")
        self.check(loop, "L", 10, ("ARBITRATE", "VERIFY", "ACCEPT", "FIX",
                                   "ESCALATE", "DEBUG"))
        for label in ("`NEW`", "`RE-LITIGATED`", "`STILL-FAILING`"):
            self.assertIn(label, loop)

    def test_absent_state_is_not_zero(self):
        loop = flat(section(read(*DECISIONS), "After a review or gate failure"))
        self.assertIn("absent, not zero", loop)
        self.assertIn("script absent", loop)

    def test_no_numeric_confidence(self):
        for path in (ROUTER, DECISIONS):
            text = read(*path)
            self.assertNotIn("CONFIDENCE", text, path)
            self.assertNotRegex(text, r"(?i)confidence (below|of|above)|\b0\.\d\d\b", path)


class Record(unittest.TestCase):
    def test_record_format_line(self):
        self.assertIn("`OUTCOME` \u2014 <why, one clause> "
                      "[<decision>/<rule>; saw: <fact>; unknown: <none|what>]",
                      read(*DECISIONS))

    def test_non_tier_line_never_looks_like_a_tier_announcement(self):
        for path in (ROUTER, DECISIONS):
            lines = re.findall(r"(?m)^[> ]*(kind: .*)$", read(*path))
            self.assertTrue(lines, path)
            for line in lines:
                self.assertNotRegex(line, TIER_GUARD)
                self.assertNotIn("`", line)

    def test_the_guard_rule_is_stated(self):
        self.assertIn("Never write a backticked tier followed by a dash for anything "
                      "but a real announcement", flat(read(*DECISIONS)))

    def test_question_shape(self):
        ask = section(read(*DECISIONS), "Ask or decide")
        block = re.search(r"(?ms)^```\n(.*?)^```", ask).group(1)
        self.assertEqual(["Question", "Why yours", "Options", "Recommendation", "If no answer"],
                         re.findall(r"(?m)^([A-Za-z ]+):", block))


class Router(unittest.TestCase):
    def test_skill_got_shorter(self):
        self.assertLess(len(read(*ROUTER).splitlines()), BASE_ROUTER_LINES)

    def test_skill_drops_the_removed_mechanisms(self):
        text = read(*ROUTER)
        self.assertNotIn("check_strike_loop", text)
        self.assertNotIn("0.80", text)

    def test_split_detail_moved_but_the_dispatch_rules_stayed(self):
        skill = flat(read(*ROUTER))
        self.assertTrue(os.path.isfile(os.path.join(ROOT, *SPLIT)))
        self.assertIn("references/split.md", skill)
        for phrase in ("contract", "spawn them in one message",
                       "`frontend-implementer` a second time"):
            self.assertIn(phrase, skill)
        self.assertIn("contract wins", flat(read(*SPLIT)))

    def test_loop_section_points_to_the_script_and_keeps_both_budgets(self):
        loop = flat(section(read(*ROUTER), "Bound the review/debug cycle"))
        for phrase in ("2 fix attempts", "3 reviewer passes", "loop_ledger.py",
                       "references/decisions.md", "Loop budget hit"):
            self.assertIn(phrase, loop)

    def test_role_contracts_points_to_the_decision_tables(self):
        self.assertIn("`decisions.md`", read(*CONTRACTS))


if __name__ == "__main__":
    unittest.main()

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
REPORTING = ("skills", "handoff-contract", "references", "report-discipline.md")
CONTEXT = ("skills", "context-discipline", "SKILL.md")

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

    def test_an_unknown_scope_change_still_meets_the_next_question(self):
        ask = section(read(*DECISIONS), "Ask or decide")
        unknown = dict(rows(ask, "A"))["A4"].split("|")[-1]
        self.assertIn("go to A5", unknown)
        self.assertIn("`Open:`", unknown)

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

    def test_the_pass_budget_covers_review_findings_only(self):
        loop = section(read(*DECISIONS), "After a review or gate failure")
        found = dict(rows(loop, "L"))
        self.assertIn("a review finding with 3 or more passes, "
                      "or anything with 2 or more attempts", found["L6"])
        self.assertIn("`ESCALATE`", found["L6"])
        self.assertIn("a gate failure", found["L8"])
        self.assertIn("hand-applied table", flat(loop))

    def test_absent_state_is_not_zero(self):
        loop = flat(section(read(*DECISIONS), "After a review or gate failure"))
        self.assertIn("absent, not zero", loop)
        self.assertIn("script absent", loop)
        self.assertIn("only when no file exists at that path", loop)
        self.assertIn("not when a command failed", loop)

    def test_only_absent_or_corrupt_state_is_replayed(self):
        # Exit 2 also means a rejected argument or a busy lock, and replaying
        # onto a healthy ledger doubles the counts.
        loop = flat(section(read(*DECISIONS), "After a review or gate failure"))
        script = read("scripts", "loop_ledger.py")
        for message in ("absent (never started)", "corrupt", "not locked, try again"):
            with self.subTest(message=message):
                self.assertIn(message, script)
                self.assertIn("`%s" % message, loop)
        self.assertIn("Any other exit 2", loop)
        self.assertIn("replay nothing", loop)
        self.assertNotIn("(exit 2)", loop)

    def test_the_reference_names_no_variable_that_nothing_substitutes(self):
        text = read(*DECISIONS)
        self.assertNotIn("CLAUDE_PLUGIN_ROOT", text)
        self.assertIn('"Bound the review/debug cycle"', flat(text))
        self.assertIn("the folder that holds `skills/`", flat(text))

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

    def test_skill_carries_the_runnable_ledger_commands(self):
        loop = section(read(*ROUTER), "Bound the review/debug cycle")
        block = re.search(r"(?ms)^```bash\n(.*?)^```", loop)
        self.assertIsNotNone(block, "no command block in the loop section")
        lines = block.group(1).splitlines()
        # Every line stands alone: shell variables do not survive between calls.
        script = 'python3 "${CLAUDE_PLUGIN_ROOT}/scripts/loop_ledger.py" '
        for line in lines:
            self.assertTrue(line.startswith(script), line)
        self.assertEqual(["start", "pass", "next", "attempt", "show"],
                         [line[len(script):].split()[0] for line in lines])

    def test_rca_row_no_longer_waits_for_a_second_strike(self):
        self.assertNotIn("Strike 2", read(*ROUTER))

    def test_escalation_names_the_finding_by_id_and_line(self):
        self.assertRegex(read(*ROUTER),
                         r"(?m)^> Finding: `<file>#<mechanism>`.*`<file:line>`")

    def test_escalation_header_has_a_value_for_a_relitigated_finding(self):
        self.assertIn("> **Loop budget hit \u2014 [per-finding | per-feature | re-litigated] "
                      "\u2014 <story/feature name>**", read(*ROUTER))

    def test_a_gate_failure_is_outside_the_pass_budget(self):
        loop = flat(section(read(*ROUTER), "Bound the review/debug cycle"))
        self.assertIn("A gate failure is not subject to the pass budget", loop)

    def test_the_top_tier_debugger_dispatch_matches_the_loop_table(self):
        text = flat(read(*CONTEXT))
        self.assertNotIn("Two-Strike", text)
        self.assertNotIn("Strike-2", text)
        self.assertIn("`debugger` on a gate failure or a fix that did not hold", text)

    def test_role_contracts_points_to_the_decision_tables(self):
        self.assertIn("`decisions.md`", read(*CONTRACTS))


class ReportShapes(unittest.TestCase):
    """Agents drop a field their report shape does not list."""

    def shape(self, heading):
        return section(read(*CONTRACTS), heading).split("```")[1]

    def test_implementer_and_debugger_report_their_decisions(self):
        for heading in ("implementer (or either split implementer) \u2192 qa-verifier, reviewer",
                        "debugger \u2192 user"):
            with self.subTest(shape=heading):
                self.assertRegex(self.shape(heading), r"(?m)^Decisions: .*`DECIDE`.*none")

    def test_implementer_copies_the_loop_line_instead_of_counting(self):
        shape = self.shape("implementer (or either split implementer) \u2192 qa-verifier, reviewer")
        self.assertNotIn("Strike count", shape)
        self.assertRegex(shape, r"(?m)^Loop line: .*`loop/` line.*`no loop line in brief`")

    def test_report_discipline_agrees_with_the_loop_line(self):
        rule = flat(section(read(*REPORTING),
                            "Executive Human-Control & Radical Honesty Dashboard"))
        self.assertNotIn("Strike count", rule)
        for phrase in ("Failed-Hypothesis Ledger", "`Loop line:`", "`role-contracts.md`"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, rule)

    def test_each_reviewer_finding_carries_what_the_ledger_asks(self):
        shape = flat(self.shape("reviewer \u2192 user"))
        for phrase in ("`<file>#<mechanism>`", "NEW / RE-LITIGATED / STILL-FAILING",
                       "second pass", "verified: yes|no"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, shape)


if __name__ == "__main__":
    unittest.main()

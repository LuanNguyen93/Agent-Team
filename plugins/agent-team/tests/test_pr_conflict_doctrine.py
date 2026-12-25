"""Work is cut into pull requests that do not collide, and repaired when they do."""

import os
import re
import unittest

from _load import ROOT


SKILL = ("skills", "parallel-work", "SKILL.md")
PLAN = ("skills", "parallel-work", "references", "plan-prs.md")
REPAIR = ("skills", "parallel-work", "references", "merge-repair.md")
CONTRACTS = ("skills", "handoff-contract", "references", "role-contracts.md")
SPLIT = ("skills", "workflow-router", "references", "split.md")
PLANNER = ("agents", "planner.md")
SHIP = ("commands", "ship.md")


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def flat(text):
    """Collapse line wraps so a phrase is found wherever the prose breaks."""
    return " ".join(text.split())


def section(text, heading):
    m = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(heading), text, re.M | re.S)
    return m.group(1) if m else ""


class Phrases(unittest.TestCase):
    def assertPhrases(self, text, *phrases):
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)


class Skill(Phrases):
    def test_references_exist_and_are_linked(self):
        skill = read(*SKILL)
        for path in (PLAN, REPAIR):
            with self.subTest(path=path[-1]):
                self.assertTrue(os.path.isfile(os.path.join(ROOT, *path)))
                self.assertIn("references/" + path[-1], skill)

    def test_the_new_triggers_are_listed(self):
        when = re.search(r"(?m)^when_to_use:\s*(.*)$", read(*SKILL)).group(1)
        self.assertPhrases(when, "planning how to split work into PRs", "a PR reports conflicts")

    def test_the_skill_names_the_repair_command_and_who_opens(self):
        self.assertPhrases(flat(read(*SKILL)), "`/agent-team:sync-prs`",
                           "Subagents do not open PRs")

    def test_references_name_no_variable_that_nothing_substitutes(self):
        for path in (PLAN, REPAIR):
            with self.subTest(path=path[-1]):
                self.assertNotIn("CLAUDE_PLUGIN_ROOT", read(*path))

    def test_the_repair_page_says_which_lines_the_user_decides(self):
        # An agent runs the script through the skill and never sees the command.
        part = flat(section(read(*REPAIR), "Two lines are the user's call"))
        self.assertPhrases(part, "Both exit 3", "`parent-reverted`", "`confirm:`",
                           "do nothing to that PR until the user answers")

    def test_both_skills_name_the_script_an_agent_runs(self):
        # The slash command disables model invocation: only a user can run it.
        for path in (SKILL, ("skills", "pr-create", "SKILL.md")):
            with self.subTest(path=path[1]):
                self.assertPhrases(read(*path), '"${CLAUDE_PLUGIN_ROOT}/scripts/pr-sync.sh"',
                                   "/agent-team:sync-prs")


class CuttingWork(Phrases):
    def test_four_questions_in_order_with_their_outcomes(self):
        cut = section(read(*PLAN), "Cut the work")
        self.assertIn("first yes wins", flat(cut))
        items = re.findall(r"(?ms)^(\d)\. (.*?)(?=^\d\. |^\s*$)", cut)
        self.assertEqual(["1", "2", "3", "4"], [n for n, _ in items])
        expected = (("contract", "**One PR**"),
                    ("need A's code", "**Stack**"),
                    ("same file", "**One PR**"),
                    ("Otherwise", "**Independent PRs**"))
        for (number, body), (question, outcome) in zip(items, expected):
            with self.subTest(question=number):
                self.assertIn(question, flat(body))
                self.assertIn(outcome, flat(body))

    def test_defaults(self):
        self.assertPhrases(flat(read(*PLAN)), "One feature is one PR", "at most 3 deep",
                           "Subagents do not open PRs", "the dispatcher integrates",
                           "`Merge after #n`", "`Independent`")

    def test_hot_files_are_named_found_and_handled(self):
        hot = section(read(*PLAN), "Hot files")
        self.assertIn("git log -200 --no-merges --name-only --pretty=format: origin/<base>", hot)
        kinds = ("Lockfile", "Numbered migration", "Route or dependency-injection registry",
                 "Barrel index", "Translation catalogue", "Deploy list", "Version", "Count")
        rows = dict(re.findall(r"(?m)^\| ([^|]+?) \| ([^|]+?) \|$", hot))
        for kind in kinds:
            with self.subTest(kind=kind):
                self.assertTrue([name for name in rows if name.startswith(kind)], kind)


class MergeRules(Phrases):
    """The owner's decisions, stated as rules."""

    def test_how_each_pr_is_merged(self):
        self.assertPhrases(flat(read(*PLAN)),
                           "Independent PRs may be squash-merged",
                           "merged with a merge commit, bottom first",
                           "Squashing a stacked parent makes the child conflict until it is synced",
                           'Avoid "rebase and merge"')

    def test_a_conflicting_pr_is_not_opened_without_an_order(self):
        self.assertPhrases(flat(read(*PLAN)),
                           "Opening a PR that conflicts with an open one is blocked",
                           "`pr-create.sh --after <n>`")

    def test_what_an_agent_may_do_after_a_sync(self):
        may = flat(section(read(*REPAIR), "Who does what"))
        self.assertPhrases(may, "ordinary push",
                           "once the parent is confirmed merged",
                           "never merges a PR or force-pushes",
                           "the user's own merge rule",
                           "never pushes")


class Repair(Phrases):
    def test_the_table_covers_every_case(self):
        table = section(read(*REPAIR), "Resolve by kind")
        rows = dict(re.findall(r"(?m)^\| ([^|]+?) \| ([^|]+?) \|$", table))
        for case, action in (("Both added list items", "keep both"),
                             ("Count or other derived value", "recompute"),
                             ("Lockfile or generated file", "generator"),
                             ("Migration number", "never edit a merged one"),
                             ("Version", "above the base's"),
                             ("Same logic changed two ways", "stop")):
            with self.subTest(case=case):
                self.assertIn(action, rows.get(case, ""))

    def test_a_semantic_clash_is_asked_in_the_one_question_shape(self):
        self.assertPhrases(flat(read(*REPAIR)), "`handoff-contract` → `references/decisions.md`",
                           "question shape")

    def test_a_clash_git_merges_cleanly_is_looked_for(self):
        clean = flat(section(read(*REPAIR), "A clean merge can still be wrong"))
        self.assertPhrases(clean, "same version number", "hand-written count",
                           "after every merge", "recompute")

    def test_how_a_resolution_ends(self):
        self.assertPhrases(read(*REPAIR), "^<<<<<<< ", "git merge --abort")


class Wiring(Phrases):
    ROW = r"(?m)^PRs:\s+one / independent / stack - per PR: files, hot files, merge order$"

    def test_both_planner_shapes_carry_the_prs_row(self):
        for heading in ("planner → implementer",
                        "planner → backend-implementer + frontend-implementer"):
            with self.subTest(heading=heading):
                shape = section(read(*CONTRACTS), heading).split("```")[1]
                self.assertRegex(shape, self.ROW)

    def test_the_planner_points_at_the_cutting_reference_and_the_script(self):
        planner = read(*PLANNER)
        self.assertPhrases(planner,
                           "${CLAUDE_PLUGIN_ROOT}/skills/parallel-work/references/plan-prs.md",
                           '"${CLAUDE_PLUGIN_ROOT}/scripts/pr-sync.sh"',
                           "`PRs:`")

    def test_ship_checks_before_opening_and_syncs_after_merging(self):
        ship = flat(read(*SHIP))
        self.assertPhrases(ship, "`conflictsWithBase`",
                           '"${CLAUDE_PLUGIN_ROOT}/scripts/pr-sync.sh"')
        self.assertLess(ship.find("conflictsWithBase"), ship.find("pr-sync.sh"))

    def test_split_ships_both_halves_in_one_pr(self):
        self.assertPhrases(flat(read(*SPLIT)), "Both halves ship in one PR",
                           "neither half opens its own")


if __name__ == "__main__":
    unittest.main()

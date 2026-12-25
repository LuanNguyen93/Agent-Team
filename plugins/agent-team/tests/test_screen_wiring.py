"""The screen job reaches the report shapes, the router, the PRD and the skill listing."""

import os
import re
import unittest

from _load import ROOT


CONTRACTS = ("skills", "handoff-contract", "references", "role-contracts.md")
ROUTER = ("skills", "workflow-router", "SKILL.md")
PRD = ("skills", "artifact-templates", "references", "prd.md")
DESIGN = ("skills", "design-intelligence", "SKILL.md")


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def flat(text):
    """Collapse line wraps so a phrase is found wherever the prose breaks."""
    return " ".join(text.split())


def section(text, heading):
    m = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(heading), text, re.M | re.S)
    return m.group(1) if m else ""


class ReportShapes(unittest.TestCase):
    def row(self):
        shape = section(read(*CONTRACTS),
                        "implementer (or either split implementer) → qa-verifier, reviewer")
        found = re.search(r"(?m)^Rendered: .*\n(Screen job: .*)$", shape)
        self.assertIsNotNone(found, "no Screen job: row directly after Rendered:")
        return found.group(1)

    def test_screen_job_row_starts_with_the_module(self):
        self.assertIn("new or rearranged screens only - module, who, job, how often, where",
                      self.row())

    def test_screen_job_row_carries_the_evidence(self):
        row = self.row()
        for field in ("kind", "block order", "primary action", "rules with source",
                      "unknowns [assumed]"):
            self.assertIn(field, row, field)

    def test_screen_job_row_carries_steps_and_references(self):
        row = self.row()
        for field in ("steps", "references (or no reference seen)"):
            self.assertIn(field, row, field)

    def test_designer_screens_row_names_the_screen_job(self):
        shape = section(read(*CONTRACTS),
                        "ux-designer → implementer (or frontend-implementer, on a split)")
        row = re.search(r"(?m)^Screens: .*$", shape)
        self.assertIsNotNone(row)
        self.assertIn("screen job", row.group(0))


class RouterLookup(unittest.TestCase):
    def paragraph(self):
        route = section(read(*ROUTER), "Route")
        found = re.search(r"(?ms)^\*\*Current-product lookup\.\*\*.*?(?=\n\n|\Z)", route)
        self.assertIsNotNone(found, "no Current-product lookup paragraph under Route")
        return flat(found.group(0))

    def test_router_dispatches_the_researcher_by_the_reference(self):
        text = self.paragraph()
        for token in ("`researcher`", "`design-intelligence`",
                      "`references/screen-composition.md`"):
            self.assertIn(token, text)
        self.assertTrue(os.path.isfile(os.path.join(
            ROOT, "skills", "design-intelligence", "references", "screen-composition.md")))

    def test_lookup_covers_new_directions_and_kinds_but_not_quick_or_vibe(self):
        text = self.paragraph()
        for phrase in ("new visual direction", "kind of screen the product does not have yet",
                       "FEATURE included", "Not for QUICK or VIBE"):
            self.assertIn(phrase, text)

    def test_lookup_is_scoped_to_the_module_and_leaks_nothing(self):
        text = self.paragraph()
        for phrase in ("arrangement and conventions of this module's kind of screen",
                       "searched by the job, never by the project's name or data"):
            self.assertIn(phrase, text)


    def test_lookup_says_what_happens_when_nobody_dispatched(self):
        self.assertIn(
            "When nobody dispatched it, `ux-designer` runs it itself and "
            'implementers record "no reference seen".',
            self.paragraph(),
        )

    def test_feature_route_points_to_the_lookup_before_implementation(self):
        route = section(read(*ROUTER), "Route")
        feature = flat(re.search(r"(?ms)^### FEATURE\n(.*?)^### ", route).group(1))
        before = feature.split("3. Implementation.")[0]
        self.assertIn(
            "a kind of screen new to the product: see Current-product lookup", before
        )


class PrdUsersTable(unittest.TestCase):
    def test_users_table_asks_how_often_and_where(self):
        table = re.search(r"(?m)^## Users and needs\n(\|.*)\n(\|.*)$", read(*PRD))
        self.assertIsNotNone(table)
        self.assertEqual("| Role | Needs | Why | How often | Where, on what device |",
                         table.group(1))
        self.assertEqual("|---|---|---|---|---|", table.group(2))


class DesignListing(unittest.TestCase):
    def listing(self):
        fm = read(*DESIGN).split("---\n")[1]
        return dict(re.findall(r"^(description|when_to_use):\s*(.*)$", fm, re.M))

    def test_only_charts_and_their_encoding_go_to_dataviz(self):
        excluded = [s for s in re.split(r"(?<=\.) ", self.listing()["when_to_use"])
                    if s.startswith("Do NOT")]
        self.assertEqual(1, len(excluded))
        self.assertIn("charts", excluded[0])
        self.assertIn("encoding", excluded[0])
        self.assertIn("dataviz", excluded[0])
        self.assertNotRegex(excluded[0], r"(?i)dashboard|monitor")

    def test_arranging_a_monitoring_or_dashboard_screen_stays_here(self):
        self.assertIn("Arranging a monitoring or dashboard screen stays here.",
                      self.listing()["when_to_use"])

    def test_listing_still_fits(self):
        self.assertLessEqual(len("".join(self.listing().values())), 1536)


if __name__ == "__main__":
    unittest.main()

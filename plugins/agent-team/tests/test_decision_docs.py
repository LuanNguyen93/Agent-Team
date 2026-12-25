"""The docs and the last agents point at the decision tables, not at gone mechanisms."""

import os
import re
import unittest

from _load import ROOT


REPO = os.path.join(ROOT, "..", "..")
FRONTEND = os.path.join(ROOT, "agents", "frontend-implementer.md")
ADR = os.path.join(ROOT, "skills", "artifact-templates", "references", "adr.md")
ROUTER = os.path.join(ROOT, "skills", "workflow-router", "SKILL.md")
DOCS = [os.path.join(REPO, *p) for p in (
    ("docs", "AGENTS.md"), ("docs", "FLOW.md"), ("docs", "architecture.md"),
    ("docs", "brief.md"), ("docs", "prd.md"), ("README.md",))]


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def flat(text):
    """Collapse line wraps so a phrase is found wherever the prose breaks."""
    return " ".join(text.split())


class Docs(unittest.TestCase):
    def test_no_file_names_the_removed_strike_check(self):
        for path in [FRONTEND, ADR, ROUTER] + DOCS:
            self.assertNotIn("check_strike_loop", read(path), path)

    def test_router_row_returns_records_not_a_confidence(self):
        row = re.search(r"(?m)^\| `router` \|.*$", read(DOCS[0])).group(0)
        self.assertNotIn("confidence", row)
        self.assertIn("rule that fired", row)

    def test_adr_template_points_at_the_adr_table(self):
        text = flat(read(ADR))
        self.assertIn('"ADR or not"', text)
        self.assertIn("**Trigger**: D1", text)

    def test_frontend_implementer_has_both_pointers(self):
        text = flat(read(FRONTEND))
        self.assertIn("`loop/`", text)
        self.assertIn("`loop_ledger.py`", text)
        self.assertIn('"Ask or decide"', text)
        self.assertIn("`references/decisions.md`", text)

    def test_listing_names_the_non_build_kinds_and_fits(self):
        fm = read(ROUTER).split("---\n")[1]
        listing = dict(re.findall(r"(?m)^(description|when_to_use):\s*(.*)$", fm))
        self.assertRegex(listing["description"], r"(?i)question|diagnosis")
        self.assertNotIn("pure questions", listing["when_to_use"])
        self.assertLessEqual(len("".join(listing.values())), 1536)


if __name__ == "__main__":
    unittest.main()

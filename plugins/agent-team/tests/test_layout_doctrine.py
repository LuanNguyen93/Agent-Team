"""Layout that survives real content, and one rule for where code belongs."""

import os
import re
import unittest

from _load import ROOT


SKILL = ("skills", "ui-layout", "SKILL.md")


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def flat(text):
    """Collapse line wraps so a phrase is found wherever the prose breaks."""
    return " ".join(text.split())


def section(text, heading):
    m = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(heading), text, re.M | re.S)
    return m.group(1) if m else ""


class UiLayoutSkill(unittest.TestCase):
    def body(self, heading):
        found = section(read(*SKILL), heading)
        self.assertTrue(found, "missing section: " + heading)
        return flat(found)

    def test_matrix_terms(self):
        matrix = self.body("Content matrix")
        for term in (
            "shortest and longest text",
            "missing fields",
            "0, 1 and many",
            "large numbers",
            "long unbroken string",
            "another locale",
            "narrowest width",
            "enlarged text",
            "font scale 1.3",
            "keyboard open",
            "safe areas",
            "short screen",
            "breakpoint",
            "1024px",
        ):
            self.assertIn(term, matrix)

    def test_look_covers_middle_widths_and_keyboard(self):
        look = self.body("Look before you report")
        self.assertIn("1024", look)
        self.assertIn("keyboard open when the change adds an input", look)

    def test_taller_than_screen_scrolls(self):
        breaks = section(read(*SKILL), "What breaks")
        self.assertRegex(breaks, r"(?m)^\| Content taller than the screen \|.*scroll")

    def test_mechanics_web_and_native(self):
        rows = read(*SKILL)
        breaks = section(rows, "What breaks")
        self.assertRegex(breaks, r"(?m)^\| Breaks \| Web \| React Native \|$")
        for mechanic in (
            "min-width: 0",
            "flexShrink",
            "minWidth",
            "numberOfLines",
            "minmax(0, 1fr)",
            "overflow-wrap",
            "safe-area",
            "keyboard",
            "aspectRatio",
        ):
            self.assertIn(mechanic, breaks)
        self.assertIn("Flutter", breaks)

    def test_width_default(self):
        self.assertRegex(self.body("Width"), r"`surfaces\.minWidth`.{0,60}else 320")

    def test_fixture_rule(self):
        tests = self.body("Tests")
        self.assertRegex(tests, r"extreme fixture at the narrowest width")
        self.assertIn("never only tidy sample data", tests)
        self.assertIn("Never assert the thing that causes the bug", tests)
        self.assertRegex(tests, r"style props does not prove layout")

    def test_absent_is_unverified(self):
        look = self.body("Look before you report")
        self.assertIn("Rendered: not rendered — <reason>", look)
        self.assertRegex(look, r"no `Rendered:` row.{0,60}unverified, not passed")
        self.assertRegex(look, r"tests are not a render")

    def test_paths_and_listing(self):
        text = read(*SKILL)
        fm = re.match(r"---\n(.*?)\n---\n", text, re.S).group(1)
        self.assertRegex(fm, r"(?m)^name: ui-layout$")
        listed = "".join(re.findall(r"^(?:description|when_to_use):\s*(.*)$", fm, re.M))
        self.assertTrue(listed)
        self.assertLessEqual(len(listed), 1536)
        paths = re.search(r"(?m)^paths:\n((?:  - .*\n?)+)", fm)
        self.assertIsNotNone(paths, "no paths: list")
        for ext in ("tsx", "jsx", "vue", "svelte", "css", "scss", "dart"):
            self.assertIn('"**/*.%s"' % ext, paths.group(1))


class Placement(unittest.TestCase):
    def body(self):
        text = read("skills", "architecture-discipline", "SKILL.md")
        found = section(text, "What kind of thing, and where")
        self.assertTrue(found, "no placement section")
        return found

    def test_placement_kinds(self):
        body = self.body()
        for kind in ("component", "hook", "utility", "constant", "type"):
            self.assertRegex(body, r"(?m)^\| [^|]+ \| %s \|$" % kind)
        self.assertIn("service or adapter", flat(body))

    def test_half_and_half(self):
        body = flat(self.body())
        self.assertRegex(body, r"Half and half")
        self.assertRegex(body, r"`use\*` function that calls no hook becomes a utility")
        self.assertNotIn("no state or effect becomes a utility", body)
        self.assertRegex(body, r"business rules inside a presentational component")
        self.assertIn("Do not reorganise the rest", body)

    def test_ambiguous_kinds_are_settled(self):
        body = flat(self.body())
        self.assertRegex(body, r"\| calls at least one hook or framework lifecycle[^|]*\| hook \|")
        self.assertIn("validation schema", body)
        self.assertIn("provider", body)

    def test_promotion_points_to_reuse(self):
        body = flat(self.body())
        self.assertIn("`code-navigation`, Reuse what the project shares", body)
        # The reuse rule allows a justified copy; restating it as "never" would contradict it.
        self.assertNotIn("never copy", body.lower())
        self.assertNotIn("point both at it", body)


class HandoffAndFloor(unittest.TestCase):
    def test_rendered_row(self):
        text = read("skills", "handoff-contract", "references", "role-contracts.md")
        shape = section(text, "implementer (or either split implementer) → qa-verifier, reviewer")
        row = re.search(r"(?m)^Tests added:.*\n(Rendered: .*)$", shape)
        self.assertIsNotNone(row, "no Rendered: row after Tests added:")
        for part in ("UI changes only", "width", "screenshot path", "not rendered — <reason>"):
            self.assertIn(part, row.group(1))

    def test_design_floor_has_no_375(self):
        floors = section(read("skills", "design-intelligence", "SKILL.md"), "Floors")
        self.assertIn("narrowest supported width (`ui-layout`)", flat(floors))
        self.assertNotRegex(floors, r"\b375\b|\d+px viewport")


if __name__ == "__main__":
    unittest.main()

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

from _load import ROOT, load


def read_file(rel_path):
    path = os.path.join(ROOT, rel_path)
    with open(path, encoding="utf-8") as fh:
        return fh.read()


DESIGN_MD_SCRIPT = os.path.join(ROOT, "skills", "awesome-design-md", "scripts", "design_md.py")
COLOUR_ROLES = (
    "bg", "surface", "border", "border-input", "text", "text-muted",
    "accent", "on-accent", "danger", "success",
)


def read_scaffold(directory):
    out_path = os.path.join(directory, "docs", "DESIGN.md")
    subprocess.run(
        [sys.executable, DESIGN_MD_SCRIPT, "init", "stripe", "--out", out_path],
        capture_output=True, text=True, check=True,
    )
    with open(out_path, encoding="utf-8") as fh:
        return fh.read()


class TestAwesomeDesignMd(unittest.TestCase):
    def test_skill_markdown_and_frontmatter(self):
        skill_path = os.path.join(ROOT, "skills", "awesome-design-md", "SKILL.md")
        self.assertTrue(os.path.isfile(skill_path), f"Missing {skill_path}")
        with open(skill_path, encoding="utf-8") as fh:
            text = fh.read()
        lines = text.splitlines()
        self.assertLessEqual(len(lines), 200, "SKILL.md should stay concise (<= 200 lines)")
        m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
        self.assertIsNotNone(m, "Missing YAML frontmatter")
        fm = m.group(1)
        self.assertIn("name: awesome-design-md", fm)
        self.assertRegex(fm, re.compile(r"^description:\s+.+", re.M))
        self.assertRegex(fm, re.compile(r"^when_to_use:\s+.+", re.M))
        self.assertIn("design_md.py", text)
        self.assertIn("contrast.py", text)
        self.assertIn("bio_design_gate.py", text)

    def test_license_catalog_and_134_brands_present(self):
        license_path = os.path.join(ROOT, "skills", "awesome-design-md", "LICENSE")
        catalog_path = os.path.join(ROOT, "skills", "awesome-design-md", "references", "catalog.md")
        design_md_dir = os.path.join(ROOT, "skills", "awesome-design-md", "references", "design-md")
        self.assertTrue(os.path.isfile(license_path), "Missing LICENSE")
        self.assertTrue(os.path.isfile(catalog_path), "Missing references/catalog.md")
        self.assertTrue(os.path.isdir(design_md_dir), "Missing references/design-md/")

        brand_dirs = [
            d for d in sorted(os.listdir(design_md_dir))
            if os.path.isdir(os.path.join(design_md_dir, d))
        ]
        self.assertGreaterEqual(len(brand_dirs), 134, f"Expected >= 134 brands, got {len(brand_dirs)}")
        for d in brand_dirs:
            dm = os.path.join(design_md_dir, d, "DESIGN.md")
            self.assertTrue(os.path.isfile(dm), f"Missing DESIGN.md in {d}")

        with open(catalog_path, encoding="utf-8") as fh:
            catalog_text = fh.read()
        self.assertNotIn("Become_a_Sponsor", catalog_text)
        self.assertNotIn("website-starter-kit", catalog_text)
        self.assertIn("references/design-md/linear.app/DESIGN.md", catalog_text)
        self.assertIn("references/design-md/stripe/DESIGN.md", catalog_text)
        self.assertIn("references/design-md/vercel/DESIGN.md", catalog_text)

    def test_design_md_cli_list_search_show(self):
        script = os.path.join(ROOT, "skills", "awesome-design-md", "scripts", "design_md.py")
        self.assertTrue(os.path.isfile(script), f"Missing {script}")

        # list
        res_list = subprocess.run(
            [sys.executable, script, "list", "--json"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(res_list.returncode, 0, res_list.stderr)
        brands = json.loads(res_list.stdout)
        self.assertGreaterEqual(len(brands), 134)

        # search
        for query in ("linear", "stripe", "vercel"):
            res_search = subprocess.run(
                [sys.executable, script, "search", query, "--json"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res_search.returncode, 0, res_search.stderr)
            matches = json.loads(res_search.stdout)
            slugs = [m["slug"] for m in matches]
            self.assertTrue(any(query in s for s in slugs), f"{query} not found in {slugs}")

        # show
        res_show = subprocess.run(
            [sys.executable, script, "show", "linear.app"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(res_show.returncode, 0, res_show.stderr)
        self.assertIn("#5e6ad2", res_show.stdout.lower())

    def test_design_md_cli_init_clean_room(self):
        script = os.path.join(ROOT, "skills", "awesome-design-md", "scripts", "design_md.py")
        with tempfile.TemporaryDirectory() as tmp:
            out_path = os.path.join(tmp, "docs", "DESIGN.md")
            res = subprocess.run(
                [
                    sys.executable, script, "init", "stripe",
                    "--out", out_path,
                    "--project-name", "Acme Ledger",
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertTrue(os.path.isfile(out_path))
            with open(out_path, encoding="utf-8") as fh:
                content = fh.read()
            self.assertIn("Acme Ledger", content)
            self.assertIn("clean-room", content.lower())
            self.assertIn("Point of view", content)
            for recipe in ("7:5", "70%", "archetype"):
                self.assertNotIn(recipe, content.lower())

    def test_design_md_cli_init_leaves_colours_to_the_project(self):
        mod = load("skills/awesome-design-md/scripts", "design_md")
        with open(mod.resolve_brand("stripe")["path"], encoding="utf-8") as fh:
            reference_colours = mod.extract_tokens_from_text(fh.read())
        self.assertTrue(reference_colours)
        with tempfile.TemporaryDirectory() as tmp:
            content = read_scaffold(tmp)
        self.assertNotRegex(content, r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
        for role in COLOUR_ROLES:
            self.assertRegex(content, re.compile(rf'^  {role}: ""$', re.M))
        self.assertIn("from the subject", content)

    def test_design_md_cli_audit_reports_unfilled_colours(self):
        with tempfile.TemporaryDirectory() as tmp:
            content = read_scaffold(tmp)
            path = os.path.join(tmp, "docs", "DESIGN.md")

            def run(command, *extra):
                return subprocess.run(
                    [sys.executable, DESIGN_MD_SCRIPT, command, path, *extra],
                    capture_output=True, text=True, check=False,
                )

            extracted = run("extract-tokens")
            self.assertEqual(extracted.returncode, 0, extracted.stderr)
            self.assertEqual(json.loads(extracted.stdout), {})

            res = run("audit", "--json")
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            errors = " ".join(json.loads(res.stdout)["errors"])
            self.assertIn("not filled in", errors)
            for role in COLOUR_ROLES:
                self.assertIn(role, errors)

            # One role left with only a comment is still unfilled.
            for role in COLOUR_ROLES:
                value = "# to choose" if role == "danger" else '"#000000"'
                if role in ("bg", "surface"):
                    value = "#ffffff"
                content = content.replace(f'  {role}: ""', f"  {role}: {value}")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(content)
            res = run("audit", "--json")
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertEqual(
                json.loads(res.stdout)["errors"], ["Colours not filled in: danger"]
            )

            with open(path, "w", encoding="utf-8") as fh:
                fh.write(content.replace("# to choose", '"#000000"'))
            res = run("audit")
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

            # A key that only groups nested colours is not an empty role.
            with open(path, "w", encoding="utf-8") as fh:
                fh.write('---\ncolors:\n  brand:\n    primary: "#000000"\n---\n')
            res = run("audit")
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_design_md_cli_audit_and_extract_tokens(self):
        mod = load("skills/awesome-design-md/scripts", "design_md")
        script = os.path.join(ROOT, "skills", "awesome-design-md", "scripts", "design_md.py")

        def audit(path):
            return subprocess.run(
                [sys.executable, script, "audit", path, "--json"],
                capture_output=True, text=True, check=False,
            )

        def design_md(directory, name, ink):
            path = os.path.join(directory, f"{name}_DESIGN.md")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(
                    "---\n"
                    f"name: {name}-demo\n"
                    "colors:\n"
                    f"  ink: \"{ink}\"\n"
                    "  canvas: \"#ffffff\"\n"
                    "---\n"
                    "# Demo\n"
                )
            return path

        with tempfile.TemporaryDirectory() as tmp:
            black = design_md(tmp, "black", "#000000")
            extracted = mod.extract_tokens_from_file(black)
            self.assertEqual(extracted, {"ink": "#000000", "canvas": "#ffffff"})

            res_black = audit(black)
            self.assertEqual(res_black.returncode, 0, res_black.stdout + res_black.stderr)

            res_grey = audit(design_md(tmp, "grey", "#999999"))
            self.assertEqual(res_grey.returncode, 1, res_grey.stdout + res_grey.stderr)
            self.assertIn("contrast", " ".join(json.loads(res_grey.stdout)["errors"]))

    def test_design_agents_carry_no_recipe(self):
        recipe = ("7:5", "7fr", "share-joy", "#faf8f5", "specular", "archetype", "halation")
        for rel in (
            "agents/ux-designer.md",
            "agents/frontend-implementer.md",
            "agents/reviewer.md",
            "skills/awesome-design-md/SKILL.md",
        ):
            text = read_file(rel).lower()
            self.assertEqual([word for word in recipe if word in text], [], rel)

    def test_designer_agents_skills_and_contracts_wired(self):
        checks = {
            "agents/ux-designer.md": ["awesome-design-md", "DESIGN.md"],
            "agents/frontend-implementer.md": ["awesome-design-md", "DESIGN.md"],
            "agents/reviewer.md": ["awesome-design-md", "DESIGN.md"],
            "skills/design-intelligence/SKILL.md": ["awesome-design-md", "DESIGN.md"],
            "skills/artifact-templates/SKILL.md": ["DESIGN.md"],
            "skills/handoff-contract/references/role-contracts.md": ["DESIGN.md"],
        }
        for rel, tokens in checks.items():
            text = read_file(rel)
            for tok in tokens:
                self.assertIn(tok, text, f"{rel} missing {tok!r}")


if __name__ == "__main__":
    unittest.main()

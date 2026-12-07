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
                    "--archetype", "monolithic-precision",
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertTrue(os.path.isfile(out_path))
            with open(out_path, encoding="utf-8") as fh:
                content = fh.read()
            self.assertIn("Acme Ledger", content)
            self.assertIn("monolithic-precision", content)
            self.assertRegex(content.lower(), r"clean-room|bio-adaptive|halation")

    def test_design_md_cli_audit_and_extract_tokens(self):
        mod = load("skills/awesome-design-md/scripts", "design_md")
        script = os.path.join(ROOT, "skills", "awesome-design-md", "scripts", "design_md.py")

        with tempfile.TemporaryDirectory() as tmp:
            bad_md = os.path.join(tmp, "bad_DESIGN.md")
            with open(bad_md, "w", encoding="utf-8") as fh:
                fh.write(
                    "---\n"
                    "name: bad-demo\n"
                    "colors:\n"
                    "  ink: \"#000000\"\n"
                    "  canvas: \"#ffffff\"\n"
                    "  primary: \"#5e6ad2\"\n"
                    "---\n"
                    "# Bad Demo\n"
                )
            extracted = mod.extract_tokens_from_file(bad_md)
            self.assertEqual(extracted["ink"].lower(), "#000000")
            self.assertEqual(extracted["canvas"].lower(), "#ffffff")

            res_bad = subprocess.run(
                [sys.executable, script, "audit", bad_md, "--json"],
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(res_bad.returncode, 0, "Pure #000000 on #ffffff should fail/warn audit")
            report_bad = json.loads(res_bad.stdout)
            self.assertTrue(
                any("halation" in w.lower() for w in report_bad.get("warnings", []) + report_bad.get("errors", [])),
                f"Expected halation finding in {report_bad}",
            )

            good_md = os.path.join(tmp, "good_DESIGN.md")
            with open(good_md, "w", encoding="utf-8") as fh:
                fh.write(
                    "---\n"
                    "name: good-demo\n"
                    "colors:\n"
                    "  ink: \"#1C1917\"\n"
                    "  canvas: \"#FAF8F5\"\n"
                    "  primary: \"#0D9488\"\n"
                    "---\n"
                    "# Good Demo\n"
                )
            res_good = subprocess.run(
                [sys.executable, script, "audit", good_md, "--json"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res_good.returncode, 0, res_good.stdout + res_good.stderr)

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

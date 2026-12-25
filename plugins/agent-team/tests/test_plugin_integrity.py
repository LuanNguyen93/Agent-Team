import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from _load import ROOT


def find_bash():
    if os.name == "nt":
        for cand in [r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files\Git\usr\bin\bash.exe"]:
            if os.path.isfile(cand):
                return cand
    b = shutil.which("bash")
    return b or "bash"


def frontmatter(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    return (m.group(1) if m else ""), text


class PluginIntegrity(unittest.TestCase):
    def test_all_skills_have_valid_frontmatter_and_under_800_lines(self):
        skills_dir = os.path.join(ROOT, "skills")
        found = sorted(d for d in os.listdir(skills_dir)
                       if os.path.isfile(os.path.join(skills_dir, d, "SKILL.md")))
        self.assertIn("market-recon", found)
        self.assertIn("product-launch", found)
        for s in found:
            path = os.path.join(skills_dir, s, "SKILL.md")
            fm, text = frontmatter(path)
            self.assertIn("name: %s\n" % s, fm + "\n", s)
            self.assertRegex(fm, r"description:", s)
            self.assertLessEqual(len(text.splitlines()), 800, s)

    def test_all_agents_under_800_lines_and_skill_paths_resolve(self):
        agents_dir = os.path.join(ROOT, "agents")
        for fn in sorted(os.listdir(agents_dir)):
            if not fn.endswith(".md"):
                continue
            path = os.path.join(agents_dir, fn)
            fm, text = frontmatter(path)
            self.assertLessEqual(len(text.splitlines()), 800, fn)
            for m in re.finditer(r"^- `(/[^`]+/SKILL\.md)`", text, re.M):
                skill_path = m.group(1)
                self.assertTrue(os.path.isfile(skill_path),
                                "%s references missing skill %s" % (fn, skill_path))
            in_skills = False
            for line in fm.splitlines():
                if re.match(r"^skills:\s*$", line):
                    in_skills = True
                    continue
                if in_skills:
                    m = re.match(r"^\s*-\s*([a-z0-9-]+)\s*$", line)
                    if m:
                        s_name = m.group(1)
                        s_path = os.path.join(ROOT, "skills", s_name, "SKILL.md")
                        self.assertTrue(os.path.isfile(s_path),
                                        "%s frontmatter references missing skill %s" % (fn, s_name))
                    else:
                        in_skills = False

    def test_package_1_ui_contrast_and_visual_diff_wired(self):
        self.assertTrue(os.path.isfile(
            os.path.join(ROOT, "skills", "design-intelligence", "scripts", "contrast.py")))
        self.assertTrue(os.path.isfile(
            os.path.join(ROOT, "skills", "design-intelligence", "references", "tokens.json")))
        self.assertTrue(os.path.isfile(
            os.path.join(ROOT, "skills", "browser-verify", "scripts", "imgdiff.py")))
        self.assertTrue(os.path.isfile(
            os.path.join(ROOT, "skills", "browser-verify", "references", "e2e.example.spec.ts")))
        _, di_text = frontmatter(os.path.join(ROOT, "skills", "design-intelligence", "SKILL.md"))
        self.assertIn("contrast.py", di_text)
        self.assertIn("tokens.json", di_text)
        _, bv_text = frontmatter(os.path.join(ROOT, "skills", "browser-verify", "SKILL.md"))
        self.assertIn("imgdiff.py", bv_text)
        self.assertIn("e2e.example.spec.ts", bv_text)

    def test_package_2_market_recon_wired(self):
        for rel in (
            ("skills", "market-recon", "SKILL.md"),
            ("skills", "market-recon", "scripts", "reviews.py"),
            ("skills", "market-recon", "references", "themes.json"),
            ("skills", "market-recon", "references", "features.csv"),
        ):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, *rel)), "/".join(rel))
        _, mr_text = frontmatter(os.path.join(ROOT, "skills", "market-recon", "SKILL.md"))
        self.assertIn("S01", mr_text)
        self.assertIn("F01", mr_text)
        _, analyst_text = frontmatter(os.path.join(ROOT, "agents", "analyst.md"))
        self.assertIn("market-recon", analyst_text)
        _, pm_text = frontmatter(os.path.join(ROOT, "agents", "pm.md"))
        self.assertIn("market-recon", pm_text)

    def test_package_3_gates_sweep_and_parity(self):
        run_gates = os.path.join(ROOT, "scripts", "run-gates.sh")
        with open(run_gates, encoding="utf-8") as fh:
            gates_text = fh.read()
        self.assertLessEqual(len(gates_text.splitlines()), 800)
        self.assertIn("run_brand_sweep", gates_text)
        self.assertIn("run_parity_check", gates_text)

        # Functional test of run-gates.sh on a temp directory with brand.json and features.csv
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "docs"), exist_ok=True)
            os.makedirs(os.path.join(d, "src"), exist_ok=True)
            with open(os.path.join(d, "docs", "brand.json"), "w") as fh:
                json.dump({"avoid": ["Calendly"]}, fh)
            with open(os.path.join(d, "src", "app.ts"), "w") as fh:
                fh.write("export const title = 'Calendly clone';\n")
            res = subprocess.run([find_bash(), run_gates], cwd=d, capture_output=True, text=True)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("brand sweep", res.stdout)

            # Fix the brand violation, add a failing must-have in docs/features.csv
            with open(os.path.join(d, "src", "app.ts"), "w") as fh:
                fh.write("export const title = 'Slotwise';\n")
            with open(os.path.join(d, "docs", "features.csv"), "w") as fh:
                fh.write("feature,area,priority,original,clone,notes\n"
                         "Book slot,booking,must,yes,no,\n")
            res2 = subprocess.run([find_bash(), run_gates], cwd=d, capture_output=True, text=True)
            self.assertNotEqual(res2.returncode, 0)
            self.assertIn("feature parity", res2.stdout)

            # Mark the must-have as done -> both gates pass
            with open(os.path.join(d, "docs", "features.csv"), "w") as fh:
                fh.write("feature,area,priority,original,clone,notes\n"
                         "Book slot,booking,must,yes,yes,\n")
            res3 = subprocess.run([find_bash(), run_gates], cwd=d, capture_output=True, text=True)
            self.assertEqual(res3.returncode, 0, res3.stdout + res3.stderr)
            self.assertIn("Gate PASSED: brand sweep", res3.stdout)
            self.assertIn("Gate PASSED: feature parity", res3.stdout)

    def test_package_4_saas_integrations_wired(self):
        ref = os.path.join(ROOT, "skills", "backend-discipline", "references", "saas-integrations.md")
        self.assertTrue(os.path.isfile(ref))
        _, bd_text = frontmatter(os.path.join(ROOT, "skills", "backend-discipline", "SKILL.md"))
        self.assertIn("references/saas-integrations.md", bd_text)
        _, bi_text = frontmatter(os.path.join(ROOT, "agents", "backend-implementer.md"))
        self.assertIn("saas-integrations.md", bi_text)

    def test_package_5_product_launch_wired(self):
        for rel in (
            ("skills", "product-launch", "SKILL.md"),
            ("skills", "product-launch", "scripts", "listing.py"),
            ("skills", "product-launch", "references", "listing.example.json"),
            ("skills", "product-launch", "references", "preflight.md"),
            ("skills", "product-launch", "references", "brand-and-trademark.md"),
        ):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, *rel)), "/".join(rel))
        ship_cmd = os.path.join(ROOT, "commands", "ship.md")
        ship_skill = os.path.join(ROOT, "skills", "ship", "SKILL.md")
        ship_path = ship_cmd if os.path.isfile(ship_cmd) else ship_skill
        _, ship_text = frontmatter(ship_path)
        self.assertIn("product-launch", ship_text)

    def test_package_6_database_architecture_wired(self):
        for rel in (
            ("skills", "database-architecture", "SKILL.md"),
            ("skills", "database-architecture", "references", "relational-and-indexing.md"),
            ("skills", "database-architecture", "references", "scalability-and-consistency.md"),
            ("scripts", "db_architecture_gate.py"),
        ):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, *rel)), "/".join(rel))
        _, da_text = frontmatter(os.path.join(ROOT, "skills", "database-architecture", "SKILL.md"))
        self.assertIn("ESR", da_text)
        self.assertIn("UUIDv7", da_text)
        self.assertIn("TIMESTAMPTZ", da_text)
        self.assertIn("db_architecture_gate.py", da_text)
        for agent_fn in ("architect.md", "backend-implementer.md", "implementer.md", "reviewer.md"):
            fm, a_text = frontmatter(os.path.join(ROOT, "agents", agent_fn))
            self.assertIn("database-architecture", fm, agent_fn)
            self.assertIn("database-architecture", a_text, agent_fn)
        _, arch_tmpl = frontmatter(
            os.path.join(ROOT, "skills", "artifact-templates", "references", "architecture.md")
        )
        self.assertIn("Access-Pattern & Composite Index Matrix", arch_tmpl)
        self.assertIn("Schema & Table Contract", arch_tmpl)

    def test_package_7_design_judgement_wired(self):
        for rel in (
            ("skills", "design-intelligence", "SKILL.md"),
            ("skills", "design-intelligence", "references", "aesthetics.md"),
            ("skills", "design-intelligence", "references", "styles.md"),
            ("skills", "design-intelligence", "references", "palettes.md"),
            ("skills", "design-intelligence", "references", "typography.md"),
            ("skills", "design-intelligence", "scripts", "bio_design_gate.py"),
        ):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, *rel)), "/".join(rel))
        skill_dir = os.path.join(ROOT, "skills", "design-intelligence")
        refs_dir = os.path.join(skill_dir, "references")
        self.assertFalse(os.path.exists(os.path.join(refs_dir, "art-direction-and-composition.md")))
        _, di_text = frontmatter(os.path.join(skill_dir, "SKILL.md"))
        self.assertLessEqual(len(di_text.splitlines()), 200)
        for phrase in ("point of view", "three", "swap test"):
            self.assertIn(phrase, di_text)
        flat = " ".join(di_text.split())
        for phrase in (
            # the three cases: existing UI, a new direction, building with no design
            "no second visual style",
            "explicit request for a new visual direction or redesign",
            "report the choices as assumptions",
            # where the choice is recorded, and the two gate commands that differ
            "docs/design-system.md",
            "--force",
            "--require-prototype",
            # each case is named, and Conform can be finished without a prototype
            "Conform",
            "New direction",
            "Build without design",
            "needs no prototype",
            # a direction's tokens file says which colour pairs contrast.py checks
            "`pairs` list",
        ):
            self.assertIn(phrase, flat)
        # the gate command for the cases without a prototype, not only the one with it
        self.assertRegex(di_text, r'(?m)bio_design_gate\.py" \.$')
        self.assertRegex(di_text, r'(?m)bio_design_gate\.py" \. --require-prototype$')
        docs = [os.path.join(skill_dir, "SKILL.md")]
        docs += [os.path.join(refs_dir, fn) for fn in sorted(os.listdir(refs_dir)) if fn.endswith(".md")]
        recipe = (
            "7:5", "8:4", "7fr", "share-joy", "eudaimonia", "archetype", "halation",
            "circadian", "specular", "70%", "supreme", "fresh canvas", "safe pause",
        )
        for path in docs:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            name = os.path.basename(path)
            self.assertEqual([word for word in recipe if word in text.lower()], [], name)
            self.assertNotRegex(text, r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b", name)
        _, fe_text = frontmatter(os.path.join(ROOT, "agents", "frontend-implementer.md"))
        self.assertIn("Which case you are in", fe_text)
        for agent_fn in ("ux-designer.md", "frontend-implementer.md", "reviewer.md"):
            fm, a_text = frontmatter(os.path.join(ROOT, "agents", agent_fn))
            self.assertIn("design-intelligence", fm, agent_fn)
            self.assertIn("bio_design_gate.py", a_text, agent_fn)

    def test_package_8_awesome_design_md_wired(self):
        for rel in (
            ("skills", "awesome-design-md", "SKILL.md"),
            ("skills", "awesome-design-md", "LICENSE"),
            ("skills", "awesome-design-md", "references", "catalog.md"),
            ("skills", "awesome-design-md", "scripts", "design_md.py"),
        ):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, *rel)), "/".join(rel))
        design_md_dir = os.path.join(ROOT, "skills", "awesome-design-md", "references", "design-md")
        self.assertTrue(os.path.isdir(design_md_dir))
        brands = [d for d in os.listdir(design_md_dir) if os.path.isdir(os.path.join(design_md_dir, d))]
        self.assertGreaterEqual(len(brands), 134)
        _, adm_text = frontmatter(os.path.join(ROOT, "skills", "awesome-design-md", "SKILL.md"))
        self.assertLessEqual(len(adm_text.splitlines()), 200)
        for agent_fn in ("ux-designer.md", "frontend-implementer.md", "reviewer.md"):
            fm, a_text = frontmatter(os.path.join(ROOT, "agents", agent_fn))
            self.assertIn("awesome-design-md", fm, agent_fn)
            self.assertIn("DESIGN.md", a_text, agent_fn)

    def test_parallel_work_is_reachable_and_fits_the_listing(self):
        fm, text = frontmatter(os.path.join(ROOT, "skills", "parallel-work", "SKILL.md"))
        listed = "".join(re.findall(r"^(?:description|when_to_use):\s*(.*)$", fm, re.M))
        self.assertLessEqual(len(listed), 1536)
        self.assertLessEqual(len(text.splitlines()), 90)
        for agent_fn in ("implementer.md", "backend-implementer.md", "frontend-implementer.md"):
            fm, a_text = frontmatter(os.path.join(ROOT, "agents", agent_fn))
            self.assertIn("  - parallel-work\n", fm + "\n", agent_fn)
            self.assertIn("`parallel-work`", a_text, agent_fn)
        for rel in (("skills", "workflow-router", "SKILL.md"), ("commands", "ship.md")):
            _, ref_text = frontmatter(os.path.join(ROOT, *rel))
            self.assertIn("`parallel-work`", ref_text, "/".join(rel))

    def test_tool_discipline_is_short_and_fits_the_listing(self):
        fm, text = frontmatter(os.path.join(ROOT, "skills", "tool-discipline", "SKILL.md"))
        self.assertIn("name: tool-discipline\n", fm + "\n")
        listed = "".join(re.findall(r"^(?:description|when_to_use):\s*(.*)$", fm, re.M))
        self.assertTrue(listed)
        self.assertLessEqual(len(listed), 1536)
        self.assertLess(len(text.splitlines()), 60)
        self.assertIn("references/shell-calls.md", text)

    def test_every_agent_but_router_loads_tool_discipline(self):
        agents_dir = os.path.join(ROOT, "agents")
        for fn in sorted(os.listdir(agents_dir)):
            if not fn.endswith(".md") or fn == "router.md":
                continue
            fm, text = frontmatter(os.path.join(agents_dir, fn))
            self.assertIn("  - tool-discipline\n", fm + "\n", fn)
            # plugin-shipping.test.sh reads the paragraph that says "Skill tool".
            step0 = " ".join(p for p in text.split("\n\n")
                             if "Skill tool" in " ".join(p.split()))
            self.assertIn("`tool-discipline`", step0, fn)

    def test_context_and_gate_skills_point_at_tool_discipline(self):
        for skill in ("context-discipline", "quality-gates"):
            _, text = frontmatter(os.path.join(ROOT, "skills", skill, "SKILL.md"))
            self.assertIn("`tool-discipline`", text, skill)

    def test_agents_doc_table_matches_frontmatter_pins(self):
        """docs/AGENTS.md is what people read; frontmatter is what runs."""
        doc_path = os.path.join(ROOT, "..", "..", "docs", "AGENTS.md")
        with open(doc_path, encoding="utf-8") as fh:
            doc = fh.read()
        rows = {}
        for line in doc.splitlines():
            m = re.match(r"^\| `([a-z-]+)` \|(.*)\|\s*$", line)
            if not m:
                continue
            cells = [c.strip().strip("*") for c in m.group(2).split("|")]
            if len(cells) >= 4:
                rows[m.group(1)] = (cells[2], cells[3])
        agents_dir = os.path.join(ROOT, "agents")
        names = sorted(fn[:-3] for fn in os.listdir(agents_dir) if fn.endswith(".md"))
        self.assertEqual(sorted(rows), names, "docs/AGENTS.md table rows != agents/*.md")
        for name in names:
            fm, _ = frontmatter(os.path.join(agents_dir, name + ".md"))
            model = re.search(r"^model:\s*(\S+)", fm, re.M)
            effort = re.search(r"^effort:\s*(\S+)", fm, re.M)
            self.assertIsNotNone(model, "%s pins no model" % name)
            self.assertEqual(rows[name][0], model.group(1), "%s model: doc vs frontmatter" % name)
            self.assertEqual(rows[name][1], effort.group(1) if effort else "default",
                             "%s effort: doc vs frontmatter" % name)

    def _pins(self):
        agents_dir = os.path.join(ROOT, "agents")
        pins = {}
        for fn in sorted(os.listdir(agents_dir)):
            if fn.endswith(".md"):
                fm, _ = frontmatter(os.path.join(agents_dir, fn))
                pins[fn[:-3]] = re.search(r"^model:\s*(\S+)", fm, re.M).group(1)
        return pins

    def _assert_tier_lines_match(self, label, lines_by_tier):
        """Each agent is named on its own tier's line and on no other tier's."""
        for name, model in self._pins().items():
            for tier, line in lines_by_tier.items():
                listed = ("`%s`" % name) in line
                self.assertEqual(listed, tier == model,
                                 "%s: %s %s the %s line (frontmatter: %s)"
                                 % (label, name, "is on" if listed else "is missing from", tier, model))

    def test_claude_md_model_allocation_matches_frontmatter_pins(self):
        with open(os.path.join(ROOT, "..", "..", "CLAUDE.md"), encoding="utf-8") as fh:
            text = fh.read()
        lines = {}
        for tier in ("haiku", "sonnet", "opus"):
            m = re.search(r"^- `%s`:.*$" % tier, text, re.M)
            self.assertIsNotNone(m, "CLAUDE.md has no allocation line for %s" % tier)
            lines[tier] = m.group(0)
        self._assert_tier_lines_match("CLAUDE.md", lines)

    def test_model_guide_tier_table_matches_frontmatter_pins(self):
        with open(os.path.join(ROOT, "..", "..", "docs", "MODEL-GUIDE.md"), encoding="utf-8") as fh:
            text = fh.read()
        lines = {}
        for tier in ("haiku", "sonnet", "opus"):
            m = re.search(r"^\| `%s` \|([^|]*)\|" % tier, text, re.M)
            self.assertIsNotNone(m, "docs/MODEL-GUIDE.md has no table row for %s" % tier)
            lines[tier] = m.group(1)
        self._assert_tier_lines_match("docs/MODEL-GUIDE.md", lines)

    def test_shell_scripts_avoid_bash4_only_builtins(self):
        """macOS ships bash 3.2: mapfile/readarray abort there, and run-gates.sh
        then skipped every declared gate while printing nothing a reader would notice."""
        scripts_dir = os.path.join(ROOT, "scripts")
        for fn in sorted(os.listdir(scripts_dir)):
            if not fn.endswith(".sh"):
                continue
            with open(os.path.join(scripts_dir, fn), encoding="utf-8") as fh:
                for no, line in enumerate(fh, 1):
                    code = line.split("#", 1)[0]
                    self.assertIsNone(re.search(r"\b(mapfile|readarray)\b", code),
                                      "%s:%d uses a bash 4 builtin" % (fn, no))

    def test_scripts_called_without_bash_are_executable(self):
        # The mode comes from git: a checkout on Windows or /mnt/d hides it.
        index = subprocess.run(["git", "ls-files", "-s", "scripts"], cwd=ROOT,
                               capture_output=True, text=True).stdout
        if not index:
            self.skipTest("not a git checkout")
        plain = {line.split("\t")[1] for line in index.splitlines() if line.startswith("100644")}
        wrong = set()
        for folder in ("skills", "commands", "agents"):
            for base, _, names in os.walk(os.path.join(ROOT, folder)):
                for name in (n for n in names if n.endswith(".md")):
                    with open(os.path.join(base, name), encoding="utf-8") as fh:
                        for m in re.finditer(r'(\w+ )?"\$\{CLAUDE_PLUGIN_ROOT\}/(scripts/[\w./-]+\.sh)"', fh.read()):
                            if m.group(1) not in ("bash ", "sh ") and m.group(2) in plain:
                                wrong.add((name, m.group(2)))
        self.assertEqual(wrong, set())

    def test_vibe_command_exists_with_frontmatter(self):
        path = os.path.join(ROOT, "commands", "vibe.md")
        self.assertTrue(os.path.isfile(path))
        fm, text = frontmatter(path)
        self.assertRegex(fm, r"(?m)^description: \S")
        self.assertRegex(fm, r"(?m)^argument-hint: \S")
        self.assertIn("`workflow-router`", text)
        self.assertIn("references/vibe.md", text)
        _, build = frontmatter(os.path.join(ROOT, "commands", "build.md"))
        self.assertIn("VIBE", build)

    def test_workflow_router_defines_vibe_mode_and_research_route(self):
        base = os.path.join(ROOT, "skills", "workflow-router")
        fm, text = frontmatter(os.path.join(base, "SKILL.md"))
        sections = dict(re.findall(r"(?ms)^## (.+?)$(.*?)(?=^## |\Z)", text))
        for name in ("Classify", "Route", "Rules that hold at every tier", "Announce the routing"):
            self.assertIn("VIBE", sections[name], name)
        self.assertIn("references/vibe.md", text)
        self.assertTrue(os.path.isfile(os.path.join(base, "references", "vibe.md")))
        for token in ("`researcher`", "`research-discipline`", "`/agent-team:research`"):
            self.assertIn(token, text)
        listed = "".join(re.findall(r"^(?:description|when_to_use):\s*(.*)$", fm, re.M))
        self.assertIn("VIBE", listed)
        self.assertLessEqual(len(listed), 1536)

    def _read(self, *parts):
        with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
            return " ".join(fh.read().split())

    def _routing_message(self):
        script = os.path.join(ROOT, "scripts", "session-routing.sh")
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, CLAUDE_PROJECT_DIR=d)
            env.pop("AGENT_TEAM_NO_AUTOROUTE", None)
            out = subprocess.run([find_bash(), script], input="", cwd=d, env=env,
                                 capture_output=True, text=True, encoding="utf-8").stdout
        # A missing hook kernel adds a warning that is not part of the routing text.
        return out.split("\nagent-team guards are OFF")[0].strip()

    def test_session_routing_message_limits_vibe_and_research(self):
        msg = " ".join(self._routing_message().split())
        self.assertIn("VIBE never pushes or opens a PR", msg)
        self.assertIn("finishing-step rules", msg)
        self.assertIn("one or two lookups", msg)
        self.assertIn("dispatch `researcher`", msg)
        self.assertIn("Never state a version, price or limit from memory", msg)
        self.assertNotIn("artifacts stay English", msg)
        self.assertNotIn("just try", msg)

    def test_vibe_is_scoped_to_the_prototype_not_the_session(self):
        docs = {
            "SKILL.md": self._read("skills", "workflow-router", "SKILL.md"),
            "vibe.md": self._read("skills", "workflow-router", "references", "vibe.md"),
            "commands/vibe.md": self._read("commands", "vibe.md"),
        }
        for name, text in docs.items():
            self.assertNotIn("rest of the session", text, name)
            self.assertNotIn("rest of this session", text, name)
            self.assertIn("No push and no PR", text, name)
        vibe = docs["vibe.md"]
        for ending in ("code that existed before the prototype",
                       "elevated-risk category",
                       "`/agent-team:build`",
                       "starts a different piece of work"):
            self.assertIn(ending, vibe.split("VIBE ends", 1)[1], ending)
        self.assertIn("VIBE never edits code in an elevated-risk category", vibe)
        self.assertIn("is NOT a VIBE declaration", vibe)
        for dropped in ('"thu nhanh"', '"lam thu"'):
            self.assertNotIn(dropped, vibe)
        self.assertIn("always leaves `VIBE`", self._read("commands", "build.md"))

    def test_ship_refuses_an_unhardened_prototype(self):
        ship = self._read("commands", "ship.md")
        self.assertIn("VIBE", ship)
        self.assertIn("hardened first", ship)

    def test_research_depth_budget_has_numbers(self):
        text = self._read("skills", "research-discipline", "SKILL.md")
        for budget in ("**quick**: 5 lookups or fewer", "**standard** (default): 15 lookups or fewer",
                       "**deep**: 40 lookups or fewer"):
            self.assertIn(budget, text)

    def test_docs_list_every_read_only_agent(self):
        doc = self._read("..", "..", "docs", "AGENTS.md")
        section = doc.split("agents are read-only", 1)[1].split("## ", 1)[0]
        for name in ("planner", "reviewer", "researcher", "router"):
            self.assertIn("`%s`" % name, section)
        readme = self._read("..", "..", "README.md")
        self.assertIn("`planner`, `reviewer`, `researcher` and `router` have Edit and Write removed", readme)

    def test_readme_lists_every_skill_one_per_line_in_order(self):
        """Every pull request that adds a skill edits this list: one line each,
        in a fixed order and with no total, so two of them do not collide."""
        skills_dir = os.path.join(ROOT, "skills")
        found = sorted(d for d in os.listdir(skills_dir)
                       if os.path.isfile(os.path.join(skills_dir, d, "SKILL.md")))
        readme = frontmatter(os.path.join(ROOT, "..", "..", "README.md"))[1]
        self.assertTrue("\n## Skills\n" in readme, "README has no '## Skills' heading")
        section = readme.split("\n## Skills\n", 1)[1].split("\n## ", 1)[0]
        bullets = [line for line in section.splitlines() if line.startswith("- ")]
        rows = [re.fullmatch(r"- `([a-z0-9-]+)`( \(activates on matching paths\))?", line)
                for line in bullets]
        self.assertNotIn(None, rows, bullets)
        # Equal to the sorted directory list: complete, no extras, in order.
        self.assertEqual([row.group(1) for row in rows], found)
        by_path = [s for s in found if re.search(
            r"^paths:", frontmatter(os.path.join(skills_dir, s, "SKILL.md"))[0], re.M)]
        self.assertEqual([row.group(1) for row in rows if row.group(2)], by_path)

    def test_readme_headings_carry_no_count(self):
        words = ("two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
                 "thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|"
                 "twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred")
        readme = frontmatter(os.path.join(ROOT, "..", "..", "README.md"))[1]
        headings = re.findall(r"^#{1,6} .*$", readme, re.M)
        counted = [h for h in headings if re.search(r"\d|\b(?:%s)\b" % words, h, re.I)]
        self.assertEqual(counted, [])

    def test_session_routing_message_names_the_exceptions_and_stays_small(self):
        """Injected into every session, so its size is paid on every request."""
        msg = self._routing_message()
        self.assertIn("VIBE", msg)
        self.assertIn("`researcher`", msg)
        self.assertIn("language the user writes in", msg)
        # 1039 bytes before VIBE, research and language; 1577 with their limits.
        self.assertLessEqual(len(msg.encode("utf-8")), 1600)

    def test_researcher_is_read_only_and_loads_its_skills(self):
        fm, text = frontmatter(os.path.join(ROOT, "agents", "researcher.md"))
        denied = re.search(r"^disallowedTools:\s*(.+)$", fm, re.M).group(1)
        for tool in ("Edit", "Write", "NotebookEdit", "Agent"):
            self.assertIn(tool, [t.strip() for t in denied.split(",")])
        self.assertRegex(text, r"(?m)^## What you do not do$")
        skills = re.findall(r"^  - ([a-z0-9-]+)$", fm, re.M)
        self.assertIn("research-discipline", skills)
        body = text[len(fm) + 8:]
        for skill in skills:
            self.assertIn("`%s`" % skill, body)

    def test_research_command_dispatches_the_researcher(self):
        fm, text = frontmatter(os.path.join(ROOT, "commands", "research.md"))
        self.assertRegex(fm, r"(?m)^description: \S")
        self.assertRegex(fm, r"(?m)^argument-hint: \S")
        self.assertIn("`researcher`", text)

    def test_research_discipline_is_short_and_its_references_exist(self):
        base = os.path.join(ROOT, "skills", "research-discipline")
        fm, text = frontmatter(os.path.join(base, "SKILL.md"))
        self.assertLessEqual(len(text.splitlines()), 200)
        listed = "".join(re.findall(r"^(?:description|when_to_use):\s*(.*)$", fm, re.M))
        self.assertLessEqual(len(listed), 1536)
        refs = set(re.findall(r"references/[\w-]+\.md", text))
        self.assertTrue(refs, "SKILL.md names no reference file")
        for rel in refs:
            self.assertTrue(os.path.isfile(os.path.join(base, rel)), rel)

    def test_router_and_fast_router_know_every_dispatchable_agent(self):
        names = {fn[:-3] for fn in os.listdir(os.path.join(ROOT, "agents"))
                 if fn.endswith(".md")} - {"router"}
        _, router = frontmatter(os.path.join(ROOT, "agents", "router.md"))
        with open(os.path.join(ROOT, "scripts", "fast_router.py"), encoding="utf-8") as fh:
            known = re.search(r"^KNOWN_AGENTS = \((.*?)\)", fh.read(), re.M | re.S).group(1)
        self.assertEqual(set(re.findall(r'"([a-z-]+)"', known)), names)
        listed = router.split("Only name agents that exist")[1]
        self.assertEqual(set(re.findall(r"`([a-z-]+)`", listed)), names)

    def test_vibe_cannot_be_stretched_past_the_prototype(self):
        """Pass-2 review: each of these was a sentence a model could misread."""
        base = os.path.join(ROOT, "skills", "workflow-router")
        with open(os.path.join(base, "references", "vibe.md"), encoding="utf-8") as fh:
            vibe = " ".join(fh.read().split())
        with open(os.path.join(base, "SKILL.md"), encoding="utf-8") as fh:
            skill = " ".join(fh.read().split())
        # The model's own edits end VIBE, not only the user's requests.
        self.assertIn("never edits, replaces or removes an existing line", vibe)
        self.assertIn("never edits an existing line", skill)
        # Wiring adds; it does not repoint.
        self.assertIn("never repoints an existing route or name", vibe)
        self.assertNotIn("one line wiring the prototype in is allowed", skill)
        # The prototype does not ride along on a later push.
        self.assertIn("stay out of every push and every PR", vibe)
        self.assertIn("every later push and PR", skill)
        # A word that names a thing is not a declaration, in the file that is loaded first.
        self.assertIn("only names a thing is not a declaration", skill)
        with open(os.path.join(ROOT, "commands", "ship.md"), encoding="utf-8") as fh:
            self.assertIn("anything else on this branch", fh.read())


if __name__ == "__main__":
    unittest.main()

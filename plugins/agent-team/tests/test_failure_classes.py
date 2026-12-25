"""The failure-class table is read by machines, so its shape is a contract."""

import os
import re
import unittest

from _load import ROOT

SKILL = os.path.join(ROOT, "skills", "tool-discipline")
TABLE = os.path.join(SKILL, "references", "failure-classes.tsv")
GUIDE = os.path.join(SKILL, "references", "shell-calls.md")
SKILL_MD = os.path.join(SKILL, "SKILL.md")
GATE_SKILL_MD = os.path.join(ROOT, "skills", "quality-gates", "SKILL.md")
COLUMNS = ["id", "real", "tool", "exit", "error_match", "command_match", "remedy", "owner"]
GATE_KINDS = ("typecheck", "lint", "test", "build", "audit", "scanner")


def table_lines():
    """Lines of the table without `#` comments: the header row, then the data rows."""
    with open(TABLE, encoding="utf-8", newline="") as fh:
        return [ln for ln in fh.read().split("\n") if ln and not ln.startswith("#")]


def rows():
    return [dict(zip(COLUMNS, ln.split("\t"))) for ln in table_lines()[1:]]


def row_for(class_id):
    return next(r for r in rows() if r["id"] == class_id)


def flat(path):
    """File text with whitespace runs collapsed, so a reflow breaks no assertion."""
    with open(path, encoding="utf-8") as fh:
        return " ".join(fh.read().split())


class FailureClasses(unittest.TestCase):
    def test_header_and_every_row_have_eight_columns(self):
        lines = table_lines()
        self.assertEqual(lines[0].split("\t"), COLUMNS)
        self.assertGreater(len(lines), 1)
        for line in lines[1:]:
            cells = line.split("\t")
            self.assertEqual(len(cells), 8, line)
            self.assertTrue(all(c.strip() for c in cells), "empty cell: " + line)

    def test_table_uses_lf_endings(self):
        with open(TABLE, "rb") as fh:
            self.assertNotIn(b"\r", fh.read())

    def test_ids_are_unique_and_unknown_is_last(self):
        ids = [r["id"] for r in rows()]
        self.assertEqual(len(ids), len(set(ids)), ids)
        self.assertEqual(ids[-1], "unknown", ids)

    def test_real_is_a_known_value(self):
        for row in rows():
            self.assertIn(row["real"], ("yes", "no", "expected"), row["id"])

    def test_built_in_matchers_are_known(self):
        for row in rows():
            if row["command_match"].startswith("@"):
                self.assertIn(row["command_match"], ("@probe", "@check"), row["id"])

    def test_built_in_matchers_cannot_shadow_a_specific_row(self):
        """First match wins: @probe and @check match on the command alone, so a
        row keyed on an error message must be tried before them."""
        classes = [r for r in rows() if r["id"] != "unknown"]
        builtin = [r["command_match"].startswith("@") for r in classes]
        self.assertEqual(builtin, sorted(builtin), [r["id"] for r in classes])

    def test_check_red_wins_over_probe_exit(self):
        """`cargo test | grep x` matches both, and the strict row must answer."""
        ids = [r["id"] for r in rows()]
        self.assertLess(ids.index("check-red"), ids.index("probe-exit"), ids)

    def test_input_validation_row_leaves_shell_tools_out(self):
        """A red test whose output names InputValidationError is not a bad tool call."""
        tools = row_for("tool-params")["tool"].split(",")
        for shell in ("*", "Bash", "PowerShell"):
            self.assertNotIn(shell, tools)
        for tool in ("Read", "Edit", "Monitor"):
            self.assertIn(tool, tools)

    def test_every_id_has_a_section_in_the_guide(self):
        with open(GUIDE, encoding="utf-8") as fh:
            headings = set(re.findall(r"^### (\S+)\s*$", fh.read(), re.M))
        for row in rows():
            self.assertIn(row["id"], headings)

    def test_every_owner_is_a_skill(self):
        for row in rows():
            self.assertTrue(os.path.isfile(os.path.join(ROOT, "skills", row["owner"], "SKILL.md")),
                            "%s: owner %s is not a skill" % (row["id"], row["owner"]))


class SafetyRules(unittest.TestCase):
    """Sentences that stop a real failure being read as noise. Do not lose them."""

    def test_quality_gates_refuses_the_probe_exception(self):
        text = flat(GATE_SKILL_MD)
        self.assertIn("probe exception", text)
        self.assertIn("never applies to a gate", text)

    def test_skill_keeps_the_never_on_a_check_rule(self):
        text = flat(SKILL_MD)
        self.assertIn("**Never on a check.**", text)
        self.assertIn("Do not add `|| true`, `; true` or `; $global:LASTEXITCODE = 0` "
                      "to a typecheck, lint, test, build, audit, scanner", text)

    def test_probe_remedy_names_every_gate_kind(self):
        remedy = row_for("probe-exit")["remedy"]
        for kind in GATE_KINDS:
            self.assertRegex(remedy, r"\b%s\b" % kind)
        self.assertIn("exit code you will report", remedy)

    def test_probe_remedy_does_not_assume_the_exit_was_harmless(self):
        remedy = row_for("probe-exit")["remedy"]
        self.assertTrue(remedy.startswith("If "), remedy)
        self.assertIn("stderr", remedy)
        self.assertIn("real failure", remedy)

    def test_cut_pipe_remedy_says_there_is_no_result_and_to_rerun(self):
        row = row_for("ps-pipe-cut")
        self.assertIn("no result", row["remedy"].lower())
        self.assertIn("re-run", row["remedy"])
        self.assertIn("real error", row["remedy"])
        self.assertNotEqual(row["real"], "no")

    def test_cut_pipe_is_never_called_noise(self):
        for path in (SKILL_MD, GUIDE):
            text = flat(path)
            self.assertNotIn("cut pipe's exit code", text, path)
            self.assertIn("no result", text.lower(), path)

    def test_cut_pipe_row_covers_every_spelling_of_the_cut(self):
        """The match is case-sensitive; a missed spelling falls through to check-red."""
        spellings = row_for("ps-pipe-cut")["command_match"].split("|")
        for cmdlet in ("Select-Object", "select-object", "Select", "select"):
            for flag in ("-First", "-first"):
                command = "npm test | %s %s 20" % (cmdlet, flag)
                with self.subTest(command=command):
                    self.assertTrue(any(s in command for s in spellings), spellings)

    def test_check_red_remedy_never_hides_the_exit_code(self):
        remedy = row_for("check-red")["remedy"]
        for phrase in ("never hide the exit code", "`|| true`", "`; true`",
                       "resetting `$LASTEXITCODE`"):
            self.assertIn(phrase, remedy)

    def test_guide_keeps_the_limit_on_probe_suppressors(self):
        with open(GUIDE, encoding="utf-8") as fh:
            paragraphs = [" ".join(p.split()) for p in fh.read().split("\n\n")]
        limit = [p for p in paragraphs if p.startswith("**The limit:**")]
        self.assertEqual(len(limit), 1, "the guide lost its **The limit:** paragraph")
        self.assertIn("never add", limit[0])
        for kind in GATE_KINDS:
            self.assertRegex(limit[0], r"\b%s\b" % kind)

    def test_skill_says_a_suppressor_hides_the_flag_not_the_error(self):
        self.assertIn("hides the error flag, not the error", flat(SKILL_MD))

    def test_worker_cap_advice_is_only_for_test_runners(self):
        """An out-of-memory typecheck or image build has no test workers to cap."""
        matches = row_for("runner-unbounded")["command_match"].split("|")
        self.assertNotIn("*", matches)
        for runner in ("jest", "vitest", "npm test", "pnpm run test", "yarn test"):
            self.assertIn(runner, matches)

    def test_guide_does_not_call_reading_a_missing_file_a_probe(self):
        section = flat(GUIDE).split("### probe-exit")[1].split("### ")[0]
        self.assertNotIn("`cat` of an optional file", section)
        self.assertIn("`[ -f x ] && cat x; true`", section)

    def test_heredoc_remedy_covers_the_short_command(self):
        remedy = row_for("heredoc-truncated")["remedy"]
        self.assertIn("6,000", remedy)
        self.assertIn("quoting error", remedy)


if __name__ == "__main__":
    unittest.main()

"""The fix-loop ledger: rows L1-L10, and counts that outlive a process."""

import itertools
import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
import unittest

from _load import ROOT, load

SCRIPT = os.path.join(ROOT, "scripts", "loop_ledger.py")

# The pattern `guards/tier.rs` treats as a tier announcement.
TIER_ANNOUNCE = re.compile(r"`(QUICK|FEATURE|PROJECT)`\s?[-–—]", re.IGNORECASE)

RECORD = re.compile(
    r"^`(?P<outcome>[A-Z]+)` — (?P<reason>[^\[\]]+) "
    r"\[loop/(?P<row>L\d+); saw: passes=(?P<passes>\d+) attempts=(?P<attempts>\d+) "
    r"seq=(?P<seq>\d+); unknown: none\]$"
)

OUTCOMES = ("FIX", "DEBUG", "ESCALATE", "ACCEPT", "VERIFY", "ARBITRATE")
STORY = "checkout totals"
FINDING = "src/invoice.py#float-rounding"

# (row, outcome, severity, novelty, verified, passes, attempts)
CASES = [
    ("L1", "ARBITRATE", "boundary", "new", "yes", 1, 0),
    ("L2", "VERIFY", "blocking", "new", "no", 1, 0),
    ("L3", "ACCEPT", "consider", "new", "yes", 1, 0),
    ("L4", "FIX", "should-fix", "new", "yes", 2, 0),
    ("L5", "ACCEPT", "should-fix", "still-failing", "yes", 2, 1),
    ("L6", "ESCALATE", "blocking", "new", "yes", 3, 0),
    ("L7", "ESCALATE", "blocking", "relitigated", "yes", 1, 1),
    ("L8", "DEBUG", "blocking", "still-failing", "yes", 2, 1),
    ("L9", "FIX", "blocking", "new", "yes", 1, 0),
]

# Inputs that match more than one row: (earlier row, severity, novelty,
# verified, passes, attempts)
ORDER_CASES = [
    ("L1", "boundary", "new", "no", 3, 2),
    ("L2", "consider", "new", "no", 1, 0),
    ("L2", "gate", "still-failing", "no", 3, 2),
    ("L3", "consider", "still-failing", "yes", 3, 2),
    ("L5", "should-fix", "new", "yes", 3, 0),
    ("L6", "gate", "still-failing", "yes", 3, 2),
    ("L6", "blocking", "relitigated", "yes", 1, 2),
    ("L7", "gate", "relitigated", "yes", 1, 1),
    ("L8", "gate", "new", "yes", 0, 0),
    ("L8", "gate", "still-failing", "yes", 3, 0),
]


class CliTest(unittest.TestCase):
    """Every call is its own interpreter, as it is in a session."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.state_dir = os.path.join(self.dir, ".agent-team", "loop")

    def env(self, **extra):
        env = dict(os.environ)
        env.pop("CLAUDE_PROJECT_DIR", None)
        env.update(extra)
        return env

    def run_raw(self, *args, cwd=None, env=None):
        return subprocess.run(
            [sys.executable, SCRIPT, *args],
            capture_output=True,
            encoding="utf-8",
            cwd=cwd or self.dir,
            env=env or self.env(),
            timeout=60,
        )

    def cli(self, *args):
        return self.run_raw(*args, "--dir", self.dir)

    def ok(self, *args):
        result = self.cli(*args)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout.strip()

    def ask(self, severity="blocking", novelty="new", verified="yes", story=STORY, finding=FINDING):
        line = self.ok(
            "next", story, finding,
            "--severity", severity, "--novelty", novelty, "--verified", verified,
        )
        match = RECORD.match(line)
        self.assertIsNotNone(match, f"not a record line: {line!r}")
        return match

    def state_files(self):
        if not os.path.isdir(self.state_dir):
            return []
        return sorted(f for f in os.listdir(self.state_dir) if f.endswith(".json"))

    def replay(self, passes, attempts):
        self.ok("start", STORY, "--reset")
        for _ in range(passes):
            self.ok("pass", STORY)
        for _ in range(attempts):
            self.ok("attempt", STORY, FINDING, "--by", "implementer")


class RowTest(unittest.TestCase):
    def setUp(self):
        self.ledger = load("scripts", "loop_ledger")

    def decide(self, severity, novelty, verified, passes, attempts):
        return self.ledger.decide(
            self.ledger.Facts(severity, novelty, verified == "yes", passes, attempts)
        )

    def test_the_table_is_ten_rows_in_order_with_closed_outcomes(self):
        self.assertEqual([r.id for r in self.ledger.ROWS], [f"L{n}" for n in range(1, 11)])
        self.assertEqual(sorted(self.ledger.OUTCOMES), sorted(OUTCOMES))
        for row in self.ledger.ROWS:
            with self.subTest(row=row.id):
                self.assertIn(row.outcome, OUTCOMES)
                self.assertNotIn(row.outcome, ("QUICK", "FEATURE", "PROJECT"))
                self.assertTrue(row.reason)

    def test_each_row_is_reached(self):
        for row_id, outcome, *facts in CASES:
            with self.subTest(row=row_id):
                row = self.decide(*facts)
                self.assertEqual((row.id, row.outcome), (row_id, outcome))

    def test_first_match_wins(self):
        for row_id, *facts in ORDER_CASES:
            with self.subTest(facts=facts):
                self.assertEqual(self.decide(*facts).id, row_id)

    def test_a_label_outside_the_set_falls_to_the_catch_all(self):
        row = self.decide("minor", "new", "yes", 1, 0)
        self.assertEqual((row.id, row.outcome), ("L10", "ESCALATE"))

    def test_no_allowed_argument_reaches_the_catch_all(self):
        # L10 is only for a label the CLI already refuses: this documents it.
        reached = {
            self.decide(*facts).id
            for facts in itertools.product(
                self.ledger.SEVERITIES, self.ledger.NOVELTIES, ("yes", "no"), range(5), range(4)
            )
        }
        self.assertEqual(reached, {f"L{n}" for n in range(1, 10)})

    def test_a_finding_called_new_after_one_attempt_gets_no_second_blind_fix(self):
        # The count on disk beats the novelty label: one fix was already tried.
        row = self.decide("blocking", "new", "yes", 2, 1)
        self.assertEqual((row.id, row.outcome), ("L8", "DEBUG"))

    def test_a_blocking_finding_never_attempted_is_fixed(self):
        # still-failing is taken by L8 before it can reach L9.
        for novelty in ("new", "relitigated"):
            with self.subTest(novelty=novelty):
                row = self.decide("blocking", novelty, "yes", 1, 0)
                self.assertEqual((row.id, row.outcome), ("L9", "FIX"))

    def test_the_pass_budget_does_not_apply_to_a_gate_failure(self):
        for passes, attempts in ((3, 0), (3, 1), (9, 0)):
            with self.subTest(passes=passes, attempts=attempts):
                row = self.decide("gate", "new", "yes", passes, attempts)
                self.assertEqual((row.id, row.outcome), ("L8", "DEBUG"))

    def test_a_gate_failure_still_has_the_attempt_budget(self):
        for passes in (0, 3):
            with self.subTest(passes=passes):
                row = self.decide("gate", "new", "yes", passes, 2)
                self.assertEqual((row.id, row.outcome), ("L6", "ESCALATE"))

    def test_the_pass_budget_still_stops_a_blocking_finding(self):
        row = self.decide("blocking", "new", "yes", 3, 0)
        self.assertEqual((row.id, row.outcome), ("L6", "ESCALATE"))

    def test_relitigated_after_one_attempt_still_escalates(self):
        row = self.decide("blocking", "relitigated", "yes", 1, 1)
        self.assertEqual((row.id, row.outcome), ("L7", "ESCALATE"))


class NextTest(CliTest):
    def test_each_row_is_reached_from_recorded_counts(self):
        for row_id, outcome, severity, novelty, verified, passes, attempts in CASES:
            with self.subTest(row=row_id):
                self.replay(passes, attempts)
                match = self.ask(severity, novelty, verified)
                self.assertEqual(
                    match.group("outcome", "row", "passes", "attempts"),
                    (outcome, row_id, str(passes), str(attempts)),
                )
                self.assertIsNone(TIER_ANNOUNCE.search(match.group(0)))

    def test_new_after_one_recorded_attempt_goes_to_the_debugger(self):
        self.replay(1, 1)
        match = self.ask("blocking", "new")
        self.assertEqual(match.group("outcome", "row"), ("DEBUG", "L8"))

    def test_seq_increases_on_every_call_and_survives_a_reset(self):
        self.ok("start", STORY)
        first = int(self.ask().group("seq"))
        self.ok("pass", STORY)
        second = int(self.ask().group("seq"))
        self.ok("start", STORY, "--reset")
        third = int(self.ask().group("seq"))
        self.assertLess(first, second)
        self.assertLess(second, third)

    def test_attempts_are_counted_per_finding(self):
        self.ok("start", STORY)
        self.ok("attempt", STORY, FINDING, "--by", "implementer")
        self.assertEqual(self.ask(finding="src/other.py#leak").group("attempts"), "0")
        self.assertEqual(self.ask().group("attempts"), "1")

    def test_invalid_values_exit_non_zero_and_name_the_allowed_ones(self):
        self.ok("start", STORY)
        good = {"--severity": "blocking", "--novelty": "new", "--verified": "yes"}
        bad = {
            "--severity": ("MINOR", "should-fix"),
            "--novelty": ("seen", "still-failing"),
            "--verified": ("maybe", "no"),
        }
        for option, (value, allowed) in bad.items():
            with self.subTest(option=option):
                args = [x for pair in {**good, option: value}.items() for x in pair]
                result = self.cli("next", STORY, FINDING, *args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(allowed, result.stderr)
                self.assertEqual(result.stdout, "")

    def test_help_lists_commands_and_outcomes(self):
        result = self.run_raw("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        for word in ("start", "pass", "attempt", "show", "next", *OUTCOMES):
            self.assertIn(word, result.stdout)
        self.assertIn(
            "A severity outside the allowed set is rejected before the table: "
            "have the reviewer restate it.",
            " ".join(result.stdout.split()),
        )


class StateTest(CliTest):
    def test_absent_state_is_never_read_as_zero(self):
        expected = f"loop story={STORY}: absent (never started)"
        commands = [
            ("pass", STORY),
            ("attempt", STORY, FINDING, "--by", "implementer"),
            ("show", STORY),
            ("next", STORY, FINDING, "--severity", "blocking", "--novelty", "new",
             "--verified", "yes"),
        ]
        for command in commands:
            with self.subTest(command=command[0]):
                result = self.cli(*command)
                self.assertEqual((result.returncode, result.stdout.strip()), (2, expected))
        self.assertEqual(self.state_files(), [])

    def test_corrupt_state_is_reported_and_not_read(self):
        self.ok("start", STORY)
        path = os.path.join(self.state_dir, self.state_files()[0])
        for content in (b"{not json", b"[]", b'{"passes": "1"}', b"\xff\xfe"):
            with self.subTest(content=content):
                with open(path, "wb") as handle:
                    handle.write(content)
                for command in (("show", STORY), ("pass", STORY)):
                    result = self.cli(*command)
                    self.assertEqual(
                        (result.returncode, result.stdout.strip()),
                        (2, f"loop story={STORY}: corrupt"),
                        result.stderr,
                    )
                with open(path, "rb") as handle:
                    self.assertEqual(handle.read(), content)

    def test_start_replaces_a_corrupt_file_and_says_so(self):
        self.ok("start", STORY)
        path = os.path.join(self.state_dir, self.state_files()[0])
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("{not json")
        self.assertIn("corrupt", self.ok("start", STORY))
        self.assertIn("passes=0", self.ok("show", STORY))

    def test_start_keeps_existing_counts_unless_reset(self):
        self.replay(2, 1)
        self.assertIn("already started", self.ok("start", STORY))
        self.assertIn("passes=2", self.ok("show", STORY))
        self.ok("start", STORY, "--reset")
        shown = self.ok("show", STORY)
        self.assertIn("passes=0", shown)
        self.assertNotIn(FINDING, shown)

    def test_counts_persist_across_processes(self):
        self.ok("start", STORY)
        self.ok("pass", STORY)
        self.ok("attempt", STORY, FINDING, "--by", "implementer")
        self.ok("attempt", STORY, FINDING, "--by", "debugger")
        shown = self.ok("show", STORY, FINDING)
        self.assertIn("passes=1", shown)
        self.assertIn("attempts=2", shown)
        self.assertIn("implementer, debugger", shown)

    def test_show_lists_every_finding_or_only_the_one_asked(self):
        self.ok("start", STORY)
        self.ok("attempt", STORY, FINDING, "--by", "implementer")
        self.ok("attempt", STORY, "src/other.py#leak", "--by", "debugger")
        self.assertIn("src/other.py#leak", self.ok("show", STORY))
        self.assertNotIn("src/other.py#leak", self.ok("show", STORY, FINDING))

    def test_a_windows_path_and_a_posix_path_are_one_finding(self):
        self.ok("start", STORY)
        self.ok("attempt", STORY, FINDING.replace("/", "\\"), "--by", "implementer")
        self.assertEqual(self.ask().group("attempts"), "1")

    def test_parallel_calls_lose_no_count(self):
        # Several fix dispatches sent in one message record themselves at once.
        self.ok("start", STORY)
        command = [sys.executable, SCRIPT, "attempt", STORY, FINDING,
                   "--by", "implementer", "--dir", self.dir]
        running = [
            subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             env=self.env())
            for _ in range(12)
        ]
        for process in running:
            out, err = process.communicate(timeout=60)
            self.assertEqual(process.returncode, 0, out + err)
        self.assertIn("attempts=12", self.ok("show", STORY, FINDING))

    def test_a_lock_left_by_a_killed_process_is_taken_over(self):
        self.ok("start", STORY)
        lock = os.path.join(self.state_dir, self.state_files()[0])[: -len(".json")] + ".lock"
        with open(lock, "w", encoding="utf-8"):
            pass
        os.utime(lock, (0, 0))
        self.ok("pass", STORY)
        self.assertFalse(os.path.exists(lock))

    def test_the_state_directory_ignores_itself(self):
        self.ok("start", STORY)
        with open(os.path.join(self.state_dir, ".gitignore"), encoding="utf-8") as handle:
            self.assertEqual(handle.read().strip(), "*")
        leftovers = sorted(os.listdir(self.state_dir))
        self.assertEqual(leftovers, sorted([".gitignore", *self.state_files()]))

    def test_slug_is_safe_and_stable_for_vietnamese_names(self):
        name = "Thanh toán đơn hàng: bước 2/3"
        self.ok("start", name)
        (file,) = self.state_files()
        self.assertRegex(file, r"^thanh-toan-don-hang-buoc-2-3-[0-9a-f]{8}\.json$")
        # The same name typed decomposed is the same story.
        self.assertIn("passes=0", self.ok("show", unicodedata.normalize("NFD", name)))
        with open(os.path.join(self.state_dir, file), encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["story"], name)
        # Without the diacritics it is a different story, not the same file.
        self.assertEqual(self.cli("show", "Thanh toan don hang: buoc 2/3").returncode, 2)

    def test_hostile_names_stay_inside_the_state_directory(self):
        for name in ("CON", "../../escape", "???", "x" * 500):
            with self.subTest(name=name[:12]):
                self.ok("start", name)
        files = self.state_files()
        self.assertEqual(len(files), 4)
        for file in files:
            self.assertRegex(file, r"^[a-z0-9][a-z0-9-]{0,80}\.json$")
            self.assertNotEqual(file.lower(), "con.json")

    def test_an_empty_name_is_refused(self):
        result = self.cli("start", "   ")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.state_files(), [])

    def test_output_is_utf8_on_a_cp1252_console(self):
        env = self.env(PYTHONIOENCODING="cp1252", PYTHONUTF8="0")
        name = "đơn hàng"
        result = self.run_raw("start", name, "--dir", self.dir, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(name, result.stdout)


class LastDecisionTest(CliTest):
    """What `next` decided stays on disk, and `attempt` is checked against it."""

    WARNING = "attempt recorded without a FIX/DEBUG decision for this finding"

    def attempt(self):
        result = self.cli("attempt", STORY, FINDING, "--by", "implementer")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("attempts=", result.stdout)
        self.assertNotIn(self.WARNING, result.stdout)
        return result.stderr.strip()

    def test_show_prints_the_last_outcome_even_before_any_attempt(self):
        self.ok("start", STORY)
        seq = self.ask().group("seq")
        self.assertIn(f"finding={FINDING}: attempts=0 last=FIX [loop/L9 seq={seq}]",
                      self.ok("show", STORY))

    def test_show_prints_only_the_latest_outcome(self):
        self.ok("start", STORY)
        self.ask()
        self.attempt()
        seq = self.ask().group("seq")
        shown = self.ok("show", STORY, FINDING)
        self.assertIn(f"attempts=1 by=implementer last=DEBUG [loop/L8 seq={seq}]", shown)
        self.assertNotIn("last=FIX", shown)

    def test_an_attempt_after_fix_or_debug_is_silent(self):
        for severity, outcome in (("blocking", "FIX"), ("gate", "DEBUG")):
            with self.subTest(outcome=outcome):
                self.ok("start", STORY, "--reset")
                self.assertEqual(self.ask(severity).group("outcome"), outcome)
                self.assertEqual(self.attempt(), "")

    def test_an_attempt_without_a_decision_is_recorded_and_warned(self):
        self.ok("start", STORY)
        warning = self.attempt()
        self.assertIn(self.WARNING, warning)
        self.assertEqual(len(warning.splitlines()), 1)
        self.assertIn("attempts=1", self.ok("show", STORY, FINDING))

    def test_an_attempt_after_another_outcome_is_warned(self):
        self.ok("start", STORY)
        self.assertEqual(self.ask(verified="no").group("outcome"), "VERIFY")
        self.assertIn(self.WARNING, self.attempt())

    def test_a_decision_for_another_finding_does_not_count(self):
        self.ok("start", STORY)
        self.ask(finding="src/other.py#leak")
        self.assertIn(self.WARNING, self.attempt())

    def test_a_reset_forgets_the_decisions(self):
        self.ok("start", STORY)
        self.ask()
        self.ok("start", STORY, "--reset")
        self.assertNotIn(FINDING, self.ok("show", STORY))
        self.assertIn(self.WARNING, self.attempt())

    def test_a_state_file_written_before_decisions_were_recorded_loads(self):
        self.ok("start", STORY)
        path = os.path.join(self.state_dir, self.state_files()[0])
        old = {"story": STORY, "passes": 2, "seq": 5, "findings": {FINDING: ["implementer"]}}
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(old, handle)
        shown = self.ok("show", STORY)
        self.assertIn("passes=2 seq=5", shown)
        self.assertIn("attempts=1 by=implementer", shown)
        self.assertNotIn("last=", shown)
        self.assertIn(self.WARNING, self.attempt())
        self.assertEqual(self.ask().group("attempts"), "2")

    def test_a_damaged_decision_record_is_reported_as_corrupt(self):
        self.ok("start", STORY)
        path = os.path.join(self.state_dir, self.state_files()[0])
        for last in ([], {FINDING: "FIX"}, {FINDING: {"outcome": "FIX"}}):
            with self.subTest(last=last):
                with open(path, "w", encoding="utf-8") as handle:
                    json.dump({"passes": 0, "seq": 1, "findings": {}, "last": last}, handle)
                result = self.cli("show", STORY)
                self.assertEqual(
                    (result.returncode, result.stdout.strip()),
                    (2, f"loop story={STORY}: corrupt"),
                    result.stderr,
                )


class ProjectDirTest(CliTest):
    """Without --dir: CLAUDE_PROJECT_DIR, then the git top level, then cwd."""

    def make(self, name):
        path = os.path.join(self.dir, name)
        os.makedirs(path)
        return path

    def assert_state_in(self, root, **kwargs):
        result = self.run_raw("start", STORY, **kwargs)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(os.path.isdir(os.path.join(root, ".agent-team", "loop")), result.stdout)

    def test_the_project_variable_wins(self):
        project, elsewhere = self.make("project"), self.make("elsewhere")
        self.assert_state_in(project, cwd=elsewhere, env=self.env(CLAUDE_PROJECT_DIR=project))

    def test_then_the_git_top_level(self):
        repo = self.make("repo")
        subprocess.run(["git", "init", "-q", repo], check=True, timeout=60)
        nested = self.make(os.path.join("repo", "src", "deep"))
        self.assert_state_in(repo, cwd=nested)

    def test_then_the_current_directory(self):
        plain = self.make("plain")
        self.assert_state_in(plain, cwd=plain, env=self.env(GIT_CEILING_DIRECTORIES=self.dir))


if __name__ == "__main__":
    unittest.main()

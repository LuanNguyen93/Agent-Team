"""The offline router's rule table, and how eval.py scores routing cases."""

import contextlib
import dataclasses
import io
import json
import os
import re
import sys
import tempfile
import unicodedata
import unittest
from unittest.mock import patch

from _load import load

router = load("scripts", "fast_router")
evals = load("scripts", "eval")

# The pattern the tier guard (kernel/rust/src/guards/tier.rs) reads as a tier announcement.
TIER_RE = re.compile("`(QUICK|FEATURE|PROJECT)`\\s*[-\u2013\u2014]", re.IGNORECASE)
BACKTICKED_TIER_RE = re.compile(r"`(QUICK|FEATURE|PROJECT)`", re.IGNORECASE)

OUTCOMES = ("QUESTION", "DIAGNOSIS", "OPERATION", "QUICK", "FEATURE", "PROJECT", "UNCLASSIFIED")
RULE_IDS = ["R%02d" % n for n in range(1, 13)] + ["R99"]

# A second phrasing per rule, beside the example the table itself carries.
SECOND_PHRASING = {
    "R01": ("t\u1ea1i sao build b\u1ecb l\u1ed7i v\u1eady?", "DIAGNOSIS"),
    "R02": ("c\u00f3 c\u00e1ch n\u00e0o ch\u1ea1y test nhanh h\u01a1n kh\u00f4ng?", "QUESTION"),
    "R03": ("\u0111\u1ea9y code l\u00ean main", "OPERATION"),
    "R04": ("t\u00ecm nguy\u00ean nh\u00e2n \u0111\u0103ng nh\u1eadp ch\u1eadm", "DIAGNOSIS"),
    "R05": ("Fix the login bug and add a password reset screen", "UNCLASSIFIED"),
    "R06": ("Bump the dependencies in all services", "UNCLASSIFIED"),
    "R07": ("vi\u1ebft l\u1ea1i to\u00e0n b\u1ed9 \u1ee9ng d\u1ee5ng b\u1eb1ng Flutter", "PROJECT"),
    "R08": ("\u0111\u1ed5i t\u00ean bi\u1ebfn userName", "QUICK"),
    "R09": ("th\u00eam c\u1ed9t ghi ch\u00fa v\u00e0o b\u1ea3ng \u0111\u01a1n h\u00e0ng", "UNCLASSIFIED"),
    "R10": ("Add a retry, the button does nothing", "UNCLASSIFIED"),
    "R11": ("Add multi currency support to everything", "UNCLASSIFIED"),
    "R12": ("th\u00eam m\u00e0n h\u00ecnh \u0111\u0103ng nh\u1eadp", "FEATURE"),
    "R99": ("make it faster", "UNCLASSIFIED"),
}


def plain(text):
    """The same text typed without Vietnamese diacritics."""
    decomposed = unicodedata.normalize("NFD", text.replace("\u0111", "d"))
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def run_cli(*argv, rules=None):
    out, err = io.StringIO(), io.StringIO()
    kwargs = {} if rules is None else {"rules": rules}
    code = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            router.main(list(argv), **kwargs)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class RouterAssertions(unittest.TestCase):
    def assert_outcome(self, text, outcome, rule=None):
        decision = router.classify_offline(text)
        self.assertEqual(decision.outcome, outcome, f"{text!r}: {decision.rule} {decision.reason}")
        if rule:
            self.assertEqual(decision.rule, rule, f"{text!r}: {decision.reason}")

    def assert_unclassified(self, *texts):
        for text in texts:
            with self.subTest(text=text):
                self.assert_outcome(text, "UNCLASSIFIED")


class RuleTableTest(RouterAssertions):
    def test_outcome_set_is_closed(self):
        self.assertEqual(router.OUTCOMES, OUTCOMES)

    def test_rules_are_the_planned_ids_in_order(self):
        self.assertIsInstance(router.RULES, tuple)
        self.assertEqual([r.id for r in router.RULES], RULE_IDS)

    def test_each_rule_fires_on_its_example(self):
        for rule in router.RULES:
            with self.subTest(rule=rule.id, text=rule.example):
                self.assert_outcome(rule.example, rule.outcome, rule.id)

    def test_each_rule_fires_on_a_second_phrasing(self):
        for rule_id, (text, outcome) in SECOND_PHRASING.items():
            for variant in (text, plain(text), unicodedata.normalize("NFD", text)):
                # Without accents "th\u00eam" is the English word "them", so it is not a signal.
                if variant != text and "th\u00eam c\u1ed9t" in text:
                    continue
                if variant == plain(text) and variant != text and rule_id == "R12":
                    variant = "them man hinh dang nhap"
                with self.subTest(rule=rule_id, text=variant):
                    self.assert_outcome(variant, outcome, rule_id)

    def test_a_decision_names_its_rule_reason_and_unknown(self):
        decision = router.classify_offline("asdf qwerty")
        self.assertEqual(
            [f.name for f in dataclasses.fields(decision)],
            ["outcome", "rule", "reason", "unknown", "parallel_safe", "suggested_agents"],
        )
        self.assertEqual(decision.rule, "R99")
        self.assertTrue(decision.reason)
        self.assertNotEqual(decision.unknown, "none")

    def test_a_classified_outcome_has_nothing_unknown(self):
        self.assertEqual(router.classify_offline("Fix typo in README").unknown, "none")


class ProbeTest(RouterAssertions):
    """The requests the decision audit probed, and the new non-build outcomes."""

    def test_typo_fix_is_quick(self):
        self.assert_outcome("fix typo in checkout header", "QUICK")

    def test_new_endpoint_is_feature(self):
        self.assert_outcome("Add a POST /vouchers endpoint with an expiry check", "FEATURE")

    def test_make_it_faster_is_unclassified(self):
        self.assert_unclassified("make it faster")

    def test_fix_and_add_is_unclassified_not_quick(self):
        self.assert_unclassified("fix logout crash and add audit log")

    def test_money_migration_is_never_quick(self):
        for text in ("migrate orders money to minor units", "fix the orders money migration"):
            with self.subTest(text=text):
                outcome = router.classify_offline(text).outcome
                self.assertIn(outcome, ("PROJECT", "UNCLASSIFIED"))

    def test_why_it_fails_is_diagnosis(self):
        for text in ("why does the deploy job keep failing?",
                     "Why does the enable toggle do nothing?",
                     "Why does the app crash on start?",
                     "can you check why the login is broken",
                     "investigate the flaky payment test"):
            with self.subTest(text=text):
                self.assert_outcome(text, "DIAGNOSIS")

    def test_a_question_is_not_a_change(self):
        for text in ("is there a way to speed up CI?",
                     "how do I fix a merge conflict?",
                     "which library should we use for dates?",
                     "how to add a column to a table?",
                     "l\u00e0m sao \u0111\u1ec3 t\u0103ng t\u1ed1c CI?"):
            with self.subTest(text=text):
                self.assert_outcome(text, "QUESTION")

    def test_a_question_that_asks_for_the_change_is_not_read_only(self):
        for text in ("why does the app crash on start? fix it",
                     "investigate the flaky test and fix it",
                     "Can you add a CSV export?"):
            with self.subTest(text=text):
                self.assertNotIn(router.classify_offline(text).outcome, ("QUESTION", "DIAGNOSIS"))

    def test_git_deploy_and_data_actions_are_operations(self):
        for text in ("merge uat into main",
                     "merge uat v\u00e0o main",
                     "g\u1ed9p nh\u00e1nh uat v\u00e0o main",
                     "please push this branch to origin",
                     "commit and push the changes",
                     "deploy the app to staging",
                     "create a pull request",
                     "delete the merged branches",
                     "back up the production database",
                     "run the migrations on staging",
                     "sao l\u01b0u database",
                     "tri\u1ec3n khai l\u00ean production"):
            with self.subTest(text=text):
                self.assert_outcome(text, "OPERATION", "R03")

    def test_an_operation_needs_a_verb_and_a_git_deploy_or_data_object(self):
        for text in ("merge the two dropdown components",
                     "merge the main and sidebar menus",
                     "g\u1ed9p hai dropdown l\u1ea1i",
                     "push the button to the left",
                     "release the lock in the worker",
                     "Deploy script should retry",
                     "revert the button colour",
                     "merge uat into main and fix the login bug",
                     "add a deploy to staging button"):
            with self.subTest(text=text):
                self.assertNotEqual(router.classify_offline(text).outcome, "OPERATION", text)

    def test_a_modifier_after_the_branch_keeps_it_an_operation(self):
        for text in ("\u0111\u1ea9y nh\u00e1nh hi\u1ec7n t\u1ea1i l\u00ean origin",
                     "push nh\u00e1nh hi\u1ec7n t\u1ea1i l\u00ean origin",
                     "\u0111\u1ea9y nh\u00e1nh n\u00e0y l\u00ean origin",
                     "push nh\u00e1nh feat/login l\u00ean origin",
                     "\u0111\u1ea9y nh\u00e1nh feat/x l\u00ean origin",
                     "\u0111\u1ea9y branch n\u00e0y l\u00ean origin",
                     "push nh\u00e1nh l\u00ean origin",
                     "merge nh\u00e1nh n\u00e0y v\u00e0o main",
                     "push the current branch to origin",
                     "push this branch to origin"):
            for variant in (text, plain(text)):
                with self.subTest(text=variant):
                    self.assert_outcome(variant, "OPERATION", "R03")

    def test_moving_or_deleting_code_is_not_a_git_operation(self):
        for text in ("merge the two dropdown components",
                     "\u0111\u1ea9y logic validate l\u00ean component cha",
                     "\u0111\u1ea9y nh\u00e1nh else l\u00ean \u0111\u1ea7u h\u00e0m",
                     "delete the unused helper functions",
                     "xo\u00e1 h\u00e0m kh\u00f4ng d\u00f9ng trong utils",
                     "delete the database seeds",
                     "drop the database seed"):
            with self.subTest(text=text):
                self.assertNotEqual(router.classify_offline(text).outcome, "OPERATION", text)

    def test_chatter_and_noise_are_unclassified(self):
        self.assert_unclassified("thanks, looks good", "asdf qwerty", "")


class WordListTest(RouterAssertions):
    def test_no_signal_is_unclassified(self):
        self.assert_unclassified("Make the app faster", "improve the dashboard",
                                 "the thing with the stuff")

    def test_conflicting_signals_are_unclassified(self):
        self.assert_unclassified("Fix a typo and rewrite the whole backend from scratch")

    def test_quick_word_with_scope_or_architecture_word_is_unclassified(self):
        self.assert_unclassified("Refactor the whole app into microservices",
                                 "Rename the helpers across the entire codebase",
                                 "Fix everything")

    def test_a_symptom_report_is_not_a_feature(self):
        self.assert_unclassified("The enable toggle does nothing", "The allow list is wrong")

    def test_feature_verb_counts_only_where_it_is_the_action(self):
        for text in ("Can you add a CSV export", "We need to validate the phone number",
                     "Signup should reject disposable emails"):
            with self.subTest(text=text):
                self.assert_outcome(text, "FEATURE")

    def test_building_a_whole_thing_is_never_a_feature(self):
        self.assert_unclassified("Build a CRM", "Create a payments service",
                                 "Develop a customer portal", "Add reporting with its own database")

    def test_a_larger_task_behind_a_small_first_clause_is_unclassified(self):
        self.assert_unclassified("Fix the billing system so it supports multiple currencies",
                                 "Refactor the backend into separate services",
                                 "Rename the app and turn it into a marketplace",
                                 "Fix checkout; also we want subscriptions",
                                 "Add OAuth login and replace our whole user store",
                                 "Build an e-commerce store")

    def test_vietnamese_compound_requests_are_unclassified(self):
        for text in ("\u0111\u1ed5i t\u00ean app r\u1ed3i chuy\u1ec3n n\u00f3 sang b\u00e1n h\u00e0ng",
                     "s\u1eeda l\u1ed7i thanh to\u00e1n, \u0111\u1ed3ng th\u1eddi mu\u1ed1n b\u00e1n g\u00f3i thu\u00ea bao",
                     "s\u1eeda l\u1ed7i \u0111\u0103ng nh\u1eadp v\u00e0 thay c\u00e1ch l\u01b0u ng\u01b0\u1eddi d\u00f9ng"):
            self.assert_unclassified(text, plain(text))

    def test_a_conjunction_without_a_new_verb_or_a_small_unit_stays_classified(self):
        for text, outcome in (
                ("Fix typo in README line 42", "QUICK"),
                ("Rename userProfileUrl to avatarUrl in types/user.ts and its callers", "QUICK"),
                ("Design and build a multi-tenant billing platform from scratch", "PROJECT"),
                ("Add an upload API and an upload dialog in settings", "FEATURE"),
                ("Create a button for the app", "FEATURE"),
                ("Build a responsive data table with sorting and pagination", "FEATURE")):
            with self.subTest(text=text):
                self.assert_outcome(text, outcome)

    def test_model_prompt_does_not_call_one_column_a_migration(self):
        self.assertIn("one additive column is not that", router.ROUTER_SYSTEM_INSTRUCTION)

    def test_ui_inside_build_does_not_make_a_frontend(self):
        decision = router.classify_offline("Add an endpoint that triggers a build")
        self.assertFalse(decision.parallel_safe)

    def test_substrings_inside_words_are_not_signals(self):
        # "api" in "capital", "auth" in "author", "job" in "jobless".
        decision = router.classify_offline("Add a button showing the capital of the author, jobless or not")
        self.assertFalse(decision.parallel_safe)
        # "bump" in "bumper", "add" in "address", "fix" in "prefix".
        self.assert_unclassified("bumper stickers", "the address prefix")

    def test_strong_signals(self):
        self.assert_outcome("Fix the race condition in the payment ledger double-spend path", "QUICK")
        self.assert_outcome("Fix the build", "QUICK")
        self.assert_outcome("Add missing null check in the discount helper", "QUICK")
        self.assert_outcome("Reject emails without a TLD at signup", "FEATURE")
        self.assert_outcome("Build a new service for sending notifications", "PROJECT")

    def test_vietnamese_with_and_without_diacritics(self):
        for text, outcome in (
                ("s\u1eeda l\u1ed7i ch\u00ednh t\u1ea3 trong README", "QUICK"),
                ("\u0111\u1ed5i t\u00ean bi\u1ebfn userName", "QUICK"),
                ("n\u00e2ng c\u1ea5p th\u01b0 vi\u1ec7n axios", "QUICK"),
                ("th\u00eam m\u00e0n h\u00ecnh \u0111\u0103ng nh\u1eadp", "FEATURE"),
                ("x\u00e2y d\u1ef1ng h\u1ec7 th\u1ed1ng qu\u1ea3n l\u00fd kho t\u1eeb \u0111\u1ea7u", "PROJECT")):
            # macOS can hand over decomposed (NFD) text.
            for variant in (text, plain(text), unicodedata.normalize("NFD", text)):
                with self.subTest(text=variant):
                    self.assert_outcome(variant, outcome)

    def test_english_them_is_not_vietnamese_them(self):
        self.assert_outcome("Rename them to match the file", "QUICK")


class LineFormatTest(unittest.TestCase):
    def line(self, text):
        return router.format_line(router.classify_offline(text))

    def test_tier_line_carries_the_record_and_the_trailing_fields(self):
        line = router.format_line(router.RouteDecision(
            "QUICK", "R08", "why", "none", False, ["implementer"]))
        self.assertEqual(
            line, "`QUICK` \u2014 why [kind/offline:R08; unknown: none] (serial, agents: implementer)")

    def test_every_tier_line_is_recognised_by_the_guard(self):
        for text in ("Fix typo in README", "Add a CSV export button", "Build a CRM from scratch"):
            with self.subTest(text=text):
                self.assertRegex(self.line(text), TIER_RE)

    def test_non_tier_line_names_the_kind_without_a_backticked_tier(self):
        for text, outcome, rule in (
                ("is there a way to speed up CI?", "QUESTION", "R02"),
                ("why does the deploy job keep failing?", "DIAGNOSIS", "R01"),
                ("merge uat into main", "OPERATION", "R03")):
            with self.subTest(text=text):
                line = self.line(text)
                self.assertTrue(line.startswith(f"kind: {outcome} \u2014 "), line)
                self.assertTrue(line.endswith(f" [kind/offline:{rule}; unknown: none]"), line)
                self.assertNotRegex(line, BACKTICKED_TIER_RE)

    def test_unclassified_line_sends_the_reader_to_the_router_agent(self):
        line = self.line("asdf qwerty")
        self.assertTrue(line.startswith("not classified [kind/offline:R99; "), line)
        self.assertTrue(line.endswith("] \u2014 ask the router agent"), line)
        self.assertNotRegex(line, BACKTICKED_TIER_RE)

    def test_a_live_reason_cannot_smuggle_a_tier_into_a_non_tier_line(self):
        line = router.format_line(router.RouteDecision(
            "QUESTION", "live", "not a `FEATURE` \u2014\nonly asked", "none", False, []))
        self.assertNotRegex(line, BACKTICKED_TIER_RE)
        self.assertNotIn("\n", line)
        self.assertIn("[kind/live; unknown: none]", line)


class CliTest(unittest.TestCase):
    def test_validate_passes_the_real_table(self):
        code, out, err = run_cli("--validate")
        self.assertEqual(code, 0, out + err)

    def test_validate_fails_each_kind_of_broken_table(self):
        rules = router.RULES
        first, rest, catch_all = rules[0], rules[1:-1], rules[-1]
        broken = {
            "duplicate id": (first, first._replace(example=first.example), *rest, catch_all),
            "outcome": (first._replace(outcome="MAYBE"), *rest, catch_all),
            "missing catch-all": rules[:-1],
            "catch-all is not last": (catch_all, *rules[:-1]),
            "empty table": (),
            "does not fire": (first._replace(example="asdf qwerty"), *rest, catch_all),
            "shadowed": (rest[0]._replace(id="R00", example=first.example), first, *rest, catch_all),
        }
        for name, table in broken.items():
            with self.subTest(table=name):
                self.assertTrue(router.validate_rules(table), name)
                code, _, err = run_cli("--validate", rules=table)
                self.assertEqual(code, 1, name)
                self.assertTrue(err.strip(), name)

    def test_validate_names_the_shadowed_rule(self):
        rules = router.RULES
        swapped = (rules[11]._replace(example=rules[7].example), *rules[:11], rules[12])
        problems = router.validate_rules(swapped)
        self.assertTrue(any(p.startswith("R12:") for p in problems), problems)

    def test_explain_lists_every_rule_in_order_and_the_one_that_fired(self):
        code, out, _ = run_cli("--explain", "fix logout crash and add audit log")
        self.assertEqual(code, 0)
        rows = re.findall(r"^(R\d\d)\s+(\w+)\s+(yes|no)\b", out, re.M)
        self.assertEqual([r[0] for r in rows], RULE_IDS)
        matched = dict((r[0], r[2]) for r in rows)
        self.assertEqual((matched["R01"], matched["R05"], matched["R99"]), ("no", "yes", "yes"))
        self.assertIn("fired: R05 UNCLASSIFIED", out)


class NoConfidenceTest(unittest.TestCase):
    def test_nothing_named_confidence_remains(self):
        with open(router.__file__, encoding="utf-8") as fh:
            self.assertNotIn("confidence", fh.read().lower())
        _, out, _ = run_cli("--offline", "Fix typo in README")
        self.assertEqual(json.loads(out)["outcome"], "QUICK")
        self.assertNotIn("confidence", out)

    def test_the_unreachable_strike_helpers_are_gone(self):
        self.assertFalse(hasattr(router, "check_strike_loop"))
        self.assertFalse(hasattr(router, "normalize_error_signature"))


def case(case_id, text, outcome, **extra):
    return {"id": case_id, "input": text, "expected_outcome": outcome, **extra}


class RoutingScoreTest(unittest.TestCase):
    def score(self, *cases):
        return evals.eval_routing_benchmark({"routing_cases": list(cases)})

    def counts(self, *cases):
        s = self.score(*cases)
        return s.passed, s.confident_wrong, s.deferred, s.total

    def test_right_outcome_passes(self):
        self.assertEqual(self.counts(case("a", "Fix typo in README", "QUICK"),
                                     case("b", "merge uat into main", "OPERATION")), (2, 0, 0, 2))

    def test_definite_wrong_outcome_is_counted_as_confident_wrong(self):
        s = self.score(case("a", "Fix typo in README", "PROJECT"))
        self.assertEqual((s.passed, s.confident_wrong, s.deferred), (0, 1, 0))
        self.assertEqual(
            s.failures, ["a: FAIL expected PROJECT, got QUICK (R08) for 'Fix typo in README'"])

    def test_an_unexpected_deferral_is_deferred(self):
        self.assertEqual(self.counts(case("a", "Make the app faster", "QUICK")), (0, 0, 1, 1))

    def test_expected_deferral_passes_on_unclassified(self):
        self.assertEqual(
            self.counts(case("a", "Make the app faster", "FEATURE", expect_unclassified=True)),
            (1, 0, 0, 1))

    def test_a_deferral_case_still_accepts_its_true_answer_and_no_other(self):
        true_answer = case("a", "Fix typo in README", "QUICK", expect_unclassified=True)
        wrong = case("b", "Fix typo in README", "UNCLASSIFIED", expect_unclassified=True)
        self.assertEqual(self.counts(true_answer, wrong), (1, 1, 0, 2))

    def test_the_labelled_cases_carry_no_retired_key(self):
        # A leftover expect_low_confidence would be ignored without a word.
        dataset = evals.load_dataset(evals.DEFAULT_DATASET)
        for row in dataset["routing_cases"] + dataset["routing_holdout"]:
            with self.subTest(case=row["id"]):
                self.assertIn(row.get("expected_outcome"), OUTCOMES)
                self.assertFalse({"expected_tier", "expect_low_confidence"} & set(row))


class EvalMainTest(unittest.TestCase):
    def run_main(self, dataset, *flags):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "benchmark.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(dataset, f)
            out = io.StringIO()
            argv = ["eval.py", "--dataset", path, *flags]
            # Structural checks read the real plugin files; stub them out here.
            with patch.object(sys, "argv", argv), contextlib.redirect_stdout(out), \
                    patch.object(evals, "eval_structural_invariants", return_value=(1, 1, [])), \
                    self.assertRaises(SystemExit) as ctx:
                evals.main()
            return ctx.exception.code, out.getvalue()

    GOOD = case("a", "Fix typo in README", "QUICK")
    BAD = case("h", "Make the app faster", "QUICK")

    def test_empty_holdout_is_absent_not_a_pass(self):
        code, out = self.run_main({"routing_cases": [self.GOOD], "routing_holdout": []}, "--strict")
        self.assertEqual(code, 0)
        self.assertIn("Routing Holdout Score:       0 cases — absent", out)
        self.assertNotIn("0/0", out)

    def test_strict_holdout_on_empty_holdout_fails(self):
        code, _ = self.run_main({"routing_cases": [self.GOOD]}, "--strict-holdout")
        self.assertEqual(code, 1)

    def test_holdout_failures_count_only_with_strict_holdout(self):
        dataset = {"routing_cases": [self.GOOD], "routing_holdout": [self.BAD]}
        code, out = self.run_main(dataset, "--strict")
        self.assertEqual(code, 0)
        self.assertIn("Routing Holdout Score:       0/1", out)
        self.assertIn("deferred: 1", out)
        self.assertIn("OVERALL EVAL SCORE: 2/2", out)
        code, _ = self.run_main(dataset, "--strict", "--strict-holdout")
        self.assertEqual(code, 1)

    def test_overall_block_is_not_all_green_over_a_confident_wrong_holdout(self):
        wrong = case("h", "Fix typo in README", "PROJECT")
        code, out = self.run_main({"routing_cases": [self.GOOD], "routing_holdout": [wrong]}, "--strict")
        self.assertEqual(code, 0)
        overall = out.split("OVERALL EVAL SCORE", 1)[1]
        self.assertIn("Holdout (not in the score above): passed 0/1, confident-wrong 1, deferred 0", overall)
        self.assertNotIn("Zero regressions", out)
        self.assertIn("NOT all green", overall)

    def test_deferred_only_holdout_is_named_next_to_the_closing_line(self):
        _, out = self.run_main({"routing_cases": [self.GOOD], "routing_holdout": [self.BAD]})
        closing = out.strip().splitlines()[-1]
        self.assertIn("holdout: 1 deferred", closing)

    def test_deferred_benchmark_case_fails_strict(self):
        code, out = self.run_main({"routing_cases": [self.BAD]}, "--strict")
        self.assertEqual(code, 1)
        self.assertNotIn("Zero regressions", out)


if __name__ == "__main__":
    unittest.main()

"""Offline router confidence, and how eval.py scores routing cases."""

import contextlib
import io
import json
import os
import sys
import tempfile
import unicodedata
import unittest
from unittest.mock import patch

from _load import load

router = load("scripts", "fast_router")
evals = load("scripts", "eval")

ESCALATE = 0.80  # workflow-router escalates below this


class OfflineRouterTest(unittest.TestCase):
    def assert_confident(self, text, tier):
        decision = router.classify_offline(text)
        self.assertEqual(decision.tier, tier, f"{text!r}: {decision.reason}")
        self.assertGreaterEqual(decision.confidence, ESCALATE, text)

    def assert_undecided(self, text, tier=None):
        decision = router.classify_offline(text)
        self.assertLess(decision.confidence, ESCALATE, f"{text!r} -> {decision.tier}")
        self.assertIn("could not decide", decision.reason, text)
        if tier:
            self.assertEqual(decision.tier, tier, text)

    def test_no_signal_is_low_confidence_and_smallest_tier(self):
        for text in ("Make the app faster", "improve the dashboard", "the thing with the stuff", ""):
            with self.subTest(text=text):
                self.assert_undecided(text, "QUICK")

    def test_conflicting_signals_are_low_confidence_and_smaller_tier(self):
        self.assert_undecided("Fix a typo and rewrite the whole backend from scratch", "QUICK")
        self.assert_undecided("Fix the login bug and add a password reset screen", "QUICK")

    def test_quick_word_with_scope_or_architecture_word_is_low_confidence(self):
        for text in ("Refactor the whole app into microservices",
                     "Rename the helpers across the entire codebase",
                     "Fix everything",
                     "Bump the dependencies in all services"):
            with self.subTest(text=text):
                self.assert_undecided(text, "QUICK")

    def test_question_or_bug_report_is_not_a_confident_feature(self):
        for text in ("Why does the enable toggle do nothing?",
                     "The enable toggle does nothing",
                     "Why does the app crash on start?"):
            with self.subTest(text=text):
                self.assert_undecided(text, "QUICK")

    def test_feature_verb_counts_only_where_it_is_the_action(self):
        self.assert_undecided("The allow list is wrong", "QUICK")
        for text in ("Can you add a CSV export", "We need to validate the phone number",
                     "Signup should reject disposable emails"):
            with self.subTest(text=text):
                self.assert_confident(text, "FEATURE")

    def test_building_a_whole_thing_is_never_a_confident_feature(self):
        for text in ("Build a CRM", "Create a payments service", "Develop a customer portal",
                     "Add reporting with its own database"):
            with self.subTest(text=text):
                self.assert_undecided(text)

    def test_a_larger_task_behind_a_small_first_clause_is_low_confidence(self):
        for text in ("Fix the billing system so it supports multiple currencies",
                     "Refactor the backend into separate services",
                     "Rename the app and turn it into a marketplace",
                     "Fix checkout; also we want subscriptions",
                     "Add OAuth login and replace our whole user store",
                     "Add multi currency support to everything",
                     "Build an e-commerce store"):
            with self.subTest(text=text):
                self.assert_undecided(text)

    def test_vietnamese_compound_requests_are_low_confidence(self):
        for text in ("đổi tên app rồi chuyển nó sang bán hàng",
                     "sửa lỗi thanh toán, đồng thời muốn bán gói thuê bao",
                     "sửa lỗi đăng nhập và thay cách lưu người dùng"):
            plain = unicodedata.normalize("NFD", text.replace("đ", "d"))
            plain = "".join(c for c in plain if not unicodedata.combining(c))
            for variant in (text, plain):
                with self.subTest(text=variant):
                    self.assert_undecided(variant, "QUICK")

    def test_a_conjunction_without_a_new_verb_or_a_small_unit_stays_confident(self):
        for text, tier in (
                ("Fix typo in README line 42", "QUICK"),
                ("Rename userProfileUrl to avatarUrl in types/user.ts and its callers", "QUICK"),
                ("Design and build a multi-tenant billing platform from scratch", "PROJECT"),
                ("Add an upload API and an upload dialog in settings", "FEATURE"),
                ("Create a button for the app", "FEATURE"),
                ("Build a responsive data table with sorting and pagination", "FEATURE")):
            with self.subTest(text=text):
                self.assert_confident(text, tier)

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
        for text in ("bumper stickers", "the address prefix"):
            with self.subTest(text=text):
                self.assert_undecided(text)

    def test_strong_signals(self):
        self.assert_confident("Fix the race condition in the payment ledger double-spend path", "QUICK")
        self.assert_confident("Fix the build", "QUICK")
        self.assert_confident("Add missing null check in the discount helper", "QUICK")
        self.assert_confident("Reject emails without a TLD at signup", "FEATURE")
        self.assert_confident("Build a new service for sending notifications", "PROJECT")

    def test_vietnamese_with_and_without_diacritics(self):
        pairs = (
            ("sửa lỗi chính tả trong README", "QUICK"),
            ("đổi tên biến userName", "QUICK"),
            ("nâng cấp thư viện axios", "QUICK"),
            ("thêm màn hình đăng nhập", "FEATURE"),
            ("xây dựng hệ thống quản lý kho từ đầu", "PROJECT"),
            ("viết lại toàn bộ ứng dụng bằng Flutter", "PROJECT"),
        )
        for text, tier in pairs:
            plain = unicodedata.normalize("NFD", text.replace("đ", "d"))
            plain = "".join(c for c in plain if not unicodedata.combining(c))
            # macOS can hand over decomposed (NFD) text.
            for variant in (text, plain, unicodedata.normalize("NFD", text)):
                with self.subTest(text=variant):
                    self.assert_confident(variant, tier)

    def test_english_them_is_not_vietnamese_them(self):
        self.assert_confident("Rename them to match the file", "QUICK")

    def test_announce_line_format_is_unchanged(self):
        line = router.format_line(router.RouteDecision("QUICK", 0.4, "why", False, ["implementer"]))
        self.assertEqual(line, "`QUICK` — why (confidence 0.40, serial, agents: implementer)")


def case(case_id, text, tier, **extra):
    return {"id": case_id, "input": text, "expected_tier": tier, **extra}


class RoutingScoreTest(unittest.TestCase):
    def score(self, *cases):
        return evals.eval_routing_benchmark({"routing_cases": list(cases)})

    def test_confident_right_tier_passes(self):
        s = self.score(case("a", "Fix typo in README", "QUICK"))
        self.assertEqual((s.passed, s.confident_wrong, s.deferred, s.total), (1, 0, 0, 1))

    def test_confident_wrong_tier_is_counted_as_confident_wrong(self):
        s = self.score(case("a", "Fix typo in README", "PROJECT"))
        self.assertEqual((s.passed, s.confident_wrong, s.deferred), (0, 1, 0))

    def test_low_confidence_on_a_confident_case_is_deferred(self):
        s = self.score(case("a", "Make the app faster", "QUICK"))
        self.assertEqual((s.passed, s.confident_wrong, s.deferred), (0, 0, 1))

    def test_expected_low_confidence(self):
        low = case("a", "Make the app faster", "FEATURE", expect_low_confidence=True)
        sure = case("b", "Fix typo in README", "QUICK", expect_low_confidence=True)
        s = self.score(low, sure)
        self.assertEqual((s.passed, s.confident_wrong, s.deferred), (1, 1, 0))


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
